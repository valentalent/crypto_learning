"""Tests for P2P networking: protocol, handshake, propagation, sync."""

import asyncio

import pytest

from valenso_coin.constants import INITIAL_REWARD, PROTOCOL_VERSION, COINBASE_MATURITY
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
from valenso_coin.network.protocol import (
    Message,
    MessageType,
    make_handshake,
    make_handshake_ack,
    make_ping,
    make_pong,
    make_new_transaction,
    make_new_block,
    make_get_blocks,
    make_blocks,
    make_reject,
)
from valenso_coin.network.node import P2PNode


def _get_port(node: P2PNode) -> int:
    """Get the actual listening port from a started node (works with port 0)."""
    return node._server.sockets[0].getsockname()[1]


# ── Protocol ─────────────────────────────────────────────────────────────


class TestProtocol:
    def test_message_roundtrip(self):
        msg = make_handshake("node123", 9333, 42)
        data = msg.serialize()
        # Skip 4-byte length prefix
        restored = Message.deserialize(data[4:])
        assert restored.msg_type == MessageType.HANDSHAKE
        assert restored.payload["node_id"] == "node123"
        assert restored.payload["best_height"] == 42

    def test_ping_pong_roundtrip(self):
        ping = make_ping(12345)
        data = ping.serialize()
        restored = Message.deserialize(data[4:])
        assert restored.msg_type == MessageType.PING
        assert restored.payload["nonce"] == 12345

    def test_all_message_types_serialize(self):
        messages = [
            make_handshake("n1", 9333, 0),
            make_handshake_ack("n2", 5),
            make_ping(1),
            make_pong(1),
            make_new_transaction({"tx_id": "abc"}),
            make_new_block({"block_hash": "def"}),
            make_get_blocks(0, 10),
            make_blocks([{"block_hash": "ghi"}]),
            make_reject("bad block"),
        ]
        for msg in messages:
            data = msg.serialize()
            assert len(data) > 4
            restored = Message.deserialize(data[4:])
            assert restored.msg_type == msg.msg_type

    def test_handshake_payload(self):
        msg = make_handshake("mynode", 9333, 10)
        assert msg.payload["version"] == PROTOCOL_VERSION
        assert msg.payload["node_id"] == "mynode"
        assert msg.payload["listen_port"] == 9333
        assert msg.payload["best_height"] == 10

    def test_reject_message(self):
        msg = make_reject("invalid block hash")
        data = msg.serialize()
        restored = Message.deserialize(data[4:])
        assert restored.msg_type == MessageType.REJECT
        assert restored.payload["reason"] == "invalid block hash"


# ── Node Integration ─────────────────────────────────────────────────────


class TestNodeHandshake:
    @pytest.mark.asyncio
    async def test_two_nodes_connect(self):
        """Test that two nodes can handshake and connect."""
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
            connected = await node2.connect_to_peer("127.0.0.1", port1)
            assert connected
            await asyncio.sleep(0.1)
            assert node1.peer_count == 1
            assert node2.peer_count == 1
        finally:
            await node1.stop()
            await node2.stop()

    @pytest.mark.asyncio
    async def test_self_connection_rejected(self):
        """A node should not connect to itself."""
        bc = Blockchain()
        mp = Mempool()
        node = P2PNode(bc, mp, "127.0.0.1", 0)
        await node.start()
        port = _get_port(node)
        try:
            connected = await node.connect_to_peer("127.0.0.1", port)
            assert not connected
        finally:
            await node.stop()

    @pytest.mark.asyncio
    async def test_connect_to_nonexistent_peer(self):
        """Connecting to a port with no listener should return False."""
        bc = Blockchain()
        mp = Mempool()
        node = P2PNode(bc, mp, "127.0.0.1", 0)
        await node.start()
        try:
            connected = await node.connect_to_peer("127.0.0.1", 1)
            assert not connected
        finally:
            await node.stop()


class TestBlockPropagation:
    @pytest.mark.asyncio
    async def test_block_broadcast(self):
        """Test that a mined block propagates to connected peers."""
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
            await node2.connect_to_peer("127.0.0.1", port1)
            await asyncio.sleep(0.1)

            priv, pub = generate_keypair()
            addr = derive_address(pub)
            block = mine_block_standalone(bc1, addr)

            await node1.broadcast_block(block)
            await asyncio.sleep(0.5)

            assert bc2.height == 1
        finally:
            await node1.stop()
            await node2.stop()


class TestTransactionPropagation:
    @pytest.mark.asyncio
    async def test_tx_broadcast(self):
        """Test that a submitted transaction propagates to peers."""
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
            await node2.connect_to_peer("127.0.0.1", port1)
            await asyncio.sleep(0.1)

            priv, pub = generate_keypair()
            addr = derive_address(pub)

            # Mine COINBASE_MATURITY blocks on both chains so coinbase is mature
            for _ in range(COINBASE_MATURITY):
                mine_block_standalone(bc1, addr)
                mine_block_standalone(bc2, addr)

            block = bc1.chain[1]

            priv2, pub2 = generate_keypair()
            addr2 = derive_address(pub2)
            coinbase_tx = block.transactions[0]

            tx = Transaction(
                inputs=[TxInput(tx_id=coinbase_tx.tx_id, output_index=0)],
                outputs=[TxOutput(amount=INITIAL_REWARD, address=addr2)],
            )
            tx = sign_transaction(tx, priv)

            mp1.add_transaction(tx, bc1.utxo_set)
            await node1.broadcast_transaction(tx)
            await asyncio.sleep(0.5)

            assert mp2.size == 1
        finally:
            await node1.stop()
            await node2.stop()


class TestPeerDisconnection:
    @pytest.mark.asyncio
    async def test_peer_removed_after_disconnect(self):
        """After a peer disconnects, it should be removed from the peer list."""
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
            await node2.connect_to_peer("127.0.0.1", port1)
            await asyncio.sleep(0.1)
            assert node1.peer_count == 1

            # Stop node2 — node1 should eventually drop the peer
            await node2.stop()
            await asyncio.sleep(0.2)

            # Try to broadcast — this should clean up dead peers
            priv, pub = generate_keypair()
            addr = derive_address(pub)
            block = mine_block_standalone(bc1, addr)
            await node1.broadcast_block(block)
            await asyncio.sleep(0.1)

            assert node1.peer_count == 0
        finally:
            await node1.stop()
