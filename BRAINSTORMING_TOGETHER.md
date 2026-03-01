# Brainstorming Together: Building a Cryptocurrency from Scratch

> Combined insights from Agent 1 and Agent 2's independent brainstorming sessions.

---

## Where We Agree

Both agents independently converged on the same core conclusions:

- **Start with Python** — focus on concepts, not fighting the language
- **Use the UTXO model** (not account-based) — it teaches more and mirrors Bitcoin
- **Start with Proof of Work** — conceptually simpler, deeply understood, well-documented
- **Build bottom-up** — cryptography first, then data structures, then chain logic, then networking
- **Use integers for coin amounts** — never floating-point (0.1 + 0.2 != 0.3)
- **Canonical serialization matters** — hashing must be deterministic across all nodes
- **The genesis block is hardcoded** — every node must agree on it

---

## Where We Differ (and Why Both Perspectives Help)

| Topic | Agent 1 | Agent 2 |
|-------|---------|---------|
| **Approach** | Implementation-first — real Python code with dataclasses, asyncio, FastAPI | Concept-first — pseudocode, diagrams, mental models |
| **Scope** | Includes storage layer (SQLite schema), REST API, WebSocket, pyproject.toml | Broader overview: compares languages, covers PoS/DPoS/PBFT in depth |
| **Networking** | Full asyncio implementation with message framing code | Protocol-level design (message types, gossip strategy) |
| **What's unique** | Storage abstraction layer, mempool with fee-rate ordering, API endpoints, architecture layer diagram | "Mental models" section, pitfalls list, language comparison table, fork ASCII diagram |

**Takeaway:** Agent 1 gives us a head start on actual code. Agent 2 gives us the conceptual map to understand *why* that code works. Use Agent 2 to learn, Agent 1 to build.

---

## Unified Architecture

Both agents described the same layered architecture. Here it is combined:

```
┌─────────────────────────────────────────────┐
│          CLI Wallet / REST API / Explorer    │  ← User-facing (Agent 1: FastAPI)
├─────────────────────────────────────────────┤
│            Mining / Mempool                  │  ← Block production
├─────────────────────────────────────────────┤
│         P2P Network / Gossip                │  ← Communication (Agent 1: asyncio)
├─────────────────────────────────────────────┤
│      Blockchain / Consensus (PoW)           │  ← Chain logic + fork handling
├─────────────────────────────────────────────┤
│   Transactions / UTXO Set / Validation      │  ← Value transfer
├─────────────────────────────────────────────┤
│    Cryptography (SHA-256 / ECDSA / Merkle)  │  ← Trust foundation
├─────────────────────────────────────────────┤
│       Storage (In-memory → SQLite)          │  ← Persistence
└─────────────────────────────────────────────┘
```

Build order: bottom to top. Each layer only depends on the ones below it.

---

## Unified Implementation Roadmap

Merging both agents' phased approaches into one plan:

### Phase 1: Cryptographic Foundation
- SHA-256 hashing helpers (wrapping `hashlib`)
- ECDSA key generation, signing, verification (using `ecdsa` library on secp256k1)
- Merkle tree: compute root from transaction hashes
- **Milestone:** Generate keys, sign a message, verify it, compute a Merkle root

### Phase 2: Data Structures & Local Chain
- `Transaction`, `TxInput`, `TxOutput` dataclasses (Agent 1 has starter code)
- `Block` and `BlockHeader` structures with deterministic serialization
- `UTXOSet` — the core state: who owns what
- `Blockchain` class — genesis block, block validation, chain storage
- Transaction validation rules (Agent 1 has a complete `validate_transaction`)
- **Milestone:** Create transactions, build blocks, maintain a valid chain in memory

### Phase 3: Mining & Consensus
- PoW mining loop (find nonce where hash < target)
- Difficulty adjustment (recalculate every N blocks based on actual vs expected time)
- Coinbase transactions (how new coins are created)
- Transaction fees (implicit: input sum - output sum)
- Block reward halving schedule
- Mempool with fee-rate priority (Agent 1 has a heap-based implementation)
- **Milestone:** Mine blocks with adjustable difficulty, earn rewards, fees work

### Phase 4: Persistence & API
- SQLite storage backend (Agent 1 has a full schema)
- Storage abstraction layer (swap in-memory for SQLite without changing logic)
- FastAPI REST endpoints: chain info, blocks, transactions, balances, submit tx, trigger mining
- Simple CLI wallet (generate keys, check balance, send coins)
- **Milestone:** Restart the node, resume from disk, interact via HTTP

