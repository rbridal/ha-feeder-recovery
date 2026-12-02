"""Scan for Petbank feeder IPs and update tuya_local hosts when they change."""

from __future__ import annotations

import logging
import re
import time
from typing import Any

from homeassistant.core import HomeAssistant, ServiceCall, ServiceResponse, SupportsResponse
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.typing import ConfigType

import voluptuous as vol

from .const import (
    DEFAULT_MIN_INTERVAL,
    DESCRIPTION_ENTITY,
    DOMAIN,
    SCAN_CACHE_TTL,
    STATUS_ENTITY,
    TITLE_PATTERN,
)

_LOGGER = logging.getLogger(__name__)

# Never log, return, or copy these config-entry keys.
_SECRET_KEYS = frozenset({"local_key", "key", "token", "password", "secret"})

TUYA_DOMAIN = "tuya_local"

CONFIG_SCHEMA = cv.empty_config_schema(DOMAIN)

SERVICE_CHECK = "check"

SERVICE_SCHEMA = vol.Schema(
    {
        vol.Optional("feeder"): vol.All(vol.Coerce(int), vol.Range(min=1, max=4)),
        vol.Optional("dry_run", default=False): cv.boolean,
        vol.Optional("force", default=False): cv.boolean,
    }
)


def _safe_host(entry) -> str | None:
    data = entry.data or {}
    options = entry.options or {}
    host = data.get("host") or options.get("host")
    if isinstance(host, str) and host:
        return host
    return None


def _discover_feeders(hass: HomeAssistant) -> dict[int, Any]:
    found: dict[int, Any] = {}
    pattern = re.compile(TITLE_PATTERN, re.IGNORECASE)
    for entry in hass.config_entries.async_entries(TUYA_DOMAIN):
        title = (entry.title or "").strip()
        match = pattern.match(title)
        if not match:
            continue
        number = int(match.group(1))
        found[number] = entry
    return found


def _description(hass: HomeAssistant, feeder: int) -> str:
    state = hass.states.get(DESCRIPTION_ENTITY.format(feeder=feeder))
    if state is None:
        return ""
    if state.state in ("unknown", "unavailable", ""):
        return ""
    return str(state.state).strip()


def _scan_lan() -> dict[str, str]:
    """Return device_id -> ip. Only those two fields are kept."""
    import tinytuya  # noqa: WPS433 — optional runtime dep

    raw = tinytuya.deviceScan(verbose=False, maxretry=3)
    mapping: dict[str, str] = {}
    if not isinstance(raw, dict):
        return mapping
    for ip, info in raw.items():
        if not isinstance(info, dict):
            continue
        device_id = info.get("gwId") or info.get("id") or info.get("devId")
        if device_id and ip:
            mapping[str(device_id)] = str(ip)
    return mapping


async def _get_scan(hass: HomeAssistant, cache: dict[str, Any]) -> dict[str, str]:
    now = time.monotonic()
    cached = cache.get("scan")
    cached_at = cache.get("scan_at", 0)
    if cached is not None and now - cached_at < SCAN_CACHE_TTL:
        return cached
    mapping = await hass.async_add_executor_job(_scan_lan)
    cache["scan"] = mapping
    cache["scan_at"] = now
    _LOGGER.info("Feeder LAN scan found %s Tuya device(s)", len(mapping))
    return mapping


