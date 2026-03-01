"""Tests for crypto primitives: hashing, keys, and merkle tree."""

import pytest

from valenso_coin.crypto.hashing import sha256, double_sha256, hash160
from valenso_coin.crypto.keys import (
    generate_keypair,
    public_key_from_private,
    derive_address,
    sign,
    verify,
)
from valenso_coin.crypto.merkle import compute_merkle_root, generate_merkle_proof, verify_merkle_proof


# ── Hashing ──────────────────────────────────────────────────────────────


class TestSHA256:
    def test_empty_input(self):
        # Known SHA-256 of empty bytes
        assert sha256(b"") == "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855"

    def test_known_vector(self):
        assert sha256(b"hello") == "2cf24dba5fb0a30e26e83b2ac5b9e29e1b161e5c1fa7425e73043362938b9824"

    def test_returns_hex_string(self):
        result = sha256(b"test")
        assert isinstance(result, str)
        assert len(result) == 64
        int(result, 16)  # should not raise


class TestDoubleSHA256:
    def test_double_not_equal_single(self):
        data = b"hello"
        assert double_sha256(data) != sha256(data)

    def test_deterministic(self):
        data = b"determinism check"
        assert double_sha256(data) == double_sha256(data)

    def test_empty_input(self):
        result = double_sha256(b"")
        assert isinstance(result, str) and len(result) == 64


class TestHash160:
    def test_returns_40_hex_chars(self):
        result = hash160(b"some public key bytes")
        assert isinstance(result, str)
        assert len(result) == 40

    def test_deterministic(self):
        data = b"key"
        assert hash160(data) == hash160(data)


# ── Keys ─────────────────────────────────────────────────────────────────


class TestKeyGeneration:
    def test_keypair_format(self):
        priv, pub = generate_keypair()
        assert len(priv) == 64   # 32-byte private key in hex
        assert len(pub) == 128   # 64-byte uncompressed public key in hex

    def test_keypairs_unique(self):
        a = generate_keypair()
        b = generate_keypair()
        assert a[0] != b[0]
        assert a[1] != b[1]

    def test_public_key_from_private(self):
        priv, pub = generate_keypair()
        assert public_key_from_private(priv) == pub


class TestAddressDerivation:
    def test_address_format(self):
        _, pub = generate_keypair()
        addr = derive_address(pub)
        assert isinstance(addr, str)
        assert len(addr) == 40

    def test_deterministic(self):
        _, pub = generate_keypair()
        assert derive_address(pub) == derive_address(pub)

    def test_different_keys_different_addresses(self):
        _, pub1 = generate_keypair()
        _, pub2 = generate_keypair()
        assert derive_address(pub1) != derive_address(pub2)


class TestSignVerify:
    def test_valid_signature(self):
        priv, pub = generate_keypair()
        msg = b"spend 10 coins"
        sig = sign(priv, msg)
        assert verify(pub, msg, sig)

    def test_wrong_message(self):
        priv, pub = generate_keypair()
        sig = sign(priv, b"original")
        assert not verify(pub, b"tampered", sig)

    def test_wrong_key(self):
        priv1, _ = generate_keypair()
        _, pub2 = generate_keypair()
        sig = sign(priv1, b"msg")
        assert not verify(pub2, b"msg", sig)

    def test_signature_hex_format(self):
        priv, _ = generate_keypair()
        sig = sign(priv, b"data")
        assert isinstance(sig, str)
        bytes.fromhex(sig)  # valid hex


# ── Merkle Tree ──────────────────────────────────────────────────────────


class TestMerkleRoot:
    def test_empty_returns_zeros(self):
        assert compute_merkle_root([]) == "0" * 64

    def test_single_hash(self):
        h = double_sha256(b"tx0")
        assert compute_merkle_root([h]) == h

    def test_two_hashes(self):
        h1 = double_sha256(b"tx0")
        h2 = double_sha256(b"tx1")
        combined = bytes.fromhex(h1) + bytes.fromhex(h2)
        expected = double_sha256(combined)
        assert compute_merkle_root([h1, h2]) == expected

    def test_odd_count_duplicates_last(self):
        hashes = [double_sha256(f"tx{i}".encode()) for i in range(3)]
        # With 3 hashes, the third is duplicated
        root = compute_merkle_root(hashes)
        assert isinstance(root, str) and len(root) == 64

    def test_deterministic(self):
        hashes = [double_sha256(f"tx{i}".encode()) for i in range(4)]
        assert compute_merkle_root(hashes) == compute_merkle_root(hashes)

    def test_order_matters(self):
        h1 = double_sha256(b"a")
        h2 = double_sha256(b"b")
        assert compute_merkle_root([h1, h2]) != compute_merkle_root([h2, h1])

    def test_large_tree(self):
        hashes = [double_sha256(f"tx{i}".encode()) for i in range(128)]
        root = compute_merkle_root(hashes)
        assert isinstance(root, str) and len(root) == 64


class TestMerkleProof:
    def test_proof_single_tx(self):
        h = double_sha256(b"only_tx")
        root = compute_merkle_root([h])
        proof = generate_merkle_proof([h], 0)
        assert proof == []
        assert verify_merkle_proof(h, proof, root)

    def test_proof_two_txs(self):
        hashes = [double_sha256(f"tx{i}".encode()) for i in range(2)]
        root = compute_merkle_root(hashes)
        for i in range(2):
            proof = generate_merkle_proof(hashes, i)
            assert len(proof) == 1
            assert verify_merkle_proof(hashes[i], proof, root)

    def test_proof_four_txs(self):
        hashes = [double_sha256(f"tx{i}".encode()) for i in range(4)]
        root = compute_merkle_root(hashes)
        for i in range(4):
            proof = generate_merkle_proof(hashes, i)
            assert len(proof) == 2
            assert verify_merkle_proof(hashes[i], proof, root)

    def test_proof_odd_count(self):
        hashes = [double_sha256(f"tx{i}".encode()) for i in range(5)]
        root = compute_merkle_root(hashes)
        for i in range(5):
            proof = generate_merkle_proof(hashes, i)
            assert verify_merkle_proof(hashes[i], proof, root)

    def test_wrong_hash_fails(self):
        hashes = [double_sha256(f"tx{i}".encode()) for i in range(4)]
        root = compute_merkle_root(hashes)
        proof = generate_merkle_proof(hashes, 0)
        fake_hash = double_sha256(b"fake")
        assert not verify_merkle_proof(fake_hash, proof, root)

    def test_wrong_root_fails(self):
        hashes = [double_sha256(f"tx{i}".encode()) for i in range(4)]
        proof = generate_merkle_proof(hashes, 0)
        fake_root = "0" * 64
        assert not verify_merkle_proof(hashes[0], proof, fake_root)

    def test_empty_list_returns_empty_proof(self):
        assert generate_merkle_proof([], 0) == []

    def test_out_of_bounds_index(self):
        hashes = [double_sha256(b"tx0")]
        assert generate_merkle_proof(hashes, 5) == []

    def test_large_tree_proof(self):
        hashes = [double_sha256(f"tx{i}".encode()) for i in range(100)]
        root = compute_merkle_root(hashes)
        proof = generate_merkle_proof(hashes, 42)
        assert verify_merkle_proof(hashes[42], proof, root)
