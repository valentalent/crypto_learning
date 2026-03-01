# Brainstorming: Building a Cryptocurrency from Scratch in Python

## 1. Core Concepts — What Makes a Cryptocurrency Work

A cryptocurrency is a decentralized digital ledger where **trust is replaced by math**. The fundamental pillars:

- **Cryptographic hashing** — One-way functions (SHA-256) that produce fixed-size fingerprints of data. Any change to input completely changes the output (avalanche effect). Used to link blocks, verify integrity, and power proof-of-work.
- **Digital signatures** — Elliptic Curve Digital Signature Algorithm (ECDSA) over `secp256k1`. Proves ownership of funds without revealing the private key. Every transaction must be signed by the sender.
- **Distributed consensus** — How nodes agree on the "true" state of the ledger without a central authority. Proof of Work is the classic mechanism: expend computational energy to earn the right to append a block.
- **Immutability** — Each block contains the hash of the previous block, forming a chain. Altering a past block invalidates every subsequent block, making retroactive tampering computationally infeasible.
- **Decentralization** — No single point of failure or control. Achieved through peer-to-peer networking where every node holds a full copy of the chain and independently validates everything.

### The Trust Model

Traditional finance: "I trust the bank to track my balance correctly."
Cryptocurrency: "I can verify every transaction myself using math. No trust required."

This is the fundamental shift. Every design decision flows from this principle — if a component requires trusting a third party, we've broken the model.

---

## 2. Data Structures

### 2.1 Block Structure

```python
import hashlib
import time
from dataclasses import dataclass, field
from typing import List

@dataclass
class BlockHeader:
    version: int                  # Protocol version for future upgrades
    previous_hash: str            # SHA-256 hash of the previous block header
    merkle_root: str              # Root of the Merkle tree of transactions
    timestamp: int                # Unix timestamp — when miner started working on block
    difficulty_target: int        # Compact representation of the target hash threshold
    nonce: int                    # The value miners iterate to find a valid hash

    def serialize(self) -> bytes:
        """Serialize header fields for hashing. Order matters and must be deterministic."""
        return (
            self.version.to_bytes(4, 'big')
            + bytes.fromhex(self.previous_hash)
            + bytes.fromhex(self.merkle_root)
            + self.timestamp.to_bytes(4, 'big')
            + self.difficulty_target.to_bytes(4, 'big')
            + self.nonce.to_bytes(4, 'big')
        )

    def hash(self) -> str:
        """Double SHA-256, same as Bitcoin."""
        first = hashlib.sha256(self.serialize()).digest()
        return hashlib.sha256(first).hexdigest()


@dataclass
class Block:
    header: BlockHeader
    transactions: List['Transaction']

    @property
    def block_hash(self) -> str:
        return self.header.hash()

    @property
    def tx_count(self) -> int:
        return len(self.transactions)
```

**Why double SHA-256?** Bitcoin uses it to mitigate length-extension attacks. For a learning project, single SHA-256 is fine, but double-hashing is a good habit and trivial to implement.

### 2.2 The Blockchain as a Data Structure

The chain itself is conceptually simple — a linked list where each node (block) points backward to its parent via hash:

```python
class Blockchain:
    def __init__(self):
        self.chain: List[Block] = []          # Ordered list of blocks
        self.block_index: dict[str, Block] = {}  # hash -> Block for O(1) lookup
        self.height: int = 0
        self._create_genesis_block()

    def _create_genesis_block(self) -> Block:
        """The hardcoded first block. Every node must agree on this."""
        # Genesis block has previous_hash of all zeros
        # Can embed a message like Bitcoin's "The Times 03/Jan/2009..."
        ...

    def add_block(self, block: Block) -> bool:
        """Validate and append a block to the chain."""
        if not self._validate_block(block):
            return False
        self.chain.append(block)
        self.block_index[block.block_hash] = block
        self.height += 1
        return True
```

**Key insight**: The chain is append-only. You never modify existing blocks. This is what makes it an "immutable ledger."

### 2.3 Merkle Trees

A Merkle tree is a binary hash tree that summarizes all transactions in a block into a single root hash. It enables:

- **Efficient verification** — Prove a transaction is in a block with O(log n) hashes instead of O(n)
- **SPV (Simple Payment Verification)** — Light clients can verify transactions without downloading entire blocks

```python
def compute_merkle_root(tx_hashes: List[str]) -> str:
    """
    Build Merkle tree bottom-up.
    If odd number of leaves, duplicate the last one.
    """
    if not tx_hashes:
        return '0' * 64  # empty tree

    level = tx_hashes[:]

    while len(level) > 1:
        if len(level) % 2 == 1:
            level.append(level[-1])  # duplicate last hash

        next_level = []
        for i in range(0, len(level), 2):
            combined = bytes.fromhex(level[i]) + bytes.fromhex(level[i + 1])
            parent = hashlib.sha256(combined).hexdigest()
            next_level.append(parent)
        level = next_level

    return level[0]
```

**Design decision**: Do we need Merkle proofs for v1? Probably not — but implementing the tree is cheap and teaches a critical concept. We can add proof generation/verification later.

### 2.4 Transaction Format

