"""Tests for blockchain: genesis, blocks, validation, UTXO, rewards, difficulty."""

import time

import pytest

from valenso_coin.constants import (
    INITIAL_REWARD,
    HALVING_INTERVAL,
    INITIAL_TARGET,
    COIN,
    TARGET_BLOCK_TIME,
    DIFFICULTY_ADJUSTMENT_INTERVAL,
    COINBASE_MATURITY,
)
from valenso_coin.crypto.keys import generate_keypair, derive_address
from valenso_coin.crypto.merkle import compute_merkle_root
from valenso_coin.core.transaction import (
    Transaction,
    TxInput,
    TxOutput,
    create_coinbase_tx,
    sign_transaction,
    compute_tx_id,
)
from valenso_coin.core.block import Block, BlockHeader, create_genesis_block
from valenso_coin.core.blockchain import Blockchain, BlockchainError
from valenso_coin.constants import MAX_BLOCK_TRANSACTIONS, MAX_TARGET


def mine_block_on_chain(blockchain: Blockchain, miner_address: str, txs: list[Transaction] = None) -> Block:
    """Helper: create and mine a valid block on the given chain."""
    height = len(blockchain.chain)
    reward = blockchain.calculate_block_reward(height)
    target = blockchain.calculate_target(height)

    coinbase = create_coinbase_tx(miner_address, reward, height)
    all_txs = [coinbase] + (txs or [])
    merkle = compute_merkle_root([tx.tx_id for tx in all_txs])

    header = BlockHeader(
        version=1,
        previous_hash=blockchain.tip.block_hash,
        merkle_root=merkle,
        timestamp=int(time.time()),
        difficulty_target=target,
        nonce=0,
    )

    block = Block(header=header, transactions=all_txs)

    # Mine (find nonce)
    while True:
        block.block_hash = block.compute_hash()
        if int(block.block_hash, 16) < target:
            break
        block.header.nonce += 1

    return block


class TestGenesis:
    def test_genesis_created(self):
        bc = Blockchain()
        assert bc.height == 0
        assert bc.chain[0].block_hash != ""

    def test_genesis_has_coinbase(self):
        bc = Blockchain()
        genesis = bc.chain[0]
        assert len(genesis.transactions) == 1
        assert genesis.transactions[0].is_coinbase

    def test_genesis_deterministic(self):
        bc1 = Blockchain()
        bc2 = Blockchain()
        assert bc1.chain[0].block_hash == bc2.chain[0].block_hash


class TestAddBlock:
    def test_add_valid_block(self):
        bc = Blockchain()
        priv, pub = generate_keypair()
        addr = derive_address(pub)
        block = mine_block_on_chain(bc, addr)
        bc.add_block(block)
        assert bc.height == 1

    def test_reject_bad_prev_hash(self):
        bc = Blockchain()
        priv, pub = generate_keypair()
        addr = derive_address(pub)
        block = mine_block_on_chain(bc, addr)
        block.header.previous_hash = "0" * 64
        block.block_hash = block.compute_hash()
        with pytest.raises(BlockchainError, match="Previous hash"):
            bc.add_block(block)

    def test_reject_bad_merkle(self):
        bc = Blockchain()
        priv, pub = generate_keypair()
        addr = derive_address(pub)
        block = mine_block_on_chain(bc, addr)
        block.header.merkle_root = "0" * 64
        block.block_hash = block.compute_hash()
        with pytest.raises(BlockchainError):
            bc.add_block(block)


