"""Config flow for gpsd_local: subnet scan or manual entry + OptionsFlow."""

from __future__ import annotations

import asyncio
import ipaddress
import logging
import socket
from typing import Any

import voluptuous as vol

from homeassistant.config_entries import ConfigEntry, ConfigFlow, ConfigFlowResult, OptionsFlow
from homeassistant.const import CONF_HOST, CONF_PORT
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import selector
from homeassistant.helpers.selector import (
    NumberSelector,
    NumberSelectorConfig,
    NumberSelectorMode,
    SelectSelector,
    SelectSelectorConfig,
    SelectSelectorMode,
    TextSelector,
)

from .const import (
    CONF_MOVING_INTERVAL,
    CONF_SPEED_THRESHOLD,
    CONF_STATIONARY_INTERVAL,
    DEFAULT_MOVING_INTERVAL,
    DEFAULT_PORT,
    DEFAULT_SPEED_THRESHOLD,
    DEFAULT_STATIONARY_INTERVAL,
    DOMAIN,
)

_LOGGER = logging.getLogger(__name__)

SCAN_CONNECT_TIMEOUT = 0.5
SCAN_CONCURRENCY = 80
VERIFY_CONNECT_TIMEOUT = 5.0


def _getLocalIp() -> str | None:
    """Return the primary local IPv4 address via a dummy UDP connect."""
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
            sock.connect(("8.8.8.8", 80))
            return sock.getsockname()[0]
    except OSError:
        return None


async def _checkPort(host: str, port: int, timeout: float) -> bool:
    """Return True if TCP port is reachable on host."""
    try:
        _, writer = await asyncio.wait_for(
            asyncio.open_connection(host, port), timeout=timeout
        )
        writer.close()
        try:
            await writer.wait_closed()
        except OSError:
            pass
        return True
    except (OSError, asyncio.TimeoutError):
        return False


async def _scanSubnet(hass: HomeAssistant, port: int) -> list[str]:
    """Concurrently scan the local /24 subnet for the given port."""
    localIp = await hass.async_add_executor_job(_getLocalIp)
    if not localIp:
        _LOGGER.warning("gpsd_local: could not determine local IP for subnet scan")
        return []

    try:
        network = ipaddress.ip_network(f"{localIp}/24", strict=False)
    except ValueError:
        return []

    sem = asyncio.Semaphore(SCAN_CONCURRENCY)

    async def checkHost(ip: str) -> str | None:
        async with sem:
            if await _checkPort(ip, port, SCAN_CONNECT_TIMEOUT):
                return ip
        return None

    results = await asyncio.gather(*(checkHost(str(ip)) for ip in network.hosts()))
    found = [r for r in results if r is not None]
    _LOGGER.debug("gpsd_local subnet scan found: %s", found)
    return found


def _optionsSchema(defaults: dict) -> vol.Schema:
    return vol.Schema(
        {
            vol.Required(
                CONF_STATIONARY_INTERVAL,
                default=defaults.get(CONF_STATIONARY_INTERVAL, DEFAULT_STATIONARY_INTERVAL),
            ): NumberSelector(
                NumberSelectorConfig(min=5, max=3600, step=1, mode=NumberSelectorMode.BOX, unit_of_measurement="s")
            ),
            vol.Required(
                CONF_MOVING_INTERVAL,
                default=defaults.get(CONF_MOVING_INTERVAL, DEFAULT_MOVING_INTERVAL),
            ): NumberSelector(
                NumberSelectorConfig(min=1, max=60, step=1, mode=NumberSelectorMode.BOX, unit_of_measurement="s")
            ),
            vol.Required(
                CONF_SPEED_THRESHOLD,
                default=defaults.get(CONF_SPEED_THRESHOLD, DEFAULT_SPEED_THRESHOLD),
            ): NumberSelector(
                NumberSelectorConfig(min=0.1, max=10.0, step=0.1, mode=NumberSelectorMode.BOX, unit_of_measurement="m/s")
            ),
        }
    )


