"""Transaction mempool for ValensoCoin."""

from __future__ import annotations

from valenso_coin.core.transaction import Transaction
from valenso_coin.core.utxo import UTXOSet


class Mempool:
    """Pool of unconfirmed transactions waiting to be mined."""

    def __init__(self) -> None:
        self._txs: dict[str, Transaction] = {}  # tx_id -> Transaction
        self._spent_utxos: set[tuple[str, int]] = set()  # (tx_id, output_index) already spent in mempool

    @property
    def size(self) -> int:
        return len(self._txs)

    def get_all(self) -> list[Transaction]:
        return list(self._txs.values())

    def get(self, tx_id: str) -> Transaction | None:
        return self._txs.get(tx_id)

    def add_transaction(self, tx: Transaction, utxo_set: UTXOSet) -> bool:
        """Add a transaction to the mempool.

        Returns True if added, False if rejected (duplicate or double-spend).
        """
        if tx.tx_id in self._txs:
            return False

        if tx.is_coinbase:
            return False

        # Double-spend check against other mempool txs
        for inp in tx.inputs:
            key = (inp.tx_id, inp.output_index)
            if key in self._spent_utxos:
                return False
            # Also check UTXO exists
            if not utxo_set.has(inp.tx_id, inp.output_index):
                return False

        # Track spent UTXOs
        for inp in tx.inputs:
            self._spent_utxos.add((inp.tx_id, inp.output_index))

        self._txs[tx.tx_id] = tx
        return True

    def remove_confirmed(self, tx_ids: list[str]) -> None:
        """Remove transactions that have been confirmed in a block."""
        for tx_id in tx_ids:
            tx = self._txs.pop(tx_id, None)
            if tx:
                for inp in tx.inputs:
                    self._spent_utxos.discard((inp.tx_id, inp.output_index))

    def remove_conflicting(self, tx: Transaction) -> None:
        """Remove any mempool transactions that conflict with the given tx."""
        conflicting_ids = []
        for inp in tx.inputs:
            key = (inp.tx_id, inp.output_index)
            # Find mempool txs that spend the same UTXO
            for mtx_id, mtx in self._txs.items():
                for minp in mtx.inputs:
                    if (minp.tx_id, minp.output_index) == key:
                        conflicting_ids.append(mtx_id)

        for tx_id in set(conflicting_ids):
            removed = self._txs.pop(tx_id, None)
            if removed:
                for inp in removed.inputs:
                    self._spent_utxos.discard((inp.tx_id, inp.output_index))

    def calculate_fee(self, tx: Transaction, utxo_set: UTXOSet) -> int:
        """Calculate the fee of a transaction."""
        input_total = 0
        for inp in tx.inputs:
            utxo = utxo_set.get(inp.tx_id, inp.output_index)
            if utxo:
                input_total += utxo.amount
        output_total = sum(out.amount for out in tx.outputs)
        return max(0, input_total - output_total)

    def select_transactions(self, utxo_set: UTXOSet, max_count: int) -> list[Transaction]:
        """Select transactions for a block, sorted by fee rate (highest first)."""
        txs_with_fee = []
        for tx in self._txs.values():
            fee = self.calculate_fee(tx, utxo_set)
            # Rough size estimate: number of inputs + outputs
            size = len(tx.inputs) + len(tx.outputs)
            fee_rate = fee / max(size, 1)
            txs_with_fee.append((fee_rate, tx))

        txs_with_fee.sort(key=lambda x: x[0], reverse=True)
        return [tx for _, tx in txs_with_fee[:max_count]]