async def _check_one(
    hass: HomeAssistant,
    cache: dict[str, Any],
    feeder: int,
    entry,
    scan: dict[str, str],
    dry_run: bool,
    force: bool,
) -> dict[str, Any]:
    unique_id = entry.unique_id or ""
    configured = _safe_host(entry)
    current = scan.get(unique_id)
    result: dict[str, Any] = {
        "feeder": feeder,
        "title": entry.title,
        "description": _description(hass, feeder),
        "configured_host": configured,
        "current_ip": current,
        "entry_state": entry.state.value if hasattr(entry.state, "value") else str(entry.state),
        "result": "error",
    }

    if not current:
        result["result"] = "not_found"
        result["likely_cause"] = "not on network - check power/Wi-Fi"
        _LOGGER.info(
            "Feeder %s not found on the LAN (configured host %s); not on network - check power/Wi-Fi",
            feeder,
            configured,
        )
        return result

    if current == configured and not force:
        result["result"] = "unchanged"
        _LOGGER.info("Feeder %s still at %s", feeder, current)
        return result

    if dry_run:
        result["result"] = "would_update" if current != configured else "would_rewrite"
        _LOGGER.info(
            "Feeder %s dry-run: configured %s, current %s, result %s",
            feeder,
            configured,
            current,
            result["result"],
        )
        return result

    last_attempt = cache.setdefault("last_attempt", {})
    now = time.monotonic()
    previous = last_attempt.get(feeder, 0)
    if not force and now - previous < DEFAULT_MIN_INTERVAL:
        result["result"] = "rate_limited"
        result["retry_after_s"] = int(DEFAULT_MIN_INTERVAL - (now - previous))
        _LOGGER.info("Feeder %s recovery rate-limited", feeder)
        return result

    last_attempt[feeder] = now

    try:
        new_data = {
            key: value
            for key, value in (entry.data or {}).items()
            if key not in _SECRET_KEYS
        }
        # Preserve secret keys without reading them into logs.
        for key, value in (entry.data or {}).items():
            if key in _SECRET_KEYS:
                new_data[key] = value
        new_data["host"] = current

        new_options = dict(entry.options or {})
        if "host" in new_options:
            new_options["host"] = current

        hass.config_entries.async_update_entry(
            entry,
            data=new_data,
            options=new_options if new_options else entry.options,
        )
        # Do not keep new_data around in result or logs.
        del new_data

        reload_ok = await hass.config_entries.async_reload(entry.entry_id)
        result["result"] = "updated" if current != configured else "rewritten"
        result["reloaded"] = bool(reload_ok)
        result["old_host"] = configured
        result["new_host"] = current
        _LOGGER.info(
            "Feeder %s host %s -> %s (force=%s, reloaded=%s)",
            feeder,
            configured,
            current,
            force,
            reload_ok,
        )
    except Exception as err:  # noqa: BLE001 — return a structured error to the service
        result["result"] = "error"
        result["error"] = err.__class__.__name__
        _LOGGER.exception("Feeder %s host update failed: %s", feeder, err.__class__.__name__)
    return result


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Set up the feeder recovery service (YAML-less, no config entry)."""
    hass.data.setdefault(DOMAIN, {"scan": None, "scan_at": 0, "last_attempt": {}})
    cache: dict[str, Any] = hass.data[DOMAIN]

    async def handle_check(call: ServiceCall) -> ServiceResponse:
        dry_run = bool(call.data.get("dry_run", False))
        force = bool(call.data.get("force", False))
        only = call.data.get("feeder")
        feeders = _discover_feeders(hass)
        scan = await _get_scan(hass, cache)

        numbers = [only] if only else sorted(feeders)
        results = []
        for number in numbers:
            entry = feeders.get(number)
            if entry is None:
                results.append(
                    {
                        "feeder": number,
                        "title": None,
                        "description": _description(hass, number),
                        "configured_host": None,
                        "current_ip": None,
                        "result": "no_entry",
                    }
                )
                continue
            results.append(
                await _check_one(hass, cache, number, entry, scan, dry_run, force)
            )
        return {"results": results}

    hass.services.async_register(
        DOMAIN,
        SERVICE_CHECK,
        handle_check,
        schema=SERVICE_SCHEMA,
        supports_response=SupportsResponse.OPTIONAL,
    )
    _LOGGER.info("Fish feeder recovery service registered")
    return True


async def async_setup_entry(hass: HomeAssistant, entry) -> bool:
    """Unused — this integration has no config entry."""
    return True
