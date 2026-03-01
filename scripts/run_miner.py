#!/usr/bin/env python3
"""Standalone mining script for ValensoCoin."""

import time

import click
from rich.console import Console
from rich.table import Table

from valenso_coin.constants import COIN
from valenso_coin.core.blockchain import Blockchain
from valenso_coin.mining.miner import mine_block_standalone
from valenso_coin.mining.difficulty import target_to_difficulty
from valenso_coin.storage.sqlite import SQLiteStorage
from valenso_coin.wallet.wallet import Wallet

console = Console()


@click.command()
@click.option("--db", default="valenso_coin.db", help="SQLite database path")
@click.option("--wallet-file", default="wallet.json", help="Wallet file path")
@click.option("--blocks", default=10, help="Number of blocks to mine")
def main(db, wallet_file, blocks):
    """Mine blocks on the ValensoCoin blockchain."""
    import os

    storage = SQLiteStorage(db)
    blockchain = Blockchain(storage=storage)

    if os.path.exists(wallet_file):
        wallet = Wallet.load(wallet_file)
    else:
        wallet = Wallet()
        wallet.generate_address()
        wallet.save(wallet_file)

    addr = wallet.primary_address
    console.print(f"[bold green]ValensoCoin Miner[/bold green]")
    console.print(f"  Miner address: {addr}")
    console.print(f"  Starting height: {blockchain.height}")
    console.print(f"  Mining {blocks} blocks...\n")

    for i in range(blocks):
        start = time.time()
        block = mine_block_standalone(blockchain, addr)
        elapsed = time.time() - start

        difficulty = target_to_difficulty(block.header.difficulty_target)
        balance = blockchain.utxo_set.get_balance(addr)

        console.print(
            f"  Block {blockchain.height:>4} | "
            f"hash={block.block_hash[:16]}... | "
            f"nonce={block.header.nonce:>8} | "
            f"time={elapsed:.2f}s | "
            f"difficulty={difficulty:.4f} | "
            f"balance={balance / COIN:.2f} VC"
        )

    console.print(f"\n[bold green]Done![/bold green] Final height: {blockchain.height}")
    console.print(f"  Balance: {blockchain.utxo_set.get_balance(addr) / COIN:.2f} VC")
    storage.close()


if __name__ == "__main__":
    main()
