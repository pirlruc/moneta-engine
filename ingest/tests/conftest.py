"""Hypothesis profile for parser properties."""

import sys
from collections.abc import Iterator
from pathlib import Path

import pytest
from hypothesis import settings

from moneta_ingest.registry import clear

sys.path.insert(0, str(Path(__file__).parent))

settings.register_profile("ci", derandomize=True, deadline=None, max_examples=200)
settings.load_profile("ci")


@pytest.fixture(autouse=True)
def _empty_registry() -> Iterator[None]:
    clear()
    yield
    clear()
