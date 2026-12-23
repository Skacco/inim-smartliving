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
# (Centrale5.dll: maps_510 for firmware 5.1x, maps_600 for 6.x; the maps of
# Centrale7.dll differ from the real 10100 6.07: thermostats, event log). The 6.x map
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
# Also from the same maps and from SmartLeague's InizializzaVariabili_6 /
# _51 (record sizes) and LeggiCodici51, LeggiChiavi20, LeggiTimer_600,
# LeggiModiInserimento20: codes (count, record size,
# "eep_prg_codici", "eep_user_code_enable"), keys (count, record size, "eep_prg_chiavi",
# "eep_chiavi_abilitate", "eep_chiavi_programmate"), timer programs
# ("eep_prg_timers", record size); offsets from the configuration base.
# The record sizes match the gaps between the tables of each map.
LAYOUTS = {
    ("SmartLiving 10100", 6): dict(
        timers=(20, 0x0E32, 0xF6A9), names="fixed", thermostat=(1, 0x8400),
        missing=_MISSING_6, tampered=_TAMPER_6, status=True, verified=True,
        codes=(100, 65, 0xA731, 0xF69C), keys=(150, 12, 0xC117, 0xF647, 0xCF18),
        timer_program=(0x9583, 178),
    ),
    ("SmartLiving 1050", 6): dict(
        timers=(10, 0x0DA4, 0xF42C), names="pointers", thermostat=(1, 0x8400),
        missing=_MISSING_6, tampered=_TAMPER_6, status=True, verified=False,
        codes=(50, 59, 0x632C, 0xF425), keys=(100, 12, 0x6F28, 0xF3EB, 0x78A6),
        timer_program=(0x5A32, 178),
    ),
    ("SmartLiving 515", 6): dict(
        timers=(10, 0x0D6E, 0x64CC), names="pointers", thermostat=(0, 0x6B00),
        missing=_MISSING_6, tampered=_TAMPER_6, status=True, verified=False,
        codes=(30, 55, 0x3987, 0x64C8), keys=(50, 12, 0x4067, 0x64AA, 0x4544),
        timer_program=(0x3165, 178),
    ),
    ("SmartLiving 505", 6): dict(
        timers=(10, 0x0D54, 0x64C5), names="pointers", thermostat=(0, 0x6B00),
        missing=_MISSING_6, tampered=_TAMPER_6, status=True, verified=False,
        codes=(30, 54, 0x31F2, 0x64C1), keys=(50, 12, 0x38B2, 0x64A3, 0x3D8F),
        timer_program=(0x29EF, 178),
    ),
    ("SmartLiving 10100", 5): dict(
        timers=(20, 0x0E26, 0xDD29), names="pointers", thermostat=(1, 0x8000),
        missing=_MISSING_5, tampered=_TAMPER_5, status=False, verified=False,
        codes=(100, 65, 0x8E28, 0xDD1C), keys=(150, 12, 0xA80E, 0xDCC7, 0xB60F),
        timer_program=(0x7CA2, 176),
    ),
    ("SmartLiving 1050", 5): dict(
        timers=(10, 0x0D9E, 0xD22C), names="pointers", thermostat=(0, 0x7740),
        missing=_MISSING_5, tampered=_TAMPER_5, status=False, verified=False,
        codes=(50, 59, 0x53E2, 0xD225), keys=(100, 12, 0x5FDE, 0xD1EB, 0x695C),
        timer_program=(0x4AFC, 176),
    ),
    ("SmartLiving 515", 5): dict(
        timers=(10, 0x0D68, 0x5DCC), names="pointers", thermostat=(0, 0x7740),
        missing=_MISSING_5, tampered=_TAMPER_5, status=False, verified=False,
        codes=(30, 55, 0x3118, 0x5DC8), keys=(50, 12, 0x37F8, 0x5DAA, 0x3CD5),
        timer_program=(0x290A, 176),
    ),
    ("SmartLiving 505", 5): dict(
        timers=(10, 0x0D4E, 0x5DC5), names="pointers", thermostat=(0, 0x7740),
        missing=_MISSING_5, tampered=_TAMPER_5, status=False, verified=False,
        codes=(30, 54, 0x2A9B, 0x5DC1), keys=(50, 12, 0x315B, 0x5DA3, 0x3638),
        timer_program=(0x22AC, 176),
    ),
}
# names of codes and keys on the 10100 (fixed, between the zone and reader
# names, and the expansion and phone-number names)
CODE_NAMES_OFFSET = 0x0D70
KEY_NAMES_OFFSET = 0x1900
# name pointers (k_sw_str_*), 2 bytes each, from 0x4014
NAME_POINTER = {"code": 0x4018, "key": 0x4020, "reader": 0x401A, "keypad": 0x401C, "expansion": 0x401E, "timer": 0x4026, "siren": 0x402E}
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
class Code:
    """A user code (its PIN is never read)."""
    code_id: int        # 1-based
    name: str
    enabled: bool
    areas: frozenset[int]
    timer: int | None   # timer that enables it (1-based), None: none


