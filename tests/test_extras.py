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
    assert extras.parse_battery_voltage(bytes.fromhex("00019b030a18")) == 13.99
    assert extras.bits(bytes([0x10, 0, 0])) == {5}


def test_panel_status():
    # 10100 6.07, as SmartLeague's "Stato centrale" showed it: all fine, battery
    # 14.01 V, an area armed, internet access enabled but not connected,
    # voice board present
    st = extras.parse_panel_status(bytes.fromhex("00019c030a10"))
    assert st.battery_voltage == 14.01
    on = {k for k, v in st.flags.items() if v}
    assert on == {"internet_access", "voice_board"}
    assert st.flags["areas_disarmed"] is False and st.flags["internet"] is False


def test_detail():
    # keypads: Alien/S fw 5.03, Joy/GR fw 1.12; expansion via radio; Flex5;
    # reader on an Alien/G keypad
    assert extras.parse_detail("keypad", bytes.fromhex("e002352e303313")) == (19, "5.03", 13.31)
    assert extras.parse_detail("keypad", bytes.fromhex("ed02312e313204")) == (4, "1.12", 13.53)
    assert extras.parse_detail("expansion", bytes.fromhex("4b03312e30360e")) == (14, "1.06", 13.28)
    assert extras.parse_detail("expansion", bytes.fromhex("e202352e31300d")) == (13, "5.10", 13.34)
    assert extras.parse_detail("reader", bytes.fromhex("c102352e303316")) == (22, "5.03", 12.77)
    # 0x8429 (589 V on a 1050 6.07): not a voltage; radio Aria: a percentage
    assert extras.parse_detail("keypad", bytes.fromhex("2984312e303022")) == (34, "1.00", None)
    assert extras.parse_detail("keypad", bytes.fromhex("6400312e303020")) == (32, "1.00", None)
    assert extras.DEVICE_TYPES[22] == "Lettore su tastiera Alien/G"


def test_read_peripherals():
    import asyncio
    from types import SimpleNamespace
    from inim.smartliving import Client
    from inim.smartliving.const import MODELS

    memory = {
        (0, 0xFF0000): bytes.fromhex("17000000ff4301000000"),   # readers 1,2,3,5; expansions 1-10, 15, 17
        (0, 0xFF000A): bytes.fromhex("1f000000"),               # keypads 1-5, no sirens
        (0, 0x000D06): bytes.fromhex("000000000000"),
        (0, 0x000D16): bytes.fromhex("000000000000"),
        (0, 0x000D1C): bytes.fromhex("00000000"),
        (0, 0x000D02): bytes.fromhex("02000000"),               # reader 2 missing
        (4, 0x022000): bytes.fromhex("ed02312e313204"),
    }

    class Proto:
        async def read(self, bank, address, length):
            for (b, start), block in memory.items():
                if b == bank and start <= address and address + length <= start + len(block):
                    return block[address - start:address - start + length]
            return bytes(length)

        read_device = read

    c = Client.__new__(Client)
    c._protocol = Proto()
    c._model = next(m for m in MODELS.values() if m.config_base == 0xFF0000 and m.extras)
    found = asyncio.run(c.read_peripherals())
    by = {(p.kind, p.index): p for p in found}
    assert sorted(k for k, i in by if k == "reader") and [i for k, i in by if k == "reader"] == [1, 2, 3, 5]
    assert [i for k, i in by if k == "expansion"] == list(range(1, 11)) + [15, 17]
    assert [i for k, i in by if k == "keypad"] == [1, 2, 3, 4, 5]
    assert by[("reader", 2)].missing and not by[("reader", 1)].missing
    assert by[("keypad", 5)].model == "Tastiera Joy/GR" and by[("keypad", 5)].firmware == "1.12"


def test_read_radio_only_radio_expansions():
    """Radio pages only on expansions of a radio type: a wired expansion does
    not answer them and the panel closes the connection (Lorenzo's 10100)."""
    import asyncio
    from types import SimpleNamespace
    from inim.smartliving import Client
    from inim.smartliving.const import MODELS

    reads = []
    memory = {
        (0, 0x032000): bytes.fromhex("e202352e31300d"),   # expansion 1: Flex5 (wired)
        (1, 0x032000): bytes.fromhex("4b03312e30360e"),   # expansion 2: Flex5 via radio
        (1, extras.RADIO_BATTERY_ADDRESS): bytes([54, 0, 0, 0, 0]),
        (1, extras.RADIO_FIELD_ADDRESS): bytes([0x25]),
    }

    class Proto:
        async def read(self, bank, address, length):
            reads.append((bank, address))
            if bank == 0 and address in (extras.RADIO_BATTERY_ADDRESS, extras.RADIO_FIELD_ADDRESS):
                raise AssertionError("radio page read on a wired expansion")
            for (b, start), block in memory.items():
                if b == bank and start <= address and address + length <= start + len(block):
                    return block[address - start:address - start + length]
            return bytes(length)

        read_device = read

    c = Client.__new__(Client)
    c._protocol = Proto()
    c._model = next(m for m in MODELS.values() if m.config_base == 0xFF0000 and m.extras)
    zones = {
        1: SimpleNamespace(zone_id=1, physical_index=10, double_of=None),   # expansion 1 T1
        2: SimpleNamespace(zone_id=2, physical_index=15, double_of=None),   # expansion 2 T1
    }
    c._configuration = SimpleNamespace(zones=zones)
    assert asyncio.run(c.read_radio()) == {2: extras.RadioStatus(5, 54)}
    # the types are kept: a second read does not ask them again
    reads.clear()
    asyncio.run(c.read_radio())
    assert (1, 0x032000) not in reads and (0, 0x032000) not in reads


