"""End-to-end integration tests for ValensoCoin."""

import asyncio

import pytest

from valenso_coin.constants import INITIAL_REWARD, COIN, COINBASE_MATURITY
from valenso_coin.crypto.keys import generate_keypair, derive_address
from valenso_coin.crypto.merkle import (
    compute_merkle_root,
    generate_merkle_proof,
    verify_merkle_proof,
)
from valenso_coin.crypto.hashing import double_sha256
from valenso_coin.core.blockchain import Blockchain
from valenso_coin.core.transaction import (
    Transaction,
    TxInput,
    TxOutput,
    sign_transaction,
    verify_transaction_signatures,
)
from valenso_coin.mining.mempool import Mempool
from valenso_coin.mining.miner import Miner, mine_block_standalone
from valenso_coin.wallet.wallet import Wallet
from valenso_coin.network.node import P2PNode


def _get_port(node: P2PNode) -> int:
    """Get the actual listening port from a started node (works with port 0)."""
    return node._server.sockets[0].getsockname()[1]


class TestFullWorkflow:
    """Test the complete workflow: wallet -> mine -> send -> confirm -> verify."""

    def test_mine_send_confirm(self):
        bc = Blockchain()

        # Alice's wallet
        alice = Wallet()
        alice_addr = alice.generate_address()

        # Bob's wallet
        bob = Wallet()
        bob_addr = bob.generate_address()

        # Alice mines COINBASE_MATURITY blocks so first coinbase is spendable
        for _ in range(COINBASE_MATURITY):
            mine_block_standalone(bc, alice_addr)
        assert alice.get_balance(bc.utxo_set) == COINBASE_MATURITY * INITIAL_REWARD
        assert bob.get_balance(bc.utxo_set) == 0

        # Alice sends 10 coins to Bob
        tx = alice.create_transaction(bob_addr, 10 * COIN, bc.utxo_set)
        assert verify_transaction_signatures(tx)

        # Validate and mine the transaction
        bc.validate_transaction(tx)
        mine_block_standalone(bc, alice_addr, [tx])

        # Verify balances
        alice_balance = alice.get_balance(bc.utxo_set)
        bob_balance = bob.get_balance(bc.utxo_set)

        assert bob_balance == 10 * COIN
        # Alice: MATURITY rewards + spend-block reward - 10 coins sent
        assert alice_balance == (COINBASE_MATURITY + 1) * INITIAL_REWARD - 10 * COIN

    def test_multiple_transfers(self):
        bc = Blockchain()

        alice = Wallet()
        alice_addr = alice.generate_address()
        bob = Wallet()
        bob_addr = bob.generate_address()
        charlie = Wallet()
        charlie_addr = charlie.generate_address()

        # Mine COINBASE_MATURITY + a few blocks so Alice has mature coins
        for _ in range(COINBASE_MATURITY + 2):
            mine_block_standalone(bc, alice_addr)

        # Alice -> Bob: 20 coins (spending a matured coinbase)
        tx1 = alice.create_transaction(bob_addr, 20 * COIN, bc.utxo_set)
        mine_block_standalone(bc, alice_addr, [tx1])

        # Bob's 20 coins are from a regular (non-coinbase) tx, so no maturity wait
        # Bob -> Charlie: 5 coins
        tx2 = bob.create_transaction(charlie_addr, 5 * COIN, bc.utxo_set)
        mine_block_standalone(bc, alice_addr, [tx2])

        assert bob.get_balance(bc.utxo_set) == 15 * COIN
        assert charlie.get_balance(bc.utxo_set) == 5 * COIN

    def test_mempool_to_block(self):
        bc = Blockchain()
        mp = Mempool()

        alice = Wallet()
        alice_addr = alice.generate_address()
        bob = Wallet()
        bob_addr = bob.generate_address()

        # Mine enough blocks so first coinbase is mature
        for _ in range(COINBASE_MATURITY):
            mine_block_standalone(bc, alice_addr)

        # Submit a transaction to the mempool
        tx = alice.create_transaction(bob_addr, 10 * COIN, bc.utxo_set)
        assert mp.add_transaction(tx, bc.utxo_set)
        assert mp.size == 1

        # Miner picks up from mempool
        miner = Miner(bc, mp, alice_addr)
        block = miner.mine()

        assert mp.size == 0  # mempool cleared
        assert len(block.transactions) == 2  # coinbase + our tx
        assert bob.get_balance(bc.utxo_set) == 10 * COIN


