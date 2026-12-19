# Local Solplanet protocol notes

Everything below describes what the integration assumes about the local JSON API of a Solplanet inverter. These are **provisional observations, not a specification**: they come from a limited set of devices and must be confirmed against sanitized captures before they are changed or extended. All of it is implemented in one place, [`models.py`](../custom_components/solplanet_inverter/models.py), and requested by [`client.py`](../custom_components/solplanet_inverter/client.py).

## The API

The API is served over HTTP on port 8484, without authentication.

Every request is a `GET` and answers with a JSON object. The integration sends these requests and no others:

| | Request | Returns |
| --- | --- | --- |
| Inverter identity | `/getdev.cgi?device=2` | The inverters reported at the address |
| Inverter telemetry | `/getdevdata.cgi?device=2&sn=<inverter serial>` | What an inverter measures |

### Bodies

The API does not always declare a content type or an encoding, and its strings may hold raw control characters. The body is therefore decoded as UTF-8 with invalid bytes replaced, and parsed as JSON that may contain control characters, whatever the content type. Text fields are stripped of surrounding whitespace, and an empty text counts as not reported.

### Readings

A reading is a JSON number that is divided by the divisor given below to obtain the unit. Booleans, texts and numbers that are not finite are not readings. Three kinds have their own values that count as not reported:

| Kind | Not reported when absent, malformed or |
| --- | --- |
| Reading | `0xFFFFFFFF`, `0x80000000`, `0xFFFF`, `0x8000` or `-32768` |
| Counter: an energy or a duration, marked *counter* below | `0xFFFFFFFF`, or negative |
| Item of a series (an array field) | `0xFFFF` or `0x8000` |

The values are those the manufacturer's Modbus profile (MB001, "AISWEI Data Types and NaN Values") gives for a value that is not available: `0xFFFF` for unsigned and `0x8000` for signed 16-bit values, `0xFFFFFFFF` for unsigned and `0x80000000` for signed 32-bit values. The JSON does not tell the type of a field, so all of them apply to every reading; a legitimate power of exactly 32768 W or 65535 W is therefore briefly unknown.

The API may send a negative 32-bit reading, such as a reactive power, as an unsigned value. A reading above `0x7FFFFFFF` and below `0xFFFFFFFF` is therefore read as the negative value it stands for. Counters are never negative.

A code is a non-negative integer that is not one of the values of a reading above.

## Inverter identity

The response lists inverters in the array `inv`. Each item has:

| Field | Meaning | Model attribute |
| --- | --- | --- |
| `isn` | Serial number | `serial_number` |
| `model` | Model | `model` |
| `msw` | Master firmware version | `master_firmware` |
| `ssw` | Slave firmware version | `slave_firmware` |
| `tsw` | Security firmware version | `security_firmware` |

An item without `isn` is ignored, and of items repeating a serial number the last one counts. The list may be empty. A response without the array `inv` is an error.

The serial number of the inverter identifies the config entry and its device.

Seen but not used: `mty`, `rate`, `safety`, `cmv`, `add`, `pac`, `etd`, `eto`, `err`.

## Inverter telemetry

| Field | Divisor | Unit | Kind | Model attribute |
| --- | ---: | --- | --- | --- |
| `flg` | – | – | State | `status` |
| `err` | – | – | Error code, see below | `error` |
| `wan` | – | – | Code; `0` is no warning | `warning_code` |
| `pac` | 1 | W | Reading | `ac_power` |
| `sac` | 1 | VA | Reading | `apparent_power` |
| `qac` | 1 | var | Reading | `reactive_power` |
| `eto` | 10 | kWh | Counter, lifetime | `energy_total` |
| `etd` | 10 | kWh | Counter, daily | `energy_today` |
| `fac` | 100 | Hz | Reading | `grid_frequency` |
| `tmp` | 10 | °C | Reading | `temperature` |
| `pf` | 100 | – | Reading | `power_factor` |
| `hto` | 1 | h | Counter, lifetime | `working_hours` |
| `vac[i]` | 10 | V | Series | `phase_voltage[i]` |
| `iac[i]` | 10 | A | Series | `phase_current[i]` |
| `pac1`–`pac3` | 1 | W | Reading | `phase_power[i]` |
| `qac1`–`qac3` | 1 | var | Reading | `phase_reactive_power[i]` |
| `vpv[i]` | 10 | V | Series | `mppt_voltage[i]` |
| `ipv[i]` | 100 | A | Series | `mppt_current[i]` |
| `vpv[i]` × `ipv[i]` | 1000 | W | Series | `mppt_power[i]` |

`flg`: `0` wait, `1` normal, `2` fault, `4` checking. Any other code, among them the `255` of a sleeping inverter, is not reported.

`err` and `wan` are the error and warning codes of the manufacturer's Modbus profile (MB001, "Warning and Error Codes"). `wan` is exposed as a number:

| Kind | Codes |
| --- | --- |
| Warning | `0` none, `30` recovered from a warning, `150` surge protection damaged, `156` internal fan, `157` external fan, `163` string current abnormal, `165` ground connection, `166`–`168` CPU self-test (register, RAM, ROM), `174` low air temperature, `175` battery charge low, `176` battery fault, `177` battery communication lost, `178` EPS output over limit, `179` no connection to the cloud, `180` PV string reversed |

