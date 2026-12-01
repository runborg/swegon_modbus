"""Config flow for the Swegon Modbus integration."""

from __future__ import annotations

import asyncio
import logging
from typing import Any, Self

from pymodbus.client import AsyncModbusSerialClient, AsyncModbusTcpClient
import voluptuous as vol

from homeassistant.config_entries import ConfigFlow, ConfigFlowResult
from homeassistant.const import CONF_HOST, CONF_PORT
from homeassistant.helpers.selector import (
    NumberSelector,
    NumberSelectorConfig,
    NumberSelectorMode,
    SelectOptionDict,
    SelectSelector,
    SelectSelectorConfig,
    SelectSelectorMode,
    TextSelector,
    TextSelectorConfig,
    TextSelectorType,
)

from .const import (
    CONF_BAUDRATE,
    CONF_BYTESIZE,
    CONF_PARITY,
    CONF_UNIT_ID,
    CONF_STOPBITS,
    CONF_TRANSPORT,
    DEFAULT_BAUDRATE,
    DEFAULT_BYTESIZE,
    DEFAULT_PARITY,
    DEFAULT_UNIT_ID,
    DEFAULT_STOPBITS,
    DEFAULT_TCP_PORT,
    DOMAIN,
    TRANSPORT_RTU,
    TRANSPORT_TCP,
)

_LOGGER = logging.getLogger(__name__)


