#!/usr/bin/env python3
"""CLI entry point for running a ValensoCoin node."""

import asyncio
import logging

import click
from rich.console import Console
from rich.logging import RichHandler

from valenso_coin.constants import DEFAULT_PORT
from valenso_coin.core.blockchain import Blockchain
from valenso_coin.mining.mempool import Mempool
from valenso_coin.mining.miner import Miner
from valenso_coin.network.node import P2PNode
from valenso_coin.network.sync import ChainSyncer
from valenso_coin.storage.sqlite import SQLiteStorage
from valenso_coin.wallet.wallet import Wallet
from valenso_coin.api.routes import create_app

console = Console()


@click.command()
@click.option("--port", default=DEFAULT_PORT, help="Port to listen on")
@click.option("--host", default="0.0.0.0", help="Host to bind to")
@click.option("--db", default="valenso_coin.db", help="SQLite database path")
@click.option("--wallet-file", default="wallet.json", help="Wallet file path")
@click.option("--connect", multiple=True, help="Peer addresses to connect to (host:port)")
@click.option("--mine/--no-mine", default=False, help="Enable mining")
@click.option("--api-port", default=8000, help="REST API port")
@click.option("--log-level", default="INFO", help="Logging level")
def main(port, host, db, wallet_file, connect, mine, api_port, log_level):
    """Run a ValensoCoin full node."""
    logging.basicConfig(
        level=getattr(logging, log_level.upper()),
        format="%(message)s",
        handlers=[RichHandler(rich_tracebacks=True)],
    )

    console.print("[bold green]ValensoCoin Node[/bold green]")
    console.print(f"  Port: {port}")
    console.print(f"  Database: {db}")

    # Initialize components
    storage = SQLiteStorage(db)
    blockchain = Blockchain(storage=storage)
    mempool = Mempool()

    # Load or create wallet
    import os
    if os.path.exists(wallet_file):
        wallet = Wallet.load(wallet_file)
        console.print(f"  Wallet loaded: {wallet.primary_address}")
    else:
        wallet = Wallet()
        wallet.generate_address()
        wallet.save(wallet_file)
        console.print(f"  New wallet created: {wallet.primary_address}")

    console.print(f"  Chain height: {blockchain.height}")
    console.print(f"  Balance: {wallet.get_balance(blockchain.utxo_set)}")

    asyncio.run(_run_node(
        blockchain, mempool, wallet, host, port, connect, mine, api_port
    ))


async def _run_node(blockchain, mempool, wallet, host, port, connect_addrs, mine_enabled, api_port):
    """Async main loop for the node."""
    node = P2PNode(blockchain, mempool, host, port)
    await node.start()

    # Connect to seed peers
    for addr in connect_addrs:
        parts = addr.split(":")
        peer_host = parts[0]
        peer_port = int(parts[1]) if len(parts) > 1 else DEFAULT_PORT
        connected = await node.connect_to_peer(peer_host, peer_port)
        if connected:
            console.print(f"  Connected to {addr}")

    # Sync with peers
    syncer = ChainSyncer(blockchain)
    for peer in node.peers.values():
        if peer.best_height > blockchain.height:
            synced = await syncer.sync_with_peer(peer)
            console.print(f"  Synced {synced} blocks from {peer.node_id[:8]}")

    # Start API server
    import uvicorn
    app = create_app(blockchain=blockchain, mempool=mempool, miner_address=wallet.primary_address)

    config = uvicorn.Config(app, host="0.0.0.0", port=api_port, log_level="warning")
    server = uvicorn.Server(config)
    api_task = asyncio.ensure_future(server.serve())

    console.print(f"  API running on http://0.0.0.0:{api_port}")

    # Mining loop
    if mine_enabled:
        miner = Miner(blockchain, mempool, wallet.primary_address)
        console.print("  Mining enabled")
        asyncio.ensure_future(_mining_loop(miner, node, console))

    console.print("[bold green]Node is running. Press Ctrl+C to stop.[/bold green]")

    try:
        await asyncio.Event().wait()  # run forever
    except asyncio.CancelledError:
        pass
    finally:
        await node.stop()


async def _mining_loop(miner, node, console):
    """Background mining loop."""
    loop = asyncio.get_event_loop()
    while True:
        try:
            block = await loop.run_in_executor(None, miner.mine)
            console.print(f"  Mined block {block.block_hash[:16]}... height={len(miner.blockchain.chain) - 1}")
            await node.broadcast_block(block)
        except Exception as e:
            console.print(f"  Mining error: {e}")
        await asyncio.sleep(0.1)


if __name__ == "__main__":
    main()
