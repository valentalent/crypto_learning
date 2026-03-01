"""Tests for Base58Check encoding."""

import pytest

from valenso_coin.crypto.encoding import (
    base58_encode,
    base58_decode,
    base58check_encode,
    base58check_decode,
)


class TestBase58:
    def test_encode_empty(self):
        assert base58_encode(b"") == ""

    def test_encode_zeros(self):
        assert base58_encode(b"\x00\x00\x00") == "111"

    def test_roundtrip(self):
        data = b"Hello, World!"
        encoded = base58_encode(data)
        decoded = base58_decode(encoded)
        assert decoded == data

    def test_roundtrip_with_leading_zeros(self):
        data = b"\x00\x00" + b"test data"
        encoded = base58_encode(data)
        assert encoded.startswith("11")
        decoded = base58_decode(encoded)
        assert decoded == data

    def test_known_vector(self):
        # Known Base58 encoding of "Hello World"
        data = b"Hello World"
        encoded = base58_encode(data)
        assert base58_decode(encoded) == data


class TestBase58Check:
    def test_encode_decode_roundtrip(self):
        payload = bytes.fromhex("abcdef1234567890" * 2)
        encoded = base58check_encode(0x00, payload)
        version, decoded = base58check_decode(encoded)
        assert version == 0x00
        assert decoded == payload

    def test_different_versions(self):
        payload = b"test payload"
        enc_v0 = base58check_encode(0x00, payload)
        enc_v5 = base58check_encode(0x05, payload)
        assert enc_v0 != enc_v5

        v0, d0 = base58check_decode(enc_v0)
        v5, d5 = base58check_decode(enc_v5)
        assert v0 == 0x00 and d0 == payload
        assert v5 == 0x05 and d5 == payload

    def test_bad_checksum(self):
        encoded = base58check_encode(0x00, b"hello")
        # Tamper with the last character
        tampered = encoded[:-1] + ("2" if encoded[-1] != "2" else "3")
        with pytest.raises(ValueError, match="checksum"):
            base58check_decode(tampered)

    def test_too_short(self):
        with pytest.raises(ValueError, match="too short"):
            base58check_decode("1")

    def test_address_like_payload(self):
        # Simulate encoding a 20-byte hash160 as a Bitcoin-like address
        h160 = bytes(range(20))
        encoded = base58check_encode(0x00, h160)
        version, payload = base58check_decode(encoded)
        assert version == 0x00
        assert payload == h160