@dataclass(frozen=True)
class Key:
    key_id: int         # 1-based
    name: str
    enabled: bool
    programmed: bool
    areas: frozenset[int]
    timer: int | None


@dataclass(frozen=True)
class TimerProgram:
    """A timer's program: per weekday (0 = Sunday ... 6 = Saturday) two
    on/off slots ("HH:MM" or None), up to 15 exceptions, the areas."""
    timer_id: int
    days: dict[int, tuple[tuple[str | None, str | None], tuple[str | None, str | None]]]
    exceptions: tuple[TimerException, ...]
    areas: frozenset[int] | None


@dataclass(frozen=True)
class TimerException:
    start: tuple[int, int]      # (month 1-12, day)
    stop: tuple[int, int]
    on: str | None
    off: str | None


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


def area_mask(raw: bytes, areas: int) -> frozenset[int]:
    value = int.from_bytes(raw[:2], "little")
    return frozenset(a for a in range(1, areas + 1) if value >> (a - 1) & 1)


def _timer_ref(value: int) -> int | None:
    return value if 1 <= value <= TIMERS else None


def parse_code(code_id: int, name: str, raw: bytes, enabled: bool, areas: int) -> Code:
    """Code record: areas u16, menus u16, 12 function keys and 10 generic keys
    (2 bytes each), options, timer, output masks, user type."""
    return Code(code_id, name, enabled, area_mask(raw, areas), _timer_ref(raw[49]))


def parse_key(key_id: int, name: str, raw: bytes, enabled: bool, programmed: bool, areas: int) -> Key:
    """12-byte key record: areas u16, 4 keys (2 bytes each), options, timer."""
    return Key(key_id, name, enabled, programmed, area_mask(raw, areas), _timer_ref(raw[11]))


def hhmm(hour: int, minute: int) -> str | None:
    """SmartLeague shows 255 as empty."""
    if hour > 23 or minute > 59:
        return None
    return f"{hour:02d}:{minute:02d}"


TIMER_DAY_LENGTH = 8      # h_on, h_on2, h_off, h_off2, min_on, min_on2, min_off, min_off2
TIMER_DAYS = 7
TIMER_EXCEPTION_LENGTH = 8  # month/day start, month/day stop, h_on, min_on, h_off, min_off
TIMER_EXCEPTIONS = 15


