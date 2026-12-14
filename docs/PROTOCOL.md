# Local Solplanet protocol notes

Everything below describes what the integration assumes about the local JSON API of a Solplanet Wi-Fi stick (data logger). These are **provisional observations, not a specification**: they come from a limited set of devices and must be confirmed against sanitized captures before they are changed or extended. All of it is implemented in one place, [`models.py`](../custom_components/solplanet_inverter/models.py), and requested by [`client.py`](../custom_components/solplanet_inverter/client.py).

## The API

The API is served by the Wi-Fi stick, without authentication:

| Stick firmware | Protocol | Port | Certificate |
| --- | --- | --- | --- |
| Older | HTTP | 8484 | – |
| Newer | HTTPS | 443 | Self-signed |

The certificate is not verified unless the user turns verification on. With automatic detection the setup flow tries HTTP, then HTTPS, each on its usual port or both on the port the user entered, and stores what answered.

Every request is a `GET` and answers with a JSON object. The integration sends these requests and no others:

| | Request | Returns |
| --- | --- | --- |
| Stick identity | `/getdev.cgi` | Who the stick is |
| Stick network | `/wlanget.cgi?info=2` | The wireless network of the stick |
| Inverter identity | `/getdev.cgi?device=2` | The inverters of the stick |
| Inverter telemetry | `/getdevdata.cgi?device=2&sn=<inverter serial>` | What an inverter measures |
| Meter identity | `/getdev.cgi?device=3` | The energy meter and the submeter |
| Meter telemetry | `/getdevdata.cgi?device=3`, on some firmware with `&sn=<inverter serial>` | What the energy meter measures |
| Submeter telemetry | `/getdevdata.cgi?device=3&submeter=1`, on some firmware with `&sn=<inverter serial>` | What the submeter measures |
| Battery identity | `/getdev.cgi?device=4&sn=<inverter serial>` | The battery of an inverter and its settings |
| Battery telemetry | `/getdevdata.cgi?device=4&sn=<inverter serial>` | What the battery of an inverter measures |

### Bodies

The stick does not always declare a content type or an encoding, and its strings may hold raw control characters. The body is therefore decoded as UTF-8 with invalid bytes replaced, and parsed as JSON that may contain control characters, whatever the content type. Text fields are stripped of surrounding whitespace, and an empty text counts as not reported.

### Readings

A reading is a JSON number that is divided by the divisor given below to obtain the unit. Booleans, texts and numbers that are not finite are not readings. Three kinds have their own values that count as not reported:

| Kind | Not reported when absent, malformed or |
| --- | --- |
| Reading | `0xFFFFFFFF`, `0x80000000`, `0xFFFF`, `0x8000` or `-32768` |
| Counter: an energy or a duration, marked *counter* below | `0xFFFFFFFF`, or negative |
| Item of a series (an array field) | `0xFFFF` or `0x8000` |

The values are those the manufacturer's Modbus profile (MB001, "AISWEI Data Types and NaN Values") gives for a value that is not available: `0xFFFF` for unsigned and `0x8000` for signed 16-bit values, `0xFFFFFFFF` for unsigned and `0x80000000` for signed 32-bit values. The JSON does not tell the type of a field, so all of them apply to every reading; a legitimate power of exactly 32768 W or 65535 W is therefore briefly unknown.

A stick may send a negative 32-bit reading, such as a reactive power, as an unsigned value. A reading above `0x7FFFFFFF` and below `0xFFFFFFFF` is therefore read as the negative value it stands for. Counters are never negative.

A percentage is a reading from 0 to 100; anything else is not reported. A code is a non-negative integer that is not one of the values of a reading above.

## Stick identity

| Field | Meaning | Model attribute |
| --- | --- | --- |
| `psn` | Serial number | `serial_number` |
| `nam` | Name | `name` |
| `mod` | Model | `model` |
| `muf` | Manufacturer | `manufacturer` |
| `hw` | Hardware version | `hardware_version` |
| `sw` | Software version | `software_version` |
| `protocol` | Protocol version | `protocol_version` |