def test_thermostat_program_block():
    from inim.smartliving import extras
    block = bytearray(extras.THERMOSTAT_PROGRAM_SIZE)
    block[0], block[1], block[2] = 3, 1, 100          # weekly, summer, 20.0 °C
    block[3 + 7] = 110                                 # daily 07:00 -> 21.0
    block[27 + 7 * 7 + 3] = 120                        # weekly: Wednesday 07:00 -> 22.0 (Sunday = 0)
    block[27 + 7 * 7 + 0] = 130                        # Sunday 07:00 -> 23.0
    assert extras.setpoint(block[2]) == 20.0
    assert extras.program_daily(bytes(block))[7] == 21.0
    assert extras.program_weekly(bytes(block))[2][7] == 22.0
    assert extras.program_weekly(bytes(block))[6][7] == 23.0
    assert len(extras.program_weekly(bytes(block))) == 7
    assert extras.weekly_index(0, 0) == 28 and extras.weekly_index(6, 0) == 27


def test_timer_enable_writes_one_bit_and_reads_back():
    import asyncio
    from types import SimpleNamespace
    from inim.smartliving.client import Client

    class P:
        def __init__(self):
            self.mem = {0xFFF6A9 + 1: 0b0000_0001}
            self.writes = []
        async def read(self, bank, address, length):
            return bytes(self.mem.get(address + i, 0) for i in range(length))

        read_device = read
        async def write_eeprom(self, bank, address, payload):
            self.writes.append((bank, address, payload))
            self.mem[address] = payload[0]

    c = Client.__new__(Client)
    c._protocol = P()
    c._model = SimpleNamespace(config_base=0xFF0000, family="6.0", names_base_5x=None, name="SmartLiving 10100")
    asyncio.run(c.set_timer_enabled(10, True))        # timer 10: byte +1, bit 1
    assert c._protocol.writes == [(0, 0xFFF6AA, bytes([0b0000_0011]))]
    asyncio.run(c.set_timer_enabled(10, True))        # already on: nothing written
    assert len(c._protocol.writes) == 1


def _fake_client(mem, model_name="SmartLiving 1050", areas=10):
    from types import SimpleNamespace
    from inim.smartliving.client import Client

    class P:
        def __init__(self):
            self.mem = dict(mem)
            self.writes = []
        async def read(self, bank, address, length):
            return bytes(self.mem.get((bank, address + i), 0) for i in range(length))

        read_device = read
        async def write_eeprom(self, bank, address, payload):
            self.writes.append((bank, address, payload))
            self.mem[(bank, address)] = payload[0]

    c = Client.__new__(Client)
    c._protocol = P()
    c._model = SimpleNamespace(
        config_base=0xFF0000, family="6.0", names_base_5x=None, name=model_name, areas=areas,
        zones=50, physical_terminals=130, keypads=10, names_bank=1)
    c._configuration = None
    return c


def _put(mem, bank, address, data):
    for i, b in enumerate(data):
        mem[(bank, address + i)] = b


def test_codes_and_keys_1050_6x():
    import asyncio
    mem = {}
    # name pointers: codes at 0x06E0, keys at 0x0D20 (as on a 1050 6.09)
    _put(mem, 0, 0x4014, bytes.fromhex("0000a000e006000a400be00b200d6013501430160017") + bytes(6))
    _put(mem, 1, 0xFF06E0, b"MARIO".ljust(16) + b"ANNA".ljust(16))
    _put(mem, 1, 0xFF0D20, b"CHIAVE ROSSA".ljust(16))
    code1 = bytes([0b101, 0, 0, 0]) + bytes(44) + bytes([0, 3]) + bytes(9)      # areas 1, 3; timer 3
    _put(mem, 0, 0xFF632C, code1 + bytes([0b10, 0]) + bytes(57))
    _put(mem, 0, 0xFFF425, bytes([0b01]))          # code 1 enabled
    _put(mem, 0, 0xFF6F28, bytes([0x03, 0x00]) + bytes(9) + bytes([0]))
    _put(mem, 0, 0xFFF3EB, bytes([0b01]))
    _put(mem, 0, 0xFF78A6, bytes([0b01]))
    c = _fake_client(mem)
    codes = asyncio.run(c.read_codes())
    keys = asyncio.run(c.read_keys())
    assert len(codes) == 50 and len(keys) == 100
    assert codes[1].name == "MARIO" and codes[1].enabled and codes[1].areas == {1, 3} and codes[1].timer == 3
    assert codes[2].name == "ANNA" and not codes[2].enabled
    assert keys[1].name == "CHIAVE ROSSA" and keys[1].enabled and keys[1].programmed and keys[1].areas == {1, 2}
    assert not keys[2].programmed
    assert c._protocol.writes == []