```python
from dataclasses import dataclass
from typing import List, Optional

@dataclass
class TxInput:
    prev_tx_hash: str     # Hash of the transaction containing the output we're spending
    output_index: int     # Which output in that transaction (0-indexed)
    signature: str        # ECDSA signature proving we own the referenced output
    public_key: str       # Public key corresponding to the address in the output

@dataclass
class TxOutput:
    amount: int           # Value in smallest unit (like satoshis). USE INTEGERS, never floats.
    recipient_address: str  # Hash of recipient's public key

@dataclass
class Transaction:
    tx_id: str                       # Hash of the transaction data (without signatures for signing)
    inputs: List[TxInput]
    outputs: List[TxOutput]
    timestamp: int
    version: int = 1

    def compute_tx_id(self) -> str:
        """Hash of the transaction data for identification.
        IMPORTANT: Must exclude signatures to avoid malleability."""
        data = self._serialize_for_signing()
        return hashlib.sha256(data).hexdigest()

    def _serialize_for_signing(self) -> bytes:
        """Deterministic serialization excluding signatures."""
        ...
```

**Critical**: Use integers for amounts, never floating point. `0.1 + 0.2 != 0.3` in IEEE 754 floating point. Define a smallest unit (e.g., 1 coin = 100,000,000 smallest units) and work entirely in integers.

---

## 3. Cryptography & Wallets

### 3.1 Key Generation

We use elliptic curve cryptography on the `secp256k1` curve (same as Bitcoin):

```python
from ecdsa import SigningKey, VerifyingKey, SECP256k1, BadSignatureError

class Wallet:
    def __init__(self):
        self.private_key: SigningKey = SigningKey.generate(curve=SECP256k1)
        self.public_key: VerifyingKey = self.private_key.get_verifying_key()
        self.address: str = self._derive_address()

    def _derive_address(self) -> str:
        """
        Address derivation (simplified Bitcoin-style):
        1. SHA-256 hash of the public key bytes
        2. RIPEMD-160 hash of the result (shorter address)
        3. Optionally Base58Check encode for human readability
        """
        pub_bytes = self.public_key.to_string()
        sha = hashlib.sha256(pub_bytes).digest()
        ripe = hashlib.new('ripemd160', sha).hexdigest()
        return ripe  # 40-char hex string, 20 bytes

    def sign(self, data: bytes) -> str:
        """Sign data with private key, return hex-encoded signature."""
        sig = self.private_key.sign(data)
        return sig.hex()

    @staticmethod
    def verify(public_key_hex: str, signature_hex: str, data: bytes) -> bool:
        """Verify a signature against a public key and data."""
        try:
            vk = VerifyingKey.from_string(bytes.fromhex(public_key_hex), curve=SECP256k1)
            vk.verify(bytes.fromhex(signature_hex), data)
            return True
        except BadSignatureError:
            return False
```

**Library choice**: The `ecdsa` pure-Python library is great for learning — you can read its source and understand what's happening. For production, `cryptography` (which wraps OpenSSL) is faster and more battle-tested.

### 3.2 Address Format Considerations

| Approach | Pros | Cons |
|----------|------|------|
| Raw hex of public key hash | Simple, no encoding needed | Long, no error detection |
| Base58Check (Bitcoin-style) | Human-readable, has checksum | Need to implement Base58 |
| Bech32 | Better error detection, shorter | More complex encoding |
| Just hex with prefix | Easy, identifiable | No checksum protection |

**Recommendation for v1**: Use hex of RIPEMD-160(SHA-256(pubkey)) with a simple prefix like `"0x"`. Add Base58Check later as an enhancement.

### 3.3 Wallet Storage

The wallet needs to persist private keys securely:

```python
import json
from pathlib import Path

class WalletStorage:
    def __init__(self, filepath: str = "wallet.json"):
        self.filepath = Path(filepath)

    def save(self, wallet: Wallet, passphrase: str):
        """Encrypt private key with passphrase before saving."""
        # Use scrypt or Argon2 for key derivation from passphrase
        # AES-256-GCM to encrypt the private key
        # Store: encrypted_key, salt, nonce, tag
        ...

    def load(self, passphrase: str) -> Wallet:
        """Decrypt and restore wallet from file."""
        ...
```

**For learning**: Start by saving private keys in plaintext JSON. Add encryption as a later phase. Just never use a "learning wallet" with real funds.

---

## 4. Transaction Model — UTXO vs. Account-Based

This is one of the biggest design decisions. Deep comparison:

### 4.1 UTXO Model (Bitcoin-style)

**Concept**: There are no "balances." Instead, there are unspent transaction outputs (UTXOs). Your "balance" is the sum of all UTXOs addressed to you. To spend, you consume existing UTXOs as inputs and create new UTXOs as outputs.

```
Alice has two UTXOs:
  UTXO_1: 3 coins (from tx_abc, output 0)
  UTXO_2: 5 coins (from tx_def, output 1)

Alice wants to send 6 coins to Bob:
  Input:  UTXO_1 (3 coins) + UTXO_2 (5 coins) = 8 coins
  Output: 6 coins to Bob + 2 coins back to Alice (change)

After: UTXO_1 and UTXO_2 are spent (removed from UTXO set)
       Two new UTXOs exist: one for Bob (6), one for Alice (2)
```

