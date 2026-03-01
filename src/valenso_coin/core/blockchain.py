"""Blockchain management for ValensoCoin."""

from __future__ import annotations

import time
from typing import Optional

from valenso_coin.constants import (
    INITIAL_REWARD,
    HALVING_INTERVAL,
    COIN,
    TARGET_BLOCK_TIME,
    DIFFICULTY_ADJUSTMENT_INTERVAL,
    INITIAL_TARGET,
    MAX_TARGET,
    MAX_BLOCK_TRANSACTIONS,
    COINBASE_MATURITY,
)
from valenso_coin.core.block import Block, BlockHeader, create_genesis_block
from valenso_coin.core.transaction import (
    Transaction,
    verify_transaction_signatures,
    compute_tx_id,
    serialize_for_signing,
)
from valenso_coin.core.utxo import UTXOSet
from valenso_coin.crypto.keys import derive_address
from valenso_coin.crypto.merkle import compute_merkle_root


class BlockchainError(Exception):
    pass


class Blockchain:
    """In-memory blockchain with UTXO tracking."""

    def __init__(self, storage=None) -> None:
        self.chain: list[Block] = []
        self.block_index: dict[str, int] = {}  # hash -> height
        self.tx_index: dict[str, Transaction] = {}  # tx_id -> Transaction
        self.tx_block_height: dict[str, int] = {}  # tx_id -> block height it was confirmed in
        self.utxo_set = UTXOSet()
        self.storage = storage

        if storage and storage.get_chain_height() >= 0:
            self._load_from_storage()
        else:
            self._init_genesis()

    def _init_genesis(self) -> None:
        genesis = create_genesis_block()
        self.chain.append(genesis)
        self.block_index[genesis.block_hash] = 0
        for tx in genesis.transactions:
            self.tx_index[tx.tx_id] = tx
            self.tx_block_height[tx.tx_id] = 0
            self.utxo_set.apply_transaction(tx)
        if self.storage:
            self.storage.save_block(genesis, 0)
            self._persist_utxos()

    def _load_from_storage(self) -> None:
        height = self.storage.get_chain_height()
        for h in range(height + 1):
            block = self.storage.get_block_by_height(h)
            self.chain.append(block)
            self.block_index[block.block_hash] = h
            for tx in block.transactions:
                self.tx_index[tx.tx_id] = tx
                self.tx_block_height[tx.tx_id] = h
                self.utxo_set.apply_transaction(tx)

    def _persist_utxos(self) -> None:
        if self.storage:
            self.storage.clear_utxos()
            for utxo in self.utxo_set.all_utxos():
                self.storage.add_utxo(utxo.tx_id, utxo.output_index, utxo.amount, utxo.address)

    @property
    def height(self) -> int:
        return len(self.chain) - 1

    @property
    def tip(self) -> Block:
        return self.chain[-1]

    def get_block_by_hash(self, block_hash: str) -> Optional[Block]:
        idx = self.block_index.get(block_hash)
        if idx is not None:
            return self.chain[idx]
        return None

    def get_block_by_height(self, height: int) -> Optional[Block]:
        if 0 <= height < len(self.chain):
            return self.chain[height]
        return None

    def get_transaction(self, tx_id: str) -> Optional[Transaction]:
        return self.tx_index.get(tx_id)

    def calculate_block_reward(self, height: int) -> int:
        halvings = height // HALVING_INTERVAL
        reward = INITIAL_REWARD
        for _ in range(halvings):
            reward //= 2
        if reward == 0:
            return 0
        return reward

    def calculate_target(self, height: int) -> int:
        if height < DIFFICULTY_ADJUSTMENT_INTERVAL:
            return INITIAL_TARGET

        if height % DIFFICULTY_ADJUSTMENT_INTERVAL != 0:
            return self.chain[height - 1].header.difficulty_target

        # Look at the last DIFFICULTY_ADJUSTMENT_INTERVAL blocks
        start_block = self.chain[height - DIFFICULTY_ADJUSTMENT_INTERVAL]
        end_block = self.chain[height - 1]

        actual_time = end_block.header.timestamp - start_block.header.timestamp
        expected_time = DIFFICULTY_ADJUSTMENT_INTERVAL * TARGET_BLOCK_TIME

        # Clamp adjustment to 4x in either direction
        if actual_time < expected_time // 4:
            actual_time = expected_time // 4
        if actual_time > expected_time * 4:
            actual_time = expected_time * 4

        new_target = end_block.header.difficulty_target * actual_time // expected_time

        # Clamp target to valid range
        new_target = max(new_target, 1)  # floor: prevent zero target / division by zero
        new_target = min(new_target, MAX_TARGET)

        return new_target

    def validate_transaction(
        self,
        tx: Transaction,
        utxo_set: Optional[UTXOSet] = None,
        block_height: Optional[int] = None,
    ) -> None:
        """Validate a non-coinbase transaction. Raises BlockchainError.

        block_height: the height of the block this tx will be included in.
        Used for coinbase maturity checks. If None, uses current chain height + 1.
        """
        uset = utxo_set or self.utxo_set
        spending_height = block_height if block_height is not None else (self.height + 1)

        # 1. Must have inputs and outputs
        if not tx.inputs:
            raise BlockchainError("Transaction has no inputs")
        if not tx.outputs:
            raise BlockchainError("Transaction has no outputs")

        # 2. All output amounts must be positive
        for out in tx.outputs:
            if out.amount <= 0:
                raise BlockchainError("Output amount must be positive")

        # 3. Verify signatures
        if not verify_transaction_signatures(tx):
            raise BlockchainError("Invalid transaction signature")

        # 4. Check that all inputs reference existing UTXOs
        total_input = 0
        for inp in tx.inputs:
            utxo = uset.get(inp.tx_id, inp.output_index)
            if utxo is None:
                raise BlockchainError(f"Input references non-existent UTXO: {inp.tx_id}:{inp.output_index}")

            # 5. Verify the spender owns the UTXO
            spender_address = derive_address(inp.public_key)
            if spender_address != utxo.address:
                raise BlockchainError("Input public key does not match UTXO address")

            # 5b. Coinbase maturity: coinbase outputs can't be spent until
            # COINBASE_MATURITY blocks have passed since the block they were mined in
            source_tx = self.tx_index.get(inp.tx_id)
            if source_tx and source_tx.is_coinbase:
                confirmed_at = self.tx_block_height.get(inp.tx_id, 0)
                if spending_height - confirmed_at < COINBASE_MATURITY:
                    raise BlockchainError(
                        f"Coinbase output not mature: confirmed at height {confirmed_at}, "
                        f"spending at height {spending_height}, need {COINBASE_MATURITY} confirmations"
                    )

            total_input += utxo.amount

        # 6. Total output must not exceed total input
        total_output = sum(out.amount for out in tx.outputs)
        if total_output > total_input:
            raise BlockchainError(f"Output total ({total_output}) exceeds input total ({total_input})")

        # 7. No duplicate inputs
        input_refs = [(inp.tx_id, inp.output_index) for inp in tx.inputs]
        if len(input_refs) != len(set(input_refs)):
            raise BlockchainError("Duplicate inputs in transaction")

    def validate_block(self, block: Block, expected_height: int) -> None:
        """Validate a block before adding. Raises BlockchainError."""
        # 1. Check block hash
        computed = block.compute_hash()
        if block.block_hash != computed:
            raise BlockchainError("Block hash mismatch")

        # 2. Check previous hash
        if block.header.previous_hash != self.tip.block_hash:
            raise BlockchainError("Previous hash does not match chain tip")

        # 3a. Check timestamp (not too far in the future)
        if block.header.timestamp > int(time.time()) + 7200:
            raise BlockchainError("Block timestamp too far in the future")

        # 3b. Check timestamp lower bound (must be >= previous block's timestamp)
        if block.header.timestamp < self.tip.header.timestamp:
            raise BlockchainError("Block timestamp is before previous block's timestamp")

        # 4. Check PoW — hash must be below target
        block_hash_int = int(block.block_hash, 16)
        if block_hash_int >= block.header.difficulty_target:
            raise BlockchainError("Block does not meet difficulty target")

        # 5. Check difficulty target
        expected_target = self.calculate_target(expected_height)
        if block.header.difficulty_target != expected_target:
            raise BlockchainError("Incorrect difficulty target")

        # 6. Must have at least one transaction (coinbase)
        if not block.transactions:
            raise BlockchainError("Block has no transactions")

        # 7. First transaction must be coinbase
        if not block.transactions[0].is_coinbase:
            raise BlockchainError("First transaction must be coinbase")

        # 8. Only one coinbase allowed
        for tx in block.transactions[1:]:
            if tx.is_coinbase:
                raise BlockchainError("Multiple coinbase transactions")

        # 9. Check block transaction limit
        if len(block.transactions) > MAX_BLOCK_TRANSACTIONS:
            raise BlockchainError("Too many transactions in block")

        # 10. Verify merkle root
        tx_hashes = [tx.tx_id for tx in block.transactions]
        expected_merkle = compute_merkle_root(tx_hashes)
        if block.header.merkle_root != expected_merkle:
            raise BlockchainError("Invalid merkle root")

        # Validate coinbase reward
        coinbase = block.transactions[0]
        expected_reward = self.calculate_block_reward(expected_height)
        fees = 0

        # Validate all non-coinbase transactions
        temp_utxo = self.utxo_set.copy()
        for tx in block.transactions[1:]:
            self.validate_transaction(tx, temp_utxo, block_height=expected_height)
            input_total = sum(
                temp_utxo.get(inp.tx_id, inp.output_index).amount
                for inp in tx.inputs
            )
            output_total = sum(out.amount for out in tx.outputs)
            fees += input_total - output_total
            temp_utxo.apply_transaction(tx)

        coinbase_output_total = sum(out.amount for out in coinbase.outputs)
        if coinbase_output_total > expected_reward + fees:
            raise BlockchainError("Coinbase reward too large")

    def add_block(self, block: Block) -> None:
        """Validate and add a block to the chain."""
        expected_height = len(self.chain)
        self.validate_block(block, expected_height)

        self.chain.append(block)
        self.block_index[block.block_hash] = expected_height

        for tx in block.transactions:
            self.tx_index[tx.tx_id] = tx
            self.tx_block_height[tx.tx_id] = expected_height
            self.utxo_set.apply_transaction(tx)

        if self.storage:
            self.storage.save_block(block, expected_height)
            self._persist_utxos()

    def get_chain_work(self) -> int:
        """Sum of difficulty across all blocks."""
        work = 0
        for block in self.chain:
            target = block.header.difficulty_target
            if target > 0:
                work += MAX_TARGET // target
        return work