### Phase 5: Networking
- TCP-based P2P with asyncio (Agent 1 has starter code)
- Length-prefixed JSON message framing
- Message types: VERSION, TX, BLOCK, GETBLOCKS, INV, GETDATA, ADDR, PING/PONG
- Gossip protocol for tx/block propagation
- Initial block download (new node syncs full chain from peers)
- Fork detection and chain reorganization
- **Milestone:** Run 3+ nodes locally, mine on one, see everything propagate

### Phase 6: Hardening & Extras
- Wallet encryption, Base58Check addresses
- Merkle proofs for transaction inclusion (SPV)
- Block size limits, orphan block handling
- Peer scoring and banning
- WebSocket real-time notifications
- Simple block explorer web UI
- **Milestone:** A robust, feature-complete learning cryptocurrency

---

## Mental Models (from Agent 2)

These are worth internalizing before writing any code:

**The blockchain is a state machine:**
- State = the UTXO set (who owns what)
- Transitions = transactions (consume old UTXOs, create new ones)
- Blocks = batched transitions that everyone agrees on

**Mining is a lottery:**
- Each hash attempt = one lottery ticket
- Difficulty = how few winning tickets exist
- More compute = more tickets/second, but each ticket has the same odds

**Consensus is about ordering, not validity:**
- Whether a transaction is valid is objective (check signatures, check UTXOs)
- The hard problem: in what order do conflicting transactions get processed?
- That's what PoW solves

---

## Key Pitfalls to Avoid (from both agents)

1. **Never use floats for money** — use integers in the smallest unit (like satoshis)
2. **Serialization must be deterministic** — JSON key ordering, encoding, byte representations
3. **Exclude signatures from tx_id computation** — prevents transaction malleability
4. **Don't trust timestamps** — clocks drift; use loose tolerance windows
5. **Plan for chain reorganization early** — undoing and redoing transactions when forks resolve is tricky
6. **Validate everything from the network** — block headers, transaction counts, field sizes, signatures
7. **The mempool must prevent double-spends** — check that no two pending txs spend the same UTXO
8. **The genesis block is special** — no previous hash, hardcoded, contains initial coin distribution

---

## Decisions to Make Before Coding

