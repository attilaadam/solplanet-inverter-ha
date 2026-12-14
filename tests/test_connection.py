"""Tests for the connection settings a config entry stores."""

from __future__ import annotations

from homeassistant.const import CONF_HOST, CONF_PORT, CONF_SSL, CONF_VERIFY_SSL

from custom_components.solplanet_inverter.connection import Connection


def test_connection_survives_being_stored_in_an_entry() -> None:
    connection = Connection(host="stick.local", port=443, use_https=True, verify_certificate=True)

    assert Connection.from_entry_data(connection.as_entry_data()) == connection


def test_connection_without_https_settings_is_plain_http() -> None:
    assert Connection.from_entry_data({CONF_HOST: "stick.local", CONF_PORT: 8484}) == Connection(
        host="stick.local", port=8484
    )


def test_connection_verifies_a_certificate_only_over_https() -> None:
    connection = Connection.from_entry_data(
        {CONF_HOST: "stick.local", CONF_PORT: 8484, CONF_SSL: False, CONF_VERIFY_SSL: True}
    )

    assert not connection.verify_certificate
