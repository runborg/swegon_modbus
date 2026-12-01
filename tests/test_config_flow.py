"""Config flow tests — 100 % branch coverage (Bronze requirement)."""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from homeassistant import config_entries
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType

try:
    from pytest_homeassistant_custom_component.common import MockConfigEntry
except ImportError:
    from tests.common import MockConfigEntry  # type: ignore[no-redef]

from custom_components.swegon_modbus.const import (
    CONF_BAUDRATE,
    CONF_BYTESIZE,
    CONF_PARITY,
    CONF_UNIT_ID,
    CONF_STOPBITS,
    CONF_TRANSPORT,
    DOMAIN,
)
from homeassistant.const import CONF_HOST, CONF_PORT

from .fixtures import MOCK_RTU_ENTRY_DATA, mock_register_result


async def _start_rtu_flow(hass: HomeAssistant):
    """Start a user flow and select the serial transport."""
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )
    return await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_TRANSPORT: "rtu"}
    )


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _rtu_connect_patch(connected: bool = True):
    """Context manager that patches the config-flow RTU client."""

    class _Ctx:
        def __enter__(self):
            self._patcher = patch(
                "custom_components.swegon_modbus.config_flow.AsyncModbusSerialClient"
            )
            mock_class = self._patcher.__enter__()
            client = MagicMock()
            client.connect = AsyncMock(return_value=connected)
            client.close = MagicMock()
            client.read_input_registers = AsyncMock(return_value=mock_register_result())
            mock_class.return_value = client
            return client

        def __exit__(self, *args):
            self._patcher.__exit__(*args)

    return _Ctx()


# ---------------------------------------------------------------------------
# User → RTU happy path
# ---------------------------------------------------------------------------


async def test_rtu_flow_success(hass: HomeAssistant) -> None:
    """Full user flow creates an RTU config entry."""
    with _rtu_connect_patch() as client:
        result = await _start_rtu_flow(hass)
        assert result["type"] == FlowResultType.FORM
        assert result["step_id"] == "rtu"

        result = await hass.config_entries.flow.async_configure(
            result["flow_id"],
            {
                CONF_PORT: MOCK_RTU_ENTRY_DATA["port"],
                CONF_UNIT_ID: MOCK_RTU_ENTRY_DATA["unit_id"],
                CONF_BAUDRATE: MOCK_RTU_ENTRY_DATA["baudrate"],
                CONF_BYTESIZE: MOCK_RTU_ENTRY_DATA["bytesize"],
                CONF_PARITY: MOCK_RTU_ENTRY_DATA["parity"],
                CONF_STOPBITS: str(MOCK_RTU_ENTRY_DATA["stopbits"]),
            },
        )

    assert result["type"] == FlowResultType.CREATE_ENTRY
    assert result["data"][CONF_PORT] == MOCK_RTU_ENTRY_DATA["port"]
    assert result["data"][CONF_UNIT_ID] == MOCK_RTU_ENTRY_DATA["unit_id"]
    assert result["data"][CONF_STOPBITS] == MOCK_RTU_ENTRY_DATA["stopbits"]
    client.read_input_registers.assert_awaited_once_with(
        6000, count=1, device_id=int(MOCK_RTU_ENTRY_DATA["unit_id"])
    )


# ---------------------------------------------------------------------------
# RTU — cannot connect
# ---------------------------------------------------------------------------


async def test_rtu_flow_cannot_connect(hass: HomeAssistant) -> None:
    """RTU flow shows 'cannot_connect' and presents the form again."""
    result = await _start_rtu_flow(hass)

    with _rtu_connect_patch(connected=False):
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"],
            {
                CONF_PORT: MOCK_RTU_ENTRY_DATA["port"],
                CONF_UNIT_ID: MOCK_RTU_ENTRY_DATA["unit_id"],
                CONF_BAUDRATE: MOCK_RTU_ENTRY_DATA["baudrate"],
                CONF_BYTESIZE: MOCK_RTU_ENTRY_DATA["bytesize"],
                CONF_PARITY: MOCK_RTU_ENTRY_DATA["parity"],
                CONF_STOPBITS: str(MOCK_RTU_ENTRY_DATA["stopbits"]),
            },
        )

    assert result["type"] == FlowResultType.FORM
    assert result["errors"] == {"base": "cannot_connect"}


