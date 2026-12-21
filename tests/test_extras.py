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
            return bytes([self.mem.get(address, 0)])
        async def write_memory(self, bank, address, payload):
            self.writes.append((bank, address, payload))
            self.mem[address] = payload[0]

    c = Client.__new__(Client)
    c._protocol = P()
    c._model = SimpleNamespace(config_base=0xFF0000, tables_5x=False, names_base_5x=None, name="SmartLiving 10100")
    asyncio.run(c.set_timer_enabled(10, True))        # timer 10: byte +1, bit 1
    assert c._protocol.writes == [(0, 0xFFF6AA, bytes([0b0000_0011]))]
    asyncio.run(c.set_timer_enabled(10, True))        # already on: nothing written
    assert len(c._protocol.writes) == 1
