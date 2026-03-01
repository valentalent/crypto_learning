"""Block data structures for ValensoCoin."""

from __future__ import annotations

import json
import struct
import time
from dataclasses import dataclass, field

from valenso_coin.constants import (
    GENESIS_PREV_HASH,
    GENESIS_TIMESTAMP,
    GENESIS_NONCE,
    GENESIS_MESSAGE,
    INITIAL_TARGET,
    INITIAL_REWARD,
)
from valenso_coin.crypto.hashing import double_sha256
from valenso_coin.crypto.merkle import compute_merkle_root
from valenso_coin.core.transaction import Transaction, create_coinbase_tx


@dataclass
class BlockHeader:
    version: int
    previous_hash: str
    merkle_root: str
    timestamp: int
    difficulty_target: int  # 256-bit target (stored as Python int)
    nonce: int

    def serialize(self) -> bytes:
        """Serialize header to bytes for hashing."""
        parts = [
            struct.pack("<I", self.version),
            bytes.fromhex(self.previous_hash),
            bytes.fromhex(self.merkle_root),
            struct.pack("<I", self.timestamp),
            self.difficulty_target.to_bytes(32, byteorder="big"),
            struct.pack("<Q", self.nonce),
        ]
        return b"".join(parts)

    def compute_hash(self) -> str:
        return double_sha256(self.serialize())

    def to_dict(self) -> dict:
        return {
            "difficulty_target": hex(self.difficulty_target),
            "merkle_root": self.merkle_root,
            "nonce": self.nonce,
            "previous_hash": self.previous_hash,
            "timestamp": self.timestamp,
            "version": self.version,
        }

    @classmethod
    def from_dict(cls, d: dict) -> BlockHeader:
        target = d["difficulty_target"]
        if isinstance(target, str):
            target = int(target, 16)
        return cls(
            version=d["version"],
            previous_hash=d["previous_hash"],
            merkle_root=d["merkle_root"],
            timestamp=d["timestamp"],
            difficulty_target=target,
            nonce=d["nonce"],
        )


@dataclass
class Block:
    header: BlockHeader
    transactions: list[Transaction] = field(default_factory=list)
    block_hash: str = ""

    def compute_hash(self) -> str:
        return self.header.compute_hash()

    def to_dict(self) -> dict:
        return {
            "block_hash": self.block_hash,
            "header": self.header.to_dict(),
            "transactions": [tx.to_dict() for tx in self.transactions],
        }

    @classmethod
    def from_dict(cls, d: dict) -> Block:
        return cls(
            header=BlockHeader.from_dict(d["header"]),
            transactions=[Transaction.from_dict(tx) for tx in d["transactions"]],
            block_hash=d.get("block_hash", ""),
        )


def create_genesis_block() -> Block:
    """Create the genesis block for ValensoCoin."""
    # Genesis coinbase: reward goes to an all-zero address
    genesis_address = "0" * 40
    coinbase = create_coinbase_tx(genesis_address, INITIAL_REWARD, 0)

    merkle = compute_merkle_root([coinbase.tx_id])

    header = BlockHeader(
        version=1,
        previous_hash=GENESIS_PREV_HASH,
        merkle_root=merkle,
        timestamp=GENESIS_TIMESTAMP,
        difficulty_target=INITIAL_TARGET,
        nonce=GENESIS_NONCE,
    )

    block = Block(header=header, transactions=[coinbase])
    block.block_hash = block.compute_hash()
    return block
