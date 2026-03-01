"""P2P network protocol for ValensoCoin — message types and serialization."""

from __future__ import annotations

import json
import struct
from dataclasses import dataclass, field
from enum import Enum, auto
from typing import Any

from valenso_coin.constants import PROTOCOL_VERSION


class MessageType(Enum):
    HANDSHAKE = "handshake"
    HANDSHAKE_ACK = "handshake_ack"
    PING = "ping"
    PONG = "pong"
    NEW_TRANSACTION = "new_transaction"
    NEW_BLOCK = "new_block"
    GET_BLOCKS = "get_blocks"
    BLOCKS = "blocks"
    GET_HEADERS = "get_headers"
    HEADERS = "headers"
    GET_DATA = "get_data"
    REJECT = "reject"


@dataclass
class Message:
    msg_type: MessageType
    payload: dict = field(default_factory=dict)

    def serialize(self) -> bytes:
        """Serialize to length-prefixed JSON bytes."""
        obj = {
            "type": self.msg_type.value,
            "payload": self.payload,
        }
        data = json.dumps(obj, sort_keys=True, separators=(",", ":")).encode()
        length_prefix = struct.pack("!I", len(data))
        return length_prefix + data

    @classmethod
    def deserialize(cls, data: bytes) -> Message:
        """Deserialize from JSON bytes (without length prefix)."""
        obj = json.loads(data.decode())
        return cls(
            msg_type=MessageType(obj["type"]),
            payload=obj.get("payload", {}),
        )


async def read_message(reader) -> Message | None:
    """Read a length-prefixed message from an asyncio StreamReader."""
    length_bytes = await reader.readexactly(4)
    length = struct.unpack("!I", length_bytes)[0]

    if length > 10_000_000:  # 10 MB max message
        return None

    data = await reader.readexactly(length)
    return Message.deserialize(data)


async def write_message(writer, message: Message) -> None:
    """Write a length-prefixed message to an asyncio StreamWriter."""
    writer.write(message.serialize())
    await writer.drain()


# ── Message factories ────────────────────────────────────────────────────


def make_handshake(node_id: str, listen_port: int, best_height: int) -> Message:
    return Message(MessageType.HANDSHAKE, {
        "version": PROTOCOL_VERSION,
        "node_id": node_id,
        "listen_port": listen_port,
        "best_height": best_height,
    })


def make_handshake_ack(node_id: str, best_height: int) -> Message:
    return Message(MessageType.HANDSHAKE_ACK, {
        "version": PROTOCOL_VERSION,
        "node_id": node_id,
        "best_height": best_height,
    })


def make_ping(nonce: int) -> Message:
    return Message(MessageType.PING, {"nonce": nonce})


def make_pong(nonce: int) -> Message:
    return Message(MessageType.PONG, {"nonce": nonce})


def make_new_transaction(tx_dict: dict) -> Message:
    return Message(MessageType.NEW_TRANSACTION, {"transaction": tx_dict})


def make_new_block(block_dict: dict) -> Message:
    return Message(MessageType.NEW_BLOCK, {"block": block_dict})


def make_get_blocks(start_height: int, count: int = 10) -> Message:
    return Message(MessageType.GET_BLOCKS, {"start_height": start_height, "count": count})


def make_blocks(blocks: list[dict]) -> Message:
    return Message(MessageType.BLOCKS, {"blocks": blocks})


def make_reject(reason: str) -> Message:
    return Message(MessageType.REJECT, {"reason": reason})
