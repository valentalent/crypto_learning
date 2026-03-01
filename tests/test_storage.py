"""Tests for storage backends (parametrized for memory + sqlite)."""

import os
import tempfile

import pytest

from valenso_coin.constants import INITIAL_REWARD, COIN, COINBASE_MATURITY
from valenso_coin.crypto.keys import generate_keypair, derive_address
from valenso_coin.core.block import create_genesis_block
from valenso_coin.core.blockchain import Blockchain
from valenso_coin.core.transaction import (
    Transaction, TxInput, TxOutput, sign_transaction,
)
from valenso_coin.mining.miner import mine_block_standalone
from valenso_coin.storage.memory import InMemoryStorage
from valenso_coin.storage.sqlite import SQLiteStorage


@pytest.fixture
def memory_storage():
    return InMemoryStorage()


@pytest.fixture
def sqlite_storage():
    fd, path = tempfile.mkstemp(suffix=".db")
    os.close(fd)
    storage = SQLiteStorage(path)
    yield storage
    storage.close()
    os.unlink(path)


@pytest.fixture(params=["memory", "sqlite"])
def storage(request, memory_storage, sqlite_storage):
    if request.param == "memory":
        return memory_storage
    return sqlite_storage


class TestStorageBackends:
    def test_save_and_load_genesis(self, storage):
        genesis = create_genesis_block()
        storage.save_block(genesis, 0)
        assert storage.get_chain_height() == 0

        loaded = storage.get_block_by_height(0)
        assert loaded is not None
        assert loaded.block_hash == genesis.block_hash

    def test_get_by_hash(self, storage):
        genesis = create_genesis_block()
        storage.save_block(genesis, 0)
        loaded = storage.get_block_by_hash(genesis.block_hash)
        assert loaded is not None
        assert loaded.block_hash == genesis.block_hash

    def test_chain_tip(self, storage):
        genesis = create_genesis_block()
        storage.save_block(genesis, 0)
        tip = storage.get_chain_tip()
        assert tip.block_hash == genesis.block_hash

    def test_get_transaction(self, storage):
        genesis = create_genesis_block()
        storage.save_block(genesis, 0)
        tx = genesis.transactions[0]
        loaded = storage.get_transaction(tx.tx_id)
        assert loaded is not None
        assert loaded.tx_id == tx.tx_id

    def test_utxo_operations(self, storage):
        storage.add_utxo("tx1", 0, 1000, "addr1")
        storage.add_utxo("tx2", 0, 2000, "addr1")
        storage.add_utxo("tx3", 0, 500, "addr2")

        assert storage.get_balance("addr1") == 3000
        assert storage.get_balance("addr2") == 500

        utxos = storage.get_utxos_for_address("addr1")
        assert len(utxos) == 2

        storage.remove_utxo("tx1", 0)
        assert storage.get_balance("addr1") == 2000

        storage.clear_utxos()
        assert storage.get_balance("addr1") == 0

    def test_get_all_blocks(self, storage):
        genesis = create_genesis_block()
        storage.save_block(genesis, 0)
        blocks = storage.get_all_blocks()
        assert len(blocks) == 1
        assert blocks[0].block_hash == genesis.block_hash

    def test_nonexistent_block(self, storage):
        assert storage.get_block_by_hash("0" * 64) is None
        assert storage.get_block_by_height(999) is None

    def test_nonexistent_transaction(self, storage):
        assert storage.get_transaction("0" * 64) is None

    def test_nonexistent_utxo(self, storage):
        assert storage.get_utxo("0" * 64, 0) is None

    def test_empty_chain_height(self, storage):
        assert storage.get_chain_height() == -1

    def test_empty_chain_tip(self, storage):
        assert storage.get_chain_tip() is None

    def test_balance_empty(self, storage):
        assert storage.get_balance("nonexistent") == 0

    def test_multiple_blocks_ordering(self, storage):
        """Blocks should come back in height order from get_all_blocks."""
        bc = Blockchain(storage=storage)
        priv, pub = generate_keypair()
        addr = derive_address(pub)

        mine_block_standalone(bc, addr)
        mine_block_standalone(bc, addr)
        mine_block_standalone(bc, addr)

        blocks = storage.get_all_blocks()
        assert len(blocks) == 4  # genesis + 3
        for i, b in enumerate(blocks):
            assert storage.get_block_by_height(i).block_hash == b.block_hash

    def test_clear_then_readd_utxos(self, storage):
        """After clearing UTXOs, new ones should work correctly."""
        storage.add_utxo("tx1", 0, 1000, "addr1")
        assert storage.get_balance("addr1") == 1000

        storage.clear_utxos()
        assert storage.get_balance("addr1") == 0

        storage.add_utxo("tx2", 0, 2000, "addr1")
        assert storage.get_balance("addr1") == 2000


class TestStorageWithTransactions:
    def test_roundtrip_block_with_user_transaction(self):
        """Save and reload a block that contains a non-coinbase transaction."""
        fd, path = tempfile.mkstemp(suffix=".db")
        os.close(fd)
        try:
            priv, pub = generate_keypair()
            addr = derive_address(pub)

            storage = SQLiteStorage(path)
            bc = Blockchain(storage=storage)

            # Mine a block to get coins
            block1 = mine_block_standalone(bc, addr)

            # Mature the coinbase
            for _ in range(COINBASE_MATURITY - 1):
                mine_block_standalone(bc, addr)

            # Create a user transaction
            priv2, pub2 = generate_keypair()
            addr2 = derive_address(pub2)
            coinbase_tx = block1.transactions[0]

            tx = Transaction(
                inputs=[TxInput(tx_id=coinbase_tx.tx_id, output_index=0)],
                outputs=[
                    TxOutput(amount=10 * COIN, address=addr2),
                    TxOutput(amount=INITIAL_REWARD - 10 * COIN, address=addr),
                ],
            )
            tx = sign_transaction(tx, priv)
            mine_block_standalone(bc, addr, [tx])

            tx_height = bc.height
            storage.close()

            # Reload and verify the transaction survived
            storage2 = SQLiteStorage(path)
            bc2 = Blockchain(storage=storage2)
            assert bc2.height == tx_height

            loaded_block = bc2.get_block_by_height(tx_height)
            assert len(loaded_block.transactions) == 2  # coinbase + user tx
            user_tx = loaded_block.transactions[1]
            assert len(user_tx.inputs) == 1
            assert len(user_tx.outputs) == 2
            assert user_tx.outputs[0].amount == 10 * COIN
            assert user_tx.outputs[0].address == addr2
            storage2.close()
        finally:
            os.unlink(path)


class TestBlockchainWithStorage:
    def test_blockchain_init_with_storage(self, storage):
        bc = Blockchain(storage=storage)
        assert bc.height == 0
        assert storage.get_chain_height() == 0

    def test_blockchain_persist_and_reload(self):
        """Test that a blockchain can be persisted and reloaded from SQLite."""
        fd, path = tempfile.mkstemp(suffix=".db")
        os.close(fd)

        try:
            priv, pub = generate_keypair()
            addr = derive_address(pub)

            # Create blockchain, mine a block, persist
            storage1 = SQLiteStorage(path)
            bc1 = Blockchain(storage=storage1)
            mine_block_standalone(bc1, addr)
            assert bc1.height == 1
            storage1.close()

            # Reload from same database
            storage2 = SQLiteStorage(path)
            bc2 = Blockchain(storage=storage2)
            assert bc2.height == 1
            assert bc2.utxo_set.get_balance(addr) == INITIAL_REWARD
            storage2.close()
        finally:
            os.unlink(path)
