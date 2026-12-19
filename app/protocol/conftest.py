from __future__ import annotations

import polars as pl
import pytest

from app.protocol.storage.tests.memory_storage import MemoryStorage


@pytest.fixture
def storage():
    return MemoryStorage()


@pytest.fixture
def frame():
    return pl.DataFrame(
        {
            "year": ["2023", "2023", "2024"],
            "value": [1, 2, 3],
        }
    )
