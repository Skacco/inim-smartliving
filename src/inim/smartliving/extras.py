"""Timers, thermostats, radio devices, Nexus and supply voltage.

Addresses as SmartLeague reads them on a SmartLiving 10100 (firmware 6.07),
offsets relative to the model's configuration base where noted. Read only.
Device pages use the bank byte as the device index: keypads (thermostats)
and expansions (a radio receiver shows up as expansions of 5 terminals).
"""
from __future__ import annotations

from dataclasses import dataclass

# keypads present: bit mask (2 bytes) at config base + 0x0A
KEYPAD_MASK_OFFSET = 0x000A
KEYPAD_NAMES_OFFSET = 0x1590        # bank 1, 16 bytes each
KEYPADS = 15

TIMER_NAMES_OFFSET = 0x2530         # bank 1, 16 bytes each
TIMERS = 20
TIMERS_ACTIVE_ADDRESS = 0x000E32    # 3 bytes, bit = timer - 1
TIMERS_ENABLED_OFFSET = 0xF6A9      # 3 bytes, bit = timer - 1

# per keypad (bank = keypad - 1)
THERMOSTAT_FLAG_ADDRESS = 0x020459  # non-zero on keypads with a thermostat
THERMOSTAT_TEMP_ADDRESS = 0x02075A  # 2 bytes LE, tenths of °C
THERMOSTAT_PROGRAM_OFFSET = 0x8400  # bank 1, 195 bytes per keypad
THERMOSTAT_PROGRAM_SIZE = 195
THERMOSTAT_SETPOINT_INDEX = 2  # manual setpoint byte in the program block

# per expansion (bank = expansion - 1), 5 terminals each
RADIO_FIELD_ADDRESS = 0x03040D      # 1 byte per terminal: 0x20 + field (0-7)
RADIO_BATTERY_ADDRESS = 0x030443    # 5 bytes: battery % per terminal
RADIO_FIELD_MAX = 7
CENTRAL_TERMINALS = 10              # physical 0-9 on the panel itself
EXPANSION_TERMINALS = 5

NEXUS_ADDRESS = 0x072000            # 22 bytes
NEXUS_LENGTH = 22
POWER_ADDRESS = 0x002005            # 6 bytes: battery voltage at bytes 2-3
POWER_LENGTH = 6
# 923 = 13.98 V in SmartLeague
BATTERY_VOLTAGE_SCALE = 0.015146
# Nexus supply: 0x036F = 13.82 V in SmartLeague
NEXUS_VOLTAGE_SCALE = 0.015722


@dataclass(frozen=True)
class Timer:
    timer_id: int       # 1-based
    name: str
    active: bool
    enabled: bool


@dataclass(frozen=True)
class Thermostat:
    keypad: int         # 1-based
    name: str           # the keypad's name
    temperature: float | None
    manual_setpoint: float | None
    mode: int           # raw byte (1 seen as "Manuale" in SmartLeague)


@dataclass(frozen=True)
class RadioStatus:
    field: int          # 0-7
    battery: int        # %


@dataclass(frozen=True)
class Nexus:
    firmware: str | None
    voltage: float | None
    operator: str | None
    signal: int | None  # % (CSQ out of 32, as SmartLeague)
    credit: int | None


def bits(raw: bytes) -> set[int]:
    """1-based numbers of the bits set."""
    return {i * 8 + b + 1 for i, v in enumerate(raw) for b in range(8) if v >> b & 1}


def setpoint(value: int) -> float | None:
    """Thermostat setpoint byte: 10 + value / 10 °C (0x43 = 16.7)."""
    return None if value in (0, 0xFF) else round(10 + value / 10, 1)


SETPOINT_MIN, SETPOINT_MAX = 10.1, 35.0  # (byte 0 reads as "not set")


def setpoint_byte(temperature: float) -> int:
    """The byte for a setpoint (inverse of `setpoint`), 0.1 °C steps."""
    if not SETPOINT_MIN <= temperature <= SETPOINT_MAX:
        raise ValueError(f"setpoint {temperature} outside {SETPOINT_MIN}-{SETPOINT_MAX} °C")
    return round((temperature - 10) * 10)


def parse_temperature(raw: bytes) -> float | None:
    value = int.from_bytes(raw[:2], "little") if len(raw) >= 2 else 0
    return None if value in (0, 0xFFFF) or value > 1000 else round(value / 10, 1)


def parse_radio(field: int, battery: int) -> RadioStatus | None:
    """None when the terminal is not a radio device."""
    if field & 0xF8 != 0x20 or not 1 <= battery <= 100:
        return None
    return RadioStatus(field & 0x07, battery)


def _text(raw: bytes) -> str | None:
    text = raw.split(b"\x00", 1)[0].replace(b"\xff", b"").decode("latin-1").strip()
    return text or None


def parse_nexus(raw: bytes) -> Nexus | None:
    if len(raw) < 18 or all(b in (0, 0xFF) for b in raw[:6]):
        return None
    value = int.from_bytes(raw[0:2], "little")
    return Nexus(
        firmware = _text(raw[2:6]),
        voltage = round(value * NEXUS_VOLTAGE_SCALE, 2) if value not in (0, 0xFFFF) else None,
        operator = _text(raw[6:16]),
        signal = min(100, round((raw[16] >> 3) * 100 / 32)) if raw[16] not in (0, 0xFF) else None,
        credit = raw[17] if raw[17] != 0xFF else None,
    )


def parse_battery_voltage(raw: bytes) -> float | None:
    if len(raw) < 4:
        return None
    value = int.from_bytes(raw[2:4], "little")
    return round(value * BATTERY_VOLTAGE_SCALE, 2) if value not in (0, 0xFFFF) else None
