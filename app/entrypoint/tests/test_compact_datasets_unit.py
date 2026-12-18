from __future__ import annotations

from app.entrypoint.compact_datasets import handler
from app.entrypoint.run_datasets import handler as run_handler

_PAYLOAD = {"vault": "main", "source": "nsw"}


def test_compacts_the_matched_datasets(system_yaml):
    run_handler(_PAYLOAD)
    _result = handler({**_PAYLOAD, "datasets": "psi_week"})
    assert _result["dataset_count"] == 1
    assert _result["results"][0]["file_count"] == 1


def test_every_dataset_when_not_given(system_yaml):
    _result = handler(_PAYLOAD)
    assert [_r["dataset"] for _r in _result["results"]] == ["psi_week", "psi_year"]