# ---------------------------------------------------------------------------
# RTU — connect() raises exception
# ---------------------------------------------------------------------------


async def test_rtu_flow_connect_raises_exception(hass: HomeAssistant) -> None:
    """RTU flow shows 'cannot_connect' when connect() raises an exception."""
    result = await _start_rtu_flow(hass)

    with patch(
        "custom_components.swegon_modbus.config_flow.AsyncModbusSerialClient"
    ) as mock_class:
        client = MagicMock()
        client.connect = AsyncMock(side_effect=OSError("no such device"))
        client.close = MagicMock()
        mock_class.return_value = client

        result = await hass.config_entries.flow.async_configure(
            result["flow_id"],
            {
                CONF_PORT: MOCK_RTU_ENTRY_DATA["port"],
                CONF_UNIT_ID: MOCK_RTU_ENTRY_DATA["unit_id"],
                CONF_BAUDRATE: MOCK_RTU_ENTRY_DATA["baudrate"],
                CONF_BYTESIZE: MOCK_RTU_ENTRY_DATA["bytesize"],
                CONF_PARITY: MOCK_RTU_ENTRY_DATA["parity"],
                CONF_STOPBITS: str(MOCK_RTU_ENTRY_DATA["stopbits"]),
            },
        )

    assert result["type"] == FlowResultType.FORM
    assert result["errors"] == {"base": "cannot_connect"}


# ---------------------------------------------------------------------------
# Duplicate entry prevention
# ---------------------------------------------------------------------------


async def test_duplicate_rtu_entry_aborts(hass: HomeAssistant) -> None:
    """A second RTU entry with the same port/unit ID is aborted."""
    with _rtu_connect_patch():
        result = await _start_rtu_flow(hass)
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"],
            {
                CONF_PORT: MOCK_RTU_ENTRY_DATA["port"],
                CONF_UNIT_ID: MOCK_RTU_ENTRY_DATA["unit_id"],
                CONF_BAUDRATE: MOCK_RTU_ENTRY_DATA["baudrate"],
                CONF_BYTESIZE: MOCK_RTU_ENTRY_DATA["bytesize"],
                CONF_PARITY: MOCK_RTU_ENTRY_DATA["parity"],
                CONF_STOPBITS: str(MOCK_RTU_ENTRY_DATA["stopbits"]),
            },
        )
        assert result["type"] == FlowResultType.CREATE_ENTRY

        result2 = await _start_rtu_flow(hass)
        result2 = await hass.config_entries.flow.async_configure(
            result2["flow_id"],
            {
                CONF_PORT: MOCK_RTU_ENTRY_DATA["port"],
                CONF_UNIT_ID: MOCK_RTU_ENTRY_DATA["unit_id"],
                CONF_BAUDRATE: MOCK_RTU_ENTRY_DATA["baudrate"],
                CONF_BYTESIZE: MOCK_RTU_ENTRY_DATA["bytesize"],
                CONF_PARITY: MOCK_RTU_ENTRY_DATA["parity"],
                CONF_STOPBITS: str(MOCK_RTU_ENTRY_DATA["stopbits"]),
            },
        )

    assert result2["type"] == FlowResultType.ABORT
    assert result2["reason"] == "already_configured"


# ---------------------------------------------------------------------------
# YAML import (async_step_import)
# ---------------------------------------------------------------------------


async def test_import_rtu(hass: HomeAssistant) -> None:
    """YAML import creates an RTU config entry without a connection test."""
    result = await hass.config_entries.flow.async_init(
        DOMAIN,
        context={"source": config_entries.SOURCE_IMPORT},
        data=MOCK_RTU_ENTRY_DATA,
    )
    assert result["type"] == FlowResultType.CREATE_ENTRY
    assert result["data"][CONF_PORT] == MOCK_RTU_ENTRY_DATA["port"]