class GpsdLocalConfigFlow(ConfigFlow, domain=DOMAIN):
    """Handle the initial setup config flow."""

    VERSION = 1

    def __init__(self) -> None:
        self._scanTask: asyncio.Task | None = None
        self._foundHosts: list[str] = []
        self._host: str = ""
        self._port: int = DEFAULT_PORT

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        return self.async_show_menu(
            step_id="user",
            menu_options=["scan", "manual"],
        )

    async def async_step_scan(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Start or await the subnet scan task."""
        if not self._scanTask:
            self._scanTask = self.hass.async_create_task(
                _scanSubnet(self.hass, DEFAULT_PORT)
            )

        if not self._scanTask.done():
            return self.async_show_progress(
                step_id="scan",
                progress_action="scanning",
                progress_task=self._scanTask,
            )

        self._foundHosts = self._scanTask.result() or []
        return self.async_show_progress_done(next_step_id="pick")

    async def async_step_pick(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Let the user pick a discovered gpsd host."""
        if not self._foundHosts:
            return await self.async_step_manual()

        if user_input is not None:
            self._host = user_input[CONF_HOST]
            self._port = DEFAULT_PORT
            return await self.async_step_options_initial()

        return self.async_show_form(
            step_id="pick",
            data_schema=vol.Schema(
                {
                    vol.Required(CONF_HOST): SelectSelector(
                        SelectSelectorConfig(
                            options=self._foundHosts,
                            mode=SelectSelectorMode.LIST,
                        )
                    )
                }
            ),
        )

    async def async_step_manual(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Manual host/port entry with connection test."""
        errors: dict[str, str] = {}

        if user_input is not None:
            host = user_input[CONF_HOST].strip()
            port = int(user_input[CONF_PORT])
            if await _checkPort(host, port, VERIFY_CONNECT_TIMEOUT):
                self._host = host
                self._port = port
                return await self.async_step_options_initial()
            errors["base"] = "cannot_connect"

        return self.async_show_form(
            step_id="manual",
            data_schema=vol.Schema(
                {
                    vol.Required(CONF_HOST, default=self._host or "192.168.1.1"): TextSelector(),
                    vol.Required(CONF_PORT, default=DEFAULT_PORT): NumberSelector(
                        NumberSelectorConfig(min=1, max=65535, step=1, mode=NumberSelectorMode.BOX)
                    ),
                }
            ),
            errors=errors,
        )

    async def async_step_options_initial(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Set adaptive polling intervals during initial setup."""
        if user_input is not None:
            await self.async_set_unique_id(f"{self._host}:{self._port}")
            self._abort_if_unique_id_configured()
            return self.async_create_entry(
                title=f"gpsd @ {self._host}:{self._port}",
                data={CONF_HOST: self._host, CONF_PORT: self._port},
                options={
                    CONF_STATIONARY_INTERVAL: int(user_input[CONF_STATIONARY_INTERVAL]),
                    CONF_MOVING_INTERVAL: int(user_input[CONF_MOVING_INTERVAL]),
                    CONF_SPEED_THRESHOLD: float(user_input[CONF_SPEED_THRESHOLD]),
                },
            )

        return self.async_show_form(
            step_id="options_initial",
            data_schema=_optionsSchema({}),
            description_placeholders={
                "host": self._host,
                "port": str(self._port),
            },
        )

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> GpsdLocalOptionsFlow:
        return GpsdLocalOptionsFlow()


class GpsdLocalOptionsFlow(OptionsFlow):
    """Handle options (adaptive polling settings)."""

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        if user_input is not None:
            return self.async_create_entry(
                data={
                    CONF_STATIONARY_INTERVAL: int(user_input[CONF_STATIONARY_INTERVAL]),
                    CONF_MOVING_INTERVAL: int(user_input[CONF_MOVING_INTERVAL]),
                    CONF_SPEED_THRESHOLD: float(user_input[CONF_SPEED_THRESHOLD]),
                }
            )

        return self.async_show_form(
            step_id="init",
            data_schema=_optionsSchema(dict(self.config_entry.options)),
        )
