"""Transaction data structures for ValensoCoin."""

from __future__ import annotations

import json
from dataclasses import dataclass, field

from valenso_coin.crypto.hashing import double_sha256
from valenso_coin.crypto.keys import sign, verify, public_key_from_private


@dataclass
class TxInput:
    tx_id: str          # hash of the transaction containing the UTXO
    output_index: int   # index within that transaction's outputs
    public_key: str = ""    # spender's public key
    signature: str = ""     # ECDSA signature


@dataclass
class TxOutput:
    amount: int         # in smallest units
    address: str        # recipient address (hash160 of public key)


@dataclass
class Transaction:
    inputs: list[TxInput] = field(default_factory=list)
    outputs: list[TxOutput] = field(default_factory=list)
    tx_id: str = ""
    is_coinbase: bool = False

    def to_dict(self) -> dict:
        return {
            "inputs": [
                {
                    "output_index": inp.output_index,
                    "public_key": inp.public_key,
                    "signature": inp.signature,
                    "tx_id": inp.tx_id,
                }
                for inp in self.inputs
            ],
            "is_coinbase": self.is_coinbase,
            "outputs": [
                {"address": out.address, "amount": out.amount}
                for out in self.outputs
            ],
            "tx_id": self.tx_id,
        }

    @classmethod
    def from_dict(cls, d: dict) -> Transaction:
        tx = cls(
            inputs=[
                TxInput(
                    tx_id=inp["tx_id"],
                    output_index=inp["output_index"],
                    public_key=inp.get("public_key", ""),
                    signature=inp.get("signature", ""),
                )
                for inp in d["inputs"]
            ],
            outputs=[
                TxOutput(amount=out["amount"], address=out["address"])
                for out in d["outputs"]
            ],
            tx_id=d.get("tx_id", ""),
            is_coinbase=d.get("is_coinbase", False),
        )
        return tx


def serialize_for_signing(tx: Transaction) -> str:
    """Canonical JSON serialization for signing (excludes signatures)."""
    obj = {
        "inputs": [
            {"output_index": inp.output_index, "tx_id": inp.tx_id}
            for inp in tx.inputs
        ],
        "is_coinbase": tx.is_coinbase,
        "outputs": [
            {"address": out.address, "amount": out.amount}
            for out in tx.outputs
        ],
    }
    return json.dumps(obj, sort_keys=True, separators=(",", ":"))


def compute_tx_id(tx: Transaction) -> str:
    """Compute the transaction ID as double-SHA256 of signing serialization."""
    data = serialize_for_signing(tx)
    return double_sha256(data.encode())


def create_coinbase_tx(address: str, reward: int, block_height: int) -> Transaction:
    """Create a coinbase transaction (mining reward)."""
    tx = Transaction(
        inputs=[TxInput(tx_id="0" * 64, output_index=block_height)],
        outputs=[TxOutput(amount=reward, address=address)],
        is_coinbase=True,
    )
    tx.tx_id = compute_tx_id(tx)
    return tx


def sign_transaction(tx: Transaction, private_key: str) -> Transaction:
    """Sign all inputs of a transaction with a single private key.

    Use sign_transaction_multi() when inputs belong to different keys.
    """
    pub = public_key_from_private(private_key)
    message = serialize_for_signing(tx).encode()
    sig = sign(private_key, message)

    for inp in tx.inputs:
        inp.public_key = pub
        inp.signature = sig

    tx.tx_id = compute_tx_id(tx)
    return tx


def sign_transaction_input(tx: Transaction, input_index: int, private_key: str) -> None:
    """Sign a single input of a transaction with the given private key."""
    pub = public_key_from_private(private_key)
    message = serialize_for_signing(tx).encode()
    sig = sign(private_key, message)

    tx.inputs[input_index].public_key = pub
    tx.inputs[input_index].signature = sig


def sign_transaction_multi(tx: Transaction, private_keys: list[str]) -> Transaction:
    """Sign each input with its corresponding private key.

    private_keys[i] is used to sign tx.inputs[i].
    """
    message = serialize_for_signing(tx).encode()

    for i, priv in enumerate(private_keys):
        pub = public_key_from_private(priv)
        sig = sign(priv, message)
        tx.inputs[i].public_key = pub
        tx.inputs[i].signature = sig

    tx.tx_id = compute_tx_id(tx)
    return tx


def verify_transaction_signatures(tx: Transaction) -> bool:
    """Verify that all input signatures are valid."""
    if tx.is_coinbase:
        return True

    message = serialize_for_signing(tx).encode()

    for inp in tx.inputs:
        if not inp.public_key or not inp.signature:
            return False
        if not verify(inp.public_key, message, inp.signature):
            return False
    return True