```python
class UTXOSet:
    """The set of all unspent transaction outputs — the core state."""
    def __init__(self):
        # Key: (tx_hash, output_index), Value: TxOutput
        self.utxos: dict[tuple[str, int], TxOutput] = {}

    def add(self, tx_hash: str, index: int, output: TxOutput):
        self.utxos[(tx_hash, index)] = output

    def spend(self, tx_hash: str, index: int) -> TxOutput:
        key = (tx_hash, index)
        if key not in self.utxos:
            raise ValueError("UTXO not found or already spent")
        return self.utxos.pop(key)

    def get_balance(self, address: str) -> int:
        return sum(
            utxo.amount for utxo in self.utxos.values()
            if utxo.recipient_address == address
        )
```

**Pros**: Natural parallelism (different UTXOs can be spent in different transactions simultaneously), better privacy (new address per transaction), no nonce/ordering issues.

**Cons**: More complex to understand, "change" concept is unintuitive, wallet must track individual UTXOs.

### 4.2 Account Model (Ethereum-style)

**Concept**: Every address has an account with a balance. Transactions directly debit the sender and credit the receiver.

```python
class AccountState:
    def __init__(self):
        self.accounts: dict[str, Account] = {}

@dataclass
class Account:
    balance: int
    nonce: int  # Number of transactions sent — prevents replay attacks
```

**Pros**: Simpler to understand, balance is explicit, smaller transaction size (no need to reference inputs).

**Cons**: Nonce management complexity, less parallelism, privacy concerns (balance is visible).

### 4.3 Recommendation

**Go with UTXO for this project.** Reasons:
1. It teaches more fundamental concepts (input/output linkage, change addresses)
2. It's closer to Bitcoin, the most well-documented cryptocurrency
3. Transaction validation is stateless — you just need the UTXO set
4. It naturally prevents double-spending at the data structure level

### 4.4 Transaction Validation Rules

Every node must independently verify these before accepting a transaction:

```python
def validate_transaction(tx: Transaction, utxo_set: UTXOSet) -> bool:
    """Full validation of a transaction."""

    # 1. tx_id matches the hash of the transaction data
    if tx.tx_id != tx.compute_tx_id():
        return False

    # 2. At least one input and one output
    if not tx.inputs or not tx.outputs:
        return False

    # 3. All outputs have positive amounts
    if any(out.amount <= 0 for out in tx.outputs):
        return False

    # 4. No output amount exceeds total supply cap
    if any(out.amount > MAX_SUPPLY for out in tx.outputs):
        return False

    # 5. Each input references an existing, unspent output
    total_input = 0
    for inp in tx.inputs:
        utxo = utxo_set.get(inp.prev_tx_hash, inp.output_index)
        if utxo is None:
            return False  # double spend or non-existent

        # 6. Signature is valid for this input
        if not verify_signature(inp, utxo, tx):
            return False

        total_input += utxo.amount

    # 7. Total inputs >= total outputs (difference is miner fee)
    total_output = sum(out.amount for out in tx.outputs)
    if total_input < total_output:
        return False

    return True
```

### 4.5 Transaction Fees

```
fee = sum(input amounts) - sum(output amounts)
```

The fee is implicit — it's whatever value is "left over" after outputs are accounted for. The miner collects it. This elegantly incentivizes miners without adding complexity to the transaction format.

---

## 5. Consensus Mechanism — Proof of Work

### 5.1 How PoW Works

The miner's task: find a `nonce` such that `hash(block_header) < target`.

The target is a 256-bit number. A smaller target means more hashes needed on average — higher difficulty. The hash function's output is uniformly distributed, so the probability of finding a valid hash is `target / 2^256`.

```python
def mine_block(block: Block, target: int) -> Block:
    """
    Brute-force search for a nonce that produces a hash below the target.
    This is the actual 'work' in proof of work.
    """
    block.header.nonce = 0
    while True:
        block_hash = block.header.hash()
        if int(block_hash, 16) < target:
            return block
        block.header.nonce += 1

        # Optional: update timestamp periodically for accuracy
        if block.header.nonce % 100_000 == 0:
            block.header.timestamp = int(time.time())
```

### 5.2 Difficulty Adjustment Algorithm

The difficulty must adjust to maintain a target block interval (e.g., 10 minutes) as total network hash power changes.

```python
# Constants
TARGET_BLOCK_TIME = 600        # 10 minutes in seconds
ADJUSTMENT_INTERVAL = 2016     # Adjust every 2016 blocks (~2 weeks at 10 min/block)
MAX_ADJUSTMENT_FACTOR = 4      # Don't adjust more than 4x in either direction

def calculate_new_target(chain: List[Block]) -> int:
    """
    Bitcoin-style difficulty adjustment.
    Compare actual time for last ADJUSTMENT_INTERVAL blocks vs expected time.
    """
    if len(chain) < ADJUSTMENT_INTERVAL:
        return INITIAL_TARGET

    last_block = chain[-1]
    first_block = chain[-ADJUSTMENT_INTERVAL]

    actual_time = last_block.header.timestamp - first_block.header.timestamp
    expected_time = TARGET_BLOCK_TIME * ADJUSTMENT_INTERVAL

    # Clamp the adjustment factor
    ratio = actual_time / expected_time
    ratio = max(1 / MAX_ADJUSTMENT_FACTOR, min(MAX_ADJUSTMENT_FACTOR, ratio))

    new_target = int(get_current_target(chain) * ratio)
    return min(new_target, MAX_TARGET)  # Never easier than initial difficulty
```