class TestTransactionValidation:
    def test_valid_spend(self):
        bc = Blockchain()
        priv, pub = generate_keypair()
        addr = derive_address(pub)

        # Mine a block to get coins
        block1 = mine_block_on_chain(bc, addr)
        bc.add_block(block1)

        # Mine COINBASE_MATURITY-1 more blocks so the coinbase matures
        for _ in range(COINBASE_MATURITY - 1):
            bc.add_block(mine_block_on_chain(bc, addr))

        # Spend the coinbase output
        priv2, pub2 = generate_keypair()
        addr2 = derive_address(pub2)

        coinbase_tx = block1.transactions[0]
        tx = Transaction(
            inputs=[TxInput(tx_id=coinbase_tx.tx_id, output_index=0)],
            outputs=[TxOutput(amount=coinbase_tx.outputs[0].amount, address=addr2)],
        )
        tx = sign_transaction(tx, priv)
        bc.validate_transaction(tx)  # should not raise

    def test_reject_immature_coinbase(self):
        """Spending a coinbase output before maturity should fail."""
        bc = Blockchain()
        priv, pub = generate_keypair()
        addr = derive_address(pub)

        block1 = mine_block_on_chain(bc, addr)
        bc.add_block(block1)

        priv2, pub2 = generate_keypair()
        addr2 = derive_address(pub2)
        coinbase_tx = block1.transactions[0]

        tx = Transaction(
            inputs=[TxInput(tx_id=coinbase_tx.tx_id, output_index=0)],
            outputs=[TxOutput(amount=coinbase_tx.outputs[0].amount, address=addr2)],
        )
        tx = sign_transaction(tx, priv)

        with pytest.raises(BlockchainError, match="Coinbase output not mature"):
            bc.validate_transaction(tx)

    def test_reject_double_spend(self):
        bc = Blockchain()
        priv, pub = generate_keypair()
        addr = derive_address(pub)

        block1 = mine_block_on_chain(bc, addr)
        bc.add_block(block1)

        # Mine enough blocks to mature the coinbase
        for _ in range(COINBASE_MATURITY - 1):
            bc.add_block(mine_block_on_chain(bc, addr))

        priv2, pub2 = generate_keypair()
        addr2 = derive_address(pub2)
        coinbase_tx = block1.transactions[0]

        tx = Transaction(
            inputs=[TxInput(tx_id=coinbase_tx.tx_id, output_index=0)],
            outputs=[TxOutput(amount=coinbase_tx.outputs[0].amount, address=addr2)],
        )
        tx = sign_transaction(tx, priv)

        # First spend in a block
        block_spend = mine_block_on_chain(bc, addr, [tx])
        bc.add_block(block_spend)

        # Double spend: same UTXO
        tx2 = Transaction(
            inputs=[TxInput(tx_id=coinbase_tx.tx_id, output_index=0)],
            outputs=[TxOutput(amount=coinbase_tx.outputs[0].amount, address=addr2)],
        )
        tx2 = sign_transaction(tx2, priv)

        with pytest.raises(BlockchainError, match="non-existent UTXO"):
            bc.validate_transaction(tx2)


class TestUTXOUpdates:
    def test_balance_after_mining(self):
        bc = Blockchain()
        priv, pub = generate_keypair()
        addr = derive_address(pub)

        block = mine_block_on_chain(bc, addr)
        bc.add_block(block)
        assert bc.utxo_set.get_balance(addr) == INITIAL_REWARD

    def test_balance_after_transfer(self):
        bc = Blockchain()
        priv1, pub1 = generate_keypair()
        addr1 = derive_address(pub1)

        block1 = mine_block_on_chain(bc, addr1)
        bc.add_block(block1)

        # Mature the coinbase
        for _ in range(COINBASE_MATURITY - 1):
            bc.add_block(mine_block_on_chain(bc, addr1))

        priv2, pub2 = generate_keypair()
        addr2 = derive_address(pub2)

        coinbase_tx = block1.transactions[0]
        send_amount = 10 * COIN
        change = coinbase_tx.outputs[0].amount - send_amount

        tx = Transaction(
            inputs=[TxInput(tx_id=coinbase_tx.tx_id, output_index=0)],
            outputs=[
                TxOutput(amount=send_amount, address=addr2),
                TxOutput(amount=change, address=addr1),
            ],
        )
        tx = sign_transaction(tx, priv1)

        block2 = mine_block_on_chain(bc, addr1, [tx])
        bc.add_block(block2)

        assert bc.utxo_set.get_balance(addr2) == send_amount


class TestRewardHalving:
    def test_initial_reward(self):
        bc = Blockchain()
        assert bc.calculate_block_reward(0) == INITIAL_REWARD

    def test_first_halving(self):
        bc = Blockchain()
        assert bc.calculate_block_reward(HALVING_INTERVAL) == INITIAL_REWARD // 2

    def test_second_halving(self):
        bc = Blockchain()
        assert bc.calculate_block_reward(2 * HALVING_INTERVAL) == INITIAL_REWARD // 4


