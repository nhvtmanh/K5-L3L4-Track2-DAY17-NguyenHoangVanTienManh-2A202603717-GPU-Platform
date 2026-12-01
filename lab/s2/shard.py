"""Section 2 · stage 5b · parcel sharding across worker processes."""

from __future__ import annotations

import hashlib


def shard_key(parcel_id: str) -> str:
    return parcel_id


def shard_of(key: str, n: int) -> int:
    digest = hashlib.sha256(key.encode("utf-8")).digest()
    return int.from_bytes(digest, byteorder="big") % n