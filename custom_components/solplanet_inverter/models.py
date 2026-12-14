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
_BATTERY_STATES: Final = {1: "idle", 2: "charging", 3: "discharging", 4: "fault"}
_BATTERY_COMMUNICATION_STATES: Final = {10: "normal", 11: "virtual_battery"}
_BATTERY_WORK_MODES: Final = {
    (1, 2): "self_consumption",
    (1, 3): "reserve_power",
    (1, 4): "custom",
    (1, 5): "time_of_use",
    (2, 1): "off_grid",
}

INVERTER_STATES: Final = tuple(_INVERTER_STATES.values())
BATTERY_STATES: Final = tuple(_BATTERY_STATES.values())
BATTERY_COMMUNICATION_STATES: Final = (*_BATTERY_COMMUNICATION_STATES.values(), "fault")
BATTERY_WORK_MODES: Final = tuple(_BATTERY_WORK_MODES.values())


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


def _percentage(payload: Payload, key: str) -> Number | None:
    """Return a reading from 0 to 100."""
    value = _reading(payload, key)
    return value if value is not None and 0 <= value <= 100 else None


def _code(payload: Payload, key: str) -> int | None:
    """Return a non-negative integer code."""
    raw = payload.get(key)
    if isinstance(raw, bool) or not isinstance(raw, int):
        return None
    return raw if raw >= 0 and raw not in _INVALID_READINGS else None


def _state(
    payload: Payload, key: str, states: Mapping[int, str], default: str | None = None
) -> str | None:
    """Return the state a code stands for, or the default for any other code."""
    code = _code(payload, key)
    return None if code is None else states.get(code, default)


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


def _reports(*readings: Number | None) -> bool:
    """Return whether any of the readings is reported and not zero."""
    return any(reading not in (None, 0) for reading in readings)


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

    @property
    def firmware(self) -> str | None:
        """Return the master, slave and security firmware versions as one text."""
        versions = [
            version
            for version in (self.master_firmware, self.slave_firmware, self.security_firmware)
            if version
        ]
        return " / ".join(versions) or None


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


@dataclass(frozen=True, slots=True, kw_only=True)
class BatteryInfo:
    """Identity and settings of the battery of an inverter."""

    serial_number: str | None = None
    manufacturer: str | None = None
    model: str | None = None
    software_version: str | None = None
    hardware_version: str | None = None
    work_mode: str | None = None
    charge_limit: Number | None = None
    discharge_limit: Number | None = None

    @classmethod
    def from_payload(cls, payload: Payload) -> Self:
        """Build the model from a ``getdev.cgi?device=4`` response."""
        details = payload.get("battery")
        if not isinstance(details, Mapping):
            details = {}
        system, mode = _code(payload, "type"), _code(payload, "mod_r")
        return cls(
            serial_number=_text(payload, "isn"),
            manufacturer=_text(details, "manufactoty"),
            model=_text(details, "partno"),
            software_version=_text(details, "softwarever"),
            hardware_version=_text(details, "hardwarever"),
            work_mode=(
                None if system is None or mode is None else _BATTERY_WORK_MODES.get((system, mode))
            ),
            charge_limit=_percentage(payload, "charge_max"),
            discharge_limit=_percentage(payload, "discharge_max"),
        )