async def test_import_duplicate_aborts(hass: HomeAssistant) -> None:
    """Duplicate YAML import is aborted silently."""
    await hass.config_entries.flow.async_init(
        DOMAIN,
        context={"source": config_entries.SOURCE_IMPORT},
        data=MOCK_RTU_ENTRY_DATA,
    )
    result = await hass.config_entries.flow.async_init(
        DOMAIN,
        context={"source": config_entries.SOURCE_IMPORT},
        data=MOCK_RTU_ENTRY_DATA,
    )
    assert result["type"] == FlowResultType.ABORT
    assert result["reason"] == "already_configured"


async def test_import_aborts_when_device_entry_has_stale_unique_id(
    hass: HomeAssistant,
) -> None:
    """YAML import must not duplicate an entry whose unique_id no longer matches its data.

    An entry's unique_id can fall out of sync with its connection data (e.g. an
    entry created by an older version). A second entry for the same device would
    then poll it alongside the first.
    """
    MockConfigEntry(
        domain=DOMAIN, unique_id="rtu__dev_ttyUSB9_1", data=MOCK_RTU_ENTRY_DATA
    ).add_to_hass(hass)

    result = await hass.config_entries.flow.async_init(
        DOMAIN,
        context={"source": config_entries.SOURCE_IMPORT},
        data=MOCK_RTU_ENTRY_DATA,
    )

    assert result["type"] == FlowResultType.ABORT
    assert result["reason"] == "already_configured"
    assert len(hass.config_entries.async_entries(DOMAIN)) == 1


# ---------------------------------------------------------------------------
# Reconfigure — RTU happy path
# ---------------------------------------------------------------------------


async def test_reconfigure_rtu_success(
    hass: HomeAssistant,
    mock_rtu_config_entry,
    mock_rtu_config_flow_client,
) -> None:
    """Reconfigure updates RTU connection parameters and unique ID."""
    mock_rtu_config_entry.add_to_hass(hass)

    result = await mock_rtu_config_entry.start_reconfigure_flow(hass)
    assert result["type"] == FlowResultType.FORM
    assert result["step_id"] == "reconfigure"

    new_port = "/dev/ttyUSB1"
    new_unit = 3

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {
            CONF_PORT: new_port,
            CONF_UNIT_ID: new_unit,
            CONF_BAUDRATE: MOCK_RTU_ENTRY_DATA["baudrate"],
            CONF_BYTESIZE: MOCK_RTU_ENTRY_DATA["bytesize"],
            CONF_PARITY: MOCK_RTU_ENTRY_DATA["parity"],
            CONF_STOPBITS: str(MOCK_RTU_ENTRY_DATA["stopbits"]),
        },
    )

    assert result["type"] == FlowResultType.ABORT
    assert result["reason"] == "reconfigure_successful"
    assert mock_rtu_config_entry.data[CONF_PORT] == new_port
    assert mock_rtu_config_entry.data[CONF_UNIT_ID] == new_unit
    assert mock_rtu_config_entry.unique_id == (
        f"rtu_{new_port.replace('/', '_')}_{new_unit}"
    )


# ---------------------------------------------------------------------------
# Reconfigure — cannot connect
# ---------------------------------------------------------------------------


