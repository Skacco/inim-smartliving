"""Protocol constants and per-model memory addresses.

Reads use first frame byte 0x00. Writes (first byte 0x01) are the panel's
commands: an unexpected write can lock the panel until it is powered off, so
the library only builds the few writes listed in COMMANDS, each with its fixed
payload length.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Final

DEFAULT_PORT: Final[int] = 5004
DEFAULT_TIMEOUT: Final[float] = 5.0
# Pause after the optional TCP password, before the first request.
PASSWORD_DELAY: Final[float] = 0.4

READ: Final[int] = 0x00
WRITE: Final[int] = 0x01
# Largest payload asked for in a single read.
MAX_READ: Final[int] = 250
# SmartLAN/G: SmartLeague never reads more than 200 bytes at once over it.
MAX_READ_G: Final[int] = 200

# Banks (second frame byte).
BANK_MAIN: Final[int] = 0x00   # live status and configuration
BANK_NAMES: Final[int] = 0x01  # 16-byte names

NAME_LENGTH: Final[int] = 16

# Live status, the same on every model.
FIRMWARE_ADDRESS: Final[int] = 0x004000
FIRMWARE_LENGTH: Final[int] = 12
# Panel serial number: 16 ASCII digits (read on a 1050 firmware 6.08).
SERIAL_ADDRESS: Final[int] = 0x00FEA0
SERIAL_LENGTH: Final[int] = 16
AREAS_STATUS_ADDRESS: Final[int] = 0x002000
ZONES_STATUS_ADDRESS: Final[int] = 0x002001
ZONES_ENABLED_ADDRESS: Final[int] = 0x002002
ZONES_ALARM_MEMORY_ADDRESS: Final[int] = 0x002003
# Area status: one nibble per area (areas // 2 + 1 bytes), then five 2-byte
# area bitmaps: the first is the alarm in progress, the third the alarm memory.
AREA_BITMAPS_LENGTH: Final[int] = 10
AREA_ALARM_BITMAP: Final[int] = 0
AREA_MEMORY_BITMAP: Final[int] = 2
ZONES_STATUS_LENGTH: Final[int] = 26
ZONES_ENABLED_LENGTH: Final[int] = 26
ZONES_ALARM_MEMORY_LENGTH: Final[int] = 28

# Name table pointers (little endian, offsets in the names bank). Only the
# output one is used: area/zone/scenario tables come from the model.
NAME_POINTERS_ADDRESS: Final[int] = 0x004014
NAME_POINTERS_LENGTH: Final[int] = 0x16
OUTPUT_NAMES_POINTER: Final[int] = 0x4028
# Fixed outputs on every model: relay, OC1, OC2 (command index 0, 1, 2).
FIXED_OUTPUTS: Final[int] = 3

# Event log (read on a 1050 by the integration that first decoded it; assumed
# the same elsewhere, see plausible_events): a 4-byte pointer at 0x1FFE, then
# 9-byte compact events in the names bank, newest first.
EVENT_POINTER_ADDRESS: Final[int] = 0x001FFE
EVENT_POINTER_LENGTH: Final[int] = 4
EVENT_LENGTH: Final[int] = 9
EVENT_BASE: Final[int] = 0x9204

COMMAND_RESULT_ADDRESS: Final[int] = 0x002004
COMMAND_RESULT_LENGTH: Final[int] = 1
COMMAND_RESULT_OK: Final[int] = 0x00
COMMAND_RESULT_BAD_PIN: Final[int] = 0x01

# Commands: address -> payload length. Every payload starts with the 6-byte PIN.
ARM_ADDRESS: Final[int] = 0x002006         # PIN + 8 bytes, one nibble per area
RESET_MEMORY_ADDRESS: Final[int] = 0x002008  # PIN + 2 bytes area mask (LE)
OUTPUT_ADDRESS: Final[int] = 0x002007      # PIN + output index + 1/0
EXCLUDE_ADDRESS: Final[int] = 0x002009     # PIN + 2 bytes physical index (LE) + 1/0
SCENARIO_ADDRESS: Final[int] = 0x00200A    # PIN + scenario number (0-based)
PIN_LENGTH: Final[int] = 6
COMMANDS: Final[dict[int, int]] = {
    ARM_ADDRESS: PIN_LENGTH + 8,
    OUTPUT_ADDRESS: PIN_LENGTH + 2,
    RESET_MEMORY_ADDRESS: PIN_LENGTH + 2,
    EXCLUDE_ADDRESS: PIN_LENGTH + 3,
    SCENARIO_ADDRESS: PIN_LENGTH + 1,
}

# Configuration memory base: the per-model offsets below are relative to it.
CONFIG_BASE: Final[int] = 0x010000
# configuration and names through a SmartLAN/G (and on the 10100)
ALT_CONFIG_BASE: Final[int] = 0xFF0000

# Terminal record: 12 bytes per logical terminal, byte 11 = terminal type.
TERMINAL_RECORD_SIZE: Final[int] = 12
TERMINAL_RECORD_TYPE_OFFSET: Final[int] = 11
TERMINAL_TYPE_ZONE: Final[int] = 0
TERMINAL_OUTPUT_TYPES: Final[tuple[int, ...]] = (1, 2)
TERMINAL_TYPE_DOUBLE_ZONE: Final[int] = 3
DOUBLE_ZONE_INDEX_FLAG: Final[int] = 0x100   # exclusion of a double terminal's second zone
# Zone record: 9 bytes per logical terminal, bytes 0-1 = area mask.
ZONE_RECORD_SIZE: Final[int] = 9

FREE: Final[int] = 0xFF


@dataclass(frozen=True)
class Model:
    """Sizes and addresses of one SmartLiving model."""

    name: str
    areas: int
    zones: int              # logical terminals
    scenarios: int
    physical_terminals: int
    # bank 0x01 (names)
    area_names: int
    zone_names: int
    scenario_names: int
    # configuration memory, relative to CONFIG_BASE
    terminal_table: int     # physical index -> logical terminal (zone - 1)
    terminal_records: int   # 12 bytes per logical terminal
    zone_records: int | None  # 9 bytes per logical terminal (area mask)
    scenario_records: int   # per scenario: one nibble per area (arm modes)
    scenario_record_size: int
    verified: bool          # read on a real panel of this model
    events: bool = False    # event log read on a real panel of this model
    # records in the event log ring (500 on the 1050, 1000 on the 10100:
    # SmartLeague lists 1000 on a full 10100 log);
    # None: not known, the read stops at the start of the ring
    event_capacity: int | None = None
    # where the configuration memory starts (bank 0, and bank 1 for the
    # name tables pointed to from 0x4014): 0x010000 on the 1050, 0xFF0000
    # on the 10100
    config_base: int = 0x010000
    # double zones (e.g. MC200: contact + inertial on one terminal): the
    # terminal record's type byte is 3 and the second zone is terminal +
    # zones, with its own name, state, exclusion and memory bits (read on a
    # 10100 firmware 6.07); excluded with the physical index + 0x100
    double_zones: bool = False
    # timers, thermostats, radio devices, Nexus and supply voltage, as
    # SmartLeague reads them (read on a 10100 firmware 6.07; see extras.py)
    extras: bool = False
    # firmware 5.x (name pointers not starting at 0, see NAMES_BASE_5X): base
    # the name pointers count from; the terminal table and the event log of
    # that layout are not known yet (no exclusion, no zone areas, no log)
    names_base_5x: int | None = None
    # firmware 5.x with its configuration tables known (TABLES_5X): read as
    # on 6.x, with the addresses below
    tables_5x: bool = False
    # bank of the name tables: 1, but 0 on the 505/515 (SmartLeague adds
    # 0x10000 to the name pointers only on the bigger panels)
    names_bank: int = BANK_NAMES
    # event log, from the configuration base (bank = names_bank)
    event_base: int = 0x9204
    # keypads: their terminals (2 each) close the physical terminal table
    keypads: int = 10


# 1050: read on a SmartLiving 1050 firmware 6.08.
# 10100: offsets from a SmartLiving 10100 firmware 6.09 dump (other project);
# on a real 10100 (firmware 6.07) they hold at base 0xFF0000 in both banks,
# zone areas included.
# 515/505: 5 areas, names from the pointers at 0x4014, tables from
# SmartLeague's map (Centrale5.dll); not read on a real panel yet.
# zone_records (area of each zone) is known only for the 1050 and the 10100.
# Firmware 5.x (1050 5.11): the name pointers at 0x4014 start at 0x8100
# instead of 0, and the name tables sit at 0xFF0000 + pointer, with the same
# layout (areas, zones, ... scenarios, outputs) as on 6.08: read with memory
# reads, areas from 0xFF8100, zones from 0xFF81A0, relay/OC1/OC2 at 0xFF9800.
NAMES_BASE_5X: Final[int] = 0xFF0000
# The configuration tables of firmware 5.1x, per model, relative to
# NAMES_BASE_5X, from SmartLeague's map (Centrale5.dll). The 1050 ones are
# confirmed on a real 1050 firmware 5.11; the others not read on a panel yet.
TABLES_5X: Final[dict[str, dict[str, int]]] = {
    "SmartLiving 505": dict(
        terminal_table=0x3689, terminal_records=0x222E, zone_records=0x217A, scenario_records=0x33B3,
    ),
    "SmartLiving 515": dict(
        terminal_table=0x3D26, terminal_records=0x2814, zone_records=0x26AC, scenario_records=0x3A50,
    ),
    "SmartLiving 1050": dict(
        terminal_table=0x69B3, terminal_records=0x489E, zone_records=0x451A, scenario_records=0x648E,
    ),
    "SmartLiving 10100": dict(
        terminal_table=0xB66C, terminal_records=0x77EC, zone_records=0x70E4, scenario_records=0xAF16,
    ),
}

MODELS: Final[dict[str, Model]] = {
    "1050": Model(
        name="SmartLiving 1050", areas=10, zones=50, scenarios=30, physical_terminals=130,
        area_names=0x010000, zone_names=0x0100A0, scenario_names=0x011450,
        terminal_table=0x78FD, terminal_records=0x57D4, zone_records=0x5450, events=True,
        event_capacity=500,
        scenario_records=0x73D8, scenario_record_size=8,
        verified=True,
    ),
    "10100": Model(
        name="SmartLiving 10100", areas=15, zones=100, scenarios=30, physical_terminals=240,
        area_names=0xFF0000, zone_names=0xFF00F0, scenario_names=0xFF2350,
        terminal_table=0xCF75, terminal_records=0x90CD, zone_records=0x89C5,
        scenario_records=0xC81F, scenario_record_size=10,
        verified=False, config_base=0xFF0000, double_zones=True, extras=True,
        event_capacity=1000, keypads=15,
    ),
    "515": Model(
        name="SmartLiving 515", areas=5, zones=20, scenarios=30, physical_terminals=70,
        area_names=0x010000, zone_names=0x0100A0, scenario_names=0x011450,
        terminal_table=0x4595, terminal_records=0x306F, zone_records=0x2F07,
        scenario_records=0x42BF, scenario_record_size=5,
        verified=False, names_bank=BANK_MAIN, event_base=0xEE5C, event_capacity=500, keypads=5,
    ),
    "505": Model(
        name="SmartLiving 505", areas=5, zones=10, scenarios=30, physical_terminals=40,
        area_names=0x010000, zone_names=0x0100A0, scenario_names=0x011450,
        terminal_table=0x3DE0, terminal_records=0x2971, zone_records=0x28BD,
        scenario_records=0x3B0A, scenario_record_size=5,
        verified=False, names_bank=BANK_MAIN, event_base=0xEE5C, event_capacity=500, keypads=5,
    ),
}


def model_from_firmware(firmware: str) -> Model | None:
    """Model from the firmware string the panel reports, e.g. '6.08 01050'."""
    parts = firmware.split()
    if len(parts) < 2:
        return None
    return MODELS.get(parts[1].lstrip("0"))
