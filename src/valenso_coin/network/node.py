"""P2P node for ValensoCoin."""

from __future__ import annotations

import asyncio
import logging
import secrets
import time

from valenso_coin.constants import MAX_PEERS, PING_INTERVAL, HANDSHAKE_TIMEOUT
from valenso_coin.core.blockchain import Blockchain, BlockchainError
from valenso_coin.core.block import Block
from valenso_coin.core.transaction import Transaction, verify_transaction_signatures
from valenso_coin.mining.mempool import Mempool
from valenso_coin.network.protocol import (
    Message,
    MessageType,
    read_message,
    write_message,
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

logger = logging.getLogger(__name__)


class Peer:
    """Represents a connected peer."""

    def __init__(
        self,
        reader: asyncio.StreamReader,
        writer: asyncio.StreamWriter,
        node_id: str = "",
        listen_port: int = 0,
        best_height: int = 0,
    ) -> None:
        self.reader = reader
        self.writer = writer
        self.node_id = node_id
        self.listen_port = listen_port
        self.best_height = best_height
        self.connected_at = time.time()
        self.last_ping = 0.0
        self.score = 100

    @property
    def address(self) -> str:
        addr = self.writer.get_extra_info("peername")
        if addr:
            return f"{addr[0]}:{addr[1]}"
        return "unknown"

    def close(self) -> None:
        if not self.writer.is_closing():
            self.writer.close()


class P2PNode:
    """Peer-to-peer network node for ValensoCoin."""

    def __init__(
        self,
        blockchain: Blockchain,
        mempool: Mempool,
        host: str = "0.0.0.0",
        port: int = 9333,
    ) -> None:
        self.blockchain = blockchain
        self.mempool = mempool
        self.host = host
        self.port = port
        self.node_id = secrets.token_hex(16)
        self.peers: dict[str, Peer] = {}
        self._server: asyncio.AbstractServer | None = None
        self._running = False
        self._tasks: list[asyncio.Task] = []

    @property
    def peer_count(self) -> int:
        return len(self.peers)

    async def start(self) -> None:
        """Start listening for incoming connections."""
        self._server = await asyncio.start_server(
            self._handle_incoming, self.host, self.port
        )
        self._running = True
        self._tasks.append(asyncio.ensure_future(self._keepalive_loop()))
        logger.info(f"Node {self.node_id[:8]} listening on {self.host}:{self.port}")

    async def stop(self) -> None:
        """Stop the node and disconnect all peers."""
        self._running = False
        for task in self._tasks:
            task.cancel()
        self._tasks.clear()

        for peer in list(self.peers.values()):
            peer.close()
        self.peers.clear()

        if self._server:
            self._server.close()
            await self._server.wait_closed()

    async def connect_to_peer(self, host: str, port: int) -> bool:
        """Initiate an outbound connection to a peer."""
        if self.peer_count >= MAX_PEERS:
            return False

        try:
            reader, writer = await asyncio.wait_for(
                asyncio.open_connection(host, port),
                timeout=HANDSHAKE_TIMEOUT,
            )
        except (ConnectionRefusedError, asyncio.TimeoutError, OSError):
            return False

        peer = Peer(reader, writer)

        # Send handshake
        hs = make_handshake(self.node_id, self.port, self.blockchain.height)
        await write_message(writer, hs)

        # Wait for ack
        try:
            msg = await asyncio.wait_for(read_message(reader), timeout=HANDSHAKE_TIMEOUT)
        except (asyncio.TimeoutError, asyncio.IncompleteReadError):
            writer.close()
            return False

        if not msg or msg.msg_type != MessageType.HANDSHAKE_ACK:
            writer.close()
            return False

        peer.node_id = msg.payload.get("node_id", "")
        peer.best_height = msg.payload.get("best_height", 0)

        if peer.node_id == self.node_id:
            writer.close()
            return False

        self.peers[peer.node_id] = peer
        self._tasks.append(asyncio.ensure_future(self._peer_loop(peer)))
        logger.info(f"Connected to peer {peer.node_id[:8]} at {host}:{port}")
        return True

    async def _handle_incoming(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        """Handle a new incoming connection."""
        if self.peer_count >= MAX_PEERS:
            writer.close()
            return

        peer = Peer(reader, writer)

        # Wait for handshake
        try:
            msg = await asyncio.wait_for(read_message(reader), timeout=HANDSHAKE_TIMEOUT)
        except (asyncio.TimeoutError, asyncio.IncompleteReadError):
            writer.close()
            return

        if not msg or msg.msg_type != MessageType.HANDSHAKE:
            writer.close()
            return

        peer.node_id = msg.payload.get("node_id", "")
        peer.listen_port = msg.payload.get("listen_port", 0)
        peer.best_height = msg.payload.get("best_height", 0)

        if peer.node_id == self.node_id or peer.node_id in self.peers:
            writer.close()
            return

        # Send ack
        ack = make_handshake_ack(self.node_id, self.blockchain.height)
        await write_message(writer, ack)

        self.peers[peer.node_id] = peer
        self._tasks.append(asyncio.ensure_future(self._peer_loop(peer)))
        logger.info(f"Accepted peer {peer.node_id[:8]} from {peer.address}")

    async def _peer_loop(self, peer: Peer) -> None:
        """Main message handling loop for a peer."""
        try:
            while self._running:
                try:
                    msg = await asyncio.wait_for(read_message(peer.reader), timeout=PING_INTERVAL * 2)
                except asyncio.TimeoutError:
                    break
                except asyncio.IncompleteReadError:
                    break

                if msg is None:
                    break

                await self._handle_message(peer, msg)
        except Exception as e:
            logger.debug(f"Peer {peer.node_id[:8]} error: {e}")
        finally:
            self.peers.pop(peer.node_id, None)
            peer.close()

    async def _handle_message(self, peer: Peer, msg: Message) -> None:
        """Dispatch a message to the appropriate handler."""
        handlers = {
            MessageType.PING: self._handle_ping,
            MessageType.PONG: self._handle_pong,
            MessageType.NEW_TRANSACTION: self._handle_new_transaction,
            MessageType.NEW_BLOCK: self._handle_new_block,
            MessageType.GET_BLOCKS: self._handle_get_blocks,
            MessageType.BLOCKS: self._handle_blocks,
        }
        handler = handlers.get(msg.msg_type)
        if handler:
            await handler(peer, msg)

    async def _handle_ping(self, peer: Peer, msg: Message) -> None:
        nonce = msg.payload.get("nonce", 0)
        await write_message(peer.writer, make_pong(nonce))

    async def _handle_pong(self, peer: Peer, msg: Message) -> None:
        peer.last_ping = time.time()

    async def _handle_new_transaction(self, peer: Peer, msg: Message) -> None:
        try:
            tx = Transaction.from_dict(msg.payload["transaction"])
        except (KeyError, ValueError):
            return

        if not verify_transaction_signatures(tx):
            return

        try:
            self.blockchain.validate_transaction(tx)
        except BlockchainError:
            return

        if self.mempool.add_transaction(tx, self.blockchain.utxo_set):
            await self.broadcast_transaction(tx, exclude=peer.node_id)

    async def _handle_new_block(self, peer: Peer, msg: Message) -> None:
        try:
            block = Block.from_dict(msg.payload["block"])
        except (KeyError, ValueError):
            return

        try:
            self.blockchain.add_block(block)
        except BlockchainError as e:
            logger.debug(f"Rejected block from {peer.node_id[:8]}: {e}")
            return

        # Remove confirmed txs from mempool
        confirmed = [tx.tx_id for tx in block.transactions[1:]]
        self.mempool.remove_confirmed(confirmed)

        # Remove conflicting txs
        for tx in block.transactions[1:]:
            self.mempool.remove_conflicting(tx)

        peer.best_height = max(peer.best_height, self.blockchain.height)
        await self.broadcast_block(block, exclude=peer.node_id)

    async def _handle_get_blocks(self, peer: Peer, msg: Message) -> None:
        start = msg.payload.get("start_height", 0)
        count = min(msg.payload.get("count", 10), 50)

        block_dicts = []
        for h in range(start, min(start + count, len(self.blockchain.chain))):
            block_dicts.append(self.blockchain.chain[h].to_dict())

        await write_message(peer.writer, make_blocks(block_dicts))

    async def _handle_blocks(self, peer: Peer, msg: Message) -> None:
        blocks = msg.payload.get("blocks", [])
        for bd in blocks:
            try:
                block = Block.from_dict(bd)
                self.blockchain.add_block(block)
            except BlockchainError:
                continue

    async def broadcast_transaction(self, tx: Transaction, exclude: str = "") -> None:
        """Broadcast a transaction to all connected peers."""
        msg = make_new_transaction(tx.to_dict())
        await self._broadcast(msg, exclude)

    async def broadcast_block(self, block: Block, exclude: str = "") -> None:
        """Broadcast a block to all connected peers."""
        msg = make_new_block(block.to_dict())
        await self._broadcast(msg, exclude)

    async def _broadcast(self, msg: Message, exclude: str = "") -> None:
        for pid, peer in list(self.peers.items()):
            if pid == exclude:
                continue
            try:
                await write_message(peer.writer, msg)
            except (ConnectionError, OSError):
                self.peers.pop(pid, None)
                peer.close()

    async def _keepalive_loop(self) -> None:
        """Periodically ping all peers."""
        while self._running:
            await asyncio.sleep(PING_INTERVAL)
            nonce = int(time.time())
            for pid, peer in list(self.peers.items()):
                try:
                    await write_message(peer.writer, make_ping(nonce))
                except (ConnectionError, OSError):
                    self.peers.pop(pid, None)
                    peer.close()
