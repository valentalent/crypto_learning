"""Tests for transactions: serialization, signing, coinbase."""

import json

from valenso_coin.constants import INITIAL_REWARD
from valenso_coin.crypto.keys import generate_keypair, derive_address
from valenso_coin.core.transaction import (
    TxInput,
    TxOutput,
    Transaction,
    serialize_for_signing,
    compute_tx_id,
    create_coinbase_tx,
    sign_transaction,
    verify_transaction_signatures,
)


class TestSerialization:
    def test_serialize_excludes_signatures(self):
        tx = Transaction(
            inputs=[TxInput(tx_id="a" * 64, output_index=0, public_key="pk", signature="sig")],
            outputs=[TxOutput(amount=100, address="addr")],
        )
        s = serialize_for_signing(tx)
        assert "sig" not in s
        assert "pk" not in s

    def test_serialize_deterministic(self):
        tx = Transaction(
            inputs=[TxInput(tx_id="b" * 64, output_index=1)],
            outputs=[TxOutput(amount=50, address="x" * 40)],
        )
        assert serialize_for_signing(tx) == serialize_for_signing(tx)

    def test_serialize_canonical_json(self):
        tx = Transaction(
            inputs=[TxInput(tx_id="c" * 64, output_index=0)],
            outputs=[TxOutput(amount=10, address="y" * 40)],
        )
        s = serialize_for_signing(tx)
        # No spaces after separators
        assert ": " not in s
        assert ", " not in s
        # Keys should be sorted
        parsed = json.loads(s)
        assert list(parsed.keys()) == sorted(parsed.keys())


class TestTxId:
    def test_compute_tx_id_format(self):
        tx = Transaction(
            inputs=[TxInput(tx_id="a" * 64, output_index=0)],
            outputs=[TxOutput(amount=100, address="addr")],
        )
        tx_id = compute_tx_id(tx)
        assert len(tx_id) == 64
        int(tx_id, 16)

    def test_different_txs_different_ids(self):
        tx1 = Transaction(
            inputs=[TxInput(tx_id="a" * 64, output_index=0)],
            outputs=[TxOutput(amount=100, address="addr1")],
        )
        tx2 = Transaction(
            inputs=[TxInput(tx_id="a" * 64, output_index=0)],
            outputs=[TxOutput(amount=200, address="addr2")],
        )
        assert compute_tx_id(tx1) != compute_tx_id(tx2)


class TestCoinbase:
    def test_coinbase_structure(self):
        addr = "a" * 40
        cb = create_coinbase_tx(addr, INITIAL_REWARD, 0)
        assert cb.is_coinbase
        assert len(cb.inputs) == 1
        assert cb.inputs[0].tx_id == "0" * 64
        assert cb.outputs[0].amount == INITIAL_REWARD
        assert cb.outputs[0].address == addr
        assert cb.tx_id != ""

    def test_different_heights_different_ids(self):
        addr = "b" * 40
        cb0 = create_coinbase_tx(addr, INITIAL_REWARD, 0)
        cb1 = create_coinbase_tx(addr, INITIAL_REWARD, 1)
        assert cb0.tx_id != cb1.tx_id


class TestSigning:
    def test_sign_and_verify(self):
        priv, pub = generate_keypair()
        addr = derive_address(pub)

        tx = Transaction(
            inputs=[TxInput(tx_id="d" * 64, output_index=0)],
            outputs=[TxOutput(amount=50, address=addr)],
        )
        signed = sign_transaction(tx, priv)
        assert signed.inputs[0].signature != ""
        assert signed.inputs[0].public_key == pub
        assert verify_transaction_signatures(signed)

    def test_tampered_fails_verification(self):
        priv, pub = generate_keypair()
        tx = Transaction(
            inputs=[TxInput(tx_id="e" * 64, output_index=0)],
            outputs=[TxOutput(amount=100, address="addr")],
        )
        signed = sign_transaction(tx, priv)
        # Tamper with output
        signed.outputs[0].amount = 999
        assert not verify_transaction_signatures(signed)

    def test_coinbase_always_verifies(self):
        cb = create_coinbase_tx("f" * 40, INITIAL_REWARD, 0)
        assert verify_transaction_signatures(cb)


