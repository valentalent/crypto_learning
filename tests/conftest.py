"""Shared test fixtures for ValensoCoin."""

import pytest

from valenso_coin.crypto.keys import generate_keypair, derive_address


@pytest.fixture
def keypair():
    """Generate a fresh keypair for testing."""
    return generate_keypair()


@pytest.fixture
def two_keypairs():
    """Generate two distinct keypairs."""
    return generate_keypair(), generate_keypair()
