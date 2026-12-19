from __future__ import annotations

from typing import Any

from app.protocol._common.protocol_json import load_rows
from app.protocol.asset.asset_layout import AssetLayout
from app.protocol.asset.asset_layout_parse import AssetLayoutParse
from app.protocol.constant.constant import Kind
from app.protocol.metadata.asset_definition import AssetDefinition
from app.protocol.storage.storage import Storage


class AssetDefinitionHistory:
    """
    The versions of the definition of one dataset, a version is written only when the definition changes.

    A version is named `<run_id>-<hash8>.json`, so the history is read from one folder listing.

    Args:
    ----------
        storage (Storage):
            Where the vault is.
        layout (AssetLayout):
            AssetLayout of the dataset.

    Methods:
    ----------
        versions() -> list[tuple[str, str]]:
            (run_id, hash8) of every version, oldest first, from the listing alone.
        latest() -> AssetDefinition | None:
            The newest version, None when there is none. Reads one object.
        is_current(definition: AssetDefinition) -> bool:
            Whether the newest version has the hash of the definition, one listing and no read.

    """

    def __init__(
        self,
        storage: Storage,
        layout: AssetLayout,
    ) -> None:
        self.storage = storage
        self.layout = layout

    def versions(self) -> list[tuple[str, str]]:
        # Get the list of definition versions from the storage listing
        _res: list[tuple[str, str]] = []
        _kpath: str = self.layout.kind_path(Kind.DEFINITIONS)
        for _o in self.storage.list_objects(_kpath):
            try:
                _parsed = AssetLayoutParse.parse(_o.location)
            except ValueError:
                continue
            _res.append((_parsed.run_id, _parsed.hash8))
        return sorted(_res)

    def latest(self) -> AssetDefinition | None:
        # Get the latest version of the asset definition
        _versions = self.versions()
        if not _versions:
            return None
        _location = self.layout.definition_location(*_versions[-1])
        _bytes: bytes = self.storage.get(_location)
        _rows: list[dict[str, Any]] = load_rows(_bytes)
        return AssetDefinition.from_rows(_rows)

    def is_current(
        self,
        definition: AssetDefinition,
    ) -> bool:
        # Check if the given definition is the current one
        # based on the latest version's hash8
        _versions = self.versions()
        if not _versions:
            return False
        _latest_hash8: str = _versions[-1][1]
        return _latest_hash8 == definition.hash8
