"""ECDSA key management for ValensoCoin (secp256k1)."""

from ecdsa import SECP256k1, SigningKey, VerifyingKey, BadSignatureError

from valenso_coin.crypto.hashing import hash160


def generate_keypair() -> tuple[str, str]:
    """Generate a new (private_key_hex, public_key_hex) keypair."""
    sk = SigningKey.generate(curve=SECP256k1)
    pk = sk.get_verifying_key()
    return sk.to_string().hex(), pk.to_string().hex()


def public_key_from_private(private_key_hex: str) -> str:
    """Derive the public key hex from a private key hex."""
    sk = SigningKey.from_string(bytes.fromhex(private_key_hex), curve=SECP256k1)
    return sk.get_verifying_key().to_string().hex()


def derive_address(public_key_hex: str) -> str:
    """Derive an address from a public key using Hash160."""
    return hash160(bytes.fromhex(public_key_hex))


def sign(private_key_hex: str, message: bytes) -> str:
    """Sign a message with ECDSA. Returns signature as hex string."""
    sk = SigningKey.from_string(bytes.fromhex(private_key_hex), curve=SECP256k1)
    sig = sk.sign(message)
    return sig.hex()


def verify(public_key_hex: str, message: bytes, signature_hex: str) -> bool:
    """Verify an ECDSA signature. Returns True if valid."""
    vk = VerifyingKey.from_string(bytes.fromhex(public_key_hex), curve=SECP256k1)
    try:
        return vk.verify(bytes.fromhex(signature_hex), message)
    except BadSignatureError:
        return False
