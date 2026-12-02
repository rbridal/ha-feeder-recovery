# Example Home Assistant config

Sanitized examples only. Do not commit secrets, Tuya `local_key` values, real
LAN IPs, or device IDs.

- `configuration.yaml` — enable the integration with `feeder_recovery:`.
- Automations and scripts are created through the HA UI / config API on the
  box that owns the feeders. Names in use on home-ha:

  - `script.fish_feeder_recover_and_alert`
  - `script.fish_feeder_feed_with_recovery` (3 PM auto-feed calls this;
    original `script.fish_feeder_feed` is unchanged)
  - `automation.fish_feeders_offline_recovery`
  - `automation.fish_feeders_back_online_resolve`

BotReact route: `home-ha/fish-feeder/offline`. Event IDs:
`home-ha-fish-feeder-<N>-offline` (and a resolved event under the same id).

`feeder_recovery.check` fields: `feeder` (optional 1–4), `dry_run`, `force`.
When a device ID is not on the LAN, the result is `not_found` with
`likely_cause`: "not on network - check power/Wi-Fi".
