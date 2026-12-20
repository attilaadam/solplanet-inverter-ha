"""Typed models of the local JSON API of a Solplanet inverter."""

from __future__ import annotations

import math
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any, ClassVar, Final, Self

type Number = int | float
type Payload = Mapping[str, Any]

_INVALID_READINGS: Final = frozenset({0xFFFFFFFF, 0x80000000, 0xFFFF, 0x8000, -32768})
_INVALID_SERIES_READINGS: Final = frozenset({0xFFFF, 0x8000})
_INVALID_COUNTER: Final = 0xFFFFFFFF
_HIGHEST_SIGNED_32_BIT: Final = 0x7FFFFFFF
_UNSIGNED_32_BIT_VALUES: Final = 2**32

_PHASES: Final = (1, 2, 3)

_INVERTER_STATES: Final = {0: "wait", 1: "normal", 2: "fault", 4: "checking"}
INVERTER_STATES: Final = tuple(_INVERTER_STATES.values())

_UNKNOWN_ERROR: Final = "unknown_error"
_INVERTER_ERRORS: Final = {
    0: "no_error",
    1: "master_slave_communication",
    2: "eeprom",
    3: "relay_check",
    4: "dc_injection_high",
    5: "auto_test",
    6: "dc_bus_voltage_high",
    7: "voltage_reference",
    8: "ac_current_sensor",
    9: "residual_current_device",
    10: "device_fault",
    11: "master_slave_version_mismatch",
    32: "rocof",
    33: "grid_frequency_out_of_range",
    34: "grid_voltage_out_of_range",
    35: "grid_lost",
    36: "residual_current",
    37: "pv_overvoltage",
    38: "insulation_fault",
    39: "fan_locked",
    40: "overtemperature",
    41: "master_slave_grid_voltage",
    42: "master_slave_grid_frequency",
    43: "master_slave_ground_current",
    44: "master_slave_dc_injection",
    45: "master_slave_grid_frequency_voltage",
    46: "dc_bus_high",
    47: "master_slave_consistency",
    48: "average_voltage_10_minutes",
    49: "pv1_surge_protection",
    50: "pv2_surge_protection",
    51: "fuse",
    52: "neutral_lost",
    53: "insulation_check_before_current",
    54: "insulation_check_voltage_range",
    55: "insulation_check_relay",
    56: "residual_current_30ma",
    57: "residual_current_60ma",
    58: "residual_current_150ma",
    59: "pv1_string_current",
    60: "pv2_string_current",
    61: "demand_response_communication",
    62: "demand_response_disconnection",
    63: "l_pe_short_circuit",
    64: "pv_input_mode",
    65: "pe_connection",
    66: "pv_reversed",
    67: "pv_reversed",
    68: "pv_reversed",
    69: "external_input",
    70: "afci_self_test",
    71: "arc_fault",
    72: "parallel_communication",
    73: "parallel_communication",
}
INVERTER_ERRORS: Final = (*dict.fromkeys(_INVERTER_ERRORS.values()), _UNKNOWN_ERROR)


