"""Base58Check encoding/decoding for ValensoCoin."""

ALPHABET = "123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz"
BASE = len(ALPHABET)


def base58_encode(data: bytes) -> str:
    """Encode bytes to Base58 string."""
    # Count leading zero bytes
    leading_zeros = 0
    for b in data:
        if b == 0:
            leading_zeros += 1
        else:
            break

    # Convert to integer
    n = int.from_bytes(data, "big")
    result = []
    while n > 0:
        n, remainder = divmod(n, BASE)
        result.append(ALPHABET[remainder])

    return "1" * leading_zeros + "".join(reversed(result))


def base58_decode(s: str) -> bytes:
    """Decode a Base58 string to bytes."""
    leading_ones = 0
    for c in s:
        if c == "1":
            leading_ones += 1
        else:
            break

    n = 0
    for c in s:
        n = n * BASE + ALPHABET.index(c)

    # Convert to bytes — compute expected length
    if n == 0:
        result = b""
    else:
        result = n.to_bytes((n.bit_length() + 7) // 8, "big")

    return b"\x00" * leading_ones + result


def base58check_encode(version: int, payload: bytes) -> str:
    """Encode with Base58Check: version byte + payload + 4-byte checksum."""
    data = bytes([version]) + payload
    checksum = _checksum(data)
    return base58_encode(data + checksum)


def base58check_decode(s: str) -> tuple[int, bytes]:
    """Decode Base58Check. Returns (version, payload). Raises ValueError on bad checksum."""
    data = base58_decode(s)
    if len(data) < 5:
        raise ValueError("Base58Check data too short")

    payload_with_version = data[:-4]
    checksum = data[-4:]

    expected = _checksum(payload_with_version)
    if checksum != expected:
        raise ValueError("Base58Check checksum mismatch")

    version = payload_with_version[0]
    payload = payload_with_version[1:]
    return version, payload


def _checksum(data: bytes) -> bytes:
    """Compute 4-byte checksum (first 4 bytes of double SHA-256)."""
    from valenso_coin.crypto.hashing import double_sha256
    return bytes.fromhex(double_sha256(data))[:4]
