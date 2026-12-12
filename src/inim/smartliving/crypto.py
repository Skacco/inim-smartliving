"""SmartLAN/G transport encryption.

The SmartLAN/G module speaks the same protocol as the SmartLAN/SI, but every
message on the wire is wrapped in AES-128-CBC. Reconstructed from the official
SmartLeague software and verified against a real /G panel.

    key = MD5(username + password)      the two strings concatenated
    iv  = key XOR (0, 1, 2, ..., 15)    derived from the key
    AES-128-CBC with PKCS#7 padding, each message encrypted on its own
    (the IV is reset at the start of every message)

Requests keep their trailing checksum byte; answers from the panel do not
carry one (the AES padding takes its place).
"""
from __future__ import annotations

import hashlib

from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes

_BLOCK = 16


def session_key(username: str, password: str) -> bytes:
    """The AES-128 key of a /G session: MD5 of username followed by password."""
    return hashlib.md5(f"{username}{password}".encode()).digest()


def _iv(key: bytes) -> bytes:
    return bytes(b ^ i for i, b in enumerate(key))


def encrypt(message: bytes, key: bytes) -> bytes:
    """Pad `message` to a block and AES-CBC encrypt it (one message)."""
    pad = _BLOCK - (len(message) % _BLOCK) or _BLOCK
    padded = message + bytes([pad]) * pad
    enc = Cipher(algorithms.AES(key), modes.CBC(_iv(key))).encryptor()
    return enc.update(padded) + enc.finalize()


def decrypt(blob: bytes, key: bytes) -> bytes:
    """AES-CBC decrypt one message and strip its PKCS#7 padding."""
    dec = Cipher(algorithms.AES(key), modes.CBC(_iv(key))).decryptor()
    padded = dec.update(blob) + dec.finalize()
    if padded:
        pad = padded[-1]
        if 1 <= pad <= _BLOCK and padded[-pad:] == bytes([pad]) * pad:
            padded = padded[:-pad]
    return padded


def wire_length(plain_length: int) -> int:
    """Bytes on the wire for a message whose plaintext is `plain_length` long."""
    return (plain_length // _BLOCK + 1) * _BLOCK