async def test_reconfigure_rtu_cannot_connect(
    hass: HomeAssistant,
    mock_rtu_config_entry,
) -> None:
    """Reconfigure shows error when the new serial port is unreachable."""
    mock_rtu_config_entry.add_to_hass(hass)

    result = await mock_rtu_config_entry.start_reconfigure_flow(hass)

    with _rtu_connect_patch(connected=False):
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"],
            {
                CONF_PORT: "/dev/ttyUSB1",
                CONF_UNIT_ID: 1,
                CONF_BAUDRATE: MOCK_RTU_ENTRY_DATA["baudrate"],
                CONF_BYTESIZE: MOCK_RTU_ENTRY_DATA["bytesize"],
                CONF_PARITY: MOCK_RTU_ENTRY_DATA["parity"],
                CONF_STOPBITS: str(MOCK_RTU_ENTRY_DATA["stopbits"]),
            },
        )

    assert result["type"] == FlowResultType.FORM
    assert result["errors"] == {"base": "cannot_connect"}


# ---------------------------------------------------------------------------
# Reconfigure — connect() raises exception
# ---------------------------------------------------------------------------


async def test_reconfigure_connect_raises_exception(
    hass: HomeAssistant,
    mock_rtu_config_entry,
) -> None:
    """Reconfigure shows error when connect() raises an exception."""
    mock_rtu_config_entry.add_to_hass(hass)

    result = await mock_rtu_config_entry.start_reconfigure_flow(hass)

    with patch(
        "custom_components.swegon_modbus.config_flow.AsyncModbusSerialClient"
    ) as mock_class:
        client = MagicMock()
        client.connect = AsyncMock(side_effect=OSError("connection refused"))
        client.close = MagicMock()
        mock_class.return_value = client

        result = await hass.config_entries.flow.async_configure(
            result["flow_id"],
            {
                CONF_PORT: "/dev/ttyUSB1",
                CONF_UNIT_ID: 1,
                CONF_BAUDRATE: MOCK_RTU_ENTRY_DATA["baudrate"],
                CONF_BYTESIZE: MOCK_RTU_ENTRY_DATA["bytesize"],
                CONF_PARITY: MOCK_RTU_ENTRY_DATA["parity"],
                CONF_STOPBITS: str(MOCK_RTU_ENTRY_DATA["stopbits"]),
            },
        )

    assert result["type"] == FlowResultType.FORM
    assert result["errors"] == {"base": "cannot_connect"}


# ---------------------------------------------------------------------------
# is_matching — returns False (allows two simultaneous user flows)
# ---------------------------------------------------------------------------


def test_is_matching_returns_false() -> None:
    """is_matching always returns False to allow parallel flows."""
    from custom_components.swegon_modbus.config_flow import SwegonModbusConfigFlow

    flow = SwegonModbusConfigFlow()
    other = MagicMock()

    assert flow.is_matching(other) is False


async def test_is_matching_allows_parallel_user_flows(
    hass: HomeAssistant,
) -> None:
    """Two concurrent user flows are both allowed (is_matching returns False)."""
    result1 = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )
    result2 = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )
    assert result1["type"] == FlowResultType.FORM
    assert result2["type"] == FlowResultType.FORM


TCP_DATA = {
    CONF_TRANSPORT: "tcp",
    CONF_HOST: "192.0.2.10",
    CONF_PORT: 506,
    CONF_UNIT_ID: 1,
}


@pytest.fixture
def mock_tcp_entry_setup():
    """Prevent real network access when flows create TCP entries."""
    with patch(
        "custom_components.swegon_modbus.async_setup_entry",
        new=AsyncMock(return_value=True),
    ):
        yield


async def _start_tcp_flow(hass: HomeAssistant):
    """Start a user flow and select TCP."""
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )
    assert result["step_id"] == "user"
    return await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_TRANSPORT: "tcp"}
    )


