"""Mining engine for ValensoCoin."""

from __future__ import annotations

import time

from valenso_coin.constants import MAX_BLOCK_TRANSACTIONS
from valenso_coin.core.block import Block, BlockHeader
from valenso_coin.core.blockchain import Blockchain
from valenso_coin.core.transaction import Transaction, create_coinbase_tx
from valenso_coin.crypto.merkle import compute_merkle_root
from valenso_coin.mining.difficulty import hash_meets_target
from valenso_coin.mining.mempool import Mempool


class Miner:
    """Block miner for ValensoCoin."""

    def __init__(self, blockchain: Blockchain, mempool: Mempool, miner_address: str) -> None:
        self.blockchain = blockchain
        self.mempool = mempool
        self.miner_address = miner_address

    def create_candidate_block(self, extra_txs: list[Transaction] | None = None) -> Block:
        """Assemble a candidate block ready for PoW mining."""
        height = len(self.blockchain.chain)
        reward = self.blockchain.calculate_block_reward(height)
        target = self.blockchain.calculate_target(height)

        # Select transactions from mempool
        max_tx = MAX_BLOCK_TRANSACTIONS - 1  # reserve slot for coinbase
        selected = self.mempool.select_transactions(self.blockchain.utxo_set, max_tx)
        if extra_txs:
            selected = extra_txs + selected
            selected = selected[:max_tx]

        # Calculate fees
        fees = 0
        for tx in selected:
            fees += self.mempool.calculate_fee(tx, self.blockchain.utxo_set)

        coinbase = create_coinbase_tx(self.miner_address, reward + fees, height)
        all_txs = [coinbase] + selected

        merkle = compute_merkle_root([tx.tx_id for tx in all_txs])

        header = BlockHeader(
            version=1,
            previous_hash=self.blockchain.tip.block_hash,
            merkle_root=merkle,
            timestamp=int(time.time()),
            difficulty_target=target,
            nonce=0,
        )

        return Block(header=header, transactions=all_txs)

    def mine_block(self, block: Block) -> Block:
        """Perform Proof of Work on a candidate block. Returns mined block."""
        target = block.header.difficulty_target
        while True:
            block.block_hash = block.compute_hash()
            if hash_meets_target(block.block_hash, target):
                return block
            block.header.nonce += 1

    def mine(self, extra_txs: list[Transaction] | None = None) -> Block:
        """Create a candidate block, mine it, and add to chain."""
        candidate = self.create_candidate_block(extra_txs)
        mined = self.mine_block(candidate)
        self.blockchain.add_block(mined)

        # Remove confirmed transactions from mempool
        confirmed_ids = [tx.tx_id for tx in mined.transactions[1:]]
        self.mempool.remove_confirmed(confirmed_ids)

        return mined


def mine_block_standalone(blockchain: Blockchain, miner_address: str, txs: list[Transaction] | None = None) -> Block:
    """Convenience function: mine a single block without a mempool."""
    mempool = Mempool()
    miner = Miner(blockchain, mempool, miner_address)
    return miner.mine(extra_txs=txs)
