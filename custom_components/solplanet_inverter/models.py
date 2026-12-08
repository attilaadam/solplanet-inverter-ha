"""Typed models of the local JSON API of a Solplanet inverter.

This module is the only place that knows the protocol's field names, scale
factors and sentinel values (see ``docs/PROTOCOL.md``). Every model is built
with ``from_payload``, which ignores unknown fields, turns missing, malformed
and sentinel values into ``None`` and converts raw readings to the units listed
in ``docs/PROTOCOL.md``. The rest of the integration never sees raw JSON.
"""

from __future__ import annotations

import math
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any, Final, Self

type Number = int | float
type Payload = Mapping[str, Any]

_INVALID_READINGS: Final = frozenset({0xFFFFFFFF, 0x80000000, 0xFFFF, 0x8000, -32768})
_INVALID_PV_READINGS: Final = frozenset({0xFFFF, 0x8000})


def _number(value: object) -> Number | None:
    """Return a finite JSON number, rejecting booleans and everything else."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    try:
        finite = math.isfinite(value)
    except OverflowError:
        return None
    return value if finite else None


def _reading(payload: Payload, key: str, divisor: int = 1) -> Number | None:
    """Return a measurement divided down to its unit, or None if not reported."""
    raw = _number(payload.get(key))
    if raw is None or raw in _INVALID_READINGS:
        return None
    return raw if divisor == 1 else _divided(raw, divisor)


def _divided(value: Number, divisor: int) -> float | None:
    """Return the quotient, or None if it is not a finite float."""
    try:
        result = value / divisor
    except OverflowError:
        return None
    return result if math.isfinite(result) else None


def _text(payload: Payload, key: str) -> str | None:
    """Return a non-empty string field."""
    value = payload.get(key)
    if isinstance(value, str) and (value := value.strip()):
        return value
    return None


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
            or voltage in _INVALID_PV_READINGS
            or current in _INVALID_PV_READINGS
        ):
            inputs.append(None)
        else:
            inputs.append(_divided(voltage * current, 1000))
    return tuple(inputs)


@dataclass(frozen=True, slots=True, kw_only=True)
class InverterInfo:
    """Identity of an inverter."""

    serial_number: str
    model: str | None = None
    software_version: str | None = None

    @classmethod
    def from_payload(cls, payload: Payload) -> Self | None:
        """Build the model from an item of ``inv``, or None if it has no serial."""
        if (serial_number := _text(payload, "isn")) is None:
            return None
        return cls(
            serial_number=serial_number,
            model=_text(payload, "model"),
            software_version=_text(payload, "msw"),
        )


@dataclass(frozen=True, slots=True, kw_only=True)
class InverterData:
    """Live inverter telemetry."""

    ac_power: Number | None = None
    energy_total: Number | None = None
    energy_today: Number | None = None
    grid_frequency: Number | None = None
    temperature: Number | None = None
    power_factor: Number | None = None
    working_hours: Number | None = None
    mppt_power: tuple[float | None, ...] = ()

    @classmethod
    def from_payload(cls, payload: Payload) -> Self:
        """Build the model from a ``getdevdata.cgi?device=2`` response."""
        return cls(
            ac_power=_reading(payload, "pac"),
            energy_total=_reading(payload, "eto", 10),
            energy_today=_reading(payload, "etd", 10),
            grid_frequency=_reading(payload, "fac", 100),
            temperature=_reading(payload, "tmp", 10),
            power_factor=_reading(payload, "pf", 100),
            working_hours=_reading(payload, "hto"),
            mppt_power=_mppt_power(payload),
        )