@dataclass(frozen=True, slots=True, kw_only=True)
class BatteryData:
    """Live telemetry of the battery of an inverter."""

    LIFETIME_COUNTERS: ClassVar[tuple[str, ...]] = (
        "pv_energy_total",
        "eps_energy_total",
        "ac_charge_total",
    )

    status: str | None = None
    communication_status: str | None = None
    state_of_charge: Number | None = None
    state_of_health: Number | None = None
    voltage: Number | None = None
    current: Number | None = None
    power: Number | None = None
    temperature: Number | None = None
    charge_current_limit: Number | None = None
    discharge_current_limit: Number | None = None
    energy_charged: Number | None = None
    energy_discharged: Number | None = None
    ac_energy_charged: Number | None = None
    ac_energy_discharged: Number | None = None
    ac_charge_today: Number | None = None
    ac_charge_total: Number | None = None
    pv_power: Number | None = None
    pv_energy_today: Number | None = None
    pv_energy_total: Number | None = None
    eps_voltage: Number | None = None
    eps_current: Number | None = None
    eps_frequency: Number | None = None
    eps_power: Number | None = None
    eps_reactive_power: Number | None = None
    eps_energy_today: Number | None = None
    eps_energy_total: Number | None = None
    eps_phase_voltage: tuple[Number | None, ...] = ()
    eps_phase_current: tuple[Number | None, ...] = ()
    eps_phase_power: tuple[Number | None, ...] = ()
    eps_phase_reactive_power: tuple[Number | None, ...] = ()

    @classmethod
    def from_payload(cls, payload: Payload) -> Self:
        """Build the model from a ``getdevdata.cgi?device=4`` response."""
        return cls(
            status=_state(payload, "bst", _BATTERY_STATES),
            communication_status=_state(payload, "cst", _BATTERY_COMMUNICATION_STATES, "fault"),
            state_of_charge=_percentage(payload, "soc"),
            state_of_health=_percentage(payload, "soh"),
            voltage=_reading(payload, "vb", 100),
            current=_reading(payload, "cb", 10),
            power=_reading(payload, "pb"),
            temperature=_reading(payload, "tb", 10),
            charge_current_limit=_reading(payload, "cli", 10),
            discharge_current_limit=_reading(payload, "clo", 10),
            energy_charged=_counter(payload, "ebi", 10),
            energy_discharged=_counter(payload, "ebo", 10),
            ac_energy_charged=_counter(payload, "eaci", 10),
            ac_energy_discharged=_counter(payload, "eaco", 10),
            ac_charge_today=_counter(payload, "charge_ac_td", 10),
            ac_charge_total=_counter(payload, "charge_ac_to", 10),
            pv_power=_reading(payload, "ppv"),
            pv_energy_today=_counter(payload, "etdpv", 10),
            pv_energy_total=_counter(payload, "etopv", 10),
            eps_voltage=_reading(payload, "vesp", 10),
            eps_current=_reading(payload, "cesp", 10),
            eps_frequency=_reading(payload, "fesp", 100),
            eps_power=_reading(payload, "pesp"),
            eps_reactive_power=_reading(payload, "rpesp"),
            eps_energy_today=_counter(payload, "etdesp", 10),
            eps_energy_total=_counter(payload, "etoesp", 10),
            eps_phase_voltage=_phases(payload, "vl{}esp", 10),
            eps_phase_current=_phases(payload, "il{}esp", 10),
            eps_phase_power=_phases(payload, "pac{}esp"),
            eps_phase_reactive_power=_phases(payload, "qac{}esp"),
        )

    @property
    def is_present(self) -> bool:
        """Return whether the telemetry shows that a battery is connected."""
        return _reports(
            self.state_of_charge,
            self.state_of_health,
            self.voltage,
            self.current,
            self.power,
            self.temperature,
            self.energy_charged,
            self.energy_discharged,
        )


@dataclass(frozen=True, slots=True, kw_only=True)
class MeterInfo:
    """Identity of the energy meter and of the submeter of a stick."""

    serial_number: str | None = None
    manufacturer: str | None = None
    model: str | None = None
    submeter_enabled: bool = False
    submeter_serial_number: str | None = None
    submeter_manufacturer: str | None = None
    submeter_model: str | None = None

    @classmethod
    def from_payload(cls, payload: Payload) -> Self:
        """Build the model from a ``getdev.cgi?device=3`` response."""
        return cls(
            serial_number=_text(payload, "sn"),
            manufacturer=_text(payload, "manufactory"),
            model=_text(payload, "name"),
            submeter_enabled=bool(_code(payload, "sec_enb")),
            submeter_serial_number=_text(payload, "sec_sn"),
            submeter_manufacturer=_text(payload, "sec_manufactory"),
            submeter_model=_text(payload, "sec_name"),
        )


@dataclass(frozen=True, slots=True, kw_only=True)
class MeterData:
    """Live telemetry of an energy meter or submeter."""

    LIFETIME_COUNTERS: ClassVar[tuple[str, ...]] = ("energy_import_total", "energy_export_total")

    power: Number | None = None
    energy_import_today: Number | None = None
    energy_export_today: Number | None = None
    energy_import_total: Number | None = None
    energy_export_total: Number | None = None

    @classmethod
    def from_payload(cls, payload: Payload) -> Self:
        """Build the model from a ``getdevdata.cgi?device=3`` response."""
        return cls(
            power=_reading(payload, "pac"),
            energy_import_today=_counter(payload, "itd", 100),
            energy_export_today=_counter(payload, "otd", 100),
            energy_import_total=_counter(payload, "iet", 10),
            energy_export_total=_counter(payload, "oet", 10),
        )

    @property
    def is_reporting(self) -> bool:
        """Return whether the telemetry shows that a meter measures anything."""
        return _reports(
            self.power,
            self.energy_import_today,
            self.energy_export_today,
            self.energy_import_total,
            self.energy_export_total,
        )
