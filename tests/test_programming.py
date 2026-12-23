"""Programming records: bytes read on a real 10100 6.07 and a real 1050 5.11."""
import pytest

from inim.smartliving import programming as prog
from inim.smartliving.maps import MAPS
from inim.smartliving.parsing import parse_event
from inim.smartliving.programming_maps import EVENT_TYPES, PROGRAMMING

# SmartLeague's MAX_NUM_EVENTI
EVENT_COUNTS = {
    "6.0": (431, 501, 916, 1511), "5.1": (424, 494, 904, 1494), "5.0": (361, 431, 841, 1431),
    "4.0": (360, 430, 840, 1430), "3.0": (336, 406, 791, 1356), "2.1": (274, 324, 639, 1084),
}


def _events(model="SmartLiving 10100", family="6.0", tables=None):
    layout = PROGRAMMING[model, family]
    return prog.Events(layout, family, prog.Names(tables or {}, layout["terminals"]))


def test_every_known_panel_has_a_programming_map():
    assert set(PROGRAMMING) == set(MAPS)


@pytest.mark.parametrize("family", EVENT_COUNTS)
def test_event_numbering_as_smartleague_counts_it(family):
    for size, count in zip(("505", "515", "1050", "10100"), EVENT_COUNTS[family]):
        assert _events(f"SmartLiving {size}", family).count == count


def test_the_event_table_ends_where_the_zones_begin():
    layout, table = PROGRAMMING["SmartLiving 10100", "6.0"], MAPS["SmartLiving 10100", "6.0"]
    offset, size = layout["event_records"]
    assert offset + size * _events().count == table["zone_records"]


def test_area_times():
    six = prog.parse_areas(bytes.fromhex("1e1e3c030005a0"), 7, 1, "5.1")[1]
    assert (six["exit"], six["entry"], six["entry2"], six["warning"], six["patrol"]) == ("30 s", "30 s", "60 s", 3, 5)
    assert six["autoreset"] and six["cancel_queue"] and not six["partial_autoarm"]
    # 2.x: no second entry time; 1.0: option bits one place higher
    old = prog.parse_areas(bytes.fromhex("1e8203000520"), 6, 1, "2.1")[1]
    assert old["entry"] == "2 min" and old["entry2"] is None and old["autoreset"] and old["patrol"] == 5
    assert prog.parse_areas(bytes.fromhex("1e1e03000540"), 6, 1, "1.0")[1]["autoreset"]


def test_zone_and_output_records():
    terminal = bytes.fromhex("10385b7db401000000000000")
    zone = prog.parse_zone(bytes.fromhex("80000208000f141e01"), terminal)
    assert zone["type"] == "Ritardata visualizzabile" and zone["options"] == ["Campanello"]
    assert (zone["cycles"], zone["sensitivity_ms"], zone["time"], zone["pulses"]) == (15, 300, 30, 1)
    short = prog.parse_zone(bytes.fromhex("010000020314 1e01".replace(" ", "")), terminal)
    assert short["options"] == ["Autoescludibile"] and short["cycles"] == 3 and short["time"] == 30
    out = prog.parse_output(0x83, 0x03, None)
    assert out["time"] == 180 and out["monostable"] and out["normally_closed"] and out["options"] == []


def test_programmable_event_formulas():
    """"Ricircolo Ac.Cal": one of the first four timers, with area 2 disarmed."""
    events = _events(tables={"timer": {1: "Ricircolo 1"}, "area": {2: "VOL. PT"}, "zone": {58: "Termostat"}})
    raw = bytes.fromhex("0f4500 104500 00000b 114500 00000b 124500 00000b 354300 00000a 01e400".replace(" ", ""))
    assert prog.equation_text(raw, events) == (
        "((([Timer (Ricircolo 1)] OR [Timer (Timer 2)]) OR [Timer (Timer 3)]) OR [Timer (Timer 4)])"
        " AND [Disinserimento di area (VOL. PT)]")
    raw = bytes.fromhex("394000 134500 00000a 00e000".replace(" ", ""))
    assert prog.equation_text(raw, events) == "[Allarme zona (Termostat)] AND [Timer (Timer 5)]"
    assert prog.equation_text(bytes(48), events) == ""
    assert prog.equation_text(b"\xff" * 48, events) == ""


