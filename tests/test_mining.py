"""Tests for mining: difficulty, mempool, miner."""

import pytest

from valenso_coin.constants import INITIAL_REWARD, INITIAL_TARGET, COIN, COINBASE_MATURITY
from valenso_coin.crypto.keys import generate_keypair, derive_address
from valenso_coin.core.transaction import (
    Transaction,
    TxInput,
    TxOutput,
    create_coinbase_tx,
    sign_transaction,
)
from valenso_coin.core.blockchain import Blockchain
from valenso_coin.mining.difficulty import (
    calculate_block_reward,
    calculate_new_target,
    hash_meets_target,
    target_to_difficulty,
)
from valenso_coin.mining.mempool import Mempool
from valenso_coin.mining.miner import Miner, mine_block_standalone


# ── Difficulty ───────────────────────────────────────────────────────────


class TestDifficulty:
    def test_reward_halving(self):
        assert calculate_block_reward(0) == INITIAL_REWARD
        assert calculate_block_reward(100) == INITIAL_REWARD // 2
        assert calculate_block_reward(200) == INITIAL_REWARD // 4

    def test_target_adjustment_clamp(self):
        # If blocks were mined 10x too fast, clamp to 4x
        old_target = INITIAL_TARGET
        new = calculate_new_target(old_target, actual_time=30, expected_time=300)
        # Should be clamped at 1/4
        assert new == old_target * 75 // 300  # actual_time clamped to 75

    def test_target_no_exceed_max(self):
        from valenso_coin.constants import MAX_TARGET
        new = calculate_new_target(MAX_TARGET, actual_time=1200, expected_time=300)
        assert new <= MAX_TARGET

    def test_hash_meets_target(self):
        # A hash of all zeros meets any non-zero target
        assert hash_meets_target("0" * 64, 1)
        # A hash of all f's doesn't meet a low target
        assert not hash_meets_target("f" * 64, 1)

    def test_target_to_difficulty(self):
        assert target_to_difficulty(INITIAL_TARGET) == 1.0
        assert target_to_difficulty(INITIAL_TARGET // 2) == 2.0


# ── Mempool ──────────────────────────────────────────────────────────────


class TestMempool:
    def _setup_chain_and_tx(self):
        """Helper: mine a block and create a spendable transaction."""
        bc = Blockchain()
        priv, pub = generate_keypair()
        addr = derive_address(pub)

        block = mine_block_standalone(bc, addr)
        coinbase_tx = block.transactions[0]

        priv2, pub2 = generate_keypair()
        addr2 = derive_address(pub2)

        tx = Transaction(
            inputs=[TxInput(tx_id=coinbase_tx.tx_id, output_index=0)],
            outputs=[TxOutput(amount=coinbase_tx.outputs[0].amount, address=addr2)],
        )
        tx = sign_transaction(tx, priv)
        return bc, tx, priv, addr, coinbase_tx

    def test_add_transaction(self):
        bc, tx, _, _, _ = self._setup_chain_and_tx()
        mp = Mempool()
        assert mp.add_transaction(tx, bc.utxo_set)
        assert mp.size == 1

    def test_reject_duplicate(self):
        bc, tx, _, _, _ = self._setup_chain_and_tx()
        mp = Mempool()
        mp.add_transaction(tx, bc.utxo_set)
        assert not mp.add_transaction(tx, bc.utxo_set)

    def test_reject_double_spend_in_mempool(self):
        bc, tx, priv, addr, coinbase_tx = self._setup_chain_and_tx()
        mp = Mempool()
        mp.add_transaction(tx, bc.utxo_set)

        # Same input, different output
        priv3, pub3 = generate_keypair()
        addr3 = derive_address(pub3)
        tx2 = Transaction(
            inputs=[TxInput(tx_id=coinbase_tx.tx_id, output_index=0)],
            outputs=[TxOutput(amount=coinbase_tx.outputs[0].amount, address=addr3)],
        )
        tx2 = sign_transaction(tx2, priv)
        assert not mp.add_transaction(tx2, bc.utxo_set)

    def test_reject_coinbase(self):
        bc = Blockchain()
        mp = Mempool()
        cb = create_coinbase_tx("a" * 40, INITIAL_REWARD, 1)
        assert not mp.add_transaction(cb, bc.utxo_set)

    def test_select_by_fee_rate(self):
        bc = Blockchain()
        priv, pub = generate_keypair()
        addr = derive_address(pub)

        # Mine two blocks to get two UTXOs
        b1 = mine_block_standalone(bc, addr)
        b2 = mine_block_standalone(bc, addr)

        priv2, pub2 = generate_keypair()
        addr2 = derive_address(pub2)

        # Low fee tx
        tx_low = Transaction(
            inputs=[TxInput(tx_id=b1.transactions[0].tx_id, output_index=0)],
            outputs=[TxOutput(amount=INITIAL_REWARD - 1 * COIN, address=addr2)],  # fee = 1 coin
        )
        tx_low = sign_transaction(tx_low, priv)

        # High fee tx
        tx_high = Transaction(
            inputs=[TxInput(tx_id=b2.transactions[0].tx_id, output_index=0)],
            outputs=[TxOutput(amount=INITIAL_REWARD - 10 * COIN, address=addr2)],  # fee = 10 coins
        )
        tx_high = sign_transaction(tx_high, priv)

        mp = Mempool()
        mp.add_transaction(tx_low, bc.utxo_set)
        mp.add_transaction(tx_high, bc.utxo_set)

        selected = mp.select_transactions(bc.utxo_set, max_count=2)
        # Higher fee should come first
        assert selected[0].tx_id == tx_high.tx_id

    def test_remove_confirmed(self):
        bc, tx, _, _, _ = self._setup_chain_and_tx()
        mp = Mempool()
        mp.add_transaction(tx, bc.utxo_set)
        mp.remove_confirmed([tx.tx_id])
        assert mp.size == 0

    def test_remove_conflicting(self):
        """Removing a conflicting tx should free the spent UTXO for reuse."""
        bc, tx, priv, addr, coinbase_tx = self._setup_chain_and_tx()
        mp = Mempool()
        mp.add_transaction(tx, bc.utxo_set)

        # Remove the conflicting tx
        mp.remove_conflicting(tx)
        assert mp.size == 0

        # Now we should be able to add a new tx spending the same UTXO
        priv3, pub3 = generate_keypair()
        addr3 = derive_address(pub3)
        tx2 = Transaction(
            inputs=[TxInput(tx_id=coinbase_tx.tx_id, output_index=0)],
            outputs=[TxOutput(amount=coinbase_tx.outputs[0].amount, address=addr3)],
        )
        tx2 = sign_transaction(tx2, priv)
        assert mp.add_transaction(tx2, bc.utxo_set)

    def test_select_truncates_to_max_count(self):
        """select_transactions should only return up to max_count transactions."""
        bc = Blockchain()
        priv, pub = generate_keypair()
        addr = derive_address(pub)

        # Mine 3 blocks to get 3 UTXOs
        blocks = []
        for _ in range(3):
            blocks.append(mine_block_standalone(bc, addr))

        priv2, pub2 = generate_keypair()
        addr2 = derive_address(pub2)

        mp = Mempool()
        for b in blocks:
            tx = Transaction(
                inputs=[TxInput(tx_id=b.transactions[0].tx_id, output_index=0)],
                outputs=[TxOutput(amount=INITIAL_REWARD - 1 * COIN, address=addr2)],
            )
            tx = sign_transaction(tx, priv)
            mp.add_transaction(tx, bc.utxo_set)

        assert mp.size == 3
        selected = mp.select_transactions(bc.utxo_set, max_count=1)
        assert len(selected) == 1

    def test_reject_nonexistent_utxo(self):
        """Transaction referencing a UTXO that doesn't exist should be rejected."""
        bc = Blockchain()
        mp = Mempool()
        priv, pub = generate_keypair()

        tx = Transaction(
            inputs=[TxInput(tx_id="f" * 64, output_index=0)],
            outputs=[TxOutput(amount=100, address="a" * 40)],
        )
        tx = sign_transaction(tx, priv)
        assert not mp.add_transaction(tx, bc.utxo_set)

    def test_get_transaction(self):
        bc, tx, _, _, _ = self._setup_chain_and_tx()
        mp = Mempool()
        mp.add_transaction(tx, bc.utxo_set)
        assert mp.get(tx.tx_id) is not None
        assert mp.get("nonexistent") is None

    def test_calculate_fee(self):
        bc, tx, _, _, coinbase_tx = self._setup_chain_and_tx()
        mp = Mempool()
        fee = mp.calculate_fee(tx, bc.utxo_set)
        # tx spends full coinbase output with no change, so fee = 0
        assert fee == 0


# ── Miner ────────────────────────────────────────────────────────────────


class TestMiner:
    def test_mine_produces_valid_block(self):
        bc = Blockchain()
        priv, pub = generate_keypair()
        addr = derive_address(pub)
        block = mine_block_standalone(bc, addr)
        assert bc.height == 1
        assert block.block_hash != ""
        assert int(block.block_hash, 16) < block.header.difficulty_target

    def test_mine_with_transactions(self):
        bc = Blockchain()
        priv, pub = generate_keypair()
        addr = derive_address(pub)

        block1 = mine_block_standalone(bc, addr)

        # Mature the coinbase
        for _ in range(COINBASE_MATURITY - 1):
            mine_block_standalone(bc, addr)

        priv2, pub2 = generate_keypair()
        addr2 = derive_address(pub2)

        coinbase_tx = block1.transactions[0]
        tx = Transaction(
            inputs=[TxInput(tx_id=coinbase_tx.tx_id, output_index=0)],
            outputs=[TxOutput(amount=INITIAL_REWARD, address=addr2)],
        )
        tx = sign_transaction(tx, priv)

        block2 = mine_block_standalone(bc, addr, [tx])
        assert bc.height == COINBASE_MATURITY + 1
        assert len(block2.transactions) == 2

    def test_miner_with_mempool(self):
        bc = Blockchain()
        priv, pub = generate_keypair()
        addr = derive_address(pub)
        mp = Mempool()

        miner = Miner(bc, mp, addr)
        block = miner.mine()
        assert bc.height == 1

    def test_mine_multiple_blocks(self):
        bc = Blockchain()
        priv, pub = generate_keypair()
        addr = derive_address(pub)

        for _ in range(5):
            mine_block_standalone(bc, addr)

        assert bc.height == 5
        assert bc.utxo_set.get_balance(addr) == INITIAL_REWARD * 5

    def test_miner_includes_fees_in_coinbase(self):
        """The miner should collect transaction fees in the coinbase output."""
        bc = Blockchain()
        priv, pub = generate_keypair()
        addr = derive_address(pub)

        # Mine a block and mature the coinbase
        block1 = mine_block_standalone(bc, addr)
        for _ in range(COINBASE_MATURITY - 1):
            mine_block_standalone(bc, addr)

        priv2, pub2 = generate_keypair()
        addr2 = derive_address(pub2)

        fee = 1 * COIN
        coinbase_tx = block1.transactions[0]
        tx = Transaction(
            inputs=[TxInput(tx_id=coinbase_tx.tx_id, output_index=0)],
            outputs=[TxOutput(amount=INITIAL_REWARD - fee, address=addr2)],
        )
        tx = sign_transaction(tx, priv)

        mp = Mempool()
        mp.add_transaction(tx, bc.utxo_set)

        miner = Miner(bc, mp, addr)
        block = miner.mine()

        # Coinbase should have reward + fee
        coinbase_output = block.transactions[0].outputs[0].amount
        expected_reward = bc.calculate_block_reward(bc.height)
        assert coinbase_output == expected_reward + fee

    def test_miner_clears_mempool_after_mining(self):
        """After mining, confirmed transactions should be removed from the mempool."""
        bc = Blockchain()
        priv, pub = generate_keypair()
        addr = derive_address(pub)

        block1 = mine_block_standalone(bc, addr)
        for _ in range(COINBASE_MATURITY - 1):
            mine_block_standalone(bc, addr)

        priv2, pub2 = generate_keypair()
        addr2 = derive_address(pub2)

        coinbase_tx = block1.transactions[0]
        tx = Transaction(
            inputs=[TxInput(tx_id=coinbase_tx.tx_id, output_index=0)],
            outputs=[TxOutput(amount=INITIAL_REWARD, address=addr2)],
        )
        tx = sign_transaction(tx, priv)

        mp = Mempool()
        mp.add_transaction(tx, bc.utxo_set)
        assert mp.size == 1

        miner = Miner(bc, mp, addr)
        miner.mine()
        assert mp.size == 0
