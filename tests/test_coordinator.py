"""Coordinator tests — covers coordinator.py for Silver test-coverage requirement."""

from __future__ import annotations

import asyncio
from datetime import timedelta
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from pymodbus.exceptions import ConnectionException, ModbusException
from homeassistant.core import HomeAssistant
from homeassistant.helpers.update_coordinator import UpdateFailed

try:
    from pytest_homeassistant_custom_component.common import MockConfigEntry
except ImportError:
    from tests.common import MockConfigEntry  # type: ignore[no-redef]

from custom_components.swegon_modbus.const import DOMAIN, SCAN_INTERVAL_SECONDS
from custom_components.swegon_modbus.coordinator import SwegonModbusCoordinator

from .fixtures import (
    MOCK_RTU_ENTRY_DATA,
    mock_empty_result,
    mock_error_result,
    mock_register_result,
)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _make_entry(hass: HomeAssistant) -> MockConfigEntry:
    """Create and register a mock RTU config entry."""
    entry = MockConfigEntry(
        domain=DOMAIN,
        data=MOCK_RTU_ENTRY_DATA,
        title=f"RTU {MOCK_RTU_ENTRY_DATA['port']} (unit {MOCK_RTU_ENTRY_DATA['unit_id']})",
        unique_id=(
            f"rtu_{MOCK_RTU_ENTRY_DATA['port'].replace('/', '_')}"
            f"_{MOCK_RTU_ENTRY_DATA['unit_id']}"
        ),
    )
    entry.add_to_hass(hass)
    return entry


def _make_coordinator(
    hass: HomeAssistant, mock_client: MagicMock
) -> SwegonModbusCoordinator:
    """Create a coordinator backed by mock_client (already connected)."""
    entry = _make_entry(hass)
    with patch(
        "custom_components.swegon_modbus.coordinator.AsyncModbusSerialClient",
        return_value=mock_client,
    ):
        return SwegonModbusCoordinator(hass, entry)


def _connected_client() -> MagicMock:
    """Return a mock client that appears already connected."""
    client = MagicMock()
    client.connected = True
    client.connect = AsyncMock(return_value=True)
    client.close = MagicMock()
    client.read_input_registers = AsyncMock(
        side_effect=lambda **kw: mock_register_result(count=kw.get("count", 1))
    )
    client.read_holding_registers = AsyncMock(
        side_effect=lambda **kw: mock_register_result(count=kw.get("count", 1))
    )
    client.write_register = AsyncMock(return_value=mock_register_result())
    return client


# ---------------------------------------------------------------------------
# Happy path
# ---------------------------------------------------------------------------


async def test_successful_update(hass: HomeAssistant) -> None:
    """Successful poll returns decoded sensor values."""
    mock_client = _connected_client()
    coordinator = _make_coordinator(hass, mock_client)

    data = await coordinator._async_update_data()

    assert data["fresh_air_temp"] == pytest.approx(21.5)
    assert coordinator._consecutive_failures == 0
    assert coordinator.update_interval == timedelta(seconds=SCAN_INTERVAL_SECONDS)


async def test_tcp_coordinator_uses_gateway_and_unit_id(hass: HomeAssistant) -> None:
    """TCP uses the same polling logic with the configured unit ID."""
    client = _connected_client()
    entry = MockConfigEntry(
        domain=DOMAIN,
        data={"transport": "tcp", "host": "192.0.2.10", "port": 506, "unit_id": 3},
    )
    entry.add_to_hass(hass)
    with patch(
        "custom_components.swegon_modbus.coordinator.AsyncModbusTcpClient",
        return_value=client,
    ) as client_class:
        coordinator = SwegonModbusCoordinator(hass, entry)
    client_class.assert_called_once_with(host="192.0.2.10", port=506, timeout=3)
    data = await coordinator._async_update_data()
    assert data["fresh_air_temp"] == pytest.approx(21.5)
    assert client.read_input_registers.await_args.kwargs["device_id"] == 3


# ---------------------------------------------------------------------------
# Connection failure — UpdateFailed + backoff
# ---------------------------------------------------------------------------


async def test_connect_failure_raises_update_failed(hass: HomeAssistant) -> None:
    """When connect() returns False the coordinator raises UpdateFailed."""
    mock_client = MagicMock()
    mock_client.connected = False
    mock_client.connect = AsyncMock(return_value=False)
    mock_client.close = MagicMock()
    coordinator = _make_coordinator(hass, mock_client)

    with pytest.raises(UpdateFailed):
        await coordinator._async_update_data()


