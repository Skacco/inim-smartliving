"""TCP connection to the SmartLAN board, read requests and commands.

A read request is 8 bytes:

    00 | bank | address (3 bytes, big endian) | 00 | length | checksum

checksum = sum of the first 7 bytes, modulo 256. The panel answers with
`length` bytes followed by their own checksum.

A command is an 8-byte write header (first byte 01) followed right away by
its payload; the panel acknowledges with the checksum of the payload, then
the result is read at 0x2004. Only the addresses in COMMANDS, each with its
fixed payload length, can be written.
"""
from __future__ import annotations

import asyncio
import logging
from typing import Final

from . import crypto
from .const import (
    DEFAULT_PORT,
    DEFAULT_TIMEOUT,
    COMMAND_RESULT_ADDRESS,
    COMMAND_RESULT_LENGTH,
    COMMANDS,
    MAX_READ,
    MAX_READ_G,
    PASSWORD_DELAY,
    READ,
    WRITE,
)

_LOGGER = logging.getLogger(__name__)


class SmartLivingError(Exception):
    """Base error of this library."""


class SmartLivingConnectionError(SmartLivingError):
    """The panel could not be reached or closed the connection.

    With the TCP password enabled on the SmartLAN board and a wrong or missing
    password, the panel closes the connection at the first request.
    """


class SmartLivingChecksumError(SmartLivingError):
    """An answer did not match its checksum."""


class SmartLivingCommandError(SmartLivingError):
    """The panel did not acknowledge a command or refused it."""


def checksum(data: bytes) -> int:
    return sum(data) & 0xFF


def read_request(bank: int, address: int, length: int) -> bytes:
    """Build a read request. Raises ValueError outside the safe range."""
    # banks 0-1: configuration and names; for device pages the bank is the
    # device's index (keypads, expansions, as SmartLeague reads them)
    if not 0x00 <= bank <= 0x0F:
        raise ValueError(f"unknown bank {bank:#04x}")
    if not 0 <= address <= 0xFFFFFF:
        raise ValueError(f"address {address:#x} out of range")
    if not 1 <= length <= MAX_READ:
        raise ValueError(f"length {length} out of range 1-{MAX_READ}")
    frame = bytes([READ, bank]) + address.to_bytes(3, "big") + bytes([0x00, length])
    return frame + bytes([checksum(frame)])


READ_DEVICE: Final[int] = 0x10   # SmartLAN/SI: a read from a device on the bus


def device_read_request(bank: int, address: int, length: int) -> bytes:
    """Read request for a bus device (keypad, reader, expansion, Nexus, ...)
    through a SmartLAN/SI: operation 0x10 and the memory type (top byte of
    `address`, as a SmartLAN/G takes it) minus one. As transfer.dll does for
    every type but 0, 0xFE and 0xFF, and as captured on a real 1050 6.08; a plain
    read there answers whatever is in the panel's buffer."""
    kind = address >> 16
    if not 1 <= kind <= 0xFD:
        raise ValueError(f"{address:#x} is not in a device's memory")
    plain = read_request(bank, address, length)
    frame = bytes([READ_DEVICE, plain[1], kind - 1]) + plain[3:7]
    return frame + bytes([checksum(frame)])


def write_request(address: int, payload: bytes) -> bytes:
    """Build a command: write header + payload. Only known commands."""
    expected = COMMANDS.get(address)
    if expected is None:
        raise ValueError(f"{address:#x} is not a known command address")
    if len(payload) != expected:
        raise ValueError(f"command {address:#x} takes {expected} bytes, got {len(payload)}")
    header = bytes([WRITE, 0x00]) + address.to_bytes(3, "big") + bytes([0x00, len(payload)])
    return header + bytes([checksum(header)]) + payload


# Configuration memory is written at its read address with the top byte 0xFD
# instead of 0xFF (10100 6.07, Inim Home app changing a thermostat setpoint:
# read 01:FF8649, write 01:FD864B). Only the addresses listed here can be
# written, one byte each: a wrong write changes the panel's programming.
MEMORY_WRITE_OFFSET: Final[int] = 0x020000
WRITE_TYPED: Final[int] = 0x11   # SmartLAN/SI: a write to memory type + 1


