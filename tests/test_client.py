"""Client against a simulated SmartLiving 1050 built from a real panel's data."""
from __future__ import annotations

import asyncio

import pytest

from inim.smartliving import (
    AreaState,
    ArmMode,
    Client,
    InvalidPinError,
    SmartLivingCommandError,
    SmartLivingConnectionError,
    UnsupportedModelError,
    ZoneState,
)
from inim.smartliving.const import MODELS
from inim.smartliving.const import COMMANDS
from inim.smartliving import crypto
from inim.smartliving.protocol import checksum, read_request, write_request

from . import panel_1050 as data
from . import panel_1050_511 as data511

MODEL = MODELS["1050"]


def _names(names: list[str]) -> bytes:
    return b"".join(n.encode("ascii").ljust(16, b" ") for n in names)


class FakePanel:
    """Answers read requests from a memory map; records every request."""

    def __init__(
        self, password: str | None = None, firmware: bytes = data.FIRMWARE, pin: str = "123456"
    ) -> None:
        self.password = password
        self.pin = bytes(int(d) for d in pin).ljust(6, b"\xff")
        self.requests: list[bytes] = []
        self.commands: list[tuple[int, bytes]] = []
        self.result = 0
        self.closes: set[tuple[int, int]] = set()  # reads the panel answers by hanging up
        self.memory: dict[tuple[int, int], bytes] = {
            (0, 0x004000): firmware,
            (0, 0x00FEA0): b"1234567890123456",
            (0, 0x002000): data.AREAS_STATUS,
            (0, 0x002001): data.ZONES_STATUS,
            (0, 0x002002): data.ZONES_ENABLED,
            (0, 0x002003): data.ZONES_ALARM_MEMORY,
            (1, MODEL.area_names): _names(data.AREA_NAMES),
            (1, MODEL.zone_names): _names(data.ZONE_NAMES),
            (1, MODEL.scenario_names): _names(data.SCENARIO_NAMES),
            (0, 0x010000 + MODEL.terminal_table): data.TERMINAL_TABLE,
            (0, 0x010000 + MODEL.terminal_records): data.TERMINAL_RECORDS,
            (0, 0x010000 + MODEL.zone_records): data.ZONE_RECORDS,
            (0, 0x010000 + MODEL.scenario_records): data.SCENARIO_RECORDS,
            (0, 0x004014): bytes.fromhex("0000a000e006000a400be00b200d6013501430160017"),
            (1, 0x011700): _names(["Sirena int", "Uscita 1", "Uscita 2"]),
            (0, 0x001FFE): bytes.fromhex("0300 0000"),
            # newest event at ((3 - 1) * 9 + 0x9204) = 0x9216, then 0x920D, 0x9204
            (1, 0x019204): (
                bytes.fromhex("10000000" "0100" "05" "02" "8a")     # area 1 armed by user 5
                + bytes.fromhex("20000000" "0100" "06" "00" "80")   # zone 7 alarm, area 1
                + bytes.fromhex("30000000" "0000" "01" "00" "9e")   # scenario 2
            ),
        }

    def lookup(self, bank: int, address: int, length: int) -> bytes:
        for (b, start), block in self.memory.items():
            if b == bank and start <= address and address + length <= start + len(block):
                return block[address - start:address - start + length]
        return bytes(length)

    async def handle(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        try:
            if self.password:
                sent = await reader.readexactly(len(self.password))
                if sent != self.password.encode():
                    writer.close()
                    return
            while True:
                request = await reader.readexactly(8)
                self.requests.append(request)
                assert request[0] in (0x00, 0x01), "unknown request type"
                assert checksum(request[:7]) == request[7]
                bank = request[1]
                address = int.from_bytes(request[2:5], "big")
                length = request[6]
                if request[0] == 0x01:
                    assert bank == 0 and COMMANDS[address] == length
                    data_in = await reader.readexactly(length)
                    self.commands.append((address, data_in))
                    self.result = 0 if data_in[:6] == self.pin else 1
                    writer.write(bytes([checksum(data_in)]))
                    await writer.drain()
                    continue
                if (bank, address) == (0, 0x002004):
                    payload = bytes([self.result])
                    writer.write(payload + bytes([checksum(payload)]))
                    await writer.drain()
                    continue
                if (bank, address) in self.closes:
                    return
                payload = self.lookup(bank, address, length)
                writer.write(payload + bytes([checksum(payload)]))
                await writer.drain()
        except asyncio.IncompleteReadError:
            pass
        finally:
            writer.close()


@pytest.fixture
async def panel():
    fake = FakePanel()
    server = await asyncio.start_server(fake.handle, "127.0.0.1", 0)
    fake.port = server.sockets[0].getsockname()[1]
    yield fake
    server.close()
    await server.wait_closed()


async def test_firmware_5_names_at_0xff0000():
    """1050 firmware 5.11: name pointers from 0x8100, names at 0xFF0000 + pointer."""
    fake = FakeGPanel(firmware=b"5.11 01050  ")
    # name pointers 0x4014-0x402F (areas ... outputs, macros, events, sirens)
    pointers = bytes.fromhex("0000a000e006000a400be00b200d6013501430160017a0174018e018")
    fake.memory = {k: v for k, v in fake.memory.items() if k[0] == 0 and k[1] < 0x010000}
    fake.memory[(0, 0x004014)] = b"".join(
        (int.from_bytes(pointers[i:i + 2], "little") + 0x8100).to_bytes(2, "little") for i in range(0, 28, 2)
    )
    fake.memory[(1, 0xFF8100)] = _names(["A1-PERIM CAMERE", "A2-VOL.APPART."] + [f"Area {n}" for n in range(3, 11)])
    fake.memory[(1, 0xFF81A0)] = _names(["SABOT.SIR.ESTERN", "PORTA INGRESSO", "", "FIN.LETTO.LORE"] + [""] * 46)
    fake.memory[(1, 0xFF9550)] = _names(["TOTALE", "DISINSERITO"] + [f"SCENARIO   {n:03d}" for n in range(3, 31)])
    fake.memory[(1, 0xFF9800)] = _names(["SIRENA", "USCITA     001", "OUT 2 TERMOSTATO"])
    for name in ("TERMINAL_TABLE", "TERMINAL_RECORDS", "ZONE_RECORDS", "SCENARIO_RECORDS"):
        fake.memory[(0, 0xFF0000 + getattr(data511, name + "_OFFSET"))] = getattr(data511, name)
    # timers (SmartLeague's 5.1x map): names at 0xFF0000 + pointer 0x4026,
    # live state at 0x0D9E, enabled at 0xFF0000 + 0xD22C, 10 timers
    fake.memory[(1, 0xFF9730)] = _names(["NOTTE", "IRRIGAZIONE"] + [f"TIMER      {n:03d}" for n in range(3, 11)])
    fake.memory[(0, 0x000D9E)] = bytes([0b00000010, 0])
    fake.memory[(0, 0xFFD22C)] = bytes([0b00000011, 0])
    # keypad 1 with a thermostat: present mask at config + 0x0A, name at
    # 0xFF0000 + pointer 0x401C, program at config + 0x7740 (bank 0 on 5.x),
    # missing and tampered keypads at 0x0D0A / 0x0D26 (5.1x map)
    fake.memory[(0, 0xFF000A)] = bytes([0b00000001, 0])
    fake.memory[(1, 0xFF8C40)] = _names(["TAST. INGRESSO"])
    fake.memory[(0, 0x020459)] = b"\x01"
    fake.memory[(0, 0x02075A)] = (215).to_bytes(2, "little")
    fake.memory[(0, 0xFF7740)] = bytes([1, 0, 0x64]) + bytes(192)
    fake.memory[(0, 0x000D0A)] = bytes([0b00000001, 0])
    # event log: 2 records written, ring not full yet (head at 0xEE58)
    fake.memory[(0, 0xFFEE58)] = bytes([2, 0, 0, 0])
    fake.memory[(0, 0xFFEE5C)] = (
        bytes.fromhex("10000000" "0100" "05" "02" "8a") + bytes.fromhex("20000000" "0100" "06" "00" "80"))
    server = await asyncio.start_server(fake.handle, "127.0.0.1", 0)
    try:
        client = Client("127.0.0.1", server.sockets[0].getsockname()[1],
                        username="installer", password="panel-secret")
        config = await client.read_configuration()
        assert client.supports_timers
        timers = await client.read_timers()
        thermostats = await client.read_thermostats()
        peripherals = await client.read_peripherals(details=False)
        assert client.supports_timers and client.supports_thermostats and client.supports_peripherals
        assert not client.supports_panel_status
        assert await client.read_panel_status() is None
        events = await client.read_events(10)
        await client.close()
    finally:
        server.close()
        await server.wait_closed()

    assert config.area_names[1] == "A1-PERIM CAMERE"
    # the zones with a terminal (zone 13 has a name left over, no terminal)
    assert sorted(config.zones) == list(range(1, 13))
    assert config.zones[1].name == "SABOT.SIR.ESTERN" and config.zones[2].name == "PORTA INGRESSO"
    assert [config.zones[z].physical_index for z in range(1, 13)] == [0] + list(range(10, 21))
    assert {z: sorted(config.zones[z].areas) for z in (1, 4, 11, 12)} == {1: [4], 4: [1], 11: [3], 12: [2]}
    assert sorted(config.scenarios) == [1, 2, 3, 4, 5, 6]
    assert config.scenarios[2].name == "DISINSERITO"
    assert config.scenarios[6].modes == {1: 4, 2: 4, 3: 1, 4: 4}
    assert config.outputs[51].name == "SIRENA" and config.outputs[53].name == "OUT 2 TERMOSTATO"
    assert [e.code for e in events] == [0x80, 0x8A] and events[0].zone == 7
    assert sorted(timers) == list(range(1, 11))
    assert timers[1].name == "NOTTE" and timers[1].enabled and not timers[1].active
    assert timers[2].name == "IRRIGAZIONE" and timers[2].enabled and timers[2].active
    assert not timers[3].enabled and not timers[3].active
    assert list(thermostats) == [1] and thermostats[1].name == "TAST. INGRESSO"
    assert thermostats[1].manual_setpoint == 20.0
    keypads = [p for p in peripherals if p.kind == "keypad"]
    assert [(p.index, p.name, p.missing) for p in keypads] == [(1, "TAST. INGRESSO", True)]


async def test_configuration_of_a_real_1050(panel):
    client = Client("127.0.0.1", panel.port)
    config = await client.read_configuration()
    await client.close()

    assert config.info.firmware == "6.08"
    assert config.info.model == "1050"
    assert config.info.serial == "1234567890123456"
    assert config.area_names[1] == "Casa"
    assert config.scenario_names[2] == "Notte"
    # 22 terminals programmed, 5 and 7 are outputs
    assert {5, 7} <= set(config.outputs)
    assert sorted(config.zones) == [z for z in range(1, 23) if z not in (5, 7)]
    assert config.zones[1].name == "Zona prova 01"
    assert config.zones[1].physical_index == 1
    assert config.zones[8].physical_index == 11
    assert config.zones[1].areas == frozenset({1})
    assert config.zones[16].areas == frozenset({3})
    assert config.zones[22].areas == frozenset({4})
    # three programmed scenarios: all away; mixed; all disarmed
    assert sorted(config.scenarios) == [1, 2, 3]
    assert config.scenarios[1].modes == {1: 1, 2: 1, 3: 1, 4: 1}
    assert config.scenarios[2].modes == {1: 2, 2: 1, 3: 3, 4: 3}
    assert config.scenarios[3].modes == {1: 4, 2: 4, 3: 4, 4: 4}
    # terminal outputs 5 and 7, then relay, OC1, OC2 named from the panel
    assert sorted(config.outputs) == [5, 7, 51, 52, 53]
    assert config.outputs[51].name == "Sirena int" and config.outputs[51].physical_index == 0
    assert config.outputs[5].physical_index == 7 and not config.outputs[5].fixed


async def test_status_of_a_real_1050(panel):
    client = Client("127.0.0.1", panel.port)
    status = await client.read_status()
    await client.close()

    assert {a.state for a in status.areas.values()} == {AreaState.DISARMED}
    assert len(status.areas) == 10
    assert all(z.state is ZoneState.STANDBY for z in status.zones.values())
    assert all(z.enabled and not z.alarm_memory for z in status.zones.values())
    assert 5 not in status.zones  # an output, not a zone
    assert not any(a.alarm for a in status.areas.values())
    assert status.active_scenarios == frozenset({3})


async def test_only_read_requests_are_sent(panel):
    client = Client("127.0.0.1", panel.port)
    await client.read_configuration()
    await client.read_status()
    await client.close()

    assert panel.requests
    assert all(r[0] == 0x00 and r[1] in (0, 1) for r in panel.requests)


class FakeGPanel(FakePanel):
    """A SmartLAN/G panel: same data, every message wrapped in AES-128-CBC.

    No password handshake, and answers carry no trailing checksum byte.
    """

    def __init__(self, username: str = "installer", password: str = "panel-secret", **kw) -> None:
        super().__init__(**kw)
        self.key = crypto.session_key(username, password)

    async def handle(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        try:
            while True:
                block = await reader.readexactly(16)  # read requests are one block
                request = crypto.decrypt(block, self.key)
                self.requests.append(request)
                assert checksum(request[:7]) == request[7]
                bank, address, length = request[1], int.from_bytes(request[2:5], "big"), request[6]
                payload = self.lookup(bank, address, length)  # no checksum byte on /G
                writer.write(crypto.encrypt(payload, self.key))
                await writer.drain()
        except asyncio.IncompleteReadError:
            pass
        finally:
            writer.close()


async def test_smartlan_g_reads_over_aes():
    fake = FakeGPanel()
    _at_0xff0000(fake)
    server = await asyncio.start_server(fake.handle, "127.0.0.1", 0)
    port = server.sockets[0].getsockname()[1]
    try:
        client = Client("127.0.0.1", port, username="installer", password="panel-secret")
        config = await client.read_configuration()
        status = await client.read_status()
        await client.close()
        assert config.info.model == "1050"
        assert config.area_names[1] == "Casa"
        assert {a.state for a in status.areas.values()} == {AreaState.DISARMED}
        # the panel really received encrypted traffic: the plaintext never on the wire
        assert fake.requests and all(r[0] == 0x00 for r in fake.requests)
    finally:
        server.close()
        await server.wait_closed()


async def test_smartlan_si_encrypted_key_is_the_password_alone():
    """SmartLAN/SI with "Criptazione dati": no username, key = MD5(password)."""
    fake = FakeGPanel(username="", password="pass")
    server = await asyncio.start_server(fake.handle, "127.0.0.1", 0)
    port = server.sockets[0].getsockname()[1]
    try:
        client = Client("127.0.0.1", port, password="pass", encrypted=True)
        info = await client.read_panel_info()
        await client.close()
        assert info.model == "1050"
        assert fake.requests
    finally:
        server.close()
        await server.wait_closed()


async def test_password_is_sent_first():
    fake = FakePanel(password="segreto")
    server = await asyncio.start_server(fake.handle, "127.0.0.1", 0)
    port = server.sockets[0].getsockname()[1]
    try:
        client = Client("127.0.0.1", port, password="segreto")
        info = await client.read_panel_info()
        await client.close()
        assert info.model == "1050"

        wrong = Client("127.0.0.1", port, password="sbagliata", timeout=1)
        with pytest.raises(SmartLivingConnectionError):
            await wrong.read_panel_info()
        await wrong.close()
    finally:
        server.close()
        await server.wait_closed()


async def test_unknown_model_is_refused():
    fake = FakePanel(firmware=b"6.08 09999  ")
    server = await asyncio.start_server(fake.handle, "127.0.0.1", 0)
    port = server.sockets[0].getsockname()[1]
    try:
        client = Client("127.0.0.1", port)
        with pytest.raises(UnsupportedModelError):
            await client.read_configuration()
        await client.close()
    finally:
        server.close()
        await server.wait_closed()


async def test_unverified_model_falls_back_to_areas_only():
    # A model not verified yet whose scenario table address makes the panel
    # hang up (as the 6.09 addresses did on a 10100 with firmware 6.07).
    # The areas must still come through.
    fake = FakePanel(firmware=b"6.07 10100  ")
    fake.closes.add((0, 0x010000 + 0xC81F))
    server = await asyncio.start_server(fake.handle, "127.0.0.1", 0)
    port = server.sockets[0].getsockname()[1]
    try:
        client = Client("127.0.0.1", port)
        config = await client.read_configuration()
        assert config.partial
        assert config.zones == {} and config.outputs == {} and config.scenarios == {}
        status = await client.read_status()
        assert status.areas
        assert await client.read_memory(0, 0x004000, 12) == b"6.07 10100  "
        await client.close()
    finally:
        server.close()
        await server.wait_closed()


def test_read_request_matches_known_frames():
    # Frames used by existing SmartLiving integrations on a 1050.
    assert read_request(0, 0x004000, 12).hex() == "0000004000000c4c"
    assert read_request(1, 0x0100A0, 250).hex() == "00010100a000fa9c"
    assert read_request(0, 0x0178FD, 130).hex() == "00000178fd0082f8"
    assert read_request(0, 0x002001, 26).hex() == "0000002001001a3b"


@pytest.mark.parametrize("bank, length", [(0x10, 1), (0, 0), (0, 251)])
def test_read_request_refuses_anything_else(bank, length):
    with pytest.raises(ValueError):
        read_request(bank, 0, length)


def test_command_frames_match_known_frames():
    pin = bytes.fromhex("01020304ffff")
    # area 1 away, PIN 1234 (documented example)
    assert write_request(0x002006, pin + bytes.fromhex("0100000000000000")).hex() == (
        "0100002006000e35" "01020304ffff" "0100000000000000"
    )
    assert write_request(0x002008, pin + bytes(2)).hex().startswith("0100002008000831")
    assert write_request(0x002009, pin + bytes(3)).hex().startswith("0100002009000933")
    assert write_request(0x00200A, pin + bytes(1)).hex().startswith("010000200a000732")


@pytest.mark.parametrize("address, length", [(0x002000, 14), (0x002006, 13), (0x000000, 255), (0x002007, 7)])
def test_write_request_refuses_unknown_commands(address, length):
    with pytest.raises(ValueError):
        write_request(address, bytes(length))


async def test_commands(panel):
    client = Client("127.0.0.1", panel.port)
    await client.read_configuration()
    await client.set_areas("123456", {1: ArmMode.AWAY, 4: ArmMode.DISARM})
    await client.set_zone_excluded("123456", 8, True)
    await client.activate_scenario("123456", 2)
    await client.reset_alarm_memory("123456", {1, 3})
    with pytest.raises(InvalidPinError):
        await client.set_areas("9999", {1: ArmMode.DISARM})
    await client.close()

    pin = bytes.fromhex("010203040506")
    assert panel.commands[:4] == [
        (0x002006, pin + bytes.fromhex("0140000000000000")),
        (0x002009, pin + bytes.fromhex("0b0001")),  # zone 8 is at physical index 11
        (0x00200A, pin + bytes([1])),
        (0x002008, pin + bytes.fromhex("0500")),
    ]


async def test_configuration_and_status_only_read(panel):
    client = Client("127.0.0.1", panel.port)
    await client.read_configuration()
    await client.read_status()
    await client.close()
    assert not panel.commands


def test_area_alarm_and_memory_bitmaps():
    from inim.smartliving.parsing import parse_area_status
    # 10 areas: 6 bytes of nibbles, then bitmaps of 2 bytes
    raw = bytes.fromhex("14 44 44 44 44 44" "01 00" "00 00" "03 00" "00 00" "00 00")
    areas = parse_area_status(raw, 10)
    assert areas[1].state is AreaState.DISARMED and areas[2].state.name == "AWAY"
    assert areas[1].alarm and not areas[2].alarm
    assert areas[1].alarm_memory and areas[2].alarm_memory and not areas[3].alarm_memory


async def test_output_states_and_events(panel):
    # output block of a 1050 starts at byte 20: terminal 5 = bit 4, OC1 = bit 51
    memory = bytearray(28)
    memory[20] = 1 << 4
    memory[20 + 51 // 8] |= 1 << (51 % 8)
    panel.memory[(0, 0x002003)] = bytes(memory)
    client = Client("127.0.0.1", panel.port)
    status = await client.read_status()
    events = await client.read_events(10)
    assert await client.read_events(1, skip=1) == events[1:2]
    assert await client.read_events(10, skip=1) == events[1:]
    assert await client.read_events(10, skip=len(events)) == []
    await client.set_output("123456", 7, True)
    await client.close()

    assert status.outputs == {5: True, 7: False, 51: False, 52: True, 53: False}
    assert [e.code for e in events] == [0x9E, 0x80, 0x8A]
    assert events[0].scenario == 2
    assert events[1].zone == 7 and events[1].areas == frozenset({1})
    assert events[2].user == 5 and events[2].timestamp.year == 2000
    assert panel.commands[-1] == (0x002007, bytes.fromhex("010203040506") + bytes([9, 1]))


def test_zone_tamper_value():
    from inim.smartliving.parsing import parse_zone_status
    zones = parse_zone_status(bytes([0b11_10_01_11]), b"\xff", b"\x00", [1, 2, 3, 4])
    assert [zones[z].state for z in (1, 2, 3, 4)] == [
        ZoneState.TAMPER, ZoneState.STANDBY, ZoneState.OPEN, ZoneState.TAMPER,
    ]


def test_event_plausibility():
    from datetime import datetime
    from inim.smartliving.models import Event
    from inim.smartliving.parsing import plausible_events
    now = datetime(2026, 11, 26)
    good = Event(1, datetime(2026, 11, 1), 0x8A, frozenset({1}), None, None, 3, b"")
    future = Event(2, datetime(2030, 1, 1), 0x8A, frozenset(), None, None, None, b"")
    unknown = Event(3, datetime(2026, 1, 1), 0x76, frozenset(), None, None, None, b"")
    assert plausible_events([good], now)
    assert not plausible_events([good, future], now)
    assert not plausible_events([unknown], now)
    assert not plausible_events([], now)


def test_event_ring_wraps():
    from inim.smartliving.parsing import event_address
    base, length = 0x9204, 9
    # full log, newest event in the 3rd record: the 4th older one is the last record
    assert event_address(3, 0, base, length, 1000) == base + 2 * length
    assert event_address(3, 2, base, length, 1000) == base
    assert event_address(3, 3, base, length, 1000) == base + 999 * length
    assert event_address(3, 1000, base, length, 1000) is None
    # capacity not known: stop at the start of the ring instead of reading before it
    assert event_address(3, 3, base, length) is None



def _at_0xff0000(fake: FakePanel) -> None:
    """The 1050 memory as a SmartLAN/G maps it: from 0xFF0000."""
    fake.memory = {
        (bank, address + 0xFE0000 if 0x010000 <= address < 0x020000 else address): block
        for (bank, address), block in fake.memory.items()
    }


async def test_1050_firmware_609_through_smartlan_g():
    """1050 6.09 through a SmartLAN/G: names and configuration at 0xFF0000;
    0x010000 holds other data (font)."""
    fake = FakeGPanel(firmware=b"6.09 01050  ")
    _at_0xff0000(fake)
    fake.memory[(1, 0x010000)] = bytes.fromhex("007f0000424100007f41000040220000") * 10
    server = await asyncio.start_server(fake.handle, "127.0.0.1", 0)
    try:
        client = Client("127.0.0.1", server.sockets[0].getsockname()[1],
                        username="installer", password="panel-secret")
        config = await client.read_configuration()
        await client.close()
    finally:
        server.close()
        await server.wait_closed()
    assert client.model.config_base == 0xFF0000
    assert config.area_names[1] == "Casa"
    assert config.scenarios and config.zones
    assert config.outputs[MODEL.zones + 2].name == "Uscita 1"


async def test_515_firmware_6_end_to_end():
    """515 6.0 through a SmartLAN/G, as SmartLeague maps it: 5 areas, names in
    bank 0 where the pointers say, tables from the 0xFF0000 base."""
    fake = FakeGPanel(firmware=b"6.07 00515  ")
    base = 0xFF0000
    pointers = [0x8100, 0x8150, 0x8290, 0x8470, 0x8510, 0x8560, 0x8600, 0x8920, 0x8A10, 0x8BF0, 0x8C90]
    fake.memory = {
        (0, 0x004000): b"6.07 00515  ", (0, 0x00FEA0): b"1234567890123456",
        (0, 0x004014): b"".join(p.to_bytes(2, "little") for p in pointers),
        (0, base + 0x8100): _names(["Casa", "Garage", "", "", ""]),
        (0, base + 0x8150): _names(["Porta", "Sirena"] + [""] * 18),
        (0, base + 0x8A10): _names(["Totale"] + [""] * 29),
        (0, base + 0x8C90): _names(["Rele", "Uno", "Due"]),
        # logical 1 on the panel, logical 2 (an output) on the first keypad
        (0, base + 0x4595): bytes([0]) + b"\xff" * 59 + bytes([1]) + b"\xff" * 9,
        (0, base + 0x306F): bytes(12 + 11) + bytes([1]) + bytes(12 * 19 - 12),
        (0, base + 0x2F07): bytes([0b10, 0]) + bytes(9 * 40 - 2),
        (0, base + 0x42BF): bytes([0x21, 0, 0, 7, 2]) + bytes(5 * 29),
        (0, 0x002000): bytes([0x14, 0, 0]) + bytes(10),
    }
    server = await asyncio.start_server(fake.handle, "127.0.0.1", 0)
    try:
        client = Client("127.0.0.1", server.sockets[0].getsockname()[1],
                        username="installer", password="panel-secret")
        config = await client.read_configuration()
        status = await client.read_status()
        await client.close()
    finally:
        server.close()
        await server.wait_closed()
    assert client.model.config_base == base and len(status.areas) == 5
    assert config.area_names[2] == "Garage"
    assert config.zones[1].name == "Porta" and config.zones[1].areas == {2}
    assert config.scenarios[1].modes == {1: 1, 2: 2} and config.scenarios[1].output == 2
    assert client.supports_timers and client.supports_codes and client.supports_thermostats


async def test_old_firmware_through_smartlan_si():
    """1050 3.0 through a SmartLAN/SI: tables of its family from 0x010000,
    names in bank 0, exclusion with the same command."""
    fake = FakePanel(firmware=b"3.05 01050  ")
    base = 0x010000
    keep = {k: v for k, v in fake.memory.items() if k[1] < 0x010000}
    pointers = [0x8100, 0x81A0, 0x87E0, 0x8B00, 0x8C40, 0x8CE0, 0x8E20, 0x9460, 0x9550, 0x9730, 0x9800]
    fake.memory = keep | {
        (0, 0x004014): b"".join(p.to_bytes(2, "little") for p in pointers),
        (0, base + 0x8100): _names(["Casa"] + [""] * 9),
        (0, base + 0x81A0): _names(["Porta", "Vol"] + [""] * 48),
        (0, base + 0x5602): bytes([0, 1]) + b"\xff" * 128,
        (0, base + 0x32BE): bytes([1, 0]) + bytes(448),
        (0, base + 0xD000): bytes([1, 0, 1, 0]),       # ring full: the newest is record 0
        (0, base + 0xD004): bytes.fromhex("10000000" "0100" "05" "02" "8a"),
        (0, base + 0xD004 + 499 * 9): bytes.fromhex("08000000" "0100" "06" "00" "80"),
    }
    server = await asyncio.start_server(fake.handle, "127.0.0.1", 0)
    client = Client("127.0.0.1", server.sockets[0].getsockname()[1])
    try:
        config = await client.read_configuration()
        events = await client.read_events(2)
        await client.set_zone_excluded("123456", 2, True)
    finally:
        await client.close()
        server.close()
        await server.wait_closed()
    assert client.model.family == "3.0" and client.model.config_base == base
    assert config.area_names[1] == "Casa" and config.zones[1].areas == {1}
    assert config.zones[2].name == "Vol"
    assert [e.code for e in events] == [0x8A, 0x80]
    assert fake.commands[-1][0] == 0x002009


def test_double_zones_on_every_model():
    """SmartLeague has them on the 505, 515, 1050 and 10100 alike."""
    from inim.smartliving.const import MODELS
    from inim.smartliving.maps import MAPS

    assert all(model.double_zones for model in MODELS.values())
    for (name, family), table in MAPS.items():
        zones = next(m.zones for m in MODELS.values() if m.name == name)
        end = table["zone_records"] + 2 * zones * table["zone_record_size"]
        assert table["terminal_records"] == end or table["terminal_records"] < table["zone_records"], (name, family)
