"""Tests for decoding payloads of the Wi-Fi stick into typed models."""

from __future__ import annotations

from dataclasses import fields
from typing import Any

import pytest

from custom_components.solplanet_inverter.models import (
    DongleInfo,
    InverterData,
    InverterInfo,
    InverterList,
    WlanInfo,
)

from .common import DONGLE_INFO, INVERTER_DATA, SECRETS, SLEEPING_INVERTER_DATA, WLAN


def test_dongle_info_never_holds_the_secrets_of_the_stick() -> None:
    info = DongleInfo.from_payload(DONGLE_INFO)

    assert info == DongleInfo(
        serial_number="STICK1",
        name="Wi-Fi Stick",
        model="STICK-MODEL",
        manufacturer="AISWEI",
        hardware_version="HW1",
        software_version="SW1",
        protocol_version="V2.0",
    )
    assert not any(secret in repr(info) for secret in (*SECRETS, "cloud.invalid"))


def test_dongle_info_requires_a_serial_number() -> None:
    assert DongleInfo.from_payload({"nam": "Wi-Fi Stick"}) is None
    assert DongleInfo.from_payload({"psn": " "}) is None


@pytest.mark.parametrize(
    ("payload", "expected"),
    [
        (WLAN, WlanInfo(ssid="Test network", signal_strength=-62)),
        ({"sid": "Other", "shr": -70}, WlanInfo(ssid="Other", signal_strength=-70)),
        ({"sid": "", "srh": 70}, WlanInfo()),
        ({"srh": "-62"}, WlanInfo()),
        ({}, WlanInfo()),
    ],
)
def test_wlan_info(payload: dict[str, Any], expected: WlanInfo) -> None:
    assert WlanInfo.from_payload(payload) == expected


def test_inverter_info_has_the_three_firmware_versions() -> None:
    info = InverterInfo.from_payload(
        {"isn": " INV1 ", "model": "ASW5000", "msw": "M1 ", "ssw": "S2", "tsw": "T3"}
    )

    assert info == InverterInfo(
        serial_number="INV1",
        model="ASW5000",
        master_firmware="M1",
        slave_firmware="S2",
        security_firmware="T3",
    )


def test_inverter_info_requires_a_serial_number() -> None:
    assert InverterInfo.from_payload({"model": "ASW5000"}) is None
    assert InverterInfo.from_payload({"isn": ""}) is None
    assert InverterInfo.from_payload({"isn": 5}) is None


def test_inverter_list_has_every_inverter_by_serial_number() -> None:
    inverter_list = InverterList.from_payload(
        {"inv": [{"isn": "INV1", "model": "ASW5000"}, {"isn": "INV2"}]}
    )

    assert inverter_list == InverterList(
        inverters={
            "INV1": InverterInfo(serial_number="INV1", model="ASW5000"),
            "INV2": InverterInfo(serial_number="INV2"),
        }
    )


def test_inverter_list_ignores_unusable_items_and_keeps_the_last_of_a_serial_number() -> None:
    inverter_list = InverterList.from_payload(
        {"inv": [{"isn": "INV1", "model": "OLD"}, "INV2", {"model": "X"}, {"isn": "INV1"}]}
    )

    assert inverter_list == InverterList(inverters={"INV1": InverterInfo(serial_number="INV1")})
    assert InverterList.from_payload({"inv": []}) == InverterList(inverters={})


@pytest.mark.parametrize("payload", [{}, {"inv": None}, {"inv": {"isn": "INV1"}}])
def test_inverter_list_requires_the_array(payload: dict[str, Any]) -> None:
    assert InverterList.from_payload(payload) is None


def test_inverter_data_is_scaled_to_units() -> None:
    assert InverterData.from_payload(INVERTER_DATA) == InverterData(
        status="normal",
        error_code=0,
        warning_code=0,
        ac_power=2040,
        apparent_power=2050,
        reactive_power=120,
        energy_total=1256.0,
        energy_today=24.3,
        grid_frequency=50.01,
        temperature=31.5,
        power_factor=0.99,
        working_hours=1200,
        phase_voltage=(230.1,),
        phase_current=(2.7,),
        phase_power=(2040, None, None),
        phase_reactive_power=(120, None, None),
        mppt_voltage=(365.0, 372.0),
        mppt_current=(0.52, 0.48),
        mppt_power=(189.8, 178.56),
    )