async def test_connect_oserror_raises_update_failed(hass: HomeAssistant) -> None:
    """When connect() raises OSError the coordinator raises UpdateFailed."""
    mock_client = MagicMock()
    mock_client.connected = False
    mock_client.connect = AsyncMock(side_effect=OSError("No such file or directory"))
    mock_client.close = MagicMock()
    coordinator = _make_coordinator(hass, mock_client)

    with pytest.raises(UpdateFailed):
        await coordinator._async_update_data()


async def test_connect_timeout_raises_update_failed(hass: HomeAssistant) -> None:
    """When connect() times out the coordinator raises UpdateFailed."""
    mock_client = MagicMock()
    mock_client.connected = False
    mock_client.connect = AsyncMock(side_effect=asyncio.TimeoutError)
    mock_client.close = MagicMock()
    coordinator = _make_coordinator(hass, mock_client)

    with pytest.raises(UpdateFailed):
        await coordinator._async_update_data()


async def test_connect_failure_applies_backoff(hass: HomeAssistant) -> None:
    """Each connection failure doubles the poll interval."""
    mock_client = MagicMock()
    mock_client.connected = False
    mock_client.connect = AsyncMock(return_value=False)
    mock_client.close = MagicMock()
    coordinator = _make_coordinator(hass, mock_client)

    base = timedelta(seconds=SCAN_INTERVAL_SECONDS)

    with pytest.raises(UpdateFailed):
        await coordinator._async_update_data()
    assert coordinator._consecutive_failures == 1
    assert coordinator.update_interval == base * 2

    with pytest.raises(UpdateFailed):
        await coordinator._async_update_data()
    assert coordinator._consecutive_failures == 2
    assert coordinator.update_interval == base * 4


async def test_backoff_capped_at_32x(hass: HomeAssistant) -> None:
    """The backoff interval is capped at 32× the base interval."""
    mock_client = MagicMock()
    mock_client.connected = False
    mock_client.connect = AsyncMock(return_value=False)
    mock_client.close = MagicMock()
    coordinator = _make_coordinator(hass, mock_client)

    base = timedelta(seconds=SCAN_INTERVAL_SECONDS)
    for _ in range(10):
        with pytest.raises(UpdateFailed):
            await coordinator._async_update_data()

    assert coordinator.update_interval == base * 32


async def test_backoff_resets_on_success(hass: HomeAssistant) -> None:
    """Backoff counters reset to base after a successful poll."""
    fail_client = MagicMock()
    fail_client.connected = False
    fail_client.connect = AsyncMock(return_value=False)
    fail_client.close = MagicMock()
    coordinator = _make_coordinator(hass, fail_client)

    with pytest.raises(UpdateFailed):
        await coordinator._async_update_data()
    assert coordinator._consecutive_failures == 1

    good_client = _connected_client()
    coordinator._client = good_client

    data = await coordinator._async_update_data()

    assert data["fresh_air_temp"] == pytest.approx(21.5)
    assert coordinator._consecutive_failures == 0
    assert coordinator.update_interval == timedelta(seconds=SCAN_INTERVAL_SECONDS)


# ---------------------------------------------------------------------------
# ConnectionException during poll → UpdateFailed + backoff
# ---------------------------------------------------------------------------


async def test_connection_exception_during_poll(hass: HomeAssistant) -> None:
    """ConnectionException raised mid-poll is converted to UpdateFailed with backoff."""
    mock_client = _connected_client()
    mock_client.read_input_registers = AsyncMock(
        side_effect=ConnectionException("lost")
    )
    coordinator = _make_coordinator(hass, mock_client)

    with pytest.raises(UpdateFailed, match="Modbus connection lost"):
        await coordinator._async_update_data()

    assert coordinator._consecutive_failures == 1


# ---------------------------------------------------------------------------
# ModbusException during register read → value is None, not UpdateFailed
# ---------------------------------------------------------------------------


async def test_modbus_exception_returns_none(hass: HomeAssistant) -> None:
    """A per-register ModbusException makes that value None, not a full failure."""
    mock_client = _connected_client()
    mock_client.read_input_registers = AsyncMock(side_effect=ModbusException("bad crc"))
    coordinator = _make_coordinator(hass, mock_client)

    data = await coordinator._async_update_data()

    assert data["fresh_air_temp"] is None
    assert coordinator._consecutive_failures == 0


# ---------------------------------------------------------------------------
# Error response from device → value is None
# ---------------------------------------------------------------------------


async def test_error_response_returns_none(hass: HomeAssistant) -> None:
    """An error response (isError=True) from the device makes the value None."""
    mock_client = _connected_client()
    mock_client.read_input_registers = AsyncMock(return_value=mock_error_result())
    coordinator = _make_coordinator(hass, mock_client)

    data = await coordinator._async_update_data()

    assert data["fresh_air_temp"] is None


# ---------------------------------------------------------------------------
# Empty registers → value is None
# ---------------------------------------------------------------------------


async def test_empty_registers_returns_none(hass: HomeAssistant) -> None:
    """An empty registers list makes the value None."""
    mock_client = _connected_client()
    mock_client.read_input_registers = AsyncMock(return_value=mock_empty_result())
    coordinator = _make_coordinator(hass, mock_client)

    data = await coordinator._async_update_data()

    assert data["fresh_air_temp"] is None


# ---------------------------------------------------------------------------
# Async disconnect
# ---------------------------------------------------------------------------


async def test_async_disconnect_closes_client(hass: HomeAssistant) -> None:
    """async_disconnect() calls close() on the Modbus client."""
    mock_client = _connected_client()
    coordinator = _make_coordinator(hass, mock_client)

    coordinator.async_disconnect()

    mock_client.close.assert_called_once()


# ---------------------------------------------------------------------------
# _decode_registers — 32-bit types and error cases (pure unit tests)
# ---------------------------------------------------------------------------

from custom_components.swegon_modbus.coordinator import (  # noqa: E402
    _decode_registers,
    _register_count,
)
from custom_components.swegon_modbus.const import (  # noqa: E402
    DATA_TYPE_FLOAT32,
    DATA_TYPE_INT32,
    DATA_TYPE_UINT16,
    DATA_TYPE_UINT32,
    INPUT_TYPE_INPUT,
)


def test_decode_registers_int32_negative() -> None:
    """0xFFFF_FFFF decodes to -1 for INT32."""
    assert _decode_registers([0xFFFF, 0xFFFF], DATA_TYPE_INT32) == -1


def test_decode_registers_int32_positive() -> None:
    """Positive INT32 value decodes correctly."""
    assert _decode_registers([0x0001, 0x0001], DATA_TYPE_INT32) == 0x00010001


def test_decode_registers_uint32() -> None:
    """UINT32 value decodes to the combined raw integer."""
    assert _decode_registers([0x0001, 0x0000], DATA_TYPE_UINT32) == 0x00010000


def test_decode_registers_float32() -> None:
    """0x3F80_0000 decodes to 1.0 for FLOAT32."""
    import math

    result = _decode_registers([0x3F80, 0x0000], DATA_TYPE_FLOAT32)
    assert math.isclose(float(result), 1.0)


def test_decode_registers_32bit_requires_two_registers() -> None:
    """Passing one register for a 32-bit type raises ValueError."""
    with pytest.raises(ValueError, match="Need 2 registers"):
        _decode_registers([100], DATA_TYPE_INT32)


def test_decode_registers_unsupported_type_raises() -> None:
    """Unsupported data_type raises ValueError."""
    with pytest.raises(ValueError, match="Unsupported data_type"):
        _decode_registers([100], "bad_type")


# ---------------------------------------------------------------------------
# _register_count — 32-bit types return 2
# ---------------------------------------------------------------------------


def test_register_count_32bit_returns_2() -> None:
    """INT32, UINT32, and FLOAT32 each occupy two registers."""
    assert _register_count(DATA_TYPE_INT32) == 2
    assert _register_count(DATA_TYPE_UINT32) == 2
    assert _register_count(DATA_TYPE_FLOAT32) == 2


# ---------------------------------------------------------------------------
# _get_enabled_keys — cache hit
# ---------------------------------------------------------------------------


async def test_get_enabled_keys_cache_hit(hass: HomeAssistant) -> None:
    """Second call to _async_update_data hits the cached enabled-keys set."""
    mock_client = _connected_client()
    coordinator = _make_coordinator(hass, mock_client)

    await coordinator._async_update_data()
    assert coordinator._enabled_keys is not None
    first_keys = coordinator._enabled_keys

    await coordinator._async_update_data()
    assert coordinator._enabled_keys is first_keys


# ---------------------------------------------------------------------------
# _get_enabled_keys — empty registry fallback
# ---------------------------------------------------------------------------