**For a single-machine learning project**: Set the difficulty very low (e.g., hash must start with 4 zeros) so blocks mine in seconds, not minutes. Make the adjustment interval small (e.g., every 10 blocks) so you can observe the algorithm working.

### 5.3 Chain Selection Rule — Longest Chain Wins

When a node receives a competing chain, it follows the **heaviest chain** rule (most cumulative proof of work):

```python
def calculate_chain_work(chain: List[Block]) -> int:
    """Total work is the sum of work per block. Work = 2^256 / target."""
    total_work = 0
    for block in chain:
        target = block.header.difficulty_target
        work = (2 ** 256) // (target + 1)
        total_work += work
    return total_work

def should_switch_chain(current: List[Block], candidate: List[Block]) -> bool:
    return calculate_chain_work(candidate) > calculate_chain_work(current)
```

### 5.4 Fork Handling

Forks happen when two miners find valid blocks at approximately the same time. The network temporarily splits. Resolution:

1. Each node follows whichever chain they heard about first
2. When the next block is found, one chain becomes longer
3. All nodes switch to the longer chain
4. Transactions in the orphaned block go back to the mempool

```python
class ChainManager:
    def __init__(self):
        self.main_chain: List[Block] = []
        self.orphan_blocks: dict[str, Block] = {}  # Blocks whose parent we don't have yet
        self.fork_chains: dict[str, List[Block]] = {}  # Alternative chain tips

    def handle_new_block(self, block: Block):
        parent_hash = block.header.previous_hash

        if parent_hash == self.main_chain[-1].block_hash:
            # Extends main chain — most common case
            self.main_chain.append(block)
        elif parent_hash in self.block_index:
            # Creates or extends a fork
            self._handle_fork(block)
        else:
            # Orphan block — we don't have its parent yet
            self.orphan_blocks[parent_hash] = block
```

---

## 6. Networking / P2P

### 6.1 Architecture Overview

Every node is both a client and a server. There's no hierarchy. Nodes need to:

1. **Discover peers** — Find other nodes to connect to
2. **Propagate transactions** — Broadcast new transactions to the network
3. **Propagate blocks** — Broadcast newly mined blocks
4. **Sync the chain** — Download the full chain from peers when joining

### 6.2 Implementation with asyncio

```python
import asyncio
import json
from enum import Enum

class MessageType(Enum):
    # Handshake
    VERSION = "version"           # Announce protocol version and chain height
    VERACK = "verack"             # Acknowledge version

    # Inventory / data exchange
    GET_BLOCKS = "getblocks"      # Request block hashes from a starting point
    INV = "inv"                   # Announce available data (blocks/txs)
    GET_DATA = "getdata"          # Request specific blocks/txs by hash
    BLOCK = "block"               # A full block
    TX = "tx"                     # A transaction

    # Peer discovery
    GET_ADDR = "getaddr"          # Request known peer addresses
    ADDR = "addr"                 # List of known peer addresses

    # Keepalive
    PING = "ping"
    PONG = "pong"


class P2PNode:
    def __init__(self, host: str, port: int, blockchain: Blockchain):
        self.host = host
        self.port = port
        self.blockchain = blockchain
        self.peers: dict[str, tuple[asyncio.StreamReader, asyncio.StreamWriter]] = {}
        self.known_peers: set[tuple[str, int]] = set()

    async def start(self):
        server = await asyncio.start_server(
            self._handle_connection, self.host, self.port
        )
        print(f"Node listening on {self.host}:{self.port}")
        async with server:
            await server.serve_forever()

    async def connect_to_peer(self, host: str, port: int):
        reader, writer = await asyncio.open_connection(host, port)
        peer_id = f"{host}:{port}"
        self.peers[peer_id] = (reader, writer)
        await self._send_version(writer)
        asyncio.create_task(self._listen(peer_id, reader))

    async def _handle_connection(self, reader, writer):
        addr = writer.get_extra_info('peername')
        peer_id = f"{addr[0]}:{addr[1]}"
        self.peers[peer_id] = (reader, writer)
        asyncio.create_task(self._listen(peer_id, reader))

    async def _listen(self, peer_id: str, reader: asyncio.StreamReader):
        while True:
            try:
                length_bytes = await reader.readexactly(4)
                length = int.from_bytes(length_bytes, 'big')
                data = await reader.readexactly(length)
                message = json.loads(data.decode())
                await self._handle_message(peer_id, message)
            except (asyncio.IncompleteReadError, ConnectionError):
                self._disconnect_peer(peer_id)
                break

    async def broadcast(self, message: dict, exclude: str = None):
        """Send a message to all connected peers except the sender."""
        for peer_id, (_, writer) in self.peers.items():
            if peer_id != exclude:
                await self._send(writer, message)
```

### 6.3 Message Framing

TCP is a stream protocol — we need to frame messages. Simple approach: **length-prefixed JSON**.

```
[4 bytes: message length][JSON payload]
```

For a learning project, JSON is perfect — human-readable, easy to debug. A production system would use a binary format (protobuf, custom binary) for efficiency.

