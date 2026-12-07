"""Hypothesis profile for parser properties."""

from collections.abc import Iterator

import pytest
from hypothesis import settings

from moneta_ingest.registry import clear

settings.register_profile("ci", derandomize=True, deadline=None, max_examples=200)
settings.load_profile("ci")


@pytest.fixture(autouse=True)
def _empty_registry() -> Iterator[None]:
    clear()
    yield
    clear()
