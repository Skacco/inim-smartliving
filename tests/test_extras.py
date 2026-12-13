"""Parsers of extras.py, on bytes read from a SmartLiving 10100 (fw 6.07)."""
from inim.smartliving import extras


def test_nexus():
    raw = bytes.fromhex("6f03352e303254454c45434f4d2049548804") + bytes(4)
    n = extras.parse_nexus(raw)
    assert (n.firmware, n.voltage, n.operator, n.signal, n.credit) == ("5.02", 13.82, "TELECOM IT", 53, 4)


def test_radio_and_values():
    assert extras.parse_radio(0x25, 0x36) == extras.RadioStatus(5, 54)
    assert extras.parse_radio(0x00, 0x00) is None
    assert extras.parse_temperature(bytes([0xB4, 0x00])) == 18.0
    assert extras.setpoint(0x43) == 16.7
    assert extras.parse_battery_voltage(bytes.fromhex("00019b030a18")) == 13.98
    assert extras.bits(bytes([0x10, 0, 0])) == {5}