def eeprom_write_request(bank: int, address: int, payload: bytes) -> bytes:
    """Write header + payload for the programming memory at its read address
    (top byte 0xFF): SmartLeague writes timers and the code enable mask with
    memory type 255 at the address it reads them from (ScriviTimer_600,
    ScriviUserCodeEnabled; smartliving.dll puts the type in the third byte).
    Through a SmartLAN/SI the read address is 0x01xxxx and so is the write
    (transfer.dll, write_w: type 255 becomes 1 in both directions; its reads
    are the ones captured on a real 1050 6.08). One byte at a time."""
    if address >> 16 not in (0xFF, 0x01):
        raise ValueError(f"{address:#x} is not in the configuration memory")
    if len(payload) != 1:
        raise ValueError("one byte at a time")
    header = bytes([WRITE, bank]) + address.to_bytes(3, "big") + bytes([0x00, len(payload)])
    return header + bytes([checksum(header)]) + payload


def memory_write_request(bank: int, address: int, payload: bytes) -> bytes:
    """Write header + payload for configuration memory (`address` as read).

    Through a SmartLAN/SI (read at 0x01xxxx) transfer.dll sends SmartLeague's
    type 0xFD as operation 0x11 with type 0xFC."""
    if address >> 16 not in (0xFF, 0x01):
        raise ValueError(f"{address:#x} is not in the configuration memory")
    if not 1 <= len(payload) <= 1:
        raise ValueError("one byte at a time")
    if address >> 16 == 0x01:
        header = bytes([WRITE_TYPED, bank, 0xFC]) + (address & 0xFFFF).to_bytes(2, "big") + bytes([0x00, len(payload)])
    else:
        header = bytes([WRITE, bank]) + (address - MEMORY_WRITE_OFFSET).to_bytes(3, "big") + bytes([0x00, len(payload)])
    return header + bytes([checksum(header)]) + payload


