from __future__ import annotations

from app.entrypoint.run_datasets import handler


def test_runs_the_matched_datasets(system_yaml):
    _result = handler({"vault": "main", "source": "nsw", "datasets": "psi_week"})
    assert _result["dataset_count"] == 1
    assert _result["results"][0]["dataset"] == "psi_week"
    assert _result["results"][0]["status"] == "success"


def test_params_reach_the_datasets(system_yaml, monkeypatch):
    from app.entrypoint import run_dataset

    _seen = []

    def _fake(payload):
        _seen.append(payload.get("params"))
        return {"ok": True, "dataset": payload["dataset"]}

    monkeypatch.setattr(run_dataset, "handler", _fake)
    from app.entrypoint import run_datasets

    run_datasets.handler({"vault": "main", "source": "nsw", "params": {"start_date": "20240101"}})
    assert _seen == [{"start_date": "20240101"}] * 2


def test_every_dataset_when_not_given(system_yaml):
    _result = handler({"vault": "main", "source": "nsw"})
    assert [_r["dataset"] for _r in _result["results"]] == ["psi_week", "psi_year"]