async def test_tcp_flow_success_and_duplicate(
    hass: HomeAssistant, mock_tcp_entry_setup
) -> None:
    """TCP setup validates the correct endpoint and prevents duplicates."""
    result = await _start_tcp_flow(hass)
    assert result["step_id"] == "tcp"
    with patch(
        "custom_components.swegon_modbus.config_flow.AsyncModbusTcpClient"
    ) as client_class:
        client = client_class.return_value
        client.connect = AsyncMock(return_value=True)
        client.read_input_registers = AsyncMock(return_value=mock_register_result())
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], {k: v for k, v in TCP_DATA.items() if k != CONF_TRANSPORT}
        )
        client_class.assert_called_once_with(host="192.0.2.10", port=506, timeout=3)
        client.read_input_registers.assert_awaited_once_with(6000, count=1, device_id=1)
        client.close.assert_called_once()

    assert result["type"] == FlowResultType.CREATE_ENTRY
    assert result["data"] == TCP_DATA
    result = await _start_tcp_flow(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {k: v for k, v in TCP_DATA.items() if k != CONF_TRANSPORT}
    )
    assert result["type"] == FlowResultType.ABORT
    assert result["reason"] == "already_configured"


async def test_tcp_flow_fails_on_register_error(hass: HomeAssistant) -> None:
    """A reachable gateway without a responding Swegon unit is rejected."""
    result = await _start_tcp_flow(hass)
    with patch(
        "custom_components.swegon_modbus.config_flow.AsyncModbusTcpClient"
    ) as client_class:
        client = client_class.return_value
        client.connect = AsyncMock(return_value=True)
        response = MagicMock()
        response.isError.return_value = True
        client.read_input_registers = AsyncMock(return_value=response)
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], {k: v for k, v in TCP_DATA.items() if k != CONF_TRANSPORT}
        )
        client.close.assert_called_once()
    assert result["type"] == FlowResultType.FORM
    assert result["errors"] == {"base": "cannot_connect"}


async def test_tcp_import_and_reconfigure(
    hass: HomeAssistant, mock_tcp_entry_setup
) -> None:
    """TCP import and reconfiguration preserve endpoint and unit ID."""
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_IMPORT}, data=TCP_DATA
    )
    assert result["type"] == FlowResultType.CREATE_ENTRY
    entry = result["result"]
    result = await hass.config_entries.flow.async_init(
        DOMAIN,
        context={"source": config_entries.SOURCE_RECONFIGURE, "entry_id": entry.entry_id},
    )
    assert result["step_id"] == "reconfigure_tcp"
    new_data = {CONF_HOST: "192.0.2.11", CONF_PORT: 507, CONF_UNIT_ID: 2}
    with patch(
        "custom_components.swegon_modbus.config_flow.AsyncModbusTcpClient"
    ) as client_class:
        client = client_class.return_value
        client.connect = AsyncMock(return_value=True)
        client.read_input_registers = AsyncMock(return_value=mock_register_result())
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], new_data
        )
    assert result["reason"] == "reconfigure_successful"
    assert entry.data == {CONF_TRANSPORT: "tcp", **new_data}
    assert entry.unique_id == "tcp_192.0.2.11_507_2"


async def test_tcp_import_duplicate_stale_unique_id(hass: HomeAssistant) -> None:
    """An existing TCP endpoint is not imported twice even with a stale ID."""
    MockConfigEntry(domain=DOMAIN, unique_id="stale", data=TCP_DATA).add_to_hass(hass)
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_IMPORT}, data=TCP_DATA
    )
    assert result["reason"] == "already_configured"


async def test_tcp_reconfigure_rejects_an_existing_endpoint(
    hass: HomeAssistant,
) -> None:
    """Reconfiguring cannot make two entries poll the same TCP endpoint."""
    entry = MockConfigEntry(
        domain=DOMAIN,
        unique_id="tcp_192.0.2.11_507_2",
        data={CONF_TRANSPORT: "tcp", CONF_HOST: "192.0.2.11", CONF_PORT: 507, CONF_UNIT_ID: 2},
    )
    entry.add_to_hass(hass)
    MockConfigEntry(domain=DOMAIN, unique_id="stale", data=TCP_DATA).add_to_hass(hass)
    result = await entry.start_reconfigure_flow(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {k: v for k, v in TCP_DATA.items() if k != CONF_TRANSPORT}
    )
    assert result["reason"] == "already_configured"
    assert entry.data[CONF_HOST] == "192.0.2.11"


# ---------------------------------------------------------------------------
