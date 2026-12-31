"""Delta computation and reconstruction.

A delta is a list of ops: ("copy", old_offset, length) for bytes the
receiver already has, ("literal", bytes) for new bytes. apply_delta
rebuilds the new file from the old file + delta, and the tests check
the round-trip byte for byte.
"""
from __future__ import annotations

from .chunking import DEFAULT_CHUNK, BlockSig, roll, rolling_checksum, strong_hash

Op = tuple  # ("copy", offset, length) | ("literal", bytes)


def compute_delta(old: bytes, new: bytes, chunk_size: int = DEFAULT_CHUNK) -> list[Op]:
    if chunk_size <= 0:
        raise ValueError("chunk_size must be positive")
    if not new:
        return []
    # index old blocks by weak checksum, confirm with strong hash
    from .chunking import signature
    by_weak: dict[int, list[BlockSig]] = {}
    for sig in signature(old, chunk_size):
        if sig.length == chunk_size:  # only full blocks can match a window
            by_weak.setdefault(sig.weak, []).append(sig)

    ops: list[Op] = []
    literal = bytearray()

    def flush_literal() -> None:
        if literal:
            ops.append(("literal", bytes(literal)))
            literal.clear()

    pos = 0
    window_weak = None
    while pos < len(new):
        matched = None
        if pos + chunk_size <= len(new):
            window = new[pos:pos + chunk_size]
            if window_weak is None:
                window_weak = rolling_checksum(window)
            for sig in by_weak.get(window_weak, []):
                if strong_hash(window) == sig.strong:
                    matched = sig
                    break
        if matched is not None:
            flush_literal()
            ops.append(("copy", matched.offset, matched.length))
            pos += chunk_size
            window_weak = None
        else:
            literal.append(new[pos])
            if window_weak is not None and pos + chunk_size < len(new):
                window_weak = roll(window_weak, new[pos], new[pos + chunk_size], chunk_size)
            else:
                window_weak = None
            pos += 1
    flush_literal()
    return _merge_copies(ops)


def _merge_copies(ops: list[Op]) -> list[Op]:
    merged: list[Op] = []
    for op in ops:
        if (merged and op[0] == "copy" and merged[-1][0] == "copy"
                and merged[-1][1] + merged[-1][2] == op[1]):
            prev = merged[-1]
            merged[-1] = ("copy", prev[1], prev[2] + op[2])
        else:
            merged.append(op)
    return merged


def apply_delta(old: bytes, ops: list[Op]) -> bytes:
    out = bytearray()
    for op in ops:
        if op[0] == "copy":
            _, offset, length = op
            if offset < 0 or offset + length > len(old):
                raise ValueError(f"copy op out of range: offset={offset} length={length}")
            out.extend(old[offset:offset + length])
        elif op[0] == "literal":
            out.extend(op[1])
        else:
            raise ValueError(f"unknown delta op {op[0]!r}")
    return bytes(out)


def delta_stats(ops: list[Op], new_size: int) -> dict:
    literal_bytes = sum(len(op[1]) for op in ops if op[0] == "literal")
    copied = sum(op[2] for op in ops if op[0] == "copy")
    return {"new_size": new_size, "literal_bytes": literal_bytes,
            "copied_bytes": copied, "ops": len(ops)}