class TestMultiInputOutput:
    def test_multiple_inputs(self):
        priv, pub = generate_keypair()
        tx = Transaction(
            inputs=[
                TxInput(tx_id="a" * 64, output_index=0),
                TxInput(tx_id="b" * 64, output_index=1),
            ],
            outputs=[TxOutput(amount=200, address="c" * 40)],
        )
        signed = sign_transaction(tx, priv)
        assert len(signed.inputs) == 2
        assert all(inp.signature != "" for inp in signed.inputs)
        assert verify_transaction_signatures(signed)

    def test_multiple_outputs(self):
        priv, pub = generate_keypair()
        tx = Transaction(
            inputs=[TxInput(tx_id="a" * 64, output_index=0)],
            outputs=[
                TxOutput(amount=50, address="b" * 40),
                TxOutput(amount=30, address="c" * 40),
                TxOutput(amount=20, address="d" * 40),
            ],
        )
        signed = sign_transaction(tx, priv)
        assert len(signed.outputs) == 3
        assert verify_transaction_signatures(signed)

    def test_multi_input_multi_output(self):
        priv, pub = generate_keypair()
        tx = Transaction(
            inputs=[
                TxInput(tx_id="a" * 64, output_index=0),
                TxInput(tx_id="b" * 64, output_index=0),
            ],
            outputs=[
                TxOutput(amount=70, address="c" * 40),
                TxOutput(amount=30, address="d" * 40),
            ],
        )
        tx_id = compute_tx_id(tx)
        assert len(tx_id) == 64
        signed = sign_transaction(tx, priv)
        assert verify_transaction_signatures(signed)


class TestTxIdStability:
    def test_tx_id_unchanged_after_signing(self):
        """tx_id should be the same before and after signing since signatures are excluded."""
        priv, pub = generate_keypair()
        tx = Transaction(
            inputs=[TxInput(tx_id="a" * 64, output_index=0)],
            outputs=[TxOutput(amount=100, address="b" * 40)],
        )
        id_before = compute_tx_id(tx)
        signed = sign_transaction(tx, priv)
        assert signed.tx_id == id_before

    def test_different_signatures_same_tx_id(self):
        """Two different keys signing the same tx structure should produce the same tx_id."""
        priv1, _ = generate_keypair()
        priv2, _ = generate_keypair()

        def make_tx():
            return Transaction(
                inputs=[TxInput(tx_id="a" * 64, output_index=0)],
                outputs=[TxOutput(amount=100, address="b" * 40)],
            )

        signed1 = sign_transaction(make_tx(), priv1)
        signed2 = sign_transaction(make_tx(), priv2)
        assert signed1.tx_id == signed2.tx_id


class TestVerificationEdgeCases:
    def test_missing_signature_fails(self):
        tx = Transaction(
            inputs=[TxInput(tx_id="a" * 64, output_index=0, public_key="ab" * 64, signature="")],
            outputs=[TxOutput(amount=100, address="b" * 40)],
        )
        assert not verify_transaction_signatures(tx)

    def test_missing_public_key_fails(self):
        priv, pub = generate_keypair()
        tx = Transaction(
            inputs=[TxInput(tx_id="a" * 64, output_index=0)],
            outputs=[TxOutput(amount=100, address="b" * 40)],
        )
        signed = sign_transaction(tx, priv)
        signed.inputs[0].public_key = ""
        assert not verify_transaction_signatures(signed)


class TestRoundtrip:
    def test_to_dict_from_dict(self):
        priv, pub = generate_keypair()
        tx = Transaction(
            inputs=[TxInput(tx_id="a" * 64, output_index=0)],
            outputs=[TxOutput(amount=100, address="b" * 40)],
        )
        tx = sign_transaction(tx, priv)

        d = tx.to_dict()
        restored = Transaction.from_dict(d)
        assert restored.tx_id == tx.tx_id
        assert restored.inputs[0].signature == tx.inputs[0].signature
        assert restored.outputs[0].amount == tx.outputs[0].amount

    def test_roundtrip_multi_input_output(self):
        priv, pub = generate_keypair()
        tx = Transaction(
            inputs=[
                TxInput(tx_id="a" * 64, output_index=0),
                TxInput(tx_id="b" * 64, output_index=1),
            ],
            outputs=[
                TxOutput(amount=50, address="c" * 40),
                TxOutput(amount=30, address="d" * 40),
            ],
        )
        tx = sign_transaction(tx, priv)
        d = tx.to_dict()
        restored = Transaction.from_dict(d)
        assert len(restored.inputs) == 2
        assert len(restored.outputs) == 2
        assert restored.tx_id == tx.tx_id

    def test_roundtrip_coinbase(self):
        cb = create_coinbase_tx("a" * 40, INITIAL_REWARD, 5)
        d = cb.to_dict()
        restored = Transaction.from_dict(d)
        assert restored.is_coinbase
        assert restored.tx_id == cb.tx_id
        assert restored.outputs[0].amount == INITIAL_REWARD
