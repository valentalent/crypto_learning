"""Tests for the wallet module."""

import os
import tempfile

import pytest

from valenso_coin.constants import INITIAL_REWARD, COIN, COINBASE_MATURITY
from valenso_coin.crypto.keys import generate_keypair, derive_address
from valenso_coin.core.blockchain import Blockchain, BlockchainError
from valenso_coin.core.transaction import verify_transaction_signatures
from valenso_coin.mining.miner import mine_block_standalone
from valenso_coin.wallet.wallet import Wallet, InsufficientBalanceError


class TestWalletKeypairs:
    def test_generate_address(self):
        w = Wallet()
        addr = w.generate_address()
        assert len(addr) == 40
        assert len(w.keypairs) == 1

    def test_primary_address(self):
        w = Wallet()
        addr1 = w.generate_address()
        addr2 = w.generate_address()
        assert w.primary_address == addr1

    def test_get_private_key_for_address(self):
        w = Wallet()
        addr = w.generate_address()
        priv = w.get_private_key_for_address(addr)
        assert priv is not None
        assert priv == w.keypairs[0][0]


class TestWalletTransactions:
    def test_create_transaction(self):
        bc = Blockchain()
        w = Wallet()
        addr = w.generate_address()

        # Mine to get coins
        mine_block_standalone(bc, addr)
        assert w.get_balance(bc.utxo_set) == INITIAL_REWARD

        # Create a transaction
        recipient = "b" * 40
        tx = w.create_transaction(recipient, 10 * COIN, bc.utxo_set)
        assert len(tx.outputs) == 2  # recipient + change
        assert tx.outputs[0].amount == 10 * COIN
        assert tx.outputs[0].address == recipient

    def test_change_output(self):
        bc = Blockchain()
        w = Wallet()
        addr = w.generate_address()

        mine_block_standalone(bc, addr)
        tx = w.create_transaction("c" * 40, 10 * COIN, bc.utxo_set)

        change = tx.outputs[1]
        assert change.address == addr
        assert change.amount == INITIAL_REWARD - 10 * COIN

    def test_exact_amount_no_change(self):
        bc = Blockchain()
        w = Wallet()
        addr = w.generate_address()

        mine_block_standalone(bc, addr)
        tx = w.create_transaction("d" * 40, INITIAL_REWARD, bc.utxo_set)
        assert len(tx.outputs) == 1  # no change

    def test_insufficient_balance(self):
        bc = Blockchain()
        w = Wallet()
        w.generate_address()
        with pytest.raises(InsufficientBalanceError):
            w.create_transaction("e" * 40, 10 * COIN, bc.utxo_set)

    def test_transaction_verifies(self):
        bc = Blockchain()
        w = Wallet()
        addr = w.generate_address()
        mine_block_standalone(bc, addr)

        tx = w.create_transaction("f" * 40, 10 * COIN, bc.utxo_set)
        assert verify_transaction_signatures(tx)

    def test_create_transaction_with_fee(self):
        """The fee parameter should reduce the amount available for outputs."""
        bc = Blockchain()
        w = Wallet()
        addr = w.generate_address()
        mine_block_standalone(bc, addr)

        fee = 1 * COIN
        send_amount = 10 * COIN
        tx = w.create_transaction("a" * 40, send_amount, bc.utxo_set, fee=fee)

        assert tx.outputs[0].amount == send_amount
        # Change should be total - send - fee
        expected_change = INITIAL_REWARD - send_amount - fee
        assert tx.outputs[1].amount == expected_change

    def test_wallet_tx_validates_against_blockchain(self):
        """A wallet-created transaction should pass full blockchain validation."""
        bc = Blockchain()
        w = Wallet()
        addr = w.generate_address()

        mine_block_standalone(bc, addr)
        # Mature the coinbase
        for _ in range(COINBASE_MATURITY - 1):
            mine_block_standalone(bc, addr)

        tx = w.create_transaction("b" * 40, 10 * COIN, bc.utxo_set)
        # Should not raise
        bc.validate_transaction(tx)

    def test_wallet_balance_across_addresses(self):
        """Balance should sum UTXOs across all wallet addresses."""
        bc = Blockchain()
        w = Wallet()
        addr1 = w.generate_address()
        addr2 = w.generate_address()

        mine_block_standalone(bc, addr1)
        mine_block_standalone(bc, addr2)

        assert w.get_balance(bc.utxo_set) == INITIAL_REWARD * 2

    def test_get_private_key_unknown_address(self):
        w = Wallet()
        w.generate_address()
        assert w.get_private_key_for_address("nonexistent") is None

    def test_primary_address_auto_generates(self):
        """Accessing primary_address on empty wallet should auto-generate."""
        w = Wallet()
        addr = w.primary_address
        assert len(addr) == 40
        assert len(w.keypairs) == 1


class TestWalletPersistence:
    def test_save_and_load(self):
        w = Wallet()
        w.generate_address()
        w.generate_address()

        fd, path = tempfile.mkstemp(suffix=".json")
        os.close(fd)
        try:
            w.save(path)
            loaded = Wallet.load(path)
            assert len(loaded.keypairs) == 2
            assert loaded.addresses == w.addresses
            assert loaded.keypairs[0][0] == w.keypairs[0][0]
        finally:
            os.unlink(path)