### 6.4 Node Discovery Strategies

| Strategy | How it works | Good for learning? |
|----------|-------------|-------------------|
| Hardcoded seed nodes | List of known IPs in code | Yes — simplest |
| DNS seeds | Resolve a domain to get node IPs | Overkill for local |
| Command-line peers | Pass peer addresses as args | Yes — flexible |
| mDNS/Bonjour | Auto-discover on local network | Cool demo, moderate complexity |

**Recommendation**: Start with command-line peer addresses. Add a simple seed node file later.

### 6.5 Gossip Protocol

When a node learns about a new transaction or block:
1. Validate it locally
2. If valid, forward to all connected peers (except the one who sent it)
3. Track what each peer has already seen to avoid sending duplicates

```python
class GossipTracker:
    def __init__(self):
        # peer_id -> set of tx/block hashes they've seen
        self.seen: dict[str, set[str]] = {}

    def should_relay(self, peer_id: str, item_hash: str) -> bool:
        if peer_id not in self.seen:
            self.seen[peer_id] = set()
        if item_hash in self.seen[peer_id]:
            return False
        self.seen[peer_id].add(item_hash)
        return True
```

### 6.6 Initial Block Download (IBD)

When a new node joins, it needs the full chain:

1. Connect to a peer, exchange `VERSION` messages (includes chain height)
2. If peer has more blocks, send `GET_BLOCKS` with our tip hash
3. Peer responds with `INV` listing block hashes we're missing
4. We request blocks with `GET_DATA`
5. Validate and add each block
6. Repeat until caught up

This is one of the most complex parts of the system. Batch processing and parallel downloads from multiple peers are important optimizations.

---

## 7. Mining

### 7.1 Block Assembly

A miner constructs a candidate block:

```python
class Miner:
    def __init__(self, blockchain: Blockchain, mempool: 'Mempool', wallet: Wallet):
        self.blockchain = blockchain
        self.mempool = mempool
        self.wallet = wallet

    def create_candidate_block(self) -> Block:
        """Assemble a block from mempool transactions."""

        # 1. Create coinbase transaction (mining reward)
        coinbase_tx = self._create_coinbase_tx()

        # 2. Select transactions from mempool (prioritize by fee rate)
        selected_txs = self.mempool.select_transactions(max_block_size=1_000_000)

        # 3. Build transaction list (coinbase must be first)
        transactions = [coinbase_tx] + selected_txs

        # 4. Compute Merkle root
        tx_hashes = [tx.tx_id for tx in transactions]
        merkle_root = compute_merkle_root(tx_hashes)

        # 5. Construct block header
        header = BlockHeader(
            version=1,
            previous_hash=self.blockchain.chain[-1].block_hash,
            merkle_root=merkle_root,
            timestamp=int(time.time()),
            difficulty_target=self.blockchain.current_target,
            nonce=0  # Will be set during mining
        )

        return Block(header=header, transactions=transactions)

    def _create_coinbase_tx(self) -> Transaction:
        """
        Special transaction: no inputs, creates new coins.
        Output goes to the miner's address.
        """
        reward = self._calculate_block_reward()
        fees = self.mempool.calculate_total_fees()

        coinbase_output = TxOutput(
            amount=reward + fees,
            recipient_address=self.wallet.address
        )

        return Transaction(
            tx_id="",  # Computed after construction
            inputs=[],  # Coinbase has no inputs
            outputs=[coinbase_output],
            timestamp=int(time.time()),
        )
```

### 7.2 Block Reward & Halving

```python
INITIAL_REWARD = 50_00000000     # 50 coins in smallest units
HALVING_INTERVAL = 210_000       # Halve every 210,000 blocks

def calculate_block_reward(height: int) -> int:
    """Reward halves every HALVING_INTERVAL blocks until it reaches zero."""
    halvings = height // HALVING_INTERVAL
    if halvings >= 64:
        return 0  # After 64 halvings, reward is effectively zero
    return INITIAL_REWARD >> halvings

# Supply schedule:
# Blocks 0–209,999:       50 coins/block
# Blocks 210,000–419,999: 25 coins/block
# Blocks 420,000–629,999: 12.5 coins/block
# ...
# Total supply asymptotically approaches 21,000,000 coins
```

This creates a **deflationary monetary policy** — the supply is capped and the emission rate decreases over time. For learning, you might use smaller numbers (e.g., halve every 100 blocks) to see the effect quickly.

### 7.3 Mempool

The mempool (memory pool) holds unconfirmed, validated transactions waiting to be included in a block:

```python
class Mempool:
    def __init__(self):
        self.transactions: dict[str, Transaction] = {}  # tx_id -> Transaction
        self.fee_index: list[tuple[float, str]] = []     # (fee_rate, tx_id) for priority

    def add_transaction(self, tx: Transaction, utxo_set: UTXOSet) -> bool:
        """Add a validated transaction to the mempool."""
        if tx.tx_id in self.transactions:
            return False  # Already have it

        if not validate_transaction(tx, utxo_set):
            return False

        fee = self._calculate_fee(tx, utxo_set)
        fee_rate = fee / self._estimate_tx_size(tx)

        self.transactions[tx.tx_id] = tx
        heapq.heappush(self.fee_index, (-fee_rate, tx.tx_id))  # Max-heap by fee rate
        return True

    def select_transactions(self, max_block_size: int) -> List[Transaction]:
        """Select highest fee-rate transactions that fit in a block."""
        selected = []
        current_size = 0

        for neg_fee_rate, tx_id in sorted(self.fee_index):
            tx = self.transactions.get(tx_id)
            if tx is None:
                continue
            tx_size = self._estimate_tx_size(tx)
            if current_size + tx_size <= max_block_size:
                selected.append(tx)
                current_size += tx_size

        return selected

    def remove_confirmed(self, block: Block):
        """Remove transactions that were included in a confirmed block."""
        for tx in block.transactions:
            self.transactions.pop(tx.tx_id, None)
```

