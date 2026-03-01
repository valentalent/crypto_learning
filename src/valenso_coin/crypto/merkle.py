"""Merkle tree computation for ValensoCoin."""

from valenso_coin.crypto.hashing import double_sha256


def compute_merkle_root(tx_hashes: list[str]) -> str:
    """Compute the Merkle root from a list of transaction hash hex strings.

    - Empty list returns 64 zeros.
    - Odd number of hashes: duplicate the last one.
    """
    if not tx_hashes:
        return "0" * 64

    level = list(tx_hashes)

    while len(level) > 1:
        if len(level) % 2 == 1:
            level.append(level[-1])

        next_level = []
        for i in range(0, len(level), 2):
            combined = bytes.fromhex(level[i]) + bytes.fromhex(level[i + 1])
            next_level.append(double_sha256(combined))
        level = next_level

    return level[0]


def generate_merkle_proof(tx_hashes: list[str], index: int) -> list[tuple[str, str]]:
    """Generate a Merkle proof for the transaction at `index`.

    Returns a list of (sibling_hash, direction) tuples where
    direction is "left" or "right" indicating the sibling's position.
    """
    if not tx_hashes or index >= len(tx_hashes):
        return []

    proof = []
    level = list(tx_hashes)

    while len(level) > 1:
        if len(level) % 2 == 1:
            level.append(level[-1])

        next_level = []
        for i in range(0, len(level), 2):
            combined = bytes.fromhex(level[i]) + bytes.fromhex(level[i + 1])
            next_level.append(double_sha256(combined))

            if i == index or i + 1 == index:
                if index % 2 == 0:
                    proof.append((level[i + 1], "right"))
                else:
                    proof.append((level[i], "left"))

        index //= 2
        level = next_level

    return proof


def verify_merkle_proof(tx_hash: str, proof: list[tuple[str, str]], root: str) -> bool:
    """Verify a Merkle proof for a given transaction hash against a root."""
    current = tx_hash

    for sibling, direction in proof:
        if direction == "left":
            combined = bytes.fromhex(sibling) + bytes.fromhex(current)
        else:
            combined = bytes.fromhex(current) + bytes.fromhex(sibling)
        current = double_sha256(combined)

    return current == root
