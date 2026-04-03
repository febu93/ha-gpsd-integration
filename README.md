# GPS (gpsd local) – Home Assistant Custom Integration

A HACS-compatible custom integration that reads live GPS data from a running [gpsd](https://gpsd.gitlab.io/gpsd/) daemon over TCP and exposes it as Home Assistant entities.

**Why not the built-in GPSD integration?**
The official `gpsd` core integration depends on `gps3`, a Python package last updated in 2016 that breaks on Python 3.9+ and uses blocking threads. This integration uses pure `asyncio` with zero extra dependencies.

---

## Features

- **Zero dependencies** – raw `asyncio` TCP, standard library only
- **Adaptive polling** – slow updates when stationary, fast when moving
- **device_tracker** entity with lat/lon on the HA map + speed, altitude, climb, heading as attributes
- **Sensors**: fix mode (no fix / 2D / 3D), satellites in view, satellites used
- **Network scan** – Config Flow can scan your local subnet for gpsd on port 2947
- **OptionsFlow** – change polling intervals anytime without re-adding the integration

---

## Installation via HACS

1. In HA: **HACS → Integrations → ⋮ → Custom repositories**
2. Add `https://github.com/febu93/ha-gpsd-integration` as type **Integration**
3. Install **GPS (gpsd local)**
4. Restart Home Assistant

### Manual installation

Copy `custom_components/gpsd_local/` into your HA config directory under `custom_components/`.

---

## Setup

**Settings → Devices & Services → Add Integration → GPS (gpsd local)**

You will be offered two options:

| Option | When to use |
|--------|-------------|
| **Scan local network** | gpsd is somewhere in your LAN – HA scans your /24 subnet for port 2947 |
| **Manual entry** | You know the IP / use a non-standard port |

> **Tip:** gpsd must be reachable by the HA host directly. If using the [gpsd add-on](https://github.com/febu93/ha-addon-gpsd), use the host machine's LAN IP (e.g. `192.168.1.10`), **not** `127.0.0.1`.

---

## Entities

### device_tracker

| Attribute | Source |
|-----------|--------|
| Latitude / Longitude | `TPV.lat` / `TPV.lon` |
| Location accuracy | RMS of `TPV.epx` + `TPV.epy` (metres) |
| `speed` | `TPV.speed` (m/s) |
| `altitude` | `TPV.altHAE` (metres) |
| `climb` | `TPV.climb` (m/s) |
| `heading` | `TPV.track` (degrees) |
| `gps_time` | `TPV.time` (ISO 8601) |

### Sensors

| Entity | Description |
|--------|-------------|
| Fix mode | `unknown` / `no_fix` / `2d_fix` / `3d_fix` |
| Satellites in view | Total satellites seen by receiver |
| Satellites used | Satellites contributing to the fix |

---

## Adaptive Polling

| Situation | Interval |
|-----------|----------|
| Speed ≤ threshold | **Stationary interval** (default 60 s) |
| Speed > threshold | **Moving interval** (default 10 s) |

All three values are configurable via **Settings → Devices & Services → GPS (gpsd local) → Configure**.

---

## Requirements

- Home Assistant ≥ 2024.8
- A running [gpsd](https://gpsd.gitlab.io/gpsd/) daemon reachable by the HA host on TCP port 2947 (or custom)
