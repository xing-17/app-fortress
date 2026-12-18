from __future__ import annotations

import polars as pl
import pytest

from app.protocol import LocalStorage


@pytest.fixture
def storage(tmp_path):
    return LocalStorage(tmp_path / "lake")


@pytest.fixture
def frame():
    return pl.DataFrame(
        {
            "year": ["2023", "2023", "2024"],
            "value": [1, 2, 3],
        }
    )
