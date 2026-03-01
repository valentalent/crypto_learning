"""Wallet for ValensoCoin — keypair management and transaction creation."""

from __future__ import annotations

import json
import os
from dataclasses import dataclass, field

from valenso_coin.crypto.keys import generate_keypair, derive_address, public_key_from_private
from valenso_coin.core.transaction import (
    Transaction,
    TxInput,
    TxOutput,
    sign_transaction_multi,
    compute_tx_id,
)
from valenso_coin.core.utxo import UTXOSet, UTXO


class InsufficientBalanceError(Exception):
    pass


class Wallet:
    """Simple HD-like wallet managing multiple keypairs."""

    def __init__(self) -> None:
        self.keypairs: list[tuple[str, str]] = []  # (private_key, public_key)
        self.addresses: list[str] = []

    def generate_address(self) -> str:
        """Generate a new keypair and return the address."""
        priv, pub = generate_keypair()
        self.keypairs.append((priv, pub))
        addr = derive_address(pub)
        self.addresses.append(addr)
        return addr

    @property
    def primary_address(self) -> str:
        if not self.addresses:
            self.generate_address()
        return self.addresses[0]

    @property
    def primary_private_key(self) -> str:
        if not self.keypairs:
            self.generate_address()
        return self.keypairs[0][0]

    def get_private_key_for_address(self, address: str) -> str | None:
        for priv, pub in self.keypairs:
            if derive_address(pub) == address:
                return priv
        return None

    def get_balance(self, utxo_set: UTXOSet) -> int:
        """Get total balance across all wallet addresses."""
        total = 0
        for addr in self.addresses:
            total += utxo_set.get_balance(addr)
        return total

    def get_all_utxos(self, utxo_set: UTXOSet) -> list[UTXO]:
        """Get all UTXOs belonging to this wallet."""
        utxos = []
        for addr in self.addresses:
            utxos.extend(utxo_set.get_utxos_for_address(addr))
        return utxos

    def create_transaction(
        self,
        recipient_address: str,
        amount: int,
        utxo_set: UTXOSet,
        fee: int = 0,
    ) -> Transaction:
        """Create and sign a transaction sending `amount` to `recipient_address`."""
        needed = amount + fee
        selected_utxos: list[UTXO] = []
        collected = 0

        # Simple UTXO selection: iterate until we have enough
        for utxo in self.get_all_utxos(utxo_set):
            selected_utxos.append(utxo)
            collected += utxo.amount
            if collected >= needed:
                break

        if collected < needed:
            raise InsufficientBalanceError(
                f"Need {needed} but only have {collected}"
            )

        # Build inputs
        inputs = []
        for utxo in selected_utxos:
            inputs.append(TxInput(tx_id=utxo.tx_id, output_index=utxo.output_index))

        # Build outputs
        outputs = [TxOutput(amount=amount, address=recipient_address)]

        change = collected - needed
        if change > 0:
            outputs.append(TxOutput(amount=change, address=self.primary_address))

        tx = Transaction(inputs=inputs, outputs=outputs)

        # Collect the private key for each input based on the UTXO it spends
        private_keys = []
        for inp in tx.inputs:
            utxo = utxo_set.get(inp.tx_id, inp.output_index)
            priv = self.get_private_key_for_address(utxo.address)
            private_keys.append(priv)

        tx = sign_transaction_multi(tx, private_keys)
        return tx

    def save(self, filepath: str) -> None:
        """Save wallet to a JSON file."""
        data = {
            "keypairs": [
                {"private_key": priv, "public_key": pub}
                for priv, pub in self.keypairs
            ],
        }
        with open(filepath, "w") as f:
            json.dump(data, f, indent=2)

    @classmethod
    def load(cls, filepath: str) -> Wallet:
        """Load wallet from a JSON file."""
        with open(filepath) as f:
            data = json.load(f)

        wallet = cls()
        for kp in data["keypairs"]:
            priv = kp["private_key"]
            pub = kp["public_key"]
            wallet.keypairs.append((priv, pub))
            wallet.addresses.append(derive_address(pub))
        return wallet
