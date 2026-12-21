"""Timers, thermostats, radio devices, Nexus, panel status and peripherals.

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
# Per model and firmware generation, from SmartLeague's memory maps
# (Centrale5.dll: maps_510 for firmware 5.1x, maps_600 for 6.x). The 6.x map
# gives for the 10100 the addresses read on Lorenzo's 10100 6.07 above; the
# 5.1x map gives for the 1050 the tables found on his 1050 5.11 (terminal
# table 0x69B3, terminal records 0x489E, zone records 0x451A, scenario
# records 0x648E). Keys: timers (count, "stato_timers_rt" in RAM,
# "eep_user_timer_enable" from the configuration base; masks of
# ceil(count / 8) bytes), names ("fixed": the offsets above, "pointers": the
# name pointers at 0x4014, "k_sw_str_*", from the configuration base),
# thermostat programs (bank, offset from the configuration base,
# "eep_prg_termostato"), the RAM masks of missing and tampered peripherals,
# and whether the panel status ("Stato centrale") and Nexus pages are known.
_MISSING_6 = {"reader": (0x0D02, 4), "expansion": (0x0D06, 6), "keypad": (0x0D0C, 2), "siren": (0x0D0E, 2)}
_TAMPER_6 = {"reader": (0x0D1C, 4), "expansion": (0x0D16, 6), "keypad": (0x0D2A, 2), "siren": (0x0D30, 2)}
_MISSING_5 = {"reader": (0x0D00, 4), "expansion": (0x0D04, 6), "keypad": (0x0D0A, 2), "siren": (0x0D0C, 2)}
_TAMPER_5 = {"reader": (0x0D18, 4), "expansion": (0x0D12, 6), "keypad": (0x0D26, 2), "siren": (0x0D2C, 2)}
LAYOUTS = {
    ("SmartLiving 10100", 6): dict(
        timers=(20, 0x0E32, 0xF6A9), names="fixed", thermostat=(1, 0x8400),
        missing=_MISSING_6, tampered=_TAMPER_6, status=True, verified=True,
    ),
    ("SmartLiving 1050", 6): dict(
        timers=(10, 0x0DA4, 0xF42C), names="pointers", thermostat=(1, 0x8400),
        missing=_MISSING_6, tampered=_TAMPER_6, status=True, verified=False,
    ),
    ("SmartLiving 1050", 5): dict(
        timers=(10, 0x0D9E, 0xD22C), names="pointers", thermostat=(0, 0x7740),
        missing=_MISSING_5, tampered=_TAMPER_5, status=False, verified=False,
    ),
}
# name pointers (k_sw_str_*), 2 bytes each, from 0x4014
NAME_POINTER = {"reader": 0x401A, "keypad": 0x401C, "expansion": 0x401E, "timer": 0x4026, "siren": 0x402E}
NAME_POINTERS_END = 0x4030

# per keypad (bank = keypad - 1)
THERMOSTAT_FLAG_ADDRESS = 0x020459  # non-zero on keypads with a thermostat
THERMOSTAT_TEMP_ADDRESS = 0x02075A  # 2 bytes LE, tenths of °C
THERMOSTAT_PROGRAM_OFFSET = 0x8400  # bank 1, 195 bytes per keypad
THERMOSTAT_PROGRAM_SIZE = 195
# the program block ("termostato" in SmartLeague, same on 5.x and 6.x):
# mode, season, manual setpoint, 24 daily hours, 24 x 7 weekly hours
# mode and season writes seen in the Inim Home app on a 10100 6.07 (keypad 1:
# 01:FD8400 = 2, 0, 1; 01:FD8401 = 1, 0), as SmartLeague's block says
THERMOSTAT_MODE_INDEX = 0      # 0 off, 1 manual, 2 daily, 3 weekly, 4 antifreeze
THERMOSTAT_SEASON_INDEX = 1    # 0 winter, 1 summer
THERMOSTAT_SETPOINT_INDEX = 2  # manual setpoint byte in the program block
THERMOSTAT_MODES = {0: "off", 1: "manual", 2: "daily", 3: "weekly", 4: "antifreeze"}
THERMOSTAT_SEASONS = {0: "winter", 1: "summer"}

# per expansion (bank = expansion - 1), 5 terminals each
RADIO_FIELD_ADDRESS = 0x03040D      # 1 byte per terminal: 0x20 + field (0-7)
RADIO_BATTERY_ADDRESS = 0x030443    # 5 bytes: battery % per terminal
RADIO_FIELD_MAX = 7
# expansion types (DEVICE_TYPES) that receive radio zones
RADIO_EXPANSION_TYPES = frozenset({3, 11, 14})   # radio transceivers (as parse_detail), Sicurit via radio, Flex5 via radio
CENTRAL_TERMINALS = 10              # physical 0-9 on the panel itself
EXPANSION_TERMINALS = 5

NEXUS_ADDRESS = 0x072000            # 22 bytes
NEXUS_LENGTH = 22
POWER_ADDRESS = 0x002005            # 6 bytes: panel status ("stato_guasti_rt")
POWER_LENGTH = 6
# battery: 10 bits at bytes 2-3, x 0.01516 V (SmartLeague's "Stato centrale":
# 924 = 14.01 V)
BATTERY_VOLTAGE_SCALE = 0.01516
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
    mode: int           # THERMOSTAT_MODES (raw byte)
    season: int | None = None  # THERMOSTAT_SEASONS (raw byte)
    program: bytes = b""       # the whole block (THERMOSTAT_PROGRAM_SIZE bytes)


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


def program_daily(block: bytes) -> tuple[float | None, ...]:
    """The daily program: 24 set points from 00:00 (block bytes 3-26)."""
    return tuple(setpoint(b) for b in block[3:27])


def weekly_index(day: int, hour: int) -> int:
    """Block byte of the weekly program for `day` (0 = Monday, as Home
    Assistant and the Prime) at `hour`: SmartLeague keeps the days from
    Sunday (rbTermo_PRG_Domenica = 0 ... Sabato = 6), hour by hour:
    27 + hour * 7 + day (ScriviPRGTermostato)."""
    if not (0 <= day <= 6 and 0 <= hour <= 23):
        raise ValueError(f"day {day} / hour {hour} out of range")
    return 27 + hour * 7 + (day + 1) % 7


def daily_index(hour: int) -> int:
    """Block byte of the daily program at `hour`."""
    if not 0 <= hour <= 23:
        raise ValueError(f"hour {hour} out of range")
    return 3 + hour


def program_weekly(block: bytes) -> tuple[tuple[float | None, ...], ...]:
    """The weekly program, 7 days (Monday first) x 24 hours."""
    return tuple(
        tuple(setpoint(block[weekly_index(day, hour)]) if len(block) > weekly_index(day, hour) else None
              for hour in range(24))
        for day in range(7)
    )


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
    if len(raw) < 4 or raw[2:4] == b"\xff\xff":
        return None
    value = (raw[3] & 0x03) << 8 | raw[2]
    return round(value * BATTERY_VOLTAGE_SCALE, 2) if value else None


# The panel status at POWER_ADDRESS, as SmartLeague's "Stato centrale" shows
# it: (byte, bit) -> name, on when the bit is set ...
STATUS_BITS: dict[str, tuple[int, int]] = {
    "zone_fuse": (0, 0),            # fusibile zone interrotto
    "ibus_fuse": (0, 1),            # fusibile I-BUS interrotto
    "battery": (0, 2),              # batteria inefficiente
    "mains": (0, 3),                # rete 230 V assente
    "phone_line": (0, 4),           # linea telefonica interrotta
    "jamming": (0, 5),              # oscuramento radio
    "wireless_battery": (0, 6),     # batteria bassa zone radio
    "wireless_missing": (0, 7),     # scomparsa zone radio
    "tamper_wrench": (4, 4),        # antistrappo centrale
    "tamper_open": (4, 5),          # antiapertura centrale
    "readers_tamper": (4, 6),
    "keypads_tamper": (4, 7),
    "expansions_tamper": (5, 0),
    "internet": (1, 6),             # connessione internet attiva
    "areas_disarmed": (5, 3),       # tutte le aree disinserite
    "internet_access": (5, 4),      # opzione "Accesso internet" abilitata
    "service_jumper": (5, 5),       # ponticello in "SERV"
    "programming": (5, 6),          # centrale in programmazione da tastiera
}
# ... these with the opposite sense: on when the bit is clear
STATUS_BITS_INVERTED: dict[str, tuple[int, int]] = {
    "voice_board": (5, 7),          # scheda vocale SmartLogos30M presente
}


@dataclass(frozen=True)
class PanelStatus:
    battery_voltage: float | None
    flags: dict[str, bool]          # STATUS_BITS and STATUS_BITS_INVERTED names


def parse_panel_status(raw: bytes) -> PanelStatus | None:
    if len(raw) < POWER_LENGTH:
        return None
    flags = {name: bool(raw[b] >> bit & 1) for name, (b, bit) in STATUS_BITS.items()}
    flags.update({name: not raw[b] >> bit & 1 for name, (b, bit) in STATUS_BITS_INVERTED.items()})
    return PanelStatus(parse_battery_voltage(raw), flags)


# Peripherals ("Dettaglio periferiche"). Present: bit masks in the
# configuration (offsets from the config base); missing and tampered: bit
# masks in RAM (bank 0). Bit n = peripheral n + 1.
PERIPHERAL_KINDS = ("reader", "keypad", "expansion", "siren")
PRESENT_OFFSET = {"reader": (0x0000, 4), "expansion": (0x0004, 6), "keypad": (0x000A, 2), "siren": (0x000C, 2)}
MISSING_ADDRESS = {"reader": (0x0D02, 4), "expansion": (0x0D06, 6), "keypad": (0x0D0C, 2), "siren": (0x0D0E, 2)}
TAMPER_ADDRESS = {"reader": (0x0D1C, 4), "expansion": (0x0D16, 6), "keypad": (0x0D2A, 2), "siren": (0x0D30, 2)}
# names: bank 1, 16 bytes each, at config base + offset; at most this many
NAMES_OFFSET = {"reader": 0x13B0, "keypad": 0x1590, "expansion": 0x1680, "siren": 0x26D0}
MAX_COUNT = {"reader": 30, "keypad": 15, "expansion": 40, "siren": 10}
# 7 bytes per device: bank = device index (0-based), address by kind:
# voltage u16 LE, firmware (4 ASCII), device type
DETAIL_ADDRESS = {"reader": 0x012000, "keypad": 0x022000, "expansion": 0x032000}
DETAIL_LENGTH = 7
DEVICE_TYPES = {
    0: "Lettore nBy/X", 1: "Lettore nBy/S", 2: "Lettore su tastiera Joy/MAX", 3: "Lettore via radio",
    4: "Tastiera Joy/GR", 5: "Tastiera Joy/MAX", 6: "Tastiera nCode/S", 7: "Tastiera nCode/G",
    8: "Tastiera Concept", 9: "Tastiera Sicurit GR", 10: "Tastiera Sicurit MAX",
    11: "Espansione Sicurit via radio", 12: "Lettore Sicurit via radio", 13: "Espansione Flex5",
    14: "Espansione Flex5 via radio", 15: "Nexus", 16: "Nexus/G", 17: "Isolatore", 18: "Sirena",
    19: "Tastiera Alien/S", 20: "Lettore su tastiera Alien/S", 21: "Tastiera Alien/G",
    22: "Lettore su tastiera Alien/G", 23: "Alimentatore LIVPWR100", 24: "Flex5/DAC",
    32: "Tastiera Aria", 33: "Sirena Hedera", 34: "Tastiera Aria cablata", 35: "Lettore su tastiera Aria cablata",
}


@dataclass(frozen=True)
class Peripheral:
    kind: str           # PERIPHERAL_KINDS
    index: int          # 1-based
    name: str
    missing: bool
    tampered: bool
    device_type: int | None = None
    model: str | None = None
    firmware: str | None = None
    voltage: float | None = None


def parse_detail(kind: str, raw: bytes) -> tuple[int | None, str | None, float | None]:
    """(type, firmware, voltage) from the 7 bytes, with SmartLeague's formulas
    (LeggiInfoDevices); readers of type 0 and 1 have no voltage."""
    if len(raw) < DETAIL_LENGTH or raw[6] == 0xFF:
        return None, None, None
    kind_byte, value = raw[6], int.from_bytes(raw[0:2], "little")
    firmware = _text(raw[2:6])
    if kind == "reader" and kind_byte in (0, 1):
        voltage = None
    # SmartLeague adds 0.5 to these two before printing: kept, so the values
    # are the ones it shows
    elif kind_byte in (3, 14):          # radio transceivers
        voltage = value * 419.1 / 27648 + 0.5
    elif kind_byte == 24:
        voltage = value / 1000
    elif kind_byte == 32:
        voltage = float(raw[0])
    else:
        voltage = value * 695 / 39936 + 0.5
    return kind_byte, firmware, round(voltage, 2) if voltage is not None else None
