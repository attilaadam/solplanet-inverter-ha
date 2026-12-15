"""Typed models of the local JSON API of a Solplanet Wi-Fi stick."""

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
    """Return the negative reading that a stick sends as an unsigned 32-bit value."""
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
class DongleInfo:
    """Identity of the Wi-Fi stick that serves the API."""

    serial_number: str
    name: str | None = None
    model: str | None = None
    manufacturer: str | None = None
    hardware_version: str | None = None
    software_version: str | None = None
    protocol_version: str | None = None

    @classmethod
    def from_payload(cls, payload: Payload) -> Self | None:
        """Build the model from a ``getdev.cgi`` response."""
        if (serial_number := _text(payload, "psn")) is None:
            return None
        return cls(
            serial_number=serial_number,
            name=_text(payload, "nam"),
            model=_text(payload, "mod"),
            manufacturer=_text(payload, "muf"),
            hardware_version=_text(payload, "hw"),
            software_version=_text(payload, "sw"),
            protocol_version=_text(payload, "protocol"),
        )


@dataclass(frozen=True, slots=True, kw_only=True)
class WlanInfo:
    """The wireless network the stick is connected to."""

    ssid: str | None = None
    signal_strength: Number | None = None

    @classmethod
    def from_payload(cls, payload: Payload) -> Self:
        """Build the model from a ``wlanget.cgi?info=2`` response."""
        signal_strength = _number(payload.get("srh", payload.get("shr")))
        return cls(
            ssid=_text(payload, "sid"),
            signal_strength=(
                signal_strength if signal_strength is not None and signal_strength < 0 else None
            ),
        )


@dataclass(frozen=True, slots=True, kw_only=True)
class InverterInfo:
    """Identity of an inverter."""

    serial_number: str
    model: str | None = None
    master_firmware: str | None = None
    slave_firmware: str | None = None
    security_firmware: str | None = None

    @classmethod
    def from_payload(cls, payload: Payload) -> Self | None:
        """Build the model from an item of a ``getdev.cgi?device=2`` response."""
        if (serial_number := _text(payload, "isn")) is None:
            return None
        return cls(
            serial_number=serial_number,
            model=_text(payload, "model"),
            master_firmware=_text(payload, "msw"),
            slave_firmware=_text(payload, "ssw"),
            security_firmware=_text(payload, "tsw"),
        )


@dataclass(frozen=True, slots=True, kw_only=True)
class InverterList:
    """Identity of every inverter the stick lists."""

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

    status: str | None = None
    error_code: int | None = None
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
    def from_payload(cls, payload: Payload) -> Self:
        """Build the model from a ``getdevdata.cgi?device=2`` response."""
        return cls(
            status=_state(payload, "flg", _INVERTER_STATES),
            error_code=_code(payload, "err"),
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
