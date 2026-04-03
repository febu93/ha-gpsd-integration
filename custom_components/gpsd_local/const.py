"""Constants for the gpsd_local integration."""

DOMAIN = "gpsd_local"

DEFAULT_PORT = 2947
GPSD_WATCH_COMMAND = '?WATCH={"enable":true,"json":true};\n'

CONF_STATIONARY_INTERVAL = "stationaryInterval"
CONF_MOVING_INTERVAL = "movingInterval"
CONF_SPEED_THRESHOLD = "speedThreshold"

DEFAULT_STATIONARY_INTERVAL = 60
DEFAULT_MOVING_INTERVAL = 10
DEFAULT_SPEED_THRESHOLD = 0.5  # m/s

CONNECT_TIMEOUT = 10.0
READ_TIMEOUT = 5.0
DRAIN_TIMEOUT = 0.3

FIX_MODE_MAP = {
    0: "unknown",
    1: "no_fix",
    2: "2d_fix",
    3: "3d_fix",
}