class SwegonModbusConfigFlow(ConfigFlow, domain=DOMAIN):
    """Handle a config flow for Swegon Modbus."""

    VERSION = 1
    MINOR_VERSION = 1

    def is_matching(self, other_flow: Self) -> bool:
        """Return False — duplicate detection is handled via unique IDs."""
        return False

    @staticmethod
    def _rtu_schema(defaults: dict[str, Any] | None = None) -> vol.Schema:
        """Build the RTU connection form schema."""
        d = defaults or {}
        return vol.Schema(
            {
                vol.Required(
                    CONF_PORT, default=d.get(CONF_PORT, vol.UNDEFINED)
                ): TextSelector(TextSelectorConfig(type=TextSelectorType.TEXT)),
                vol.Required(
                    CONF_UNIT_ID, default=d.get(CONF_UNIT_ID, DEFAULT_UNIT_ID)
                ): NumberSelector(
                    NumberSelectorConfig(
                        min=1, max=247, step=1, mode=NumberSelectorMode.BOX
                    )
                ),
                vol.Required(
                    CONF_BAUDRATE, default=d.get(CONF_BAUDRATE, DEFAULT_BAUDRATE)
                ): NumberSelector(
                    NumberSelectorConfig(
                        min=300, max=115200, step=1, mode=NumberSelectorMode.BOX
                    )
                ),
                vol.Required(
                    CONF_BYTESIZE, default=d.get(CONF_BYTESIZE, DEFAULT_BYTESIZE)
                ): NumberSelector(
                    NumberSelectorConfig(
                        min=5, max=8, step=1, mode=NumberSelectorMode.BOX
                    )
                ),
                vol.Required(
                    CONF_PARITY, default=d.get(CONF_PARITY, DEFAULT_PARITY)
                ): SelectSelector(
                    SelectSelectorConfig(
                        options=[
                            SelectOptionDict(value="N", label="None"),
                            SelectOptionDict(value="E", label="Even"),
                            SelectOptionDict(value="O", label="Odd"),
                        ],
                        mode=SelectSelectorMode.LIST,
                    )
                ),
                vol.Required(
                    CONF_STOPBITS,
                    default=str(d.get(CONF_STOPBITS, DEFAULT_STOPBITS)),
                ): SelectSelector(
                    SelectSelectorConfig(
                        options=[
                            SelectOptionDict(value="1", label="1"),
                            SelectOptionDict(value="2", label="2"),
                        ],
                        mode=SelectSelectorMode.LIST,
                    )
                ),
            }
        )

    @staticmethod
    def _tcp_schema(defaults: dict[str, Any] | None = None) -> vol.Schema:
        """Build the TCP connection form schema."""
        d = defaults or {}
        return vol.Schema(
            {
                vol.Required(
                    CONF_HOST, default=d.get(CONF_HOST, vol.UNDEFINED)
                ): TextSelector(TextSelectorConfig(type=TextSelectorType.TEXT)),
                vol.Required(
                    CONF_PORT, default=d.get(CONF_PORT, DEFAULT_TCP_PORT)
                ): NumberSelector(
                    NumberSelectorConfig(
                        min=1, max=65535, step=1, mode=NumberSelectorMode.BOX
                    )
                ),
                vol.Required(
                    CONF_UNIT_ID, default=d.get(CONF_UNIT_ID, DEFAULT_UNIT_ID)
                ): NumberSelector(
                    NumberSelectorConfig(
                        min=1, max=247, step=1, mode=NumberSelectorMode.BOX
                    )
                ),
            }
        )

    @staticmethod
    async def _async_test_rtu_connection(user_input: dict[str, Any]) -> dict[str, str]:
        """Test an RTU connection and validate device identity."""
        client = AsyncModbusSerialClient(
            port=user_input[CONF_PORT],
            baudrate=int(user_input[CONF_BAUDRATE]),
            bytesize=int(user_input[CONF_BYTESIZE]),
            parity=user_input[CONF_PARITY],
            stopbits=int(user_input[CONF_STOPBITS]),
        )
        return await SwegonModbusConfigFlow._async_test_connection(
            client, int(user_input[CONF_UNIT_ID])
        )

    @staticmethod
    async def _async_test_tcp_connection(user_input: dict[str, Any]) -> dict[str, str]:
        """Test a TCP connection and validate device identity."""
        client = AsyncModbusTcpClient(
            host=user_input[CONF_HOST], port=int(user_input[CONF_PORT]), timeout=3
        )
        return await SwegonModbusConfigFlow._async_test_connection(
            client, int(user_input[CONF_UNIT_ID])
        )

    @staticmethod
    async def _async_test_connection(
        client: AsyncModbusSerialClient | AsyncModbusTcpClient, unit_id: int
    ) -> dict[str, str]:
        """Connect and read the firmware version register."""
        try:
            connected = await asyncio.wait_for(client.connect(), timeout=10.0)
            if not connected:
                _LOGGER.debug("Modbus connection test failed (connection returned False)")
                return {"base": "cannot_connect"}

            # Validate device identity by reading firmware major version (3x6001)
            result = await asyncio.wait_for(
                client.read_input_registers(6000, count=1, device_id=unit_id),
                timeout=10.0,
            )
            if result.isError():
                _LOGGER.debug(
                    "Modbus device validation failed: cannot read firmware register"
                )
                return {"base": "cannot_connect"}

        except asyncio.TimeoutError:
            _LOGGER.debug("Modbus connection or device read test timed out", exc_info=True)
            return {"base": "cannot_connect"}
        except Exception:  # noqa: BLE001
            _LOGGER.debug("Modbus connection test failed", exc_info=True)
            return {"base": "cannot_connect"}
        finally:
            client.close()

        return {}

    async def async_step_import(self, import_data: dict[str, Any]) -> ConfigFlowResult:
        """Create a config entry from a configuration.yaml entry."""
        if import_data.get(CONF_TRANSPORT, TRANSPORT_RTU) == TRANSPORT_TCP:
            data = {
                CONF_TRANSPORT: TRANSPORT_TCP,
                CONF_HOST: import_data[CONF_HOST],
                CONF_PORT: int(import_data.get(CONF_PORT, DEFAULT_TCP_PORT)),
                CONF_UNIT_ID: int(import_data.get(CONF_UNIT_ID, DEFAULT_UNIT_ID)),
            }
            self._async_abort_entries_match(data)
            await self.async_set_unique_id(self._tcp_unique_id(data))
            self._abort_if_unique_id_configured()
            return self.async_create_entry(
                title=f"Swegon CASA TCP {data[CONF_HOST]}:{data[CONF_PORT]}", data=data
            )

        port = import_data[CONF_PORT]
        unit_id = import_data.get(CONF_UNIT_ID, DEFAULT_UNIT_ID)
        unique_id = f"rtu_{str(port).replace('/', '_')}_{unit_id}"
        data = {
            CONF_PORT: port,
            CONF_UNIT_ID: unit_id,
            CONF_BAUDRATE: import_data.get(CONF_BAUDRATE, DEFAULT_BAUDRATE),
            CONF_BYTESIZE: import_data.get(CONF_BYTESIZE, DEFAULT_BYTESIZE),
            CONF_PARITY: import_data.get(CONF_PARITY, DEFAULT_PARITY),
            CONF_STOPBITS: import_data.get(CONF_STOPBITS, DEFAULT_STOPBITS),
        }

        # Match on the connection data too: an entry's unique_id can be stale,
        # and a second entry for the same device would poll it in parallel.
        self._async_abort_entries_match({CONF_PORT: port, CONF_UNIT_ID: unit_id})
        await self.async_set_unique_id(unique_id)
        self._abort_if_unique_id_configured()
        return self.async_create_entry(title=f"Swegon CASA RTU {port}", data=data)

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Choose the connection type."""
        if user_input is not None:
            if user_input[CONF_TRANSPORT] == TRANSPORT_TCP:
                return await self.async_step_tcp()
            return await self.async_step_rtu()
        return self.async_show_form(
            step_id="user",
            data_schema=vol.Schema(
                {
                    vol.Required(CONF_TRANSPORT, default=TRANSPORT_RTU): SelectSelector(
                        SelectSelectorConfig(
                            options=[
                                SelectOptionDict(value=TRANSPORT_RTU, label="Modbus RTU (serial)"),
                                SelectOptionDict(value=TRANSPORT_TCP, label="Modbus TCP"),
                            ],
                            mode=SelectSelectorMode.LIST,
                        )
                    )
                }
            ),
        )

    @staticmethod
    def _tcp_unique_id(data: dict[str, Any]) -> str:
        """Identify a device by its TCP endpoint and unit ID."""
        return f"tcp_{data[CONF_HOST]}_{data[CONF_PORT]}_{data[CONF_UNIT_ID]}"

    async def async_step_tcp(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Gather TCP settings and test the connection."""
        errors: dict[str, str] = {}
        if user_input is not None:
            data = {
                CONF_TRANSPORT: TRANSPORT_TCP,
                CONF_HOST: user_input[CONF_HOST],
                CONF_PORT: int(user_input[CONF_PORT]),
                CONF_UNIT_ID: int(user_input[CONF_UNIT_ID]),
            }
            self._async_abort_entries_match(data)
            errors = await self._async_test_tcp_connection(data)
            if not errors:
                await self.async_set_unique_id(self._tcp_unique_id(data))
                self._abort_if_unique_id_configured()
                return self.async_create_entry(
                    title=f"Swegon CASA TCP {data[CONF_HOST]}:{data[CONF_PORT]}",
                    data=data,
                )
        return self.async_show_form(
            step_id="tcp",
            data_schema=self._tcp_schema(user_input),
            errors=errors,
        )

    async def async_step_rtu(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Gather serial port settings; test the connection."""
        errors: dict[str, str] = {}

        if user_input is not None:
            errors = await self._async_test_rtu_connection(user_input)

            if not errors:
                port = user_input[CONF_PORT]
                unit_id = int(user_input[CONF_UNIT_ID])
                unique_id = f"rtu_{str(port).replace('/', '_')}_{unit_id}"
                await self.async_set_unique_id(unique_id)
                self._abort_if_unique_id_configured()
                return self.async_create_entry(
                    title=f"Swegon CASA RTU {port}",
                    data={
                        CONF_PORT: port,
                        CONF_UNIT_ID: unit_id,
                        CONF_BAUDRATE: int(user_input[CONF_BAUDRATE]),
                        CONF_BYTESIZE: int(user_input[CONF_BYTESIZE]),
                        CONF_PARITY: user_input[CONF_PARITY],
                        CONF_STOPBITS: int(user_input[CONF_STOPBITS]),
                    },
                )

        return self.async_show_form(
            step_id="rtu",
            data_schema=self._rtu_schema(),
            errors=errors,
        )

    async def async_step_reconfigure(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Allow updating connection parameters for an existing entry."""
        entry = self._get_reconfigure_entry()
        errors: dict[str, str] = {}

        if entry.data.get(CONF_TRANSPORT, TRANSPORT_RTU) == TRANSPORT_TCP:
            if user_input is not None:
                data = {
                    CONF_TRANSPORT: TRANSPORT_TCP,
                    CONF_HOST: user_input[CONF_HOST],
                    CONF_PORT: int(user_input[CONF_PORT]),
                    CONF_UNIT_ID: int(user_input[CONF_UNIT_ID]),
                }
                self._async_abort_entries_match(data)
                unique_id = self._tcp_unique_id(data)
                for other in self._async_current_entries():
                    if other.entry_id != entry.entry_id and other.unique_id == unique_id:
                        return self.async_abort(reason="already_configured")
                errors = await self._async_test_tcp_connection(data)
                if not errors:
                    return self.async_update_reload_and_abort(
                        entry,
                        unique_id=unique_id,
                        data_updates=data,
                    )
            return self.async_show_form(
                step_id="reconfigure_tcp",
                data_schema=self._tcp_schema(user_input or dict(entry.data)),
                errors=errors,
            )

        if user_input is not None:
            errors = await self._async_test_rtu_connection(user_input)

            if not errors:
                port_str = user_input[CONF_PORT]
                unit_id = int(user_input[CONF_UNIT_ID])
                new_unique_id = f"rtu_{port_str.replace('/', '_')}_{unit_id}"
                data_updates: dict[str, Any] = {
                    CONF_PORT: port_str,
                    CONF_UNIT_ID: unit_id,
                    CONF_BAUDRATE: int(user_input[CONF_BAUDRATE]),
                    CONF_BYTESIZE: int(user_input[CONF_BYTESIZE]),
                    CONF_PARITY: user_input[CONF_PARITY],
                    CONF_STOPBITS: int(user_input[CONF_STOPBITS]),
                }
                return self.async_update_reload_and_abort(
                    entry,
                    unique_id=new_unique_id,
                    data_updates=data_updates,
                )

        return self.async_show_form(
            step_id="reconfigure",
            data_schema=self._rtu_schema(dict(entry.data)),
            errors=errors,
        )

    async def async_step_reconfigure_tcp(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Process the TCP reconfiguration form."""
        return await self.async_step_reconfigure(user_input)
