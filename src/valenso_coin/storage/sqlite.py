"""SQLite storage backend for ValensoCoin."""

from __future__ import annotations

import json
import sqlite3
from typing import Optional

from valenso_coin.core.block import Block, BlockHeader
from valenso_coin.core.transaction import Transaction, TxInput, TxOutput
from valenso_coin.storage.base import ChainStorage


class SQLiteStorage(ChainStorage):
    """Persistent storage backed by SQLite."""

    def __init__(self, db_path: str = "valenso_coin.db") -> None:
        self.db_path = db_path
        self._conn = sqlite3.connect(db_path, check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._conn.execute("PRAGMA journal_mode=WAL")
        self._create_tables()

    def _create_tables(self) -> None:
        c = self._conn
        c.execute("""
            CREATE TABLE IF NOT EXISTS blocks (
                height INTEGER PRIMARY KEY,
                block_hash TEXT UNIQUE NOT NULL,
                header_json TEXT NOT NULL
            )
        """)
        c.execute("""
            CREATE TABLE IF NOT EXISTS transactions (
                tx_id TEXT PRIMARY KEY,
                block_hash TEXT NOT NULL,
                is_coinbase INTEGER NOT NULL,
                tx_index INTEGER NOT NULL
            )
        """)
        c.execute("""
            CREATE TABLE IF NOT EXISTS tx_inputs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                tx_id TEXT NOT NULL,
                ref_tx_id TEXT NOT NULL,
                output_index INTEGER NOT NULL,
                public_key TEXT,
                signature TEXT
            )
        """)
        c.execute("""
            CREATE TABLE IF NOT EXISTS tx_outputs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                tx_id TEXT NOT NULL,
                output_index INTEGER NOT NULL,
                amount INTEGER NOT NULL,
                address TEXT NOT NULL
            )
        """)
        c.execute("""
            CREATE TABLE IF NOT EXISTS utxo_set (
                tx_id TEXT NOT NULL,
                output_index INTEGER NOT NULL,
                amount INTEGER NOT NULL,
                address TEXT NOT NULL,
                PRIMARY KEY (tx_id, output_index)
            )
        """)
        c.execute("CREATE INDEX IF NOT EXISTS idx_tx_block ON transactions(block_hash)")
        c.execute("CREATE INDEX IF NOT EXISTS idx_utxo_addr ON utxo_set(address)")
        c.commit()

    def save_block(self, block: Block, height: int) -> None:
        c = self._conn
        header_json = json.dumps(block.header.to_dict(), sort_keys=True, separators=(",", ":"))
        c.execute(
            "INSERT OR REPLACE INTO blocks (height, block_hash, header_json) VALUES (?, ?, ?)",
            (height, block.block_hash, header_json),
        )

        for idx, tx in enumerate(block.transactions):
            c.execute(
                "INSERT OR REPLACE INTO transactions (tx_id, block_hash, is_coinbase, tx_index) VALUES (?, ?, ?, ?)",
                (tx.tx_id, block.block_hash, int(tx.is_coinbase), idx),
            )
            # Delete existing inputs/outputs before reinserting (idempotent re-save)
            c.execute("DELETE FROM tx_inputs WHERE tx_id = ?", (tx.tx_id,))
            c.execute("DELETE FROM tx_outputs WHERE tx_id = ?", (tx.tx_id,))
            for inp in tx.inputs:
                c.execute(
                    "INSERT INTO tx_inputs (tx_id, ref_tx_id, output_index, public_key, signature) VALUES (?, ?, ?, ?, ?)",
                    (tx.tx_id, inp.tx_id, inp.output_index, inp.public_key, inp.signature),
                )
            for oidx, out in enumerate(tx.outputs):
                c.execute(
                    "INSERT INTO tx_outputs (tx_id, output_index, amount, address) VALUES (?, ?, ?, ?)",
                    (tx.tx_id, oidx, out.amount, out.address),
                )
        c.commit()

    def _reconstruct_block(self, row) -> Block:
        """Reconstruct a Block from a blocks table row."""
        header = BlockHeader.from_dict(json.loads(row["header_json"]))
        block_hash = row["block_hash"]

        # Load transactions for this block
        tx_rows = self._conn.execute(
            "SELECT tx_id, is_coinbase, tx_index FROM transactions WHERE block_hash = ? ORDER BY tx_index",
            (block_hash,),
        ).fetchall()

        transactions = []
        for tr in tx_rows:
            tx_id = tr["tx_id"]

            inputs = []
            inp_rows = self._conn.execute(
                "SELECT ref_tx_id, output_index, public_key, signature FROM tx_inputs WHERE tx_id = ?",
                (tx_id,),
            ).fetchall()
            for ir in inp_rows:
                inputs.append(TxInput(
                    tx_id=ir["ref_tx_id"],
                    output_index=ir["output_index"],
                    public_key=ir["public_key"] or "",
                    signature=ir["signature"] or "",
                ))

            outputs = []
            out_rows = self._conn.execute(
                "SELECT output_index, amount, address FROM tx_outputs WHERE tx_id = ? ORDER BY output_index",
                (tx_id,),
            ).fetchall()
            for orw in out_rows:
                outputs.append(TxOutput(amount=orw["amount"], address=orw["address"]))

            transactions.append(Transaction(
                inputs=inputs,
                outputs=outputs,
                tx_id=tx_id,
                is_coinbase=bool(tr["is_coinbase"]),
            ))

        return Block(header=header, transactions=transactions, block_hash=block_hash)

    def get_block_by_hash(self, block_hash: str) -> Optional[Block]:
        row = self._conn.execute(
            "SELECT * FROM blocks WHERE block_hash = ?", (block_hash,)
        ).fetchone()
        if row:
            return self._reconstruct_block(row)
        return None

    def get_block_by_height(self, height: int) -> Optional[Block]:
        row = self._conn.execute(
            "SELECT * FROM blocks WHERE height = ?", (height,)
        ).fetchone()
        if row:
            return self._reconstruct_block(row)
        return None

    def get_chain_tip(self) -> Optional[Block]:
        h = self.get_chain_height()
        if h < 0:
            return None
        return self.get_block_by_height(h)

    def get_chain_height(self) -> int:
        row = self._conn.execute("SELECT MAX(height) as h FROM blocks").fetchone()
        if row and row["h"] is not None:
            return row["h"]
        return -1

    def get_transaction(self, tx_id: str) -> Optional[Transaction]:
        tr = self._conn.execute(
            "SELECT tx_id, is_coinbase FROM transactions WHERE tx_id = ?", (tx_id,)
        ).fetchone()
        if not tr:
            return None

        inputs = []
        for ir in self._conn.execute(
            "SELECT ref_tx_id, output_index, public_key, signature FROM tx_inputs WHERE tx_id = ?",
            (tx_id,),
        ).fetchall():
            inputs.append(TxInput(
                tx_id=ir["ref_tx_id"],
                output_index=ir["output_index"],
                public_key=ir["public_key"] or "",
                signature=ir["signature"] or "",
            ))

        outputs = []
        for orw in self._conn.execute(
            "SELECT output_index, amount, address FROM tx_outputs WHERE tx_id = ? ORDER BY output_index",
            (tx_id,),
        ).fetchall():
            outputs.append(TxOutput(amount=orw["amount"], address=orw["address"]))

        return Transaction(
            inputs=inputs, outputs=outputs,
            tx_id=tx_id, is_coinbase=bool(tr["is_coinbase"]),
        )

    def get_all_blocks(self) -> list[Block]:
        rows = self._conn.execute("SELECT * FROM blocks ORDER BY height").fetchall()
        return [self._reconstruct_block(r) for r in rows]

    def add_utxo(self, tx_id: str, output_index: int, amount: int, address: str) -> None:
        self._conn.execute(
            "INSERT OR REPLACE INTO utxo_set (tx_id, output_index, amount, address) VALUES (?, ?, ?, ?)",
            (tx_id, output_index, amount, address),
        )
        self._conn.commit()

    def remove_utxo(self, tx_id: str, output_index: int) -> None:
        self._conn.execute(
            "DELETE FROM utxo_set WHERE tx_id = ? AND output_index = ?",
            (tx_id, output_index),
        )
        self._conn.commit()

    def clear_utxos(self) -> None:
        self._conn.execute("DELETE FROM utxo_set")
        self._conn.commit()

    def get_utxo(self, tx_id: str, output_index: int) -> Optional[dict]:
        row = self._conn.execute(
            "SELECT * FROM utxo_set WHERE tx_id = ? AND output_index = ?",
            (tx_id, output_index),
        ).fetchone()
        if row:
            return dict(row)
        return None

    def get_utxos_for_address(self, address: str) -> list[dict]:
        rows = self._conn.execute(
            "SELECT * FROM utxo_set WHERE address = ?", (address,)
        ).fetchall()
        return [dict(r) for r in rows]

    def get_balance(self, address: str) -> int:
        row = self._conn.execute(
            "SELECT COALESCE(SUM(amount), 0) as bal FROM utxo_set WHERE address = ?",
            (address,),
        ).fetchone()
        return row["bal"]

    def close(self) -> None:
        self._conn.close()

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.close()