def test_a_sleeping_inverter_reports_nothing() -> None:
    assert InverterData.from_payload(SLEEPING_INVERTER_DATA) == InverterData(
        phase_power=(None, None, None), phase_reactive_power=(None, None, None)
    )


@pytest.mark.parametrize(
    "raw",
    [
        None,
        "2040",
        True,
        [2040],
        float("nan"),
        float("inf"),
        0xFFFFFFFF,
        0x80000000,
        0xFFFF,
        0x8000,
        -32768,
        2**2000,
    ],
)
def test_missing_malformed_and_sentinel_readings_are_none(raw: Any) -> None:
    data = InverterData.from_payload({"pac": raw, "tmp": raw})

    assert (data.ac_power, data.temperature) == (None, None)


@pytest.mark.parametrize(
    ("raw", "expected"),
    [(4294967294, -2), (0x80000001, -0x7FFFFFFF), (0x7FFFFFFF, 0x7FFFFFFF), (-2, -2)],
)
def test_negative_readings_sent_as_unsigned_32_bit_values_are_negative(
    raw: int, expected: int
) -> None:
    assert InverterData.from_payload({"qac": raw}).reactive_power == expected


def test_counters_are_never_read_as_negative() -> None:
    assert InverterData.from_payload({"hto": 4294967294}).working_hours == 4294967294


@pytest.mark.parametrize("raw", [None, "5", True, -1, 0xFFFFFFFF, float("nan"), 2**2000])
def test_counters_that_are_not_reported_are_none(raw: Any) -> None:
    data = InverterData.from_payload({"eto": raw, "etd": raw, "hto": raw})

    assert (data.energy_total, data.energy_today, data.working_hours) == (None, None, None)


@pytest.mark.parametrize("raw", [0, 0x8000, 0xFFFF, 0x80000000])
def test_counters_keep_readings_that_only_look_like_sentinels(raw: int) -> None:
    assert InverterData.from_payload({"eto": raw}).energy_total == raw / 10


@pytest.mark.parametrize(
    ("code", "status"), [(0, "wait"), (1, "normal"), (2, "fault"), (4, "checking"), (3, None)]
)
def test_inverter_status(code: int, status: str | None) -> None:
    assert InverterData.from_payload({"flg": code}).status == status


@pytest.mark.parametrize("raw", [None, "1", True, 1.0, -1, 0xFFFF])
def test_codes_that_are_not_reported_are_none(raw: Any) -> None:
    assert InverterData.from_payload({"err": raw}).error_code is None


def test_unknown_fields_are_ignored() -> None:
    assert InverterData.from_payload({"pac": 5, "future_field": 1}).ac_power == 5


@pytest.mark.parametrize(
    ("voltages", "currents", "expected"),
    [
        ([3650, 3720], [52, 48], (189.8, 178.56)),
        ([3650, 3720, 100], [52], (189.8,)),
        ([0xFFFF, 3720], [52, 0x8000], (None, None)),
        ([True, 3720], [52, "48"], (None, None)),
        ([1e200, 2**600, 1e308], [1e200, 2**600, 1e3], (None, None, None)),
        (None, [52], ()),
        ([3650], "52", ()),
    ],
)
def test_mppt_power(voltages: Any, currents: Any, expected: tuple[float | None, ...]) -> None:
    payload = {"vpv": voltages, "ipv": currents}
    assert InverterData.from_payload(payload).mppt_power == expected


def test_series_keep_the_position_of_readings_that_are_not_reported() -> None:
    data = InverterData.from_payload({"vac": [2301, 0xFFFF, "x", 2**2000], "iac": "27"})

    assert data.phase_voltage == (230.1, None, None, None)
    assert data.phase_current == ()


def test_lifetime_counters_are_fields_of_the_telemetry() -> None:
    assert set(InverterData.LIFETIME_COUNTERS) <= {field.name for field in fields(InverterData)}