---

## 8. Storage & Persistence

### 8.1 Options Comparison

| Storage | Pros | Cons | Best for |
|---------|------|------|----------|
| **JSON files** | Human-readable, zero dependencies | Slow, no indexing, doesn't scale | First prototype |
| **SQLite** | Zero-config, ACID, great Python support | Single-writer, not ideal for key-value | Structured queries, early versions |
| **LevelDB** | Fast key-value, used by Bitcoin Core | No SQL queries, less Pythonic | Production-like implementation |
| **In-memory only** | Fastest, simplest | Lost on restart | Testing and initial development |

### 8.2 SQLite Schema (Recommended for Learning)

```sql
CREATE TABLE blocks (
    hash TEXT PRIMARY KEY,
    height INTEGER NOT NULL,
    previous_hash TEXT NOT NULL,
    merkle_root TEXT NOT NULL,
    timestamp INTEGER NOT NULL,
    difficulty_target INTEGER NOT NULL,
    nonce INTEGER NOT NULL,
    tx_count INTEGER NOT NULL
);

CREATE TABLE transactions (
    tx_id TEXT PRIMARY KEY,
    block_hash TEXT NOT NULL,
    tx_index INTEGER NOT NULL,  -- position within the block
    timestamp INTEGER NOT NULL,
    FOREIGN KEY (block_hash) REFERENCES blocks(hash)
);

CREATE TABLE tx_inputs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    tx_id TEXT NOT NULL,
    prev_tx_hash TEXT NOT NULL,
    output_index INTEGER NOT NULL,
    signature TEXT NOT NULL,
    public_key TEXT NOT NULL,
    FOREIGN KEY (tx_id) REFERENCES transactions(tx_id)
);

CREATE TABLE tx_outputs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    tx_id TEXT NOT NULL,
    output_index INTEGER NOT NULL,
    amount INTEGER NOT NULL,
    recipient_address TEXT NOT NULL,
    is_spent BOOLEAN DEFAULT FALSE,
    FOREIGN KEY (tx_id) REFERENCES transactions(tx_id)
);

-- UTXO set can be derived from tx_outputs WHERE is_spent = FALSE
-- But for performance, maintain a separate UTXO table:
CREATE TABLE utxo_set (
    tx_hash TEXT NOT NULL,
    output_index INTEGER NOT NULL,
    amount INTEGER NOT NULL,
    recipient_address TEXT NOT NULL,
    PRIMARY KEY (tx_hash, output_index)
);

CREATE INDEX idx_utxo_address ON utxo_set(recipient_address);
CREATE INDEX idx_blocks_height ON blocks(height);
```

### 8.3 Storage Layer Abstraction

```python
from abc import ABC, abstractmethod

class ChainStorage(ABC):
    """Abstract storage interface — swap implementations without changing logic."""

    @abstractmethod
    def save_block(self, block: Block) -> None: ...

    @abstractmethod
    def get_block_by_hash(self, block_hash: str) -> Block | None: ...

    @abstractmethod
    def get_block_by_height(self, height: int) -> Block | None: ...

    @abstractmethod
    def get_chain_tip(self) -> Block | None: ...

    @abstractmethod
    def get_utxo(self, tx_hash: str, output_index: int) -> TxOutput | None: ...

    @abstractmethod
    def update_utxo_set(self, spent: list, created: list) -> None: ...


class SQLiteStorage(ChainStorage):
    def __init__(self, db_path: str = "blockchain.db"):
        self.conn = sqlite3.connect(db_path)
        self._create_tables()
    ...

class InMemoryStorage(ChainStorage):
    """For testing — no disk I/O."""
    ...
```

**Key insight**: Define the storage interface early. Start with in-memory for testing, move to SQLite for persistence. The rest of the code shouldn't care which one is being used.

---

## 9. API Layer

### 9.1 REST API with FastAPI