class TestBlockValidationRejections:
    def test_reject_bad_pow(self):
        """Block hash that doesn't meet the difficulty target should be rejected."""
        bc = Blockchain()
        priv, pub = generate_keypair()
        addr = derive_address(pub)

        height = len(bc.chain)
        reward = bc.calculate_block_reward(height)
        target = bc.calculate_target(height)

        coinbase = create_coinbase_tx(addr, reward, height)
        merkle = compute_merkle_root([coinbase.tx_id])
        header = BlockHeader(
            version=1,
            previous_hash=bc.tip.block_hash,
            merkle_root=merkle,
            timestamp=int(time.time()),
            difficulty_target=1,  # impossibly low target — no hash will be below 1
            nonce=0,
        )
        block = Block(header=header, transactions=[coinbase])
        block.block_hash = block.compute_hash()  # valid hash, but won't meet target=1
        with pytest.raises(BlockchainError, match="difficulty target"):
            bc.add_block(block)

    def test_reject_future_timestamp(self):
        """Block with timestamp too far in the future should be rejected."""
        bc = Blockchain()
        priv, pub = generate_keypair()
        addr = derive_address(pub)

        height = len(bc.chain)
        reward = bc.calculate_block_reward(height)
        target = bc.calculate_target(height)

        coinbase = create_coinbase_tx(addr, reward, height)
        merkle = compute_merkle_root([coinbase.tx_id])
        header = BlockHeader(
            version=1,
            previous_hash=bc.tip.block_hash,
            merkle_root=merkle,
            timestamp=int(time.time()) + 8000,  # > 7200 seconds in future
            difficulty_target=target,
            nonce=0,
        )
        block = Block(header=header, transactions=[coinbase])
        # Mine it to get a valid hash
        while True:
            block.block_hash = block.compute_hash()
            if int(block.block_hash, 16) < target:
                break
            block.header.nonce += 1

        with pytest.raises(BlockchainError, match="future"):
            bc.add_block(block)

    def test_reject_oversized_coinbase_reward(self):
        """Block with coinbase paying more than reward + fees should be rejected."""
        bc = Blockchain()
        priv, pub = generate_keypair()
        addr = derive_address(pub)

        height = len(bc.chain)
        reward = bc.calculate_block_reward(height)
        target = bc.calculate_target(height)

        # Create coinbase with double the reward
        coinbase = create_coinbase_tx(addr, reward * 2, height)
        merkle = compute_merkle_root([coinbase.tx_id])
        header = BlockHeader(
            version=1,
            previous_hash=bc.tip.block_hash,
            merkle_root=merkle,
            timestamp=int(time.time()),
            difficulty_target=target,
            nonce=0,
        )
        block = Block(header=header, transactions=[coinbase])
        while True:
            block.block_hash = block.compute_hash()
            if int(block.block_hash, 16) < target:
                break
            block.header.nonce += 1

        with pytest.raises(BlockchainError, match="Coinbase reward too large"):
            bc.add_block(block)

    def test_reject_duplicate_coinbase(self):
        """Block with more than one coinbase transaction should be rejected."""
        bc = Blockchain()
        priv, pub = generate_keypair()
        addr = derive_address(pub)

        height = len(bc.chain)
        reward = bc.calculate_block_reward(height)
        target = bc.calculate_target(height)

        coinbase1 = create_coinbase_tx(addr, reward, height)
        coinbase2 = create_coinbase_tx(addr, reward, height + 1)  # different to avoid same tx_id
        all_txs = [coinbase1, coinbase2]
        merkle = compute_merkle_root([tx.tx_id for tx in all_txs])
        header = BlockHeader(
            version=1,
            previous_hash=bc.tip.block_hash,
            merkle_root=merkle,
            timestamp=int(time.time()),
            difficulty_target=target,
            nonce=0,
        )
        block = Block(header=header, transactions=all_txs)
        while True:
            block.block_hash = block.compute_hash()
            if int(block.block_hash, 16) < target:
                break
            block.header.nonce += 1

        with pytest.raises(BlockchainError, match="Multiple coinbase"):
            bc.add_block(block)

    def test_reject_no_coinbase(self):
        """Block whose first transaction is not coinbase should be rejected."""
        bc = Blockchain()
        priv, pub = generate_keypair()
        addr = derive_address(pub)

        height = len(bc.chain)
        target = bc.calculate_target(height)

        fake_tx = Transaction(
            inputs=[TxInput(tx_id="a" * 64, output_index=0)],
            outputs=[TxOutput(amount=100, address=addr)],
        )
        fake_tx = sign_transaction(fake_tx, priv)
        merkle = compute_merkle_root([fake_tx.tx_id])
        header = BlockHeader(
            version=1,
            previous_hash=bc.tip.block_hash,
            merkle_root=merkle,
            timestamp=int(time.time()),
            difficulty_target=target,
            nonce=0,
        )
        block = Block(header=header, transactions=[fake_tx])
        while True:
            block.block_hash = block.compute_hash()
            if int(block.block_hash, 16) < target:
                break
            block.header.nonce += 1

        with pytest.raises(BlockchainError, match="First transaction must be coinbase"):
            bc.add_block(block)

    def test_reject_empty_block(self):
        """Block with no transactions should be rejected."""
        bc = Blockchain()
        target = bc.calculate_target(len(bc.chain))
        header = BlockHeader(
            version=1,
            previous_hash=bc.tip.block_hash,
            merkle_root="0" * 64,
            timestamp=int(time.time()),
            difficulty_target=target,
            nonce=0,
        )
        block = Block(header=header, transactions=[])
        while True:
            block.block_hash = block.compute_hash()
            if int(block.block_hash, 16) < target:
                break
            block.header.nonce += 1

        with pytest.raises(BlockchainError, match="no transactions"):
            bc.add_block(block)

    def test_reject_block_hash_mismatch(self):
        """Block with incorrect block_hash should be rejected."""
        bc = Blockchain()
        priv, pub = generate_keypair()
        addr = derive_address(pub)
        block = mine_block_on_chain(bc, addr)
        block.block_hash = "a" * 64  # wrong hash
        with pytest.raises(BlockchainError, match="hash mismatch"):
            bc.add_block(block)


