"""In-memory storage backend for ValensoCoin."""

from __future__ import annotations

import json
from typing import Optional

from valenso_coin.core.block import Block
from valenso_coin.core.transaction import Transaction
from valenso_coin.storage.base import ChainStorage


class InMemoryStorage(ChainStorage):
    """Store the entire blockchain in memory (dicts and lists)."""

    def __init__(self) -> None:
        self._blocks_by_height: dict[int, dict] = {}
        self._blocks_by_hash: dict[str, int] = {}
        self._transactions: dict[str, dict] = {}
        self._utxos: dict[tuple[str, int], dict] = {}

    def save_block(self, block: Block, height: int) -> None:
        d = block.to_dict()
        self._blocks_by_height[height] = d
        self._blocks_by_hash[block.block_hash] = height
        for tx in block.transactions:
            self._transactions[tx.tx_id] = tx.to_dict()

    def get_block_by_hash(self, block_hash: str) -> Optional[Block]:
        h = self._blocks_by_hash.get(block_hash)
        if h is not None:
            return Block.from_dict(self._blocks_by_height[h])
        return None

    def get_block_by_height(self, height: int) -> Optional[Block]:
        d = self._blocks_by_height.get(height)
        if d is not None:
            return Block.from_dict(d)
        return None

    def get_chain_tip(self) -> Optional[Block]:
        h = self.get_chain_height()
        if h < 0:
            return None
        return self.get_block_by_height(h)

    def get_chain_height(self) -> int:
        if not self._blocks_by_height:
            return -1
        return max(self._blocks_by_height.keys())

    def get_transaction(self, tx_id: str) -> Optional[Transaction]:
        d = self._transactions.get(tx_id)
        if d:
            return Transaction.from_dict(d)
        return None

    def get_all_blocks(self) -> list[Block]:
        blocks = []
        for h in sorted(self._blocks_by_height.keys()):
            blocks.append(Block.from_dict(self._blocks_by_height[h]))
        return blocks

    def add_utxo(self, tx_id: str, output_index: int, amount: int, address: str) -> None:
        self._utxos[(tx_id, output_index)] = {
            "tx_id": tx_id,
            "output_index": output_index,
            "amount": amount,
            "address": address,
        }

    def remove_utxo(self, tx_id: str, output_index: int) -> None:
        self._utxos.pop((tx_id, output_index), None)

    def clear_utxos(self) -> None:
        self._utxos.clear()

    def get_utxo(self, tx_id: str, output_index: int) -> Optional[dict]:
        return self._utxos.get((tx_id, output_index))

    def get_utxos_for_address(self, address: str) -> list[dict]:
        return [u for u in self._utxos.values() if u["address"] == address]

    def get_balance(self, address: str) -> int:
        return sum(u["amount"] for u in self._utxos.values() if u["address"] == address)
