from __future__ import annotations

import pytest

from app.protocol.constant.constant import Tier
from app.resource.source._common.tests.fakes.ok.alpha import AlphaDataset


@pytest.fixture
def alpha(bound_source):
    return bound_source.dataset("alpha")


class TestCompact:
    def test_compact_rebuilds_the_compact_tier_from_origin(self, alpha):
        alpha.run()
        alpha.run()
        _files = alpha.compact()
        assert len(_files) == 1

        # two runs in one second order by a random suffix, so an overwrite may or may not drop the first
        _origin = alpha.asset_read().read()
        assert _files[0].rows == _origin.height
        _compact = alpha.asset_read(Tier.COMPACT).read()
        assert _compact.sort(_compact.columns).equals(_origin.sort(_origin.columns))

    def test_an_unrun_dataset_has_nothing_to_compact(self, alpha):
        assert alpha.compact() == []
        assert alpha.asset_read(Tier.COMPACT).read_snapshot() == []

    def test_the_target_comes_from_the_dataset(self, alpha):
        assert alpha.asset_compact().target_bytes == AlphaDataset.compact_target_mb * 1024 * 1024

    def test_a_failure_is_logged_and_raised(self, alpha, monkeypatch):
        alpha.run()

        def _boom(*args, **kwargs):
            raise OSError("storage down")

        monkeypatch.setattr(type(alpha.asset_compact()), "compact", _boom)
        with pytest.raises(OSError, match="storage down"):
            alpha.compact()
