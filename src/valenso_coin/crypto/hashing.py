"""Cryptographic hashing primitives for ValensoCoin."""

import hashlib


def sha256(data: bytes) -> str:
    """Single SHA-256 hash. Returns hex string."""
    return hashlib.sha256(data).hexdigest()


def double_sha256(data: bytes) -> str:
    """Double SHA-256 hash (SHA-256 of SHA-256 bytes). Returns hex string."""
    first = hashlib.sha256(data).digest()
    return hashlib.sha256(first).hexdigest()


def hash160(data: bytes) -> str:
    """RIPEMD-160(SHA-256(data)). Returns hex string."""
    sha = hashlib.sha256(data).digest()
    ripemd = hashlib.new("ripemd160", sha).digest()
    return ripemd.hex()