def _number(value: object) -> Number | None:
    """Return a finite JSON number, rejecting booleans and everything else."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    try:
        finite = math.isfinite(value)
    except OverflowError:
        return None
    return value if finite else None


def _divided(value: Number, divisor: int) -> Number:
    """Return the raw value in its unit."""
    return value if divisor == 1 else value / divisor


def _signed(raw: Number) -> Number:
    """Return the negative reading that the API sends as an unsigned 32-bit value."""
    if _HIGHEST_SIGNED_32_BIT < raw < _UNSIGNED_32_BIT_VALUES:
        return raw - _UNSIGNED_32_BIT_VALUES
    return raw


def _reading(payload: Payload, key: str, divisor: int = 1) -> Number | None:
    """Return a measurement divided down to its unit, or None if not reported."""
    raw = _number(payload.get(key))
    if raw is None or raw in _INVALID_READINGS:
        return None
    return _divided(_signed(raw), divisor)


def _counter(payload: Payload, key: str, divisor: int = 1) -> Number | None:
    """Return a counter that only grows: an energy or a duration."""
    raw = _number(payload.get(key))
    if raw is None or raw < 0 or raw == _INVALID_COUNTER:
        return None
    return _divided(raw, divisor)


def _code(payload: Payload, key: str) -> int | None:
    """Return a non-negative integer code."""
    raw = payload.get(key)
    if isinstance(raw, bool) or not isinstance(raw, int):
        return None
    return raw if raw >= 0 and raw not in _INVALID_READINGS else None


def _state(payload: Payload, key: str, states: Mapping[int, str]) -> str | None:
    """Return the state a code stands for, or None for any other code."""
    code = _code(payload, key)
    return None if code is None else states.get(code)


def _error(payload: Payload, key: str) -> str | None:
    """Return the error a code stands for, and an unknown error for a code without a meaning."""
    code = _code(payload, key)
    return None if code is None else _INVERTER_ERRORS.get(code, _UNKNOWN_ERROR)


def _text(payload: Payload, key: str) -> str | None:
    """Return a non-empty string field."""
    value = payload.get(key)
    if isinstance(value, str) and (value := value.strip()):
        return value
    return None


def _series(payload: Payload, key: str, divisor: int) -> tuple[Number | None, ...]:
    """Return every reading of an array field, in its unit."""
    values = payload.get(key)
    if not isinstance(values, list):
        return ()
    readings: list[Number | None] = []
    for value in values:
        raw = _number(value)
        if raw is None or raw in _INVALID_SERIES_READINGS:
            readings.append(None)
        else:
            readings.append(_divided(raw, divisor))
    return tuple(readings)


def _phases(payload: Payload, template: str, divisor: int = 1) -> tuple[Number | None, ...]:
    """Return the readings of the three fields that a phase number completes."""
    return tuple(_reading(payload, template.format(phase), divisor) for phase in _PHASES)


def _mppt_power(payload: Payload) -> tuple[float | None, ...]:
    """Return the power in W of each MPPT input from its voltage and current."""
    voltages, currents = payload.get("vpv"), payload.get("ipv")
    if not isinstance(voltages, list) or not isinstance(currents, list):
        return ()
    inputs: list[float | None] = []
    for raw_voltage, raw_current in zip(voltages, currents, strict=False):
        voltage, current = _number(raw_voltage), _number(raw_current)
        if (
            voltage is None
            or current is None
            or voltage in _INVALID_SERIES_READINGS
            or current in _INVALID_SERIES_READINGS
        ):
            inputs.append(None)
            continue
        try:
            power = voltage * current / 1000
        except OverflowError:
            inputs.append(None)
            continue
        inputs.append(power if math.isfinite(power) else None)
    return tuple(inputs)


@dataclass(frozen=True, slots=True, kw_only=True)
class InverterInfo:
    """Identity of an inverter."""

    serial_number: str
    model: str | None = None

    @classmethod
    def from_payload(cls, payload: Payload) -> Self | None:
        """Build the model from an item of a ``getdev.cgi?device=2`` response."""
        if (serial_number := _text(payload, "isn")) is None:
            return None
        return cls(
            serial_number=serial_number,
            model=_text(payload, "model"),
        )


@dataclass(frozen=True, slots=True, kw_only=True)
class InverterList:
    """Identity of every inverter reported at the address."""

    inverters: dict[str, InverterInfo]

    @classmethod
    def from_payload(cls, payload: Payload) -> Self | None:
        """Build the model from a ``getdev.cgi?device=2`` response."""
        items = payload.get("inv")
        if not isinstance(items, list):
            return None
        return cls(
            inverters={
                inverter.serial_number: inverter
                for item in items
                if isinstance(item, Mapping) and (inverter := InverterInfo.from_payload(item))
            }
        )


@dataclass(frozen=True, slots=True, kw_only=True)
class InverterData:
    """Live inverter telemetry."""

    LIFETIME_COUNTERS: ClassVar[tuple[str, ...]] = ("energy_total", "working_hours")
    FIELDS: ClassVar[frozenset[str]] = frozenset(
        {"flg", "err", "wan", "pac", "sac", "qac", "eto", "etd", "fac", "tmp", "pf", "hto"}
        | {"vac", "iac", "vpv", "ipv", "pac1", "pac2", "pac3", "qac1", "qac2", "qac3"}
    )

    status: str | None = None
    error: str | None = None
    warning_code: int | None = None
    ac_power: Number | None = None
    apparent_power: Number | None = None
    reactive_power: Number | None = None
    energy_total: Number | None = None
    energy_today: Number | None = None
    grid_frequency: Number | None = None
    temperature: Number | None = None
    power_factor: Number | None = None
    working_hours: Number | None = None
    phase_voltage: tuple[Number | None, ...] = ()
    phase_current: tuple[Number | None, ...] = ()
    phase_power: tuple[Number | None, ...] = ()
    phase_reactive_power: tuple[Number | None, ...] = ()
    mppt_voltage: tuple[Number | None, ...] = ()
    mppt_current: tuple[Number | None, ...] = ()
    mppt_power: tuple[float | None, ...] = ()

    @classmethod
    def is_in(cls, payload: Payload) -> bool:
        """Return whether a response has any field of the telemetry, so that it is one."""
        return not cls.FIELDS.isdisjoint(payload)

    @classmethod
    def from_payload(cls, payload: Payload) -> Self:
        """Build the model from a ``getdevdata.cgi?device=2`` response."""
        return cls(
            status=_state(payload, "flg", _INVERTER_STATES),
            error=_error(payload, "err"),
            warning_code=_code(payload, "wan"),
            ac_power=_reading(payload, "pac"),
            apparent_power=_reading(payload, "sac"),
            reactive_power=_reading(payload, "qac"),
            energy_total=_counter(payload, "eto", 10),
            energy_today=_counter(payload, "etd", 10),
            grid_frequency=_reading(payload, "fac", 100),
            temperature=_reading(payload, "tmp", 10),
            power_factor=_reading(payload, "pf", 100),
            working_hours=_counter(payload, "hto"),
            phase_voltage=_series(payload, "vac", 10),
            phase_current=_series(payload, "iac", 10),
            phase_power=_phases(payload, "pac{}"),
            phase_reactive_power=_phases(payload, "qac{}"),
            mppt_voltage=_series(payload, "vpv", 10),
            mppt_current=_series(payload, "ipv", 100),
            mppt_power=_mppt_power(payload),
        )