A response without `psn` is not a stick. The serial number identifies the config entry.

**Never read:** `key`, `pdk` and `ser` are secrets of the stick, and `host`, `port` and `status` describe its cloud connection. No model has a field for them, and they must not be added to models, logs, diagnostics or tests.

Seen but not used: `typ`, `brd`, `wsw`, `tim`.

## Stick network

| Field | Meaning | Unit | Model attribute |
| --- | --- | --- | --- |
| `sid` | Name of the wireless network | – | `ssid` |
| `srh`, on some firmware `shr` | Signal strength; only negative values are accepted | dBm | `signal_strength` |

Not used: `mode`, `ip`, `gtw`, `msk`. A stick may not have this endpoint; then it has no network sensors.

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

Seen but not used: `mty`, `rate`, `safety`, `cmv`, `add`, `pac`, `etd`, `eto`, `err`.

## Inverter telemetry

| Field | Divisor | Unit | Kind | Model attribute |
| --- | ---: | --- | --- | --- |
| `flg` | – | – | State | `status` |
| `err` | – | – | Code; `0` is no error | `error_code` |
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

`err` and `wan` are the error and warning codes of the manufacturer's Modbus profile (MB001, "Warning and Error Codes"), and are exposed as numbers:

| Kind | Codes |
| --- | --- |
| Warning | `0` none, `30` recovered from a warning, `150` surge protection damaged, `156` internal fan, `157` external fan, `163` string current abnormal, `165` ground connection, `166`–`168` CPU self-test (register, RAM, ROM), `174` low air temperature, `175` battery charge low, `176` battery fault, `177` battery communication lost, `178` EPS output over limit, `179` no connection to the cloud, `180` PV string reversed |
| Error | `1` communication between master and slave, `3` relay check, `4` DC injection high, `5` auto test, `6` DC bus too high, `8` AC current sensor, `9` residual current device, `10` device fault, `32` rate of change of frequency, `33` grid frequency out of range, `34` grid voltage out of range, `35` grid lost, `36` residual current, `37` PV overvoltage, `38` isolation, `40` overtemperature, `41`–`45` and `47` master and slave disagree, `46` DC bus high, `48` ten-minute average voltage, `49`–`50` PV lightning arrester, `51` fuse, `52` neutral lost, `53`–`55` insulation impedance test, `56`–`58` residual current at 30, 60 and 150 mA, `59`–`60` PV string current abnormal, `61`–`62` demand response, `63` L-PE short circuit, `64` PV input mode, `65` PE connection, `66`–`68` PV reversed, `69` external input, `70`–`71` arc fault detection, `72`–`73` parallel communication |

