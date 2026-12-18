"""Thermostat setpoint write, as the Inim Home app sends it (10100 6.07, keypad 4)."""
import pytest

from inim.smartliving import extras
from inim.smartliving.protocol import memory_write_request


def test_write_frame_matches_the_app():
    # keypad 4 (bank 3): program block 0xFF8649, setpoint at +2; 20.0 °C, then 19.1 °C
    assert memory_write_request(0x01, 0xFF864B, bytes([extras.setpoint_byte(20.0)])).hex() == "0101fd864b0001d164"
    assert memory_write_request(0x01, 0xFF864B, bytes([extras.setpoint_byte(19.1)])).hex() == "0101fd864b0001d15b"


def test_setpoint_byte_is_the_inverse_of_setpoint():
    for t in (10.1, 16.7, 19.1, 20.0, 35.0):
        assert extras.setpoint(extras.setpoint_byte(t)) == t
    with pytest.raises(ValueError):
        extras.setpoint_byte(36)


def test_only_configuration_memory_one_byte():
    with pytest.raises(ValueError):
        memory_write_request(0x01, 0x02075A, b"\x01")
    with pytest.raises(ValueError):
        memory_write_request(0x01, 0xFF864B, b"\x01\x02")