async def test_get_enabled_keys_empty_registry_fallback(hass: HomeAssistant) -> None:
    """With an empty entity registry, _get_enabled_keys returns all default-enabled keys."""
    from custom_components.swegon_modbus.models import (  # noqa: PLC0415
        BINARY_SENSOR_DESCRIPTIONS,
        BUTTON_DESCRIPTIONS,
        COMBINED_SENSOR_DESCRIPTIONS,
        NUMBER_DESCRIPTIONS,
        SELECT_DESCRIPTIONS,
        SENSOR_DESCRIPTIONS,
        SWITCH_DESCRIPTIONS,
    )

    mock_client = _connected_client()
    coordinator = _make_coordinator(hass, mock_client)

    # Entity registry has no entries for this config entry yet (first boot)
    keys = coordinator._get_enabled_keys()

    all_descs = (
        *SENSOR_DESCRIPTIONS,
        *BINARY_SENSOR_DESCRIPTIONS,
        *COMBINED_SENSOR_DESCRIPTIONS,
        *SWITCH_DESCRIPTIONS,
        *SELECT_DESCRIPTIONS,
        *NUMBER_DESCRIPTIONS,
        *BUTTON_DESCRIPTIONS,
    )
    expected = {desc.key for desc in all_descs if desc.entity_registry_enabled_default}
    disabled = {
        desc.key for desc in all_descs if not desc.entity_registry_enabled_default
    }

    assert keys == expected
    # Disabled-by-default keys must be excluded from the fallback set
    assert not disabled.intersection(keys)


# ---------------------------------------------------------------------------
# _read_batched — empty request list
# ---------------------------------------------------------------------------


async def test_read_batched_empty_requests(hass: HomeAssistant) -> None:
    """Calling _read_batched with an empty list returns an empty dict immediately."""
    mock_client = _connected_client()
    coordinator = _make_coordinator(hass, mock_client)

    result = await coordinator._read_batched([])

    assert result == {}


# ---------------------------------------------------------------------------
# _read_register_int — success and error paths
# ---------------------------------------------------------------------------


async def test_read_register_int_success(hass: HomeAssistant) -> None:
    """_read_register_int returns the decoded integer value on a successful read."""
    mock_client = _connected_client()
    coordinator = _make_coordinator(hass, mock_client)

    result = await coordinator._read_register_int(
        "test_key", 100, DATA_TYPE_UINT16, INPUT_TYPE_INPUT
    )

    assert isinstance(result, int)


async def test_read_register_int_returns_none_on_error(hass: HomeAssistant) -> None:
    """_read_register_int returns None when the device returns a Modbus error."""
    mock_client = _connected_client()
    mock_client.read_input_registers = AsyncMock(
        side_effect=ModbusException("register error")
    )
    coordinator = _make_coordinator(hass, mock_client)

    result = await coordinator._read_register_int(
        "test_key", 100, DATA_TYPE_UINT16, INPUT_TYPE_INPUT
    )

    assert result is None


# ---------------------------------------------------------------------------
# write_holding_register — bounds and write error
# ---------------------------------------------------------------------------


async def test_write_register_below_min_raises(hass: HomeAssistant) -> None:
    """write_holding_register raises HomeAssistantError when value < min_raw."""
    from homeassistant.exceptions import HomeAssistantError

    mock_client = _connected_client()
    coordinator = _make_coordinator(hass, mock_client)

    with pytest.raises(HomeAssistantError):
        await coordinator.write_holding_register(100, 5, min_raw=10)


async def test_write_register_above_max_raises(hass: HomeAssistant) -> None:
    """write_holding_register raises HomeAssistantError when value > max_raw."""
    from homeassistant.exceptions import HomeAssistantError

    mock_client = _connected_client()
    coordinator = _make_coordinator(hass, mock_client)

    with pytest.raises(HomeAssistantError):
        await coordinator.write_holding_register(100, 200, max_raw=100)


async def test_write_register_error_response_raises(hass: HomeAssistant) -> None:
    """write_holding_register raises HomeAssistantError when the device returns an error."""
    from homeassistant.exceptions import HomeAssistantError

    mock_client = _connected_client()
    mock_client.write_register = AsyncMock(return_value=mock_error_result())
    coordinator = _make_coordinator(hass, mock_client)

    with pytest.raises(HomeAssistantError):
        await coordinator.write_holding_register(100, 1)
