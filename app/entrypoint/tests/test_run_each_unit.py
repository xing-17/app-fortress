from __future__ import annotations

import pytest

from app.entrypoint import run_dataset
from app.entrypoint._run_each import run_each, select_datasets

_PAYLOAD = {"vault": "main", "source": "nsw"}


@pytest.fixture
def source(system_yaml):
    return run_dataset.resolve_vault(_PAYLOAD, "main").source("nsw")


class TestSelectDatasets:
    def test_none_selects_every_dataset(self, source):
        assert select_datasets(source, None) == ["psi_week", "psi_year"]

    def test_patterns_are_comma_separated_trimmed_and_not_repeated(self, source):
        assert select_datasets(source, "psi_y*, psi_*") == ["psi_year", "psi_week"]

    def test_a_list_of_patterns_is_accepted(self, source):
        assert select_datasets(source, ["psi_week"]) == ["psi_week"]

    def test_a_pattern_without_a_match_fails(self, source):
        with pytest.raises(ValueError, match="no dataset matches `cpi_\\*`"):
            select_datasets(source, "psi_*, cpi_*")

    def test_an_exclusion_takes_datasets_out_of_the_rest(self, source):
        assert select_datasets(source, "psi_*, !psi_week") == ["psi_year"]

    def test_exclusions_only_start_from_every_dataset(self, source):
        assert select_datasets(source, ["!psi_year"]) == ["psi_week"]

    def test_an_exclusion_without_a_match_fails(self, source):
        with pytest.raises(ValueError, match="no dataset matches `cpi_\\*`"):
            select_datasets(source, "psi_*, !cpi_*")

    def test_an_empty_exclusion_fails(self, source):
        with pytest.raises(ValueError, match="empty exclusion"):
            select_datasets(source, "psi_*, !")

    @pytest.mark.parametrize("spec", ["", " , ", []])
    def test_no_pattern_fails(self, source, spec):
        with pytest.raises(ValueError, match="has no pattern"):
            select_datasets(source, spec)

    @pytest.mark.parametrize("spec", [1, ["a", 1]])
    def test_wrong_type_fails(self, source, spec):
        with pytest.raises(ValueError, match="string or a list"):
            select_datasets(source, spec)


class TestRunEach:
    def test_runs_the_action_for_every_selected_dataset(self, system_yaml):
        _calls = []

        def _action(payload):
            _calls.append(payload["dataset"])
            return {"ok": True, "dataset": payload["dataset"]}

        _result = run_each({**_PAYLOAD, "datasets": "psi_*"}, _action)
        assert _calls == ["psi_week", "psi_year"]
        assert (_result["ok"], _result["dataset_count"]) == (True, 2)

    def test_a_failed_dataset_does_not_stop_the_others_and_fails_the_call(self, system_yaml):
        _calls = []

        def _action(payload):
            _calls.append(payload["dataset"])
            if payload["dataset"] == "psi_week":
                raise OSError("boom")
            return {"ok": True, "dataset": payload["dataset"]}

        with pytest.raises(RuntimeError, match="1 of 2 datasets failed, psi_week: OSError: boom"):
            run_each(_PAYLOAD, _action)
        assert _calls == ["psi_week", "psi_year"]

    def test_params_go_to_every_dataset_as_they_are(self, system_yaml):
        _params = {"start_date": "20240101", "end_date": "20240131"}
        _calls = []

        def _action(payload):
            _calls.append(payload)
            return {"ok": True, "dataset": payload["dataset"]}

        run_each({**_PAYLOAD, "params": _params}, _action)
        assert [_c["params"] for _c in _calls] == [_params, _params]

    def test_no_params_are_not_made_up(self, system_yaml):
        _calls = []
        run_each(_PAYLOAD, lambda p: _calls.append(p) or {"ok": True, "dataset": p["dataset"]})
        assert all("params" not in _c for _c in _calls)

    @pytest.mark.parametrize("params", ["a=1", [1], 3])
    def test_params_must_be_an_object(self, system_yaml, params):
        with pytest.raises(ValueError, match="`params` must be an object"):
            run_each({**_PAYLOAD, "params": params}, lambda p: {"ok": True})

    @pytest.mark.parametrize("missing", ["vault", "source"])
    def test_names_are_required(self, system_yaml, missing):
        with pytest.raises(ValueError, match=f"`{missing}`"):
            run_each({k: v for k, v in _PAYLOAD.items() if k != missing}, lambda p: {"ok": True})