An inverter without sunlight sleeps. A stick that is powered by its inverter then does not answer at all, typically every night, so the poll fails as described under [Failures](#failures). Around falling asleep and waking up an inverter may be listed and answer with nothing but values that count as not reported and empty arrays.

Seen but not used: `tim`, `str`, `stu`.

## Battery identity

| Field | Meaning | Model attribute |
| --- | --- | --- |
| `isn` | Serial number of the battery | `serial_number` |
| `battery.manufactoty` | Manufacturer (spelled like this) | `manufacturer` |
| `battery.partno` | Part number, used as the model | `model` |
| `battery.softwarever` | Software version | `software_version` |
| `battery.hardwarever` | Hardware version | `hardware_version` |
| `type`, `mod_r` | Work mode, see below | `work_mode` |
| `charge_max` | Maximum state of charge, % | `charge_limit` |
| `discharge_max` | Minimum state of charge, % | `discharge_limit` |

| `type` | `mod_r` | Work mode |
| ---: | ---: | --- |
| 1 | 2 | `self_consumption` |
| 1 | 3 | `reserve_power` |
| 1 | 4 | `custom` |
| 1 | 5 | `time_of_use` |
| 2 | 1 | `off_grid` |

Any other pair is not reported.

Seen but not used: `stu_r`, `muf`, `mod`, `num`, `fir_r`, `charging`, and in `battery`: `bid`, `devtype`, `model1sn`–`model8sn`, `modeltotal`, `monomertotoal`, `monomerinmodel`, `ratedvoltage`, `capacity`.

## Battery telemetry

| Field | Divisor | Unit | Kind | Model attribute |
| --- | ---: | --- | --- | --- |
| `bst` | – | – | State | `status` |
| `cst` | – | – | State | `communication_status` |
| `soc` | 1 | % | Percentage | `state_of_charge` |
| `soh` | 1 | % | Percentage | `state_of_health` |
| `vb` | 100 | V | Reading | `voltage` |
| `cb` | 10 | A | Reading | `current` |
| `pb` | 1 | W | Reading | `power` |
| `tb` | 10 | °C | Reading | `temperature` |
| `cli` | 10 | A | Reading | `charge_current_limit` |
| `clo` | 10 | A | Reading | `discharge_current_limit` |
| `ebi` | 10 | kWh | Counter | `energy_charged` |
| `ebo` | 10 | kWh | Counter | `energy_discharged` |
| `eaci` | 10 | kWh | Counter | `ac_energy_charged` |
| `eaco` | 10 | kWh | Counter | `ac_energy_discharged` |
| `charge_ac_td` | 10 | kWh | Counter, daily | `ac_charge_today` |
| `charge_ac_to` | 10 | kWh | Counter, lifetime | `ac_charge_total` |
| `ppv` | 1 | W | Reading | `pv_power` |
| `etdpv` | 10 | kWh | Counter, daily | `pv_energy_today` |
| `etopv` | 10 | kWh | Counter, lifetime | `pv_energy_total` |
| `vesp` | 10 | V | Reading | `eps_voltage` |
| `cesp` | 10 | A | Reading | `eps_current` |
| `fesp` | 100 | Hz | Reading | `eps_frequency` |
| `pesp` | 1 | W | Reading | `eps_power` |
| `rpesp` | 1 | var | Reading | `eps_reactive_power` |
| `etdesp` | 10 | kWh | Counter, daily | `eps_energy_today` |
| `etoesp` | 10 | kWh | Counter, lifetime | `eps_energy_total` |
| `vl1esp`–`vl3esp` | 10 | V | Reading | `eps_phase_voltage[i]` |
| `il1esp`–`il3esp` | 10 | A | Reading | `eps_phase_current[i]` |
| `pac1esp`–`pac3esp` | 1 | W | Reading | `eps_phase_power[i]` |
| `qac1esp`–`qac3esp` | 1 | var | Reading | `eps_phase_reactive_power[i]` |

`bst`: `1` idle, `2` charging, `3` discharging, `4` fault; any other code, among them the `0` of a battery that is not available, is not reported. `cst`: `10` normal, `11` virtual battery; any other code, among them the `5` of a communication error, is `fault`.

Seen but not used: `flg`, `tim`, and the error and warning bit fields `eb1`–`eb4` and `wb1`–`wb4`. The manufacturer's Modbus profile lists what the bits of the battery's error and warning status mean; `0xFFFF` is a bit field that is not available.

## Meter identity

One response describes the energy meter and the submeter.

| Field | Meaning | Model attribute |
| --- | --- | --- |
| `sn` | Serial number of the meter | `serial_number` |
| `manufactory` | Manufacturer of the meter | `manufacturer` |
| `name` | Name of the meter, used as its model | `model` |
| `sec_enb` | Whether a submeter is enabled: a code other than `0` | `submeter_enabled` |
| `sec_sn` | Serial number of the submeter | `submeter_serial_number` |
| `sec_manufactory` | Manufacturer of the submeter | `submeter_manufacturer` |
| `sec_name` | Name of the submeter, used as its model | `submeter_model` |

Seen but not used: `mod`, `enb`, `exp_m`, `regulate`, `enb_PF`, `target_PF`, `total_pac`, `total_fac`, `meter_pac`, `type`, `model`, `abs`, `abs_offset`, `sec_mod`, `sec_meter_location`, `sec_addr`.

## Meter and submeter telemetry

| Field | Divisor | Unit | Kind | Model attribute |
| --- | ---: | --- | --- | --- |
| `pac` | 1 | W | Reading; positive while importing from the grid, negative while exporting | `power` |
| `itd` | 100 | kWh | Counter, daily | `energy_import_today` |
| `otd` | 100 | kWh | Counter, daily | `energy_export_today` |
| `iet` | 10 | kWh | Counter, lifetime | `energy_import_total` |
| `oet` | 10 | kWh | Counter, lifetime | `energy_export_total` |

Seen but not used: `flg`, `tim`, `mod`, `enb`.

## How the integration uses the API

### Which devices exist

A stick answers the battery and meter requests even when no such device is installed. A device therefore only exists once its telemetry shows it:

| Device | Exists when |
| --- | --- |
| Wi-Fi stick | Always |
| Inverter | `inv` lists it |
| Battery of an inverter | Any of `soc`, `soh`, `vb`, `cb`, `pb`, `tb`, `ebi`, `ebo` is reported and not zero |
| Energy meter | Any of `pac`, `itd`, `otd`, `iet`, `oet` is reported and not zero |
| Submeter | `sec_enb` is set, and any of its `pac`, `itd`, `otd`, `iet`, `oet` is reported and not zero |

A device that existed once is known from Home Assistant's device registry and is polled from then on, also while it reports zeros or nothing. The user can delete a device that is no longer reported.

### Polling

The stick is identified once, when an entry is set up; another serial number than the entry's fails the setup. Every poll then requests, one after the other:

1. The stick's network.
2. The inverter list.
3. The telemetry of every listed inverter.
4. The telemetry and the identity of every known battery.
5. The telemetry of the meter and of the submeter, if known.

Firmware differs in whether the meter telemetry must name an inverter. The request is therefore sent without `sn` and, if that reports nothing, with the serial number of the first listed inverter. The variant that reported a value is used for as long as it reports and its inverter is still the first one listed; otherwise both are tried again. The same goes for the submeter.

Batteries, the meter and the submeter that are not yet known are looked for at setup, when the inverter list has a new serial number, and otherwise every 10 minutes: the battery telemetry of every inverter without a known battery, the meter identity, the meter telemetry and, if `sec_enb` is set, the submeter telemetry.

### Failures

| Failure | Effect |
| --- | --- |
| The address cannot be reached, or a request times out (10 s), in any request | The poll fails and stops; every entity is unavailable |
| The inverter list answers with an HTTP error or an unusable payload | The poll fails |
| Any other request answers with an HTTP error or an unusable payload | Only that device loses its telemetry; its entities are unavailable |

### Lifetime counters

A lifetime counter (`eto`, `hto`, `iet`, `oet`, `etopv`, `etoesp`, `charge_ac_to`) that reads zero after it has read more counts as not reported until it reads more than zero again. Devices have been seen to report such a zero briefly, which would appear in the statistics as energy that was never produced or consumed.

## Still to be validated

Fields listed as seen but not used have no established meaning or scaling; do not expose them without evidence. The same goes for these questions:

- The sign of the battery's `pb` and `cb`. The manufacturer's Modbus profile only gives it for the power command: charging negative, discharging positive.
- Whether negative 16-bit readings, such as a battery temperature below zero, arrive as negative numbers or as unsigned values, which cannot be told from large positive ones.
- Which firmware spells the signal strength `shr`, and which needs `sn` in the meter telemetry request. With several inverters, whether the serial number of any inverter will do, or only that of the one the meter is wired to: the first listed one is used.
- Inverters with several battery ports: whether and how the second battery is reported.
- Whether `eb1`–`eb4` and `wb1`–`wb4` are the battery error and warning status registers of the Modbus profile, in that order.
