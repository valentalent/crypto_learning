"""Protocol constants for ValensoCoin."""

# --- Currency ---
COIN = 100_000_000  # 1 coin = 10^8 smallest units (8 decimal places)

# --- Block Rewards ---
INITIAL_REWARD = 50 * COIN  # 50 coins per block
HALVING_INTERVAL = 100  # halve reward every 100 blocks

# --- Timing ---
TARGET_BLOCK_TIME = 30  # seconds between blocks
DIFFICULTY_ADJUSTMENT_INTERVAL = 10  # recalculate every 10 blocks

# --- Difficulty / PoW ---
MAX_TARGET = (1 << 256) - 1  # highest possible target (lowest difficulty)
INITIAL_TARGET = 1 << 240  # starting target — easy enough for dev/testing

# --- Genesis Block ---
GENESIS_PREV_HASH = "0" * 64
GENESIS_TIMESTAMP = 1709251200  # 2024-03-01 00:00:00 UTC
GENESIS_NONCE = 0
GENESIS_MESSAGE = "ValensoCoin genesis — 2024-03-01"

# --- Network ---
PROTOCOL_VERSION = 1
DEFAULT_PORT = 9333
MAX_PEERS = 8
PING_INTERVAL = 60  # seconds between keepalive pings
HANDSHAKE_TIMEOUT = 10  # seconds

# --- Block Limits ---
MAX_BLOCK_TRANSACTIONS = 100
MAX_BLOCK_SIZE = 1_000_000  # 1 MB in bytes

# --- Misc ---
COINBASE_MATURITY = 5  # coinbase outputs spendable after N confirmations
