"""FastAPI REST API for ValensoCoin."""

from __future__ import annotations

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel

from valenso_coin.api.dashboard import setup_dashboard
from valenso_coin.core.blockchain import Blockchain, BlockchainError
from valenso_coin.core.transaction import Transaction, verify_transaction_signatures
from valenso_coin.mining.mempool import Mempool
from valenso_coin.mining.miner import Miner


class TxSubmitRequest(BaseModel):
    transaction: dict


class MineRequest(BaseModel):
    miner_address: str


def create_app(
    blockchain: Blockchain | None = None,
    mempool: Mempool | None = None,
    miner_address: str = "",
) -> FastAPI:
    """Create the FastAPI application with injected dependencies."""
    app = FastAPI(title="ValensoCoin API", version="0.1.0")

    bc = blockchain or Blockchain()
    mp = mempool or Mempool()

    @app.get("/chain/info")
    def chain_info():
        return {
            "height": bc.height,
            "tip_hash": bc.tip.block_hash,
            "difficulty_target": hex(bc.tip.header.difficulty_target),
            "total_work": bc.get_chain_work(),
        }

    @app.get("/block/{block_hash}")
    def get_block(block_hash: str):
        block = bc.get_block_by_hash(block_hash)
        if not block:
            raise HTTPException(404, "Block not found")
        return block.to_dict()

    @app.get("/block/height/{height}")
    def get_block_by_height(height: int):
        block = bc.get_block_by_height(height)
        if not block:
            raise HTTPException(404, "Block not found")
        return block.to_dict()

    @app.get("/blocks")
    def get_blocks(start: int = 0, limit: int = 10):
        blocks = []
        for h in range(start, min(start + limit, len(bc.chain))):
            blocks.append(bc.chain[h].to_dict())
        return {"blocks": blocks, "total": len(bc.chain)}

    @app.get("/tx/{tx_id}")
    def get_transaction(tx_id: str):
        tx = bc.get_transaction(tx_id)
        if not tx:
            raise HTTPException(404, "Transaction not found")
        return tx.to_dict()

    @app.get("/address/{address}/balance")
    def get_balance(address: str):
        balance = bc.utxo_set.get_balance(address)
        return {"address": address, "balance": balance}

    @app.get("/address/{address}/utxos")
    def get_utxos(address: str):
        utxos = bc.utxo_set.get_utxos_for_address(address)
        return {
            "address": address,
            "utxos": [
                {
                    "tx_id": u.tx_id,
                    "output_index": u.output_index,
                    "amount": u.amount,
                }
                for u in utxos
            ],
        }

    @app.get("/mempool")
    def get_mempool():
        txs = mp.get_all()
        return {
            "size": mp.size,
            "transactions": [tx.to_dict() for tx in txs],
        }

    @app.post("/tx/submit")
    def submit_transaction(req: TxSubmitRequest):
        try:
            tx = Transaction.from_dict(req.transaction)
        except (KeyError, ValueError) as e:
            raise HTTPException(400, f"Invalid transaction format: {e}")

        if not verify_transaction_signatures(tx):
            raise HTTPException(400, "Invalid transaction signatures")

        try:
            bc.validate_transaction(tx)
        except BlockchainError as e:
            raise HTTPException(400, str(e))

        if not mp.add_transaction(tx, bc.utxo_set):
            raise HTTPException(400, "Transaction rejected by mempool (duplicate or double-spend)")

        return {"tx_id": tx.tx_id, "status": "accepted"}

    @app.post("/mine")
    def mine_block(req: MineRequest):
        miner = Miner(bc, mp, req.miner_address)
        try:
            block = miner.mine()
        except BlockchainError as e:
            raise HTTPException(500, f"Mining failed: {e}")

        return {
            "block_hash": block.block_hash,
            "height": bc.height,
            "transactions": len(block.transactions),
        }

    setup_dashboard(app, miner_address)

    return app
