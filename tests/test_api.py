"""Tests for the REST API."""

import pytest
from fastapi.testclient import TestClient

from valenso_coin.constants import INITIAL_REWARD, COIN, COINBASE_MATURITY
from valenso_coin.crypto.keys import generate_keypair, derive_address
from valenso_coin.core.blockchain import Blockchain
from valenso_coin.core.transaction import (
    Transaction,
    TxInput,
    TxOutput,
    sign_transaction,
)
from valenso_coin.mining.mempool import Mempool
from valenso_coin.mining.miner import mine_block_standalone
from valenso_coin.api.routes import create_app


@pytest.fixture
def setup():
    bc = Blockchain()
    mp = Mempool()
    priv, pub = generate_keypair()
    addr = derive_address(pub)
    app = create_app(blockchain=bc, mempool=mp, miner_address=addr)
    client = TestClient(app)
    return client, bc, mp, priv, pub, addr


class TestChainEndpoints:
    def test_chain_info(self, setup):
        client, bc, *_ = setup
        r = client.get("/chain/info")
        assert r.status_code == 200
        data = r.json()
        assert data["height"] == 0

    def test_get_genesis_block(self, setup):
        client, bc, *_ = setup
        genesis_hash = bc.chain[0].block_hash
        r = client.get(f"/block/{genesis_hash}")
        assert r.status_code == 200
        assert r.json()["block_hash"] == genesis_hash

    def test_get_block_by_height(self, setup):
        client, *_ = setup
        r = client.get("/block/height/0")
        assert r.status_code == 200

    def test_block_not_found(self, setup):
        client, *_ = setup
        r = client.get("/block/" + "0" * 64)
        assert r.status_code == 404

    def test_get_blocks(self, setup):
        client, *_ = setup
        r = client.get("/blocks")
        assert r.status_code == 200
        assert r.json()["total"] == 1


class TestTransactionEndpoints:
    def test_get_transaction(self, setup):
        client, bc, *_ = setup
        tx_id = bc.chain[0].transactions[0].tx_id
        r = client.get(f"/tx/{tx_id}")
        assert r.status_code == 200

    def test_transaction_not_found(self, setup):
        client, *_ = setup
        r = client.get("/tx/" + "0" * 64)
        assert r.status_code == 404

    def test_submit_transaction(self, setup):
        client, bc, mp, priv, pub, addr = setup

        # Mine enough blocks to get mature coins
        for _ in range(COINBASE_MATURITY):
            mine_block_standalone(bc, addr)

        priv2, pub2 = generate_keypair()
        addr2 = derive_address(pub2)

        coinbase_tx = bc.chain[1].transactions[0]
        tx = Transaction(
            inputs=[TxInput(tx_id=coinbase_tx.tx_id, output_index=0)],
            outputs=[TxOutput(amount=INITIAL_REWARD, address=addr2)],
        )
        tx = sign_transaction(tx, priv)

        r = client.post("/tx/submit", json={"transaction": tx.to_dict()})
        assert r.status_code == 200
        assert r.json()["status"] == "accepted"


class TestAddressEndpoints:
    def test_balance(self, setup):
        client, bc, _, _, _, addr = setup
        mine_block_standalone(bc, addr)
        r = client.get(f"/address/{addr}/balance")
        assert r.status_code == 200
        assert r.json()["balance"] == INITIAL_REWARD

    def test_utxos(self, setup):
        client, bc, _, _, _, addr = setup
        mine_block_standalone(bc, addr)
        r = client.get(f"/address/{addr}/utxos")
        assert r.status_code == 200
        assert len(r.json()["utxos"]) == 1


class TestBlocksPagination:
    def test_blocks_with_start_and_limit(self, setup):
        client, bc, _, _, _, addr = setup
        mine_block_standalone(bc, addr)
        mine_block_standalone(bc, addr)
        mine_block_standalone(bc, addr)

        r = client.get("/blocks?start=1&limit=2")
        assert r.status_code == 200
        data = r.json()
        assert len(data["blocks"]) == 2
        assert data["total"] == 4  # genesis + 3

    def test_blocks_limit_beyond_chain(self, setup):
        client, *_ = setup
        r = client.get("/blocks?start=0&limit=100")
        assert r.status_code == 200
        assert len(r.json()["blocks"]) == 1  # only genesis


