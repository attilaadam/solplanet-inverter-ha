"""Tests for decoding inverter payloads into typed models."""

from __future__ import annotations

from typing import Any

import pytest

from custom_components.solplanet_inverter.models import InverterData, InverterInfo

from .common import INVERTER_DATA


def test_inverter_data_is_scaled_to_units() -> None:
    assert InverterData.from_payload(INVERTER_DATA) == InverterData(
        ac_power=2040,
        energy_total=1256.0,
        energy_today=24.3,
        grid_frequency=50.01,
        temperature=31.5,
        power_factor=0.99,
        working_hours=1200,
        mppt_power=(189.8, 178.56),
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
    assert InverterData.from_payload({"pac": raw, "eto": raw}) == InverterData()


def test_unknown_fields_are_ignored() -> None:
    assert InverterData.from_payload({"pac": 5, "future_field": 1}).ac_power == 5


@pytest.mark.parametrize(
    ("voltages", "currents", "expected"),
    [
        ([3650, 3720], [52, 48], (189.8, 178.56)),
        ([3650, 3720, 100], [52], (189.8,)),
        ([0xFFFF, 3720], [52, 0x8000], (None, None)),
        ([True, 3720], [52, "48"], (None, None)),
        (None, [52], ()),
        ([3650], "52", ()),
    ],
)
def test_mppt_power(voltages: Any, currents: Any, expected: tuple[float | None, ...]) -> None:
    payload = {"vpv": voltages, "ipv": currents}
    assert InverterData.from_payload(payload).mppt_power == expected


def test_mppt_power_out_of_range_is_none() -> None:
    data = InverterData.from_payload({"vpv": [1e200, 2**600], "ipv": [1e200, 2**600]})

    assert data.mppt_power == (None, None)


def test_inverter_info_requires_a_serial_number() -> None:
    info = InverterInfo.from_payload({"isn": " INV1 ", "model": "ASW5000", "msw": "V610"})
    assert info == InverterInfo(serial_number="INV1", model="ASW5000", software_version="V610")
    assert InverterInfo.from_payload({"model": "ASW5000"}) is None
    assert InverterInfo.from_payload({"isn": ""}) is None
    assert InverterInfo.from_payload({"isn": 5}) is None