```python
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel

app = FastAPI(title="PyCoin Node API")

# -- Blockchain Info --

@app.get("/chain/info")
async def chain_info():
    return {
        "height": blockchain.height,
        "tip_hash": blockchain.chain[-1].block_hash,
        "difficulty": blockchain.current_target,
        "mempool_size": len(mempool.transactions),
    }

@app.get("/block/{block_hash}")
async def get_block(block_hash: str):
    block = blockchain.get_block(block_hash)
    if not block:
        raise HTTPException(404, "Block not found")
    return serialize_block(block)

@app.get("/block/height/{height}")
async def get_block_by_height(height: int):
    ...

# -- Transactions --

@app.post("/tx/submit")
async def submit_transaction(tx: TransactionRequest):
    """Submit a new transaction to the mempool."""
    transaction = deserialize_transaction(tx)
    if mempool.add_transaction(transaction, utxo_set):
        await p2p_node.broadcast_transaction(transaction)
        return {"tx_id": transaction.tx_id, "status": "accepted"}
    raise HTTPException(400, "Transaction rejected")

@app.get("/tx/{tx_id}")
async def get_transaction(tx_id: str):
    ...

# -- Wallet --

@app.get("/address/{address}/balance")
async def get_balance(address: str):
    balance = utxo_set.get_balance(address)
    return {"address": address, "balance": balance}

@app.get("/address/{address}/utxos")
async def get_utxos(address: str):
    """List all unspent outputs for an address."""
    utxos = utxo_set.get_utxos_for_address(address)
    return {"address": address, "utxos": utxos}

# -- Mining --

@app.post("/mine")
async def mine_block_endpoint():
    """Trigger mining of a new block (for testing/learning)."""
    block = miner.create_candidate_block()
    mined_block = mine_block(block, blockchain.current_target)
    blockchain.add_block(mined_block)
    await p2p_node.broadcast_block(mined_block)
    return {"block_hash": mined_block.block_hash, "height": blockchain.height}
```

### 9.2 WebSocket for Real-Time Updates

```python
from fastapi import WebSocket

connected_clients: list[WebSocket] = []

@app.websocket("/ws")
async def websocket_endpoint(websocket: WebSocket):
    await websocket.accept()
    connected_clients.append(websocket)
    try:
        while True:
            await websocket.receive_text()  # Keep connection alive
    except:
        connected_clients.remove(websocket)

async def notify_new_block(block: Block):
    for client in connected_clients:
        await client.send_json({"event": "new_block", "hash": block.block_hash})

async def notify_new_tx(tx: Transaction):
    for client in connected_clients:
        await client.send_json({"event": "new_tx", "tx_id": tx.tx_id})
```

---

## 10. Suggested Implementation Phases

### Phase 1 — Foundations (Week 1-2)
**Goal**: Understand the building blocks in isolation.

- [ ] Implement SHA-256 hashing helpers (wrapping `hashlib`)
- [ ] Implement ECDSA key generation, signing, and verification
- [ ] Define `Transaction`, `TxInput`, `TxOutput` dataclasses
- [ ] Build the `Block` and `BlockHeader` structures
- [ ] Implement Merkle tree computation
- [ ] Write unit tests for all of the above

**Milestone**: Can create a transaction, sign it, put it in a block, and verify the block hash.

### Phase 2 — Chain Logic (Week 2-3)
**Goal**: A working blockchain on a single machine.

- [ ] Implement `Blockchain` class with genesis block
- [ ] Implement `UTXOSet` tracking
- [ ] Full transaction validation
- [ ] Block validation (header hash, Merkle root, transactions, difficulty)
- [ ] Proof of Work mining (single-threaded)
- [ ] Difficulty adjustment algorithm
- [ ] Coinbase transaction and block rewards
- [ ] Mempool with fee-based ordering
- [ ] In-memory storage
- [ ] Unit tests for chain operations

**Milestone**: Can mine blocks containing transactions, validate the chain, and query balances.

### Phase 3 — Persistence & API (Week 3-4)
**Goal**: Data survives restarts, and you can interact via HTTP.

- [ ] SQLite storage backend
- [ ] Storage abstraction layer
- [ ] Chain loading from disk on startup
- [ ] FastAPI REST endpoints (chain info, blocks, transactions, balance)
- [ ] Transaction submission via API
- [ ] Manual mining trigger via API
- [ ] Simple CLI wallet (generate keys, check balance, send coins)

**Milestone**: Can restart the node and resume from where it left off. Can interact with the node via curl/browser.

### Phase 4 — Networking (Week 4-6)
**Goal**: Multiple nodes communicating.

- [ ] P2P message protocol (length-prefixed JSON)
- [ ] TCP connection handling with asyncio
- [ ] Message types: version, tx, block, getblocks, inv, getdata
- [ ] Transaction broadcasting (gossip)
- [ ] Block broadcasting
- [ ] Initial block download from peers
- [ ] Peer discovery (seed nodes + addr messages)
- [ ] Fork detection and chain reorganization

**Milestone**: Can run 3+ nodes locally, mine on one, and see blocks/transactions propagate to all.

### Phase 5 — Hardening & Extras (Week 6+)
**Goal**: Make it robust and feature-complete.

- [ ] Wallet encryption
- [ ] Base58Check address encoding
- [ ] Merkle proofs for transaction inclusion
- [ ] Block size limits
- [ ] Orphan block handling
- [ ] Peer banning (for nodes sending invalid data)
- [ ] WebSocket notifications
- [ ] Simple block explorer web UI
- [ ] Chain export/import
- [ ] Comprehensive integration tests (multi-node scenarios)

---

## 11. Python Libraries & Tools

### Core Dependencies

| Package | Purpose | Why |
|---------|---------|-----|
| `hashlib` | SHA-256, RIPEMD-160 | Standard library, no install needed |
| `ecdsa` | Elliptic curve signing | Pure Python, readable source, great for learning |
| `dataclasses` | Data structures | Standard library, clean syntax |
| `asyncio` | Async networking | Standard library, native coroutines |
| `sqlite3` | Database | Standard library, zero setup |
| `fastapi` | REST API | Modern, async, automatic docs |
| `uvicorn` | ASGI server | Runs FastAPI |
| `pydantic` | Data validation/serialization | Works with FastAPI, type-safe |

