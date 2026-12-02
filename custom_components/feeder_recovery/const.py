"""Constants for fish feeder recovery."""

DOMAIN = "feeder_recovery"
DEFAULT_MIN_INTERVAL = 15 * 60
SCAN_CACHE_TTL = 60
TITLE_PATTERN = r"^Feeder\s+(\d+)$"
DESCRIPTION_ENTITY = "input_text.feeder_{feeder}_description"
STATUS_ENTITY = "binary_sensor.feeder_{feeder}_status"
