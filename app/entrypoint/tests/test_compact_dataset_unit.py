from __future__ import annotations

import pytest

from app.entrypoint import run_dataset
from app.entrypoint.compact_dataset import handler
from app.entrypoint.run_dataset import handler as run_handler
from app.protocol.constant.constant import Tier

_PAYLOAD = {"vault": "main", "source": "nsw", "dataset": "psi_week"}


class TestHandler:
    def test_compacts_what_a_run_wrote(self, system_yaml):
        run_handler(_PAYLOAD)
        _result = handler(_PAYLOAD)
        assert _result["ok"] is True
        assert (_result["file_count"], _result["row_count"]) == (1, 1)

        _vault = run_dataset._load_vault(str(system_yaml), "main", "compute")
        _snapshot = _vault.dataset("nsw", "psi_week").asset_read(Tier.COMPACT).read_snapshot()
        assert _snapshot[0].run_id == _result["run_id"]

    def test_a_dataset_without_data_compacts_nothing(self, system_yaml):
        _result = handler(_PAYLOAD)
        assert (_result["run_id"], _result["file_count"], _result["row_count"]) == ("", 0, 0)

    @pytest.mark.parametrize("missing", ["vault", "source", "dataset"])
    def test_names_are_required(self, system_yaml, missing):
        with pytest.raises(ValueError, match=f"`{missing}`"):
            handler({k: v for k, v in _PAYLOAD.items() if k != missing})