def parse_timer_program(timer_id: int, raw: bytes, areas: int) -> TimerProgram:
    days = {}
    for day in range(TIMER_DAYS):
        b = raw[day * TIMER_DAY_LENGTH:(day + 1) * TIMER_DAY_LENGTH]
        days[day] = ((hhmm(b[0], b[4]), hhmm(b[2], b[6])), (hhmm(b[1], b[5]), hhmm(b[3], b[7])))
    exceptions = []
    base = TIMER_DAYS * TIMER_DAY_LENGTH
    for n in range(TIMER_EXCEPTIONS):
        b = raw[base + n * TIMER_EXCEPTION_LENGTH:base + (n + 1) * TIMER_EXCEPTION_LENGTH]
        # months 0-based (SmartLeague shows month + 1), 255 = empty
        if len(b) < TIMER_EXCEPTION_LENGTH or b[0] > 11 or b[2] > 11 or not (1 <= b[1] <= 31 and 1 <= b[3] <= 31):
            continue
        exceptions.append(TimerException((b[0] + 1, b[1]), (b[2] + 1, b[3]), hhmm(b[4], b[5]), hhmm(b[6], b[7])))
    end = base + TIMER_EXCEPTIONS * TIMER_EXCEPTION_LENGTH
    return TimerProgram(
        timer_id, days, tuple(exceptions), area_mask(raw[end:end + 2], areas) if len(raw) >= end + 2 else None,
    )


def timer_day_bytes(slots: list[tuple[str | None, str | None]]) -> bytes:
    """The 8 bytes of a day from up to two (on, off) slots ("HH:MM" or None)."""
    pairs = list(slots) + [(None, None)] * (2 - len(slots))
    if len(pairs) != 2:
        raise ValueError("at most two slots per day")
    def split(t: str | None) -> tuple[int, int]:
        if t is None:
            return 0xFF, 0xFF
        h, m = (int(x) for x in t.split(":"))
        if not (0 <= h <= 23 and 0 <= m <= 59):
            raise ValueError(f"bad time {t!r}")
        return h, m
    (h1, m1), (h1o, m1o) = split(pairs[0][0]), split(pairs[0][1])
    (h2, m2), (h2o, m2o) = split(pairs[1][0]), split(pairs[1][1])
    return bytes([h1, h2, h1o, h2o, m1, m2, m1o, m2o])


def timer_exceptions_bytes(items: list[TimerException]) -> bytes:
    """The 15 exception records (120 bytes), empty ones 0xFF."""
    if len(items) > TIMER_EXCEPTIONS:
        raise ValueError(f"at most {TIMER_EXCEPTIONS} exceptions")
    out = bytearray(b"\xff" * (TIMER_EXCEPTIONS * TIMER_EXCEPTION_LENGTH))
    for n, e in enumerate(items):
        for month, day in (e.start, e.stop):
            if not (1 <= month <= 12 and 1 <= day <= 31):
                raise ValueError(f"bad date {day}/{month}")
        times = []
        for t in (e.on, e.off):
            if t is None:
                times.append((0xFF, 0xFF))
            else:
                h, m = (int(x) for x in t.split(":"))
                if not (0 <= h <= 23 and 0 <= m <= 59):
                    raise ValueError(f"bad time {t!r}")
                times.append((h, m))
        out[n * 8:(n + 1) * 8] = bytes([
            e.start[0] - 1, e.start[1], e.stop[0] - 1, e.stop[1], *times[0], *times[1]])
    return bytes(out)


# Line value of a terminal (SmartLeague LeggiValoreSoglia): int16 LE / 100,
# shown as 100 when negative. Panel terminals at 0x0CD4 + 2 * physical
# index (bank 0); expansion terminals in the expansion's page at
# 0x030416 + 2 * terminal (bank = expansion index), keypad terminals in the
# keypad's page at 0x0204C4 + 2 * terminal (bank = keypad index). Physical
# order: panel, expansions (5 each), keypads (2 each), as term_cent, term_exp
# and term_tast in the maps.
ZONE_VALUES_ADDRESS = 0x000CD4
EXPANSION_VALUES_ADDRESS = 0x030416
KEYPAD_VALUES_ADDRESS = 0x0204C4
KEYPAD_TERMINALS = 2


def line_value(raw: bytes) -> float:
    value = int.from_bytes(raw[:2], "little", signed=True) / 100
    return 100.0 if value < 0 else round(value, 2)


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
