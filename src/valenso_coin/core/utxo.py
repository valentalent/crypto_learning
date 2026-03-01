"""UTXO (Unspent Transaction Output) set management for ValensoCoin."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Optional

from valenso_coin.core.transaction import Transaction, TxOutput


@dataclass(frozen=True)
class UTXOKey:
    """Unique identifier for a UTXO: (tx_id, output_index)."""
    tx_id: str
    output_index: int


@dataclass
class UTXO:
    """A single unspent transaction output."""
    tx_id: str
    output_index: int
    amount: int
    address: str


class UTXOSet:
    """In-memory set of unspent transaction outputs."""

    def __init__(self) -> None:
        self._utxos: dict[UTXOKey, UTXO] = {}

    def add(self, tx_id: str, output_index: int, output: TxOutput) -> None:
        key = UTXOKey(tx_id, output_index)
        self._utxos[key] = UTXO(
            tx_id=tx_id,
            output_index=output_index,
            amount=output.amount,
            address=output.address,
        )

    def spend(self, tx_id: str, output_index: int) -> Optional[UTXO]:
        key = UTXOKey(tx_id, output_index)
        return self._utxos.pop(key, None)

    def get(self, tx_id: str, output_index: int) -> Optional[UTXO]:
        return self._utxos.get(UTXOKey(tx_id, output_index))

    def has(self, tx_id: str, output_index: int) -> bool:
        return UTXOKey(tx_id, output_index) in self._utxos

    def get_balance(self, address: str) -> int:
        return sum(u.amount for u in self._utxos.values() if u.address == address)

    def get_utxos_for_address(self, address: str) -> list[UTXO]:
        return [u for u in self._utxos.values() if u.address == address]

    def apply_transaction(self, tx: Transaction) -> None:
        """Apply a transaction: spend inputs, create outputs."""
        if not tx.is_coinbase:
            for inp in tx.inputs:
                self.spend(inp.tx_id, inp.output_index)

        for idx, out in enumerate(tx.outputs):
            self.add(tx.tx_id, idx, out)

    def copy(self) -> UTXOSet:
        new = UTXOSet()
        new._utxos = dict(self._utxos)
        return new

    def __len__(self) -> int:
        return len(self._utxos)

    def all_utxos(self) -> list[UTXO]:
        return list(self._utxos.values())
