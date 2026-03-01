"""Chain synchronization for ValensoCoin — initial block download and reorg handling."""

from __future__ import annotations

import asyncio
import logging

from valenso_coin.core.blockchain import Blockchain, BlockchainError
from valenso_coin.core.block import Block
from valenso_coin.network.protocol import (
    read_message,
    write_message,
    make_get_blocks,
    MessageType,
)
from valenso_coin.network.node import Peer

logger = logging.getLogger(__name__)

SYNC_BATCH_SIZE = 10


class ChainSyncer:
    """Handles initial block download and chain synchronization."""

    def __init__(self, blockchain: Blockchain) -> None:
        self.blockchain = blockchain

    async def sync_with_peer(self, peer: Peer) -> int:
        """Download blocks from a peer to catch up. Returns number of blocks synced."""
        synced = 0
        current_height = self.blockchain.height

        if peer.best_height <= current_height:
            return 0

        while current_height < peer.best_height:
            start = current_height + 1
            count = min(SYNC_BATCH_SIZE, peer.best_height - current_height)

            request = make_get_blocks(start, count)
            await write_message(peer.writer, request)

            try:
                msg = await asyncio.wait_for(read_message(peer.reader), timeout=30)
            except (asyncio.TimeoutError, asyncio.IncompleteReadError):
                logger.warning(f"Sync timeout with peer {peer.node_id[:8]}")
                break

            if not msg or msg.msg_type != MessageType.BLOCKS:
                break

            blocks_data = msg.payload.get("blocks", [])
            if not blocks_data:
                break

            for bd in blocks_data:
                try:
                    block = Block.from_dict(bd)
                    self.blockchain.add_block(block)
                    synced += 1
                    current_height = self.blockchain.height
                except BlockchainError as e:
                    logger.debug(f"Sync block rejected: {e}")
                    return synced

        logger.info(f"Synced {synced} blocks from peer {peer.node_id[:8]}")
        return synced

    def find_common_ancestor(self, peer_hashes: list[str]) -> int:
        """Find the highest block height that matches between our chain and peer's hash list.

        peer_hashes: list of block hashes from the peer, index = height.
        Returns the height of the common ancestor, or -1 if no match.
        """
        for h in range(min(len(peer_hashes), len(self.blockchain.chain)) - 1, -1, -1):
            if self.blockchain.chain[h].block_hash == peer_hashes[h]:
                return h
        return -1

    async def handle_reorg(self, peer: Peer, fork_height: int) -> bool:
        """Handle a chain reorganization from fork_height.

        This is a simplified reorg: we rebuild from the fork point.
        Returns True if reorg was successful.
        """
        # For a real implementation we'd need to:
        # 1. Save the current chain tip
        # 2. Roll back to fork_height
        # 3. Download and apply the new chain
        # 4. If the new chain has more work, keep it; otherwise roll back

        # For now, we only support reorgs where the peer's chain is longer
        # and we can get all blocks from the fork point
        logger.info(f"Attempting reorg from height {fork_height}")

        request = make_get_blocks(fork_height + 1, peer.best_height - fork_height)
        await write_message(peer.writer, request)

        try:
            msg = await asyncio.wait_for(read_message(peer.reader), timeout=30)
        except (asyncio.TimeoutError, asyncio.IncompleteReadError):
            return False

        if not msg or msg.msg_type != MessageType.BLOCKS:
            return False

        new_blocks = []
        for bd in msg.payload.get("blocks", []):
            try:
                new_blocks.append(Block.from_dict(bd))
            except (KeyError, ValueError):
                return False

        if not new_blocks:
            return False

        # Try to apply the new blocks
        applied = 0
        for block in new_blocks:
            try:
                self.blockchain.add_block(block)
                applied += 1
            except BlockchainError as e:
                logger.debug(f"Reorg block rejected: {e}")
                break

        logger.info(f"Reorg applied {applied} blocks")
        return applied > 0
