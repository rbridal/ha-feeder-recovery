# Fish Feeder Recovery

Home Assistant service integration for the house Petbank (tuya_local) fish feeders.

When a feeder has been offline long enough that it likely got a new DHCP address, this
integration scans the LAN for the feeder's Tuya device ID, updates the `tuya_local`
config entry host if it changed, and reloads that entry. Automations on home-ha then
send BotReact alerts.

No secrets are stored in this package. Device local keys are never logged.

## Services

- `feeder_recovery.check`
  - `feeder` (optional, 1–4): one feeder, or omit to check all discovered `Feeder N` entries
  - `dry_run` (optional, default false): scan and report only; do not write or reload
  - `force` (optional, default false): ignore the 15-minute rate limit and rewrite the host even if it is unchanged (used for tests)

The service returns a `results` list with `feeder`, `description`, `configured_host`,
`current_ip`, and `result` (`updated`, `unchanged`, `not_found`, `rate_limited`, `error`). A `not_found` result includes `likely_cause`: "not on network - check power/Wi-Fi".

## Safety

- Never presses feed buttons
- Never logs or returns `local_key`
- At most one update attempt per feeder every 15 minutes unless `force` is set


## Enable

Add this to `configuration.yaml` (no options, no secrets) and restart:

```yaml
feeder_recovery:
```

Example snippets: [examples/](examples/).
