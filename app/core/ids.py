from __future__ import annotations
import os, time, secrets

_CROCKFORD32 = "0123456789ABCDEFGHJKMNPQRSTVWXYZ"

def _encode_crockford32(v: int, length: int) -> str:
    out = []
    for _ in range(length):
        out.append(_CROCKFORD32[v & 31])
        v >>= 5
    return "".join(reversed(out))

def ulid() -> str:
    """Generate a sortable ULID-like id (26 chars Crockford Base32).

    Note: This is a minimal implementation for scaffolding.
    """
    # 48-bit timestamp (ms)
    ts = int(time.time() * 1000) & ((1 << 48) - 1)
    # 80-bit randomness
    rand = int.from_bytes(secrets.token_bytes(10), "big")
    return _encode_crockford32(ts, 10) + _encode_crockford32(rand, 16)