class TestMerkleProofs:
    def test_proof_for_single_tx(self):
        hashes = [double_sha256(b"tx0")]
        root = compute_merkle_root(hashes)
        proof = generate_merkle_proof(hashes, 0)
        assert verify_merkle_proof(hashes[0], proof, root)

    def test_proof_for_multiple_txs(self):
        hashes = [double_sha256(f"tx{i}".encode()) for i in range(4)]
        root = compute_merkle_root(hashes)

        for i in range(4):
            proof = generate_merkle_proof(hashes, i)
            assert verify_merkle_proof(hashes[i], proof, root), f"Proof failed for index {i}"

    def test_proof_for_odd_count(self):
        hashes = [double_sha256(f"tx{i}".encode()) for i in range(5)]
        root = compute_merkle_root(hashes)

        for i in range(5):
            proof = generate_merkle_proof(hashes, i)
            assert verify_merkle_proof(hashes[i], proof, root), f"Proof failed for index {i}"

    def test_wrong_hash_fails_proof(self):
        hashes = [double_sha256(f"tx{i}".encode()) for i in range(4)]
        root = compute_merkle_root(hashes)
        proof = generate_merkle_proof(hashes, 0)
        wrong_hash = double_sha256(b"wrong")
        assert not verify_merkle_proof(wrong_hash, proof, root)


class TestMultiNodeSync:
    @pytest.mark.asyncio
    async def test_three_node_propagation(self):
        """Test block propagation across 3 nodes."""
        nodes = []
        blockchains = []

        for i in range(3):
            bc = Blockchain()
            mp = Mempool()
            node = P2PNode(bc, mp, "127.0.0.1", 0)
            await node.start()
            nodes.append(node)
            blockchains.append(bc)

        try:
            port0 = _get_port(nodes[0])
            port1 = _get_port(nodes[1])

            # Connect in a chain: 0 <-> 1 <-> 2
            await nodes[1].connect_to_peer("127.0.0.1", port0)
            await nodes[2].connect_to_peer("127.0.0.1", port1)
            await asyncio.sleep(0.2)

            # Mine on node 0
            priv, pub = generate_keypair()
            addr = derive_address(pub)
            block = mine_block_standalone(blockchains[0], addr)

            # Broadcast from node 0
            await nodes[0].broadcast_block(block)
            await asyncio.sleep(0.5)

            # Node 1 should have it
            assert blockchains[1].height == 1

            # Node 2 should also have it (via node 1 relay)
            await asyncio.sleep(0.5)
            assert blockchains[2].height == 1
        finally:
            for node in nodes:
                await node.stop()

    @pytest.mark.asyncio
    async def test_chain_info_matches_after_sync(self):
        """Two nodes should agree on chain state after syncing blocks."""
        bc1 = Blockchain()
        bc2 = Blockchain()
        mp1 = Mempool()
        mp2 = Mempool()

        node1 = P2PNode(bc1, mp1, "127.0.0.1", 0)
        node2 = P2PNode(bc2, mp2, "127.0.0.1", 0)

        await node1.start()
        await node2.start()
        port1 = _get_port(node1)

        try:
            # Connect first, then mine and broadcast
            await node2.connect_to_peer("127.0.0.1", port1)
            await asyncio.sleep(0.1)

            # Mine 3 blocks on node1 and broadcast each
            priv, pub = generate_keypair()
            addr = derive_address(pub)
            for _ in range(3):
                block = mine_block_standalone(bc1, addr)
                await node1.broadcast_block(block)
                await asyncio.sleep(0.2)

            await asyncio.sleep(0.3)

            assert bc2.height == 3
            assert bc2.tip.block_hash == bc1.tip.block_hash
        finally:
            await node1.stop()
            await node2.stop()