class TestSubmitTransactionErrors:
    def test_submit_invalid_signature(self, setup):
        """Transaction with a bad signature should be rejected."""
        client, bc, mp, priv, pub, addr = setup
        for _ in range(COINBASE_MATURITY):
            mine_block_standalone(bc, addr)

        priv2, pub2 = generate_keypair()
        addr2 = derive_address(pub2)
        coinbase_tx = bc.chain[1].transactions[0]

        tx = Transaction(
            inputs=[TxInput(tx_id=coinbase_tx.tx_id, output_index=0)],
            outputs=[TxOutput(amount=INITIAL_REWARD, address=addr2)],
        )
        # Sign with WRONG key
        tx = sign_transaction(tx, priv2)

        r = client.post("/tx/submit", json={"transaction": tx.to_dict()})
        assert r.status_code == 400

    def test_submit_double_spend(self, setup):
        """Submitting the same UTXO spend twice should fail on the second."""
        client, bc, mp, priv, pub, addr = setup
        for _ in range(COINBASE_MATURITY):
            mine_block_standalone(bc, addr)

        priv2, pub2 = generate_keypair()
        addr2 = derive_address(pub2)
        coinbase_tx = bc.chain[1].transactions[0]

        tx = Transaction(
            inputs=[TxInput(tx_id=coinbase_tx.tx_id, output_index=0)],
            outputs=[TxOutput(amount=INITIAL_REWARD, address=addr2)],
        )
        tx = sign_transaction(tx, priv)

        r1 = client.post("/tx/submit", json={"transaction": tx.to_dict()})
        assert r1.status_code == 200

        # Same tx again
        r2 = client.post("/tx/submit", json={"transaction": tx.to_dict()})
        assert r2.status_code == 400

    def test_submit_malformed_transaction(self, setup):
        """Malformed transaction JSON should return 400 or 422."""
        client, *_ = setup
        r = client.post("/tx/submit", json={"transaction": {"garbage": True}})
        assert r.status_code in (400, 422)


class TestMempoolAndMining:
    def test_mempool_empty(self, setup):
        client, *_ = setup
        r = client.get("/mempool")
        assert r.status_code == 200
        assert r.json()["size"] == 0

    def test_mine_endpoint(self, setup):
        client, bc, _, _, _, addr = setup
        r = client.post("/mine", json={"miner_address": addr})
        assert r.status_code == 200
        assert r.json()["height"] == 1

    def test_mine_includes_mempool_transactions(self, setup):
        """Mining should include pending mempool transactions."""
        client, bc, mp, priv, pub, addr = setup

        for _ in range(COINBASE_MATURITY):
            mine_block_standalone(bc, addr)

        priv2, pub2 = generate_keypair()
        addr2 = derive_address(pub2)
        coinbase_tx = bc.chain[1].transactions[0]

        tx = Transaction(
            inputs=[TxInput(tx_id=coinbase_tx.tx_id, output_index=0)],
            outputs=[TxOutput(amount=INITIAL_REWARD, address=addr2)],
        )
        tx = sign_transaction(tx, priv)
        mp.add_transaction(tx, bc.utxo_set)

        r = client.post("/mine", json={"miner_address": addr})
        assert r.status_code == 200
        assert r.json()["transactions"] == 2  # coinbase + user tx

    def test_mempool_after_submit(self, setup):
        """After submitting a tx, the mempool endpoint should show it."""
        client, bc, mp, priv, pub, addr = setup
        for _ in range(COINBASE_MATURITY):
            mine_block_standalone(bc, addr)

        priv2, pub2 = generate_keypair()
        addr2 = derive_address(pub2)
        coinbase_tx = bc.chain[1].transactions[0]

        tx = Transaction(
            inputs=[TxInput(tx_id=coinbase_tx.tx_id, output_index=0)],
            outputs=[TxOutput(amount=INITIAL_REWARD, address=addr2)],
        )
        tx = sign_transaction(tx, priv)
        client.post("/tx/submit", json={"transaction": tx.to_dict()})

        r = client.get("/mempool")
        assert r.json()["size"] == 1
