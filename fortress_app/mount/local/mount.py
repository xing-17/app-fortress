from __future__ import annotations

from pathlib import Path
from typing import ClassVar

from fortress_region.identity import BaseIdentity

from fortress_app.mount._common import BaseMount


class LocalMount(BaseMount):
    """A vault in a local directory, see `BaseMount`."""

    # ---------- Class variables ----------
    filesystem: ClassVar[str] = "local"

    # ---------- Public methods ----------
    def identity(self) -> BaseIdentity | None:
        return None

    # ---------- Private methods ----------
    def _build_root(self) -> str:
        return self._join(Path(self.setting.bucket).expanduser().resolve().as_posix())