def test_functions_and_phone():
    names = prog.Names({"scenario": {2: "DISINSERITO"}, "output": {68: "Ricircolo"}}, 100, prog.FUNCTIONS_5)
    assert names.function(1, 1) == "Esegui inserimenti: DISINSERITO"
    assert names.function(5, 0x43) == "Attivazione uscita: Ricircolo"
    assert names.function(16, 0) == "Stato aree" and names.function(0, 0) == "—"
    record = b"3330000000".ljust(20, b"\xff") + bytes.fromhex("010000000000000041007f00")
    phone = prog.parse_phone(record, "Casa", 1, 15, "6.0")
    assert phone["number"] == "3330000000" and phone["type"] == "Vocale" and phone["areas"] == [1, 2, 3, 4, 5, 6, 7]
    record = b"192168001010*5004\xff\xff\xff" + bytes([11, 0]) + bytes(10)
    assert prog.parse_phone(record, "", 1, 15, "6.0")["type"] == "SIA-IP"


def test_event_names_follow_the_firmware():
    """Code 12: area disarmed on 6.0, area memories reset before."""
    raw = bytes(4) + bytes([1, 0, 4, 0, 0x8C])
    six, five = parse_event(raw, 0, 15, "6.0"), parse_event(raw, 0, 10, "5.1")
    assert six.name == "Disinserimento di area" and five.name == "Reset memorie di area"
    assert six.user == 4 and five.user == 4
    # the scenario event is 0x9D before 6.0
    raw = bytes(4) + bytes([0, 0, 2, 0, 0x9D])
    assert parse_event(raw, 0, 10, "5.1").scenario == 3 and parse_event(raw, 0, 15, "6.0").scenario is None
    assert all(name for types in EVENT_TYPES.values() for name, _ in types)


def test_line_settings():
    """Thresholds of a real 10100 and 1050: SmartLeague's defaults."""
    record = bytes.fromhex("10385b7db404400000000003")
    assert prog.parse_line(record) == ((1.6, 5.6, 9.1, 12.5, 18.0), 4, 0x40)
    assert prog.BALANCES[4] == "Zona doppia"
    assert prog.parse_line(bytes(12)) is None and prog.parse_line(b"\xff" * 12) is None


def test_siren_events_have_their_own_numbering():
    """430 on a real 1050: the memory reset of area 1, SmartLeague's default
    cause for switching a siren off (the 6.0 event table has disarming there)."""
    record = b"\xff\x7f" * 10 + (430).to_bytes(2, "little") + (0x8000 | 2).to_bytes(2, "little") + b"\xff\x7f" * 8
    for family in ("5.1", "6.0"):
        layout = PROGRAMMING["SmartLiving 1050", family]
        events = prog.Events(layout, family, prog.Names({"area": {1: "Casa"}}, layout["terminals"]), sirens=True)
        assert prog.parse_siren(record, events, lambda kind, index: True) == {
            "LED verde": [], "LED rosso": [],
            "Spegnimento": ["Reset memorie di area (Casa)", "Allarme zona (Zona 3) (invertito)"]}
    assert prog.parse_siren(record, events, lambda kind, index: False)["Spegnimento"] == []


def test_siren_event_ids_as_smartleague():
    """The constants of Centrale5.dll for a 1050 5.1 (SABOTAGGIO_CENTRALE...)."""
    layout = PROGRAMMING["SmartLiving 1050", "5.1"]
    events = prog.Events(layout, "5.1", prog.Names({}, layout["terminals"]), sirens=True)
    assert events.text(745).startswith("Applicazione scenario") and events.text(775).startswith("Evento programmabile")
    assert events.find(805)[0] == "Tasto di emergenza" and events.find(808)[0] == "Sabotaggio centrale da antiapertura"