class Protocol:
    """One TCP connection to the SmartLAN board, serialised by a lock.

    The board accepts a single client at a time: while this connection is open
    the installer software and apps that connect locally cannot.
    """

    def __init__(
        self,
        host: str,
        port: int = DEFAULT_PORT,
        password: str | None = None,
        timeout: float = DEFAULT_TIMEOUT,
        logger: logging.Logger | None = None,
        username: str | None = None,
        encrypted: bool = False,
    ) -> None:
        # whoever uses the library can pass its own logger (e.g. the Home
        # Assistant integration's), so its debug logging shows this one too
        self._log = logger or _LOGGER
        self._host = host
        self._port = port
        self._password = password or None
        self._timeout = timeout
        # With a username (SmartLAN/G) or `encrypted` (SmartLAN/SI with
        # "Criptazione dati", no username: the key is MD5 of the password alone)
        # it is the same protocol, but every message wrapped in AES-128-CBC and
        # no plain password handshake.
        # SmartLAN/G: the panel memory is mapped from 0xFF0000
        self.smartlan_g = bool(username)
        self._key = (
            crypto.session_key(username or "", password or "") if (username or encrypted) else None
        )
        self._reader: asyncio.StreamReader | None = None
        self._writer: asyncio.StreamWriter | None = None
        self._lock = asyncio.Lock()

    @property
    def connected(self) -> bool:
        return self._writer is not None and not self._writer.is_closing()

    async def connect(self) -> None:
        await self.close()
        self._log.debug("connecting to %s:%s", self._host, self._port)
        try:
            self._reader, self._writer = await asyncio.wait_for(
                asyncio.open_connection(self._host, self._port), self._timeout
            )
        except (OSError, TimeoutError) as err:
            self._log.debug("cannot connect to %s:%s: %r", self._host, self._port, err)
            raise SmartLivingConnectionError(
                f"cannot connect to {self._host}:{self._port}: {err}"
            ) from err
        if self._key is not None:
            # SmartLAN/G: no plain handshake, messages are encrypted instead.
            self._log.debug("connected (encrypted)")
            return
        self._log.debug("connected%s", " (sending the TCP password)" if self._password else "")
        if self._password:
            # Sent as plain ASCII right after connecting.
            self._writer.write(self._password.encode("ascii"))
            await self._writer.drain()
            await asyncio.sleep(PASSWORD_DELAY)

    async def close(self) -> None:
        writer, self._reader, self._writer = self._writer, None, None
        if writer is not None:
            writer.close()
            try:
                await writer.wait_closed()
            except OSError:
                pass

    async def _exchange(self, request: bytes, answer_length: int) -> bytes:
        if not self.connected:
            await self.connect()
        assert self._reader is not None and self._writer is not None
        try:
            if self._key is not None:
                # SmartLAN/G: the request goes out encrypted, the answer comes
                # back encrypted and padded; the plaintext is logged either way.
                wire_request = crypto.encrypt(request, self._key)
                wire_length = crypto.wire_length(answer_length)
            else:
                wire_request = request
                wire_length = answer_length
            self._writer.write(wire_request)
            await self._writer.drain()
            self._log.debug("TX %s", request.hex(" "))
            answer = await asyncio.wait_for(
                self._reader.readexactly(wire_length), self._timeout
            )
            if self._key is not None:
                answer = crypto.decrypt(answer, self._key)[:answer_length]
            self._log.debug("RX %s", answer.hex(" "))
            return answer
        except (OSError, TimeoutError, asyncio.IncompleteReadError) as err:
            self._log.debug("no answer (%d bytes expected): %r", answer_length, err)
            await self.close()
            raise SmartLivingConnectionError(f"no answer from the panel: {err!r}") from err

    async def read_device(self, bank: int, address: int, length: int) -> bytes:
        """Read from a device on the bus: `address` has the device's memory type
        in its top byte, `bank` is the device's index. The two boards want
        different requests (see device_read_request)."""
        return await self.read(bank, address, length, device = not self.smartlan_g)

    async def read(self, bank: int, address: int, length: int, device: bool = False) -> bytes:
        """Read `length` bytes (any size) starting at `address` in `bank`."""
        build = device_read_request if device else read_request
        data = bytearray()
        async with self._lock:
            limit = MAX_READ if self._key is None else MAX_READ_G
            while len(data) < length:
                size = min(limit, length - len(data))
                part_address = address + len(data)
                if self._key is None:
                    # SmartLAN/SI: the answer carries a trailing checksum byte.
                    raw = await self._exchange(build(bank, part_address, size), size + 1)
                    payload, received = raw[:-1], raw[-1]
                    if checksum(payload) != received:
                        raise SmartLivingChecksumError(
                            f"bad checksum at {bank:02x}:{part_address:06x}"
                        )
                else:
                    # SmartLAN/G: AES already guards integrity, no checksum byte.
                    payload = await self._exchange(build(bank, part_address, size), size)
                data += payload
        return bytes(data)

    async def write_memory(self, bank: int, address: int, payload: bytes) -> None:
        """Write configuration memory at `address` (as it is read).

        The panel answers the checksum of the payload (the byte itself, for
        one byte). Never retried.
        """
        request = memory_write_request(bank, address, payload)
        async with self._lock:
            ack = await self._exchange(request, 1)
        if ack[0] != checksum(payload):
            raise SmartLivingCommandError(
                f"write {bank:02x}:{address:06x}: ack {ack[0]:#04x}, expected {checksum(payload):#04x}")

    async def write_eeprom(self, bank: int, address: int, payload: bytes) -> None:
        """Write the programming memory at its read address (see
        eeprom_write_request). Never retried."""
        request = eeprom_write_request(bank, address, payload)
        async with self._lock:
            ack = await self._exchange(request, 1)
        if ack[0] != checksum(payload):
            raise SmartLivingCommandError(
                f"write {bank:02x}:{address:06x}: ack {ack[0]:#04x}, expected {checksum(payload):#04x}")

    async def command(self, address: int, payload: bytes) -> int:
        """Send a command and return the result byte read at 0x2004.

        Never retried: if the acknowledgement does not come, the connection
        is closed so nothing else sent later can be taken as command data.
        """
        request = write_request(address, payload)
        async with self._lock:
            ack = await self._exchange(request, 1)
            if ack[0] != checksum(payload):
                # Seen on some panels (ack 0x00): the result below still tells.
                self._log.debug("command %#x: ack %#04x, expected %#04x", address, ack[0], checksum(payload))
            # /SI answers the result with a trailing checksum byte, /G does not.
            result_length = COMMAND_RESULT_LENGTH + (1 if self._key is None else 0)
            raw = await self._exchange(
                read_request(0x00, COMMAND_RESULT_ADDRESS, COMMAND_RESULT_LENGTH),
                result_length,
            )
        return raw[0]