def test_timer_program_read_and_day_write():
    import asyncio
    mem = {}
    day = bytes([7, 18, 8, 22, 30, 0, 15, 45])     # 07:30-08:15, 18:00-22:45
    empty = bytes([0xFF] * 8)
    record = day + empty * 6 + bytes([11, 24, 11, 26, 9, 0, 10, 0]) + empty * 14 + bytes([0b11, 0])
    assert len(record) == 178
    _put(mem, 0, 0xFF5A32, record)
    c = _fake_client(mem)
    programs = asyncio.run(c.read_timer_programs())
    p = programs[1]
    assert p.days[0] == (("07:30", "08:15"), ("18:00", "22:45"))
    assert p.days[1] == ((None, None), (None, None))
    assert len(p.exceptions) == 1 and p.exceptions[0].start == (12, 24) and p.exceptions[0].on == "09:00"
    assert p.areas == {1, 2}
    asyncio.run(c.set_timer_day(1, 1, [("06:00", "06:30")]))
    base = 0xFF5A32 + 8
    assert c._protocol.writes == [
        (0, base + 0, bytes([6])), (0, base + 2, bytes([6])),
        (0, base + 4, bytes([0])), (0, base + 6, bytes([30])),
    ]
    assert asyncio.run(c.read_timer_programs())[1].days[1] == (("06:00", "06:30"), (None, None))


def test_eeprom_write_frame_keeps_the_read_address():
    from inim.smartliving.protocol import eeprom_write_request
    frame = eeprom_write_request(0, 0xFFF425, b"\x03")
    assert frame[:7] == bytes([0x01, 0x00, 0xFF, 0xF4, 0x25, 0x00, 0x01]) and frame[-1] == 0x03


def test_scenario_output_is_the_last_byte():
    from inim.smartliving.parsing import parse_scenarios
    raw = bytes([0x21, 0, 0, 0, 0, 0, 5, 12]) + bytes([0x01]) + bytes(7)
    sc = parse_scenarios(raw, 8, {1: "NOTTE", 2: "GIORNO"}, 10)
    assert sc[1].modes == {1: 1, 2: 2} and sc[1].output == 12
    assert sc[2].output is None


def test_line_value():
    from inim.smartliving.extras import line_value
    assert line_value((4250).to_bytes(2, "little")) == 42.5
    assert line_value((-5).to_bytes(2, "little", signed=True)) == 100.0


def test_zone_values_panel_and_expansion():
    import asyncio
    from types import SimpleNamespace
    from inim.smartliving.models import Zone
    mem = {}
    _put(mem, 0, 0x000CD4 + 2 * 3, (1234).to_bytes(2, "little"))
    _put(mem, 1, 0x030416 + 2 * 2, (5000).to_bytes(2, "little"))
    _put(mem, 1, 0x0204C4 + 2, (700).to_bytes(2, "little"))     # keypad 2, terminal 2
    _put(mem, 0, 0x0D06, bytes([0b100]))                         # expansion 3 missing
    c = _fake_client(mem)
    c._configuration = SimpleNamespace(zones={
        1: Zone(1, "A", 3), 2: Zone(2, "B", 10 + 5 + 2), 3: Zone(3, "C", -1),
        4: Zone(4, "D", 110 + 2 + 1), 5: Zone(5, "E", 10 + 10),
    })
    assert asyncio.run(c.read_zone_values()) == {1: 12.34, 2: 50.0, 4: 7.0}


def test_timer_exceptions_write():
    import asyncio
    from inim.smartliving.extras import TimerException
    c = _fake_client({})
    asyncio.run(c.set_timer_exceptions(2, [TimerException((12, 24), (1, 6), "09:00", None)]))
    base = 0xFF5A32 + 178 + 56
    mem = c._protocol.mem
    assert [mem.get((0, base + i), 0) for i in range(9)] == [11, 24, 0, 6, 9, 0, 0xFF, 0xFF, 0xFF]
    p = asyncio.run(c.read_timer_programs())[2]
    assert p.exceptions == (TimerException((12, 24), (1, 6), "09:00", None),)


