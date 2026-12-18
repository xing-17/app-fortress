from __future__ import annotations

from app.entrypoint.run_datasets import handler


def test_runs_the_matched_datasets(system_yaml):
    _result = handler({"vault": "main", "source": "nsw", "datasets": "psi_week"})
    assert _result["dataset_count"] == 1
    assert _result["results"][0]["dataset"] == "psi_week"
    assert _result["results"][0]["status"] == "success"


def test_every_dataset_when_not_given(system_yaml):
    _result = handler({"vault": "main", "source": "nsw"})
    assert [_r["dataset"] for _r in _result["results"]] == ["psi_week", "psi_year"]