`err` is exposed as the error it stands for, a state of an enumeration. The meanings are those of MB001; codes `2`, `7`, `11` and `39` are not in the MB001 table recorded here and come from the error table of the same inverter protocol that another local Solplanet integration uses:

| Code | Error |
| ---: | --- |
| `0` | `no_error` |
| `1` | `master_slave_communication` |
| `2` | `eeprom`: EEPROM read/write failure |
| `3` | `relay_check` |
| `4` | `dc_injection_high` |
| `5` | `auto_test` |
| `6` | `dc_bus_voltage_high` |
| `7` | `voltage_reference`: internal voltage reference abnormal |
| `8` | `ac_current_sensor` |
| `9` | `residual_current_device` |
| `10` | `device_fault` |
| `11` | `master_slave_version_mismatch`: master and slave firmware do not match |
| `32` | `rocof`: rate of change of frequency |
| `33` | `grid_frequency_out_of_range` |
| `34` | `grid_voltage_out_of_range` |
| `35` | `grid_lost` |
| `36` | `residual_current` |
| `37` | `pv_overvoltage` |
| `38` | `insulation_fault` |
| `39` | `fan_locked` |
| `40` | `overtemperature` |
| `41` | `master_slave_grid_voltage` |
| `42` | `master_slave_grid_frequency` |
| `43` | `master_slave_ground_current` |
| `44` | `master_slave_dc_injection` |
| `45` | `master_slave_grid_frequency_voltage` |
| `46` | `dc_bus_high` |
| `47` | `master_slave_consistency` |
| `48` | `average_voltage_10_minutes` |
| `49`, `50` | `pv1_surge_protection`, `pv2_surge_protection`: PV lightning arresters |
| `51` | `fuse` |
| `52` | `neutral_lost` |
| `53` | `insulation_check_before_current` |
| `54` | `insulation_check_voltage_range` |
| `55` | `insulation_check_relay` |
| `56`, `57`, `58` | `residual_current_30ma`, `residual_current_60ma`, `residual_current_150ma` |
| `59`, `60` | `pv1_string_current`, `pv2_string_current` |
| `61` | `demand_response_communication` |
| `62` | `demand_response_disconnection` |
| `63` | `l_pe_short_circuit` |
| `64` | `pv_input_mode` |
| `65` | `pe_connection` |
| `66`–`68` | `pv_reversed` |
| `69` | `external_input` |
| `70` | `afci_self_test`: arc fault detection self-test |
| `71` | `arc_fault` |
| `72`, `73` | `parallel_communication` |

Any other code, is `unknown_error`: the inverter reports an error the integration cannot name.

An inverter without sunlight sleeps. At night it usually does not answer at all, so the poll fails as described under [Failures](#failures). Around falling asleep and waking up an inverter may be listed and answer with nothing but values that count as not reported and empty arrays.

Seen but not used: `tim`, `str`, `stu`.

## How the integration uses the API

### One inverter per config entry

A config entry is one inverter, identified by its serial number `isn`, and the inverter is the only device of the entry.

At setup the inverter list is requested. An empty list is refused; a list with one inverter adds that inverter; with several, the user chooses one. At reconfiguration the list of the new address has to contain the inverter of the entry. An empty list and a list without that inverter are reported as different errors.

### Polling

Every poll requests, one after the other:

1. The inverter list. It has to contain the inverter of the entry.
2. The telemetry of that inverter.

### Failures

| Failure | Effect |
| --- | --- |
| The address cannot be reached, or a request times out (10 s), in any request | The poll fails and stops; every entity is unavailable |
| The inverter list answers with an HTTP error or an unusable payload | The poll fails |
| The inverter list is empty | The poll fails, saying that no inverter is reported at the address |
| The inverter list has inverters, but not the one of the entry | The poll fails, saying that the configured inverter is not reported at its address |
| The telemetry answers with an HTTP error or an unusable payload | The telemetry is missing; its sensors are unavailable, the firmware sensors are not |

A poll that fails while the entry is set up makes Home Assistant retry the setup.

### Lifetime counters

A lifetime counter (`eto`, `hto`) that reads zero after it has read more counts as not reported until it reads more than zero again. Inverters have been seen to report such a zero briefly, which would appear in the statistics as energy that was never produced.

## Still to be validated

Fields listed as seen but not used have no established meaning or scaling; do not expose them without evidence. The same goes for these questions:

- Whether negative 16-bit readings, such as a temperature below zero, arrive as negative numbers or as unsigned values, which cannot be told from large positive ones.
- The error codes `305` and `2000`–`2047` that another local Solplanet integration names for hybrid inverters, some of them with the same text twice (`2006` and `2007`). They are `unknown_error` until a manufacturer source confirms them.
- Codes `66`–`69`, `72` and `73`, which MB001 names here but the table of that integration lists as reserved.
- Whether an inverter that is only asleep ever stops being listed. The integration treats an inverter that is not listed as temporarily missing and keeps polling.