def test_keys_and_timer_of_a_real_1050_511():
    """Records read on a real 1050 firmware 5.11."""
    from inim.smartliving.extras import parse_key, parse_timer_program
    from inim.smartliving.maps import MAPS
    key = parse_key(1, "", bytes.fromhex("0100010001010200051c8400"), True, True, 10)
    assert key.areas == {1} and key.timer is None
    size = MAPS["SmartLiving 1050", "5.1"]["timer_program"][1]
    raw = (bytes.fromhex("ffff06ffffff00ff") * 7).ljust(size, b"\xff")
    p = parse_timer_program(1, raw, 10)
    assert p.days[0] == ((None, "06:00"), (None, None)) and p.exceptions == () and p.areas is None


def test_code_of_a_real_1050_511():
    from inim.smartliving.extras import parse_code
    raw = bytes.fromhex("0100ff540c000d0015000f00180019001c001d001e001f001b00010000000100"
                        "01010a00020003001100000000000000" "5c00" "074000001000000002")
    assert len(raw) == 59
    code = parse_code(1, "", raw, True, 10)
    assert code.areas == {1} and code.timer is None


def test_tables_are_contiguous_in_the_maps():
    """Each table ends where the next one of SmartLeague's map starts."""
    from inim.smartliving.const import MODELS
    from inim.smartliving.extras import TIMER_FORMATS
    from inim.smartliving.maps import MAPS
    models = {m.name: m for m in MODELS.values()}
    assert len(MAPS) == 30
    for (name, family), t in MAPS.items():
        zones = models[name].zones
        count, size, codes, _ = t["codes"]
        keys = t["keys"]
        assert t["zone_records"] + 2 * zones * t["zone_record_size"] == t["terminal_records"]
        assert codes + (count + 2) * size == keys[2]
        assert keys[2] + keys[0] * keys[1] == t["scenario_records"]
        assert t["timer_program"][1] in TIMER_FORMATS


def test_timer_program_one_slot():
    """Firmware up to 4.x: one slot a day (LeggiTimer_100_400)."""
    from inim.smartliving.extras import TIMER_FORMATS, parse_timer_program, timer_day_bytes
    import pytest
    for size, exceptions in ((148, 15), (68, 5)):
        raw = bytes([7, 30, 8, 15]) + b"\xff" * 24 + bytes([11, 24, 0, 6, 9, 0, 10, 0]) + b"\xff" * (8 * (exceptions - 1))
        assert len(raw) == size
        p = parse_timer_program(1, raw, 10)
        assert p.days[0] == (("07:30", "08:15"), (None, None)) and p.exceptions[0].stop == (1, 6)
        assert timer_day_bytes([("07:30", "08:15")], TIMER_FORMATS[size]) == raw[:4]
        with pytest.raises(ValueError):
            timer_day_bytes([("07:30", "08:15"), ("09:00", "10:00")], TIMER_FORMATS[size])


def test_writes_through_a_smartlan_si_as_transfer_dll():
    """write_w: type 255 -> operation 1, type 1; type 253 -> operation 0x11, type 0xFC."""
    from inim.smartliving.protocol import eeprom_write_request, memory_write_request, read_request
    assert eeprom_write_request(0, 0x01F425, b"\x03") == bytes.fromhex("010001f42500011c03")
    # the same bank, type and address as the read
    assert eeprom_write_request(0, 0x01F425, b"\x03")[1:7] == read_request(0, 0x01F425, 1)[1:7]
    assert memory_write_request(1, 0x01B525, b"\x6e") == bytes.fromhex("1101fcb5250001e96e")


def test_device_reads_through_a_smartlan_si():
    """Requests SmartLeague sent to a real 1050 6.08 through a SmartLAN/SI."""
    from inim.smartliving.protocol import device_read_request as req
    assert req(0, extras.DETAIL_ADDRESS["reader"], 7) == bytes.fromhex("1000002000000737")
    assert req(1, extras.DETAIL_ADDRESS["keypad"], 7) == bytes.fromhex("1001012000000739")
    assert req(3, extras.DETAIL_ADDRESS["expansion"], 7) == bytes.fromhex("100302200000073c")
    assert req(1, extras.THERMOSTAT_FLAG_ADDRESS, 1) == bytes.fromhex("1001010459000170")
    # and its answers
    assert extras.parse_detail("keypad", bytes.fromhex("cb02352e313115")) == (21, "5.11", 12.94)
    assert extras.parse_detail("expansion", bytes.fromhex("b502352e31300d")) == (13, "5.10", 12.56)


def test_nexus_page_that_is_not_one():
    # a 1050 6.07: the panel's buffer, not the Nexus
    assert extras.parse_nexus(bytes.fromhex("4144444444440000000000000000ffff0a1455555555")) is None