class TestTransactionValidationEdgeCases:
    def test_reject_wrong_spender_key(self):
        """Spending a UTXO with a key that doesn't match the address should fail."""
        bc = Blockchain()
        priv1, pub1 = generate_keypair()
        addr1 = derive_address(pub1)

        block1 = mine_block_on_chain(bc, addr1)
        bc.add_block(block1)

        # Mature the coinbase
        for _ in range(COINBASE_MATURITY - 1):
            bc.add_block(mine_block_on_chain(bc, addr1))

        # Try to spend with a DIFFERENT key
        priv2, pub2 = generate_keypair()
        addr2 = derive_address(pub2)
        coinbase_tx = block1.transactions[0]

        tx = Transaction(
            inputs=[TxInput(tx_id=coinbase_tx.tx_id, output_index=0)],
            outputs=[TxOutput(amount=coinbase_tx.outputs[0].amount, address=addr2)],
        )
        # Sign with wrong key — signature is valid for priv2, but UTXO belongs to addr1
        tx = sign_transaction(tx, priv2)

        with pytest.raises(BlockchainError, match="does not match UTXO address"):
            bc.validate_transaction(tx)

    def test_reject_output_exceeds_input(self):
        """Total outputs exceeding total inputs should be rejected."""
        bc = Blockchain()
        priv, pub = generate_keypair()
        addr = derive_address(pub)

        block1 = mine_block_on_chain(bc, addr)
        bc.add_block(block1)

        for _ in range(COINBASE_MATURITY - 1):
            bc.add_block(mine_block_on_chain(bc, addr))

        coinbase_tx = block1.transactions[0]
        tx = Transaction(
            inputs=[TxInput(tx_id=coinbase_tx.tx_id, output_index=0)],
            outputs=[TxOutput(amount=coinbase_tx.outputs[0].amount + 1, address=addr)],
        )
        tx = sign_transaction(tx, priv)

        with pytest.raises(BlockchainError, match="exceeds input"):
            bc.validate_transaction(tx)

    def test_reject_negative_output(self):
        """Output with amount <= 0 should be rejected."""
        bc = Blockchain()
        priv, pub = generate_keypair()
        addr = derive_address(pub)

        block1 = mine_block_on_chain(bc, addr)
        bc.add_block(block1)

        for _ in range(COINBASE_MATURITY - 1):
            bc.add_block(mine_block_on_chain(bc, addr))

        coinbase_tx = block1.transactions[0]
        tx = Transaction(
            inputs=[TxInput(tx_id=coinbase_tx.tx_id, output_index=0)],
            outputs=[TxOutput(amount=0, address=addr)],
        )
        tx = sign_transaction(tx, priv)

        with pytest.raises(BlockchainError, match="positive"):
            bc.validate_transaction(tx)

    def test_reject_duplicate_inputs(self):
        """Transaction spending the same UTXO twice should be rejected."""
        bc = Blockchain()
        priv, pub = generate_keypair()
        addr = derive_address(pub)

        block1 = mine_block_on_chain(bc, addr)
        bc.add_block(block1)

        for _ in range(COINBASE_MATURITY - 1):
            bc.add_block(mine_block_on_chain(bc, addr))

        coinbase_tx = block1.transactions[0]
        tx = Transaction(
            inputs=[
                TxInput(tx_id=coinbase_tx.tx_id, output_index=0),
                TxInput(tx_id=coinbase_tx.tx_id, output_index=0),
            ],
            outputs=[TxOutput(amount=coinbase_tx.outputs[0].amount, address=addr)],
        )
        tx = sign_transaction(tx, priv)

        with pytest.raises(BlockchainError, match="Duplicate inputs"):
            bc.validate_transaction(tx)

    def test_reject_no_inputs(self):
        """Non-coinbase transaction with no inputs should be rejected."""
        bc = Blockchain()
        tx = Transaction(
            inputs=[],
            outputs=[TxOutput(amount=100, address="a" * 40)],
        )
        with pytest.raises(BlockchainError, match="no inputs"):
            bc.validate_transaction(tx)

    def test_reject_no_outputs(self):
        """Transaction with no outputs should be rejected."""
        bc = Blockchain()
        tx = Transaction(
            inputs=[TxInput(tx_id="a" * 64, output_index=0)],
            outputs=[],
        )
        with pytest.raises(BlockchainError, match="no outputs"):
            bc.validate_transaction(tx)