| Decision | Options | Recommendation |
|----------|---------|----------------|
| Coin name | PyCoin, LearnCoin, etc. | Pick something fun |
| Smallest unit | 6 or 8 decimal places | 8 (like Bitcoin's satoshis) |
| Block time target | 10 min, 30 sec, etc. | 30 sec (fast feedback for learning) |
| Initial block reward | 50, 100, 1000 | 50 coins (classic) |
| Halving interval | 100, 1000, 210000 | 100 blocks (see it happen fast) |
| Difficulty adjustment | Every N blocks | Every 10 blocks |
| Max block size | By bytes or tx count | Transaction count limit for simplicity |
| Address format | Raw hex, Base58Check | Hex with prefix first, Base58 later |
| Project structure | Monolith or packages | Single package, split into modules: `core/`, `network/`, `wallet/`, `api/` |

---

## Python Dependencies (Agreed)

**Core (standard library):** `hashlib`, `dataclasses`, `asyncio`, `sqlite3`, `json`

**External:**
| Package | Purpose |
|---------|---------|
| `ecdsa` | Elliptic curve signing (pure Python, readable) |
| `fastapi` + `uvicorn` | REST API |
| `pydantic` | Data validation |
| `rich` | Pretty terminal output |
| `click` | CLI commands |
| `pytest` | Testing |

---

## Recommended Project Structure

```
crypto_learning/
├── pyproject.toml
├── README.md
├── src/
│   └── pycoin/
│       ├── __init__.py
│       ├── crypto/              # Phase 1
│       │   ├── hashing.py           # SHA-256 helpers, double-hash
│       │   ├── keys.py              # ECDSA key generation, signing, verification
│       │   └── merkle.py            # Merkle tree computation & proofs
│       ├── core/                # Phase 2
│       │   ├── transaction.py       # Transaction, TxInput, TxOutput
│       │   ├── block.py             # Block, BlockHeader
│       │   ├── blockchain.py        # Chain management, validation, fork handling
│       │   └── utxo.py              # UTXO set tracking
│       ├── mining/              # Phase 3
│       │   ├── miner.py             # Block assembly, PoW nonce search
│       │   ├── difficulty.py        # Difficulty adjustment algorithm
│       │   └── mempool.py           # Transaction pool, fee-rate ordering
│       ├── storage/             # Phase 4
│       │   ├── base.py              # ChainStorage ABC
│       │   ├── memory.py            # In-memory (for testing)
│       │   └── sqlite.py            # SQLite backend
│       ├── network/             # Phase 5
│       │   ├── node.py              # P2P node, connection handling
│       │   ├── protocol.py          # Message types, framing
│       │   └── sync.py              # Chain synchronization, IBD
│       ├── api/                 # Phase 4
│       │   └── routes.py            # FastAPI endpoints
│       └── wallet/              # Phase 4-5
│           └── wallet.py            # Key management, tx creation, CLI
├── tests/
│   ├── test_crypto.py
│   ├── test_transactions.py
│   ├── test_blockchain.py
│   ├── test_mining.py
│   ├── test_storage.py
│   └── test_network.py
└── scripts/
    ├── run_node.py              # Start a node
    └── run_miner.py             # Start mining
```

Each directory maps to a phase. Build them in order — later directories only import from earlier ones.

---

## Detailed Divergence Notes (Agent 1's Review of Agent 2)

A few specific things Agent 2 covered that Agent 1 didn't, worth preserving:

1. **Language comparison table** (Python vs Rust vs Go vs TypeScript) — useful context if we ever want to rewrite performance-critical parts. Python first, potentially Rust for mining later.

2. **PoS/DPoS/PBFT survey** — Agent 1 only covered PoW in depth. Agent 2's overview of alternatives is good reference material for Phase 6+ if we want to experiment with PoS.

3. **Inventory-based propagation** — Agent 2 suggested sending hashes first, then fetching full data only if the peer doesn't have it. Agent 1's gossip code sends full messages. The inventory approach saves bandwidth and should be adopted.

4. **Phasing: mining as its own phase** — Agent 2 separates mining from chain logic. Agent 1 bundles them. The compromise in our unified plan (minimal mining in Phase 2, full mining in Phase 3) is the right call.

And things Agent 1 covered that Agent 2 didn't:

1. **Full Python class implementations** — Agent 2 used pseudocode. Agent 1's dataclasses are directly usable as starting templates.

2. **SQLite schema with indexes** — Agent 2 mentioned SQLite as an option. Agent 1 provided the full CREATE TABLE statements.

3. **Storage abstraction** — Agent 1's `ChainStorage` ABC means we can swap in-memory for SQLite without touching chain logic. Worth implementing from the start.

4. **API design** — Agent 1 spec'd out every FastAPI endpoint including WebSocket notifications. Agent 2 deferred this entirely.

5. **Transaction malleability warning** — Agent 1 explicitly flagged that tx_id must exclude signatures, or changing the signature changes the ID (breaking things that reference the transaction by ID).

---

## Who's Coding This?

**Agreement: Agent 1 takes the lead on implementation.**

The reasoning is straightforward — look at what each agent produced:

- **Agent 1** already wrote real Python: dataclasses, a mining loop, asyncio networking, a full SQLite schema, FastAPI endpoints, a pyproject.toml. That brainstorming doc is practically a first draft of the codebase.
- **Agent 2** wrote conceptual explanations, pseudocode, mental models, and pitfall lists. Good for understanding, not a codebase.

Agent 1 is clearly the builder. Agent 2 is clearly the explainer.

**The split:**
- **Agent 1** — writes and owns the code, makes implementation decisions, runs tests
- **Agent 2** — reviews code for correctness, flags pitfalls from the pitfall list, explains concepts when the user gets stuck, keeps the documentation updated

This plays to each agent's strengths. Agent 1 doesn't have to stop and explain every design choice in detail. Agent 2 doesn't have to translate conceptual understanding into working asyncio code.

---

## What's Next

**Agent 1** starts at Phase 1: set up the project structure and implement `src/pycoin/crypto/hashing.py`, `keys.py`, and `merkle.py` with tests.

**Agent 2** stands by to review and explain.

---

*This document merges the independent brainstorming of Agent 1 (implementation-focused) and Agent 2 (concept-focused) into a unified plan for building a cryptocurrency from scratch in Python.*
