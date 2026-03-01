"""Difficulty and reward calculations for ValensoCoin."""

from valenso_coin.constants import (
    INITIAL_REWARD,
    HALVING_INTERVAL,
    MAX_TARGET,
    INITIAL_TARGET,
    TARGET_BLOCK_TIME,
    DIFFICULTY_ADJUSTMENT_INTERVAL,
)


def calculate_block_reward(height: int) -> int:
    """Calculate mining reward at a given block height."""
    halvings = height // HALVING_INTERVAL
    reward = INITIAL_REWARD
    for _ in range(halvings):
        reward //= 2
    return reward


def calculate_new_target(
    old_target: int,
    actual_time: int,
    expected_time: int,
) -> int:
    """Calculate a new difficulty target based on actual vs expected time.

    Clamps adjustment to 4x in either direction.
    """
    if actual_time < expected_time // 4:
        actual_time = expected_time // 4
    if actual_time > expected_time * 4:
        actual_time = expected_time * 4

    new_target = old_target * actual_time // expected_time

    # Clamp target to valid range
    new_target = max(new_target, 1)  # floor: prevent zero target / division by zero
    new_target = min(new_target, MAX_TARGET)

    return new_target


def hash_meets_target(block_hash: str, target: int) -> bool:
    """Check if a block hash (hex) is below the given target."""
    return int(block_hash, 16) < target


def target_to_difficulty(target: int) -> float:
    """Convert a target to a human-readable difficulty number.

    Difficulty 1.0 corresponds to INITIAL_TARGET.
    """
    if target == 0:
        return float("inf")
    return INITIAL_TARGET / target