class TestChainWork:
    def test_chain_work_increases(self):
        bc = Blockchain()
        priv, pub = generate_keypair()
        addr = derive_address(pub)

        work_before = bc.get_chain_work()
        block = mine_block_on_chain(bc, addr)
        bc.add_block(block)
        work_after = bc.get_chain_work()

        assert work_after > work_before

    def test_chain_work_positive(self):
        bc = Blockchain()
        assert bc.get_chain_work() > 0


class TestDifficulty:
    def test_initial_target(self):
        bc = Blockchain()
        assert bc.calculate_target(1) == INITIAL_TARGET

    def test_no_change_before_interval(self):
        bc = Blockchain()
        # Targets stay the same until DIFFICULTY_ADJUSTMENT_INTERVAL
        for h in range(1, DIFFICULTY_ADJUSTMENT_INTERVAL):
            assert bc.calculate_target(h) == INITIAL_TARGET

    def test_difficulty_adjusts_after_interval(self):
        """After DIFFICULTY_ADJUSTMENT_INTERVAL blocks, the target should adjust."""
        bc = Blockchain()
        priv, pub = generate_keypair()
        addr = derive_address(pub)

        # Mine DIFFICULTY_ADJUSTMENT_INTERVAL blocks
        for _ in range(DIFFICULTY_ADJUSTMENT_INTERVAL):
            block = mine_block_on_chain(bc, addr)
            bc.add_block(block)

        # Now the next block should have an adjusted target
        new_target = bc.calculate_target(len(bc.chain))
        # Genesis has a fixed timestamp from 2024, so actual_time >> expected_time,
        # causing the target to increase (difficulty decreases). The clamping limits
        # the adjustment to 4x in either direction.
        assert new_target != INITIAL_TARGET
        assert 1 <= new_target <= MAX_TARGET

    def test_difficulty_never_exceeds_max(self):
        """Even with very slow blocks, target should never exceed MAX_TARGET."""
        from valenso_coin.mining.difficulty import calculate_new_target

        # Simulate extremely slow blocks: actual_time = 100x expected
        # The 4x clamping should prevent target from blowing up
        target = INITIAL_TARGET
        for _ in range(20):
            target = calculate_new_target(target, actual_time=30000, expected_time=300)
            assert target <= MAX_TARGET
