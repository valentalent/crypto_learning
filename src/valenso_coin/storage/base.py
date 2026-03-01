"""Abstract base class for chain storage backends."""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Optional

from valenso_coin.core.block import Block
from valenso_coin.core.transaction import Transaction


class ChainStorage(ABC):
    """Abstract storage interface for the blockchain."""

    @abstractmethod
    def save_block(self, block: Block, height: int) -> None:
        ...

    @abstractmethod
    def get_block_by_hash(self, block_hash: str) -> Optional[Block]:
        ...

    @abstractmethod
    def get_block_by_height(self, height: int) -> Optional[Block]:
        ...

    @abstractmethod
    def get_chain_tip(self) -> Optional[Block]:
        ...

    @abstractmethod
    def get_chain_height(self) -> int:
        ...

    @abstractmethod
    def get_transaction(self, tx_id: str) -> Optional[Transaction]:
        ...

    @abstractmethod
    def get_all_blocks(self) -> list[Block]:
        ...

    # UTXO operations
    @abstractmethod
    def add_utxo(self, tx_id: str, output_index: int, amount: int, address: str) -> None:
        ...

    @abstractmethod
    def remove_utxo(self, tx_id: str, output_index: int) -> None:
        ...

    @abstractmethod
    def clear_utxos(self) -> None:
        ...

    @abstractmethod
    def get_utxo(self, tx_id: str, output_index: int) -> Optional[dict]:
        ...

    @abstractmethod
    def get_utxos_for_address(self, address: str) -> list[dict]:
        ...

    @abstractmethod
    def get_balance(self, address: str) -> int:
        ...
