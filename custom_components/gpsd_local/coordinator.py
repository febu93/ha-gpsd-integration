"""DataUpdateCoordinator for gpsd_local: asyncio TCP + adaptive polling."""

from __future__ import annotations

import asyncio
import json
import logging
import math
from dataclasses import dataclass
from datetime import timedelta

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_HOST, CONF_PORT
from homeassistant.core import HomeAssistant
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .const import (
    CONF_MOVING_INTERVAL,
    CONF_SPEED_THRESHOLD,
    CONF_STATIONARY_INTERVAL,
    CONNECT_TIMEOUT,
    DEFAULT_MOVING_INTERVAL,
    DEFAULT_SPEED_THRESHOLD,
    DEFAULT_STATIONARY_INTERVAL,
    DOMAIN,
    DRAIN_TIMEOUT,
    GPSD_WATCH_COMMAND,
    READ_TIMEOUT,
)

_LOGGER = logging.getLogger(__name__)


@dataclass
class GpsdData:
    """Snapshot of a single gpsd poll cycle."""

    mode: int = 0
    latitude: float | None = None
    longitude: float | None = None
    altitude: float | None = None
    speed: float | None = None
    climb: float | None = None
    heading: float | None = None
    epx: float | None = None
    epy: float | None = None
    time: str | None = None
    satellitesTotal: int | None = None
    satellitesUsed: int | None = None

    @property
    def locationAccuracy(self) -> float:
        """Horizontal position error in metres (RMS of epx/epy)."""
        if self.epx is not None and self.epy is not None:
            return round(math.sqrt((self.epx**2 + self.epy**2) / 2), 1)
        if self.epx is not None:
            return round(self.epx, 1)
        if self.epy is not None:
            return round(self.epy, 1)
        return 0.0


class GpsdCoordinator(DataUpdateCoordinator[GpsdData]):
    """Manage a persistent TCP connection to gpsd with adaptive polling."""

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        self._host: str = entry.data[CONF_HOST]
        self._port: int = entry.data[CONF_PORT]
        self._stationaryInterval: int = entry.options.get(
            CONF_STATIONARY_INTERVAL, DEFAULT_STATIONARY_INTERVAL
        )
        self._movingInterval: int = entry.options.get(
            CONF_MOVING_INTERVAL, DEFAULT_MOVING_INTERVAL
        )
        self._speedThreshold: float = entry.options.get(
            CONF_SPEED_THRESHOLD, DEFAULT_SPEED_THRESHOLD
        )
        self._reader: asyncio.StreamReader | None = None
        self._writer: asyncio.StreamWriter | None = None

        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=DOMAIN,
            update_interval=timedelta(seconds=self._stationaryInterval),
        )

    async def _async_setup(self) -> None:
        """Open TCP connection to gpsd and send the WATCH command."""
        await self._connect()

    async def _connect(self) -> None:
        """Establish a fresh TCP connection."""
        try:
            self._reader, self._writer = await asyncio.wait_for(
                asyncio.open_connection(self._host, self._port),
                timeout=CONNECT_TIMEOUT,
            )
            self._writer.write(GPSD_WATCH_COMMAND.encode())
            await self._writer.drain()
            _LOGGER.debug("Connected to gpsd at %s:%s", self._host, self._port)
        except (OSError, asyncio.TimeoutError) as err:
            self._reader = None
            self._writer = None
            raise UpdateFailed(f"Cannot connect to gpsd at {self._host}:{self._port}: {err}") from err

    def _isConnected(self) -> bool:
        return self._writer is not None and not self._writer.is_closing()

    async def _async_update_data(self) -> GpsdData:
        """Drain the gpsd stream and return the most recent TPV/SKY data."""
        if not self._isConnected():
            await self._connect()

        latestTpv: dict | None = None
        latestSky: dict | None = None

        try:
            while True:
                # Use READ_TIMEOUT for the very first message,
                # then DRAIN_TIMEOUT to flush remaining buffered lines.
                timeout = DRAIN_TIMEOUT if (latestTpv or latestSky) else READ_TIMEOUT
                line = await asyncio.wait_for(
                    self._reader.readline(),  # type: ignore[union-attr]
                    timeout=timeout,
                )
                if not line:
                    self._reader = None
                    self._writer = None
                    raise UpdateFailed("gpsd closed the connection unexpectedly")

                try:
                    msg: dict = json.loads(line.decode().strip())
                except (json.JSONDecodeError, UnicodeDecodeError):
                    continue

                cls = msg.get("class")
                if cls == "TPV":
                    latestTpv = msg
                elif cls == "SKY":
                    latestSky = msg

        except asyncio.TimeoutError:
            pass  # Buffer fully drained
        except (OSError, ConnectionResetError) as err:
            self._reader = None
            self._writer = None
            raise UpdateFailed(f"Connection to gpsd lost: {err}") from err

        if latestTpv is None:
            raise UpdateFailed("No TPV message received from gpsd within timeout")

        data = GpsdData(
            mode=latestTpv.get("mode", 0),
            latitude=latestTpv.get("lat"),
            longitude=latestTpv.get("lon"),
            altitude=latestTpv.get("altHAE") or latestTpv.get("alt"),
            speed=latestTpv.get("speed"),
            climb=latestTpv.get("climb"),
            heading=latestTpv.get("track"),
            epx=latestTpv.get("epx"),
            epy=latestTpv.get("epy"),
            time=latestTpv.get("time"),
        )

        if latestSky:
            sats = latestSky.get("satellites", [])
            if isinstance(sats, list):
                data.satellitesTotal = len(sats)
                data.satellitesUsed = sum(
                    1 for s in sats if isinstance(s, dict) and s.get("used", False)
                )

        speed = data.speed or 0.0
        self.update_interval = timedelta(
            seconds=self._movingInterval if speed > self._speedThreshold else self._stationaryInterval
        )

        return data

    async def async_shutdown(self) -> None:
        """Close the TCP connection cleanly on shutdown."""
        if self._writer and not self._writer.is_closing():
            self._writer.close()
            try:
                await self._writer.wait_closed()
            except OSError:
                pass
        await super().async_shutdown()
