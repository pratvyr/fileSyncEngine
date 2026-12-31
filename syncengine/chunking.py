"""Chunking + checksums, the rsync idea in miniature.

rsync splits the old file into blocks, sends a weak rolling checksum and
a strong hash per block, then slides a window over the new file looking
for blocks it already has. Same thing here, smaller and slower.
"""
from __future__ import annotations

import hashlib
from dataclasses import dataclass

DEFAULT_CHUNK = 1024
_MOD = 65521  # Adler-32 prime


def rolling_checksum(data: bytes) -> int:
    """Adler-style weak checksum. Weak on purpose: cheap to roll."""
    a, b = 1, 0
    for byte in data:
        a = (a + byte) % _MOD
        b = (b + a) % _MOD
    return (b << 16) | a


def roll(checksum: int, out_byte: int, in_byte: int, window: int) -> int:
    """Update the checksum when the window slides by one byte.

    Derived from the Adler sums: a' = a - out + in,
    b' = b - window*out + (a' - 1). Verified against rolling_checksum
    in the tests - that identity is the whole trick.
    """
    a, b = checksum & 0xFFFF, checksum >> 16
    a = (a - out_byte + in_byte) % _MOD
    b = (b - window * out_byte + a - 1) % _MOD
    return (b << 16) | a


def strong_hash(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


@dataclass
class BlockSig:
    index: int
    offset: int
    length: int
    weak: int
    strong: str


def signature(data: bytes, chunk_size: int = DEFAULT_CHUNK) -> list[BlockSig]:
    if chunk_size <= 0:
        raise ValueError("chunk_size must be positive")
    sigs = []
    for i, start in enumerate(range(0, len(data), chunk_size)):
        block = data[start:start + chunk_size]
        sigs.append(BlockSig(i, start, len(block), rolling_checksum(block), strong_hash(block)))
    return sigs