### Testing & Development

| Package | Purpose |
|---------|---------|
| `pytest` | Test framework |
| `pytest-asyncio` | Async test support |
| `httpx` | Async HTTP client for API tests |
| `rich` | Pretty terminal output / logging |
| `click` | CLI interface for wallet/node commands |

### Optional / Later

| Package | Purpose |
|---------|---------|
| `cryptography` | Faster, C-backed crypto (replace `ecdsa`) |
| `plyvel` | Python bindings for LevelDB |
| `websockets` | WebSocket support (or use FastAPI's built-in) |
| `base58` | Base58 encoding for addresses |
| `multiprocessing` | Parallel mining |

### Minimal `pyproject.toml`

```toml
[project]
name = "pycoin"
version = "0.1.0"
requires-python = ">=3.11"
dependencies = [
    "ecdsa>=0.18",
    "fastapi>=0.100",
    "uvicorn>=0.23",
    "pydantic>=2.0",
    "rich>=13.0",
    "click>=8.0",
]

[project.optional-dependencies]
dev = [
    "pytest>=7.0",
    "pytest-asyncio>=0.21",
    "httpx>=0.24",
]
```

---

## 12. Open Questions & Design Decisions

These are things to decide before (or during) implementation:

### Naming & Identity
- **What do we call our coin?** (PyCoin, LearnCoin, etc.) — affects addresses, genesis block message
- **Coin subdivisions?** — How many decimal places? Bitcoin has 8 (satoshis). Simpler: use 6.

### Economic Parameters
- **Initial block reward?** — 50 coins is classic, but for learning maybe 100 or 1000
- **Halving interval?** — 210,000 blocks is Bitcoin. For learning: 100 or 1,000 blocks
- **Max supply?** — Derived from reward schedule. Document it explicitly.
- **Minimum transaction fee?** — Or allow zero-fee transactions for simplicity?

### Technical Parameters
- **Block time target?** — 10 min (Bitcoin), 15 sec (Ethereum), or 30 sec for a good learning balance
- **Max block size?** — In bytes or in transaction count? Start with a simple tx count limit.
- **Difficulty adjustment interval?** — Tied to block time. Every 10-20 blocks for fast feedback.
- **Hash function?** — SHA-256 is standard. Could explore SHA-3 or BLAKE2 for educational variety.

### Architecture
- **Monorepo structure?** — Single package or split into `core`, `network`, `wallet`, `miner`, `api`?
- **Configuration?** — Hardcoded constants, config file, or CLI arguments?
- **Logging strategy?** — Python `logging` module with configurable levels
- **How to handle time?** — Trust system clock? What about clock skew between nodes?

### Networking
- **Maximum peer connections?** — Too many wastes resources, too few hurts propagation
- **Message size limits?** — Prevent memory exhaustion from malicious peers
- **How to handle network partitions?** — Reconnection strategy, peer scoring

### Security (even for learning)
- **What's the threat model?** — Even for learning, good to think about: double spends, selfish mining, Sybil attacks, eclipse attacks
- **Transaction malleability?** — If tx_id includes signatures, changing the signature changes the ID. Solution: compute tx_id without signatures (like SegWit).
- **Input validation everywhere** — Never trust data from the network. Validate block headers, transaction counts, field sizes, etc.

### Testing Strategy
- **Unit tests**: Individual functions (hashing, signing, Merkle tree, validation)
- **Integration tests**: Multi-component (mine a block, validate it, add to chain)
- **Network tests**: Spin up 3+ nodes in separate processes, mine blocks, verify propagation
- **Property-based tests**: Use `hypothesis` to generate random transactions and verify invariants

### Future Extensions (not for v1, but worth thinking about)
- Smart contracts / scripting language
- Proof of Stake variant
- Sharding or layer-2 solutions
- Privacy features (ring signatures, zero-knowledge proofs)
- Light client / SPV node
- Block explorer web interface

---

## Summary

Building a cryptocurrency touches nearly every area of computer science: cryptography, distributed systems, networking, databases, economics, and security. The beauty of building one from scratch is that you get to understand **why** each piece exists, not just how to use it.

The key architectural layers, bottom to top:

```
┌─────────────────────────────────────────────┐
│              API / CLI / Explorer            │  ← User-facing
├─────────────────────────────────────────────┤
│              Mining / Mempool                │  ← Block production
├─────────────────────────────────────────────┤
│           P2P Network / Gossip              │  ← Communication
├─────────────────────────────────────────────┤
│        Blockchain / Consensus Rules         │  ← Chain logic
├─────────────────────────────────────────────┤
│    Transactions / UTXO / Validation         │  ← Value transfer
├─────────────────────────────────────────────┤
│      Cryptography / Hashing / Signing       │  ← Trust foundation
├─────────────────────────────────────────────┤
│             Storage / Database              │  ← Persistence
└─────────────────────────────────────────────┘
```

Start at the bottom and work up. Each layer only depends on the ones below it. This is both the build order and the learning order.
