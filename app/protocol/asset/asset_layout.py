from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime

from app.protocol._common.protocol_domain import IProtocolDomain
from app.protocol.constant.constant import Kind, Tier
from app.protocol.run.run import Run

_NAME_PATTERN = re.compile(r"^[a-z0-9][a-z0-9_]*$")
_DAY_PATTERN = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_HASH8_PATTERN = re.compile(r"^[0-9a-f]{8}$")
_MAX_SEQ = 100_000  # the sequence is five digits


@dataclass(kw_only=True, frozen=True)
class AssetLayout(IProtocolDomain):
    """
    Location derivation of one dataset, everything is relative to the vault root and uses "/".

    A location is the address of a file and a path is the address of a folder.

    sources/<source>/datasets/<dataset>/
        definitions/<run_id>-<hash8>.json
        <tier>/partitions/<k=v>/.../<run_id>.parquet
        <tier>/health/<k=v>/.../<run_id>.json
        runs/date=<yyyy-mm-dd>/<run_id>.json | <run_id>.files.json | <run_id>.events.json
        compact/partitions/<run_id>-<seq>.parquet, compact/health/<run_id>-<seq>.json, compact/snapshot.json

    A compact file holds many partitions, so it has no partition folder and is named by the compact run and a
    sequence number. The snapshot lists the files of the newest complete compact run.

    Args:
    ----------
        source (str):
            Source name, lowercase letters, digits and "_", not starting with "_".
        dataset (str):
            Dataset name, same rule as the source.
        tier (Tier):
            Tier of the dataset, default is origin.

    Methods:
    ----------
        dataset_path() -> str:
            `sources/<source>/datasets/<dataset>`.
        tier_path() -> str:
            `<dataset path>/<tier>`.
        kind_path(kind: Kind) -> str:
            Folder of a kind, partitions and health sit under the tier, definitions and runs beside it.
        partition_path(partitions: dict[str, str], kind: Kind = Kind.PARTITIONS) -> str:
            Folder of a partition under partitions or health.
        run_path(day: str) -> str:
            Folder of the run objects of a day, `YYYY-MM-DD` becomes `runs/date=YYYY-MM-DD`.
        data_location(partitions: dict[str, str], run_id: str) -> str:
            Location of a data file.
        compact_location(run_id: str, seq: int) -> str:
            Location of a compact file, the tier must be compact.
        snapshot_location() -> str:
            Location of the snapshot of the compact tier, the tier must be compact.
        health_location(data_location: str) -> str:
            Location of the health of a data file, the partitions segment becomes health and the extension json.
        definition_location(run_id: str, hash8: str) -> str:
            Location of a definition version.
        run_location(run_id: str) -> str:
            Location of the record of a run.
        files_location(run_id: str) -> str:
            Location of the files a run wrote.
        events_location(run_id: str) -> str:
            Location of the events of a run.
        check_key(key: str) -> str:
            Validate a partition key and return it.
        check_value(key: str, value: str) -> str:
            Validate a partition value and return it.

    Raises:
    ----------
        ValueError: A name, partition, day, hash or run id breaks the naming rule.

    Example:
    ----------
        >>> layout = AssetLayout(source="abs", dataset="cpi")
        >>> layout.data_location({"year": "2024"}, "20240101T000000Z-0a1b2c3d")
        'sources/abs/datasets/cpi/origin/partitions/year=2024/20240101T000000Z-0a1b2c3d.parquet'

    """

    source: str
    dataset: str
    tier: Tier = Tier.ORIGIN

    def __post_init__(self) -> None:
        for _label, _name in (
            ("source", self.source),  # check source name
            ("dataset", self.dataset),  # check dataset name
        ):
            if not isinstance(_name, str) or not _NAME_PATTERN.match(_name):
                _msg: str = f"AssetLayout: invalid {_label} name {_name!r}"
                raise ValueError(_msg)

    def dataset_path(self) -> str:
        return f"sources/{self.source}/datasets/{self.dataset}"

    def tier_path(self) -> str:
        return f"{self.dataset_path()}/{self.tier.value}"

    def kind_path(
        self,
        kind: Kind,
    ) -> str:
        if kind in (Kind.PARTITIONS, Kind.HEALTH):
            return f"{self.tier_path()}/{kind.value}"
        return f"{self.dataset_path()}/{kind.value}"

    def partition_path(
        self,
        partitions: dict[str, str],
        kind: Kind = Kind.PARTITIONS,
    ) -> str:
        if kind not in (Kind.PARTITIONS, Kind.HEALTH):
            _msg: str = f"AssetLayout: {kind.value} has no partition"
            raise ValueError(_msg)

        _segments = [self.kind_path(kind)]
        for _key, _value in partitions.items():
            _ckey = self.check_key(_key)
            _cvalue = self.check_value(_key, _value)
            _segments.append(f"{_ckey}={_cvalue}")
        return "/".join(_segments)

    def run_path(
        self,
        day: str,
    ) -> str:
        if not isinstance(day, str) or _DAY_PATTERN.match(day) is None:
            _msg: str = f"AssetLayout: invalid day {day!r}"
            raise ValueError(_msg)
        try:
            datetime.strptime(day, "%Y-%m-%d")
        except ValueError:
            _msg: str = f"AssetLayout: invalid day {day!r}"
            raise ValueError(_msg) from None
        return f"{self.kind_path(Kind.RUNS)}/date={day}"

    def data_location(
        self,
        partitions: dict[str, str],
        run_id: str,
    ) -> str:
        Run(run_id=run_id)
        return f"{self.partition_path(partitions)}/{run_id}.parquet"

    def compact_location(
        self,
        run_id: str,
        seq: int,
    ) -> str:
        self._require_compact()
        Run(run_id=run_id)
        if not isinstance(seq, int) or isinstance(seq, bool) or not 0 <= seq < _MAX_SEQ:
            _msg: str = f"AssetLayout: invalid compact sequence {seq!r}"
            raise ValueError(_msg)
        return f"{self.kind_path(Kind.PARTITIONS)}/{run_id}-{seq:05d}.parquet"

    def snapshot_location(self) -> str:
        self._require_compact()
        return f"{self.tier_path()}/snapshot.json"

    def health_location(
        self,
        data_location: str,
    ) -> str:
        _head = self.kind_path(Kind.PARTITIONS) + "/"
        if not data_location.startswith(_head) or not data_location.endswith(".parquet"):
            _msg: str = f"AssetLayout: not a data location of {self.dataset_path()}: {data_location!r}"
            raise ValueError(_msg)
        _rest: str = data_location[len(_head) : -len(".parquet")]
        return f"{self.kind_path(Kind.HEALTH)}/{_rest}.json"

    def definition_location(
        self,
        run_id: str,
        hash8: str,
    ) -> str:
        Run(run_id=run_id)
        if not isinstance(hash8, str) or not _HASH8_PATTERN.match(hash8):
            _msg: str = f"AssetLayout: invalid hash {hash8!r}"
            raise ValueError(_msg)
        _kpath: str = self.kind_path(Kind.DEFINITIONS)
        return f"{_kpath}/{run_id}-{hash8}.json"

    def run_location(
        self,
        run_id: str,
    ) -> str:
        _run_day: str = Run(run_id=run_id).day
        _run_path: str = self.run_path(_run_day)
        return f"{_run_path}/{run_id}.json"

    def files_location(
        self,
        run_id: str,
    ) -> str:
        _run_day: str = Run(run_id=run_id).day
        _run_path: str = self.run_path(_run_day)
        return f"{_run_path}/{run_id}.files.json"

    def events_location(
        self,
        run_id: str,
    ) -> str:
        _run_day: str = Run(run_id=run_id).day
        _run_path: str = self.run_path(_run_day)
        return f"{_run_path}/{run_id}.events.json"

    def _require_compact(self) -> None:
        if self.tier != Tier.COMPACT:
            _msg: str = f"AssetLayout: only the compact tier has this location, not {self.tier.value}"
            raise ValueError(_msg)

    @staticmethod
    def check_key(key: str) -> str:
        if not isinstance(key, str):
            _msg: str = f"AssetLayout: expected string key, got {type(key).__name__}"
            raise ValueError(_msg)
        if not _NAME_PATTERN.match(key):
            _msg: str = f"AssetLayout: invalid partition key {key!r}"
            raise ValueError(_msg)
        return key

    @staticmethod
    def check_value(
        key: str,
        value: str,
    ) -> str:
        if not isinstance(value, str):
            _msg: str = f"AssetLayout: expected string value for partition {key!r}, got {type(value).__name__}"
            raise ValueError(_msg)
        if not value or value in (".", ".."):
            _msg: str = f"AssetLayout: empty or invalid value {value!r} for partition {key!r}"
            raise ValueError(_msg)
        if any(c in value for c in "/\\\x00"):
            _msg: str = f"AssetLayout: invalid character in value {value!r} for partition {key!r}"
            raise ValueError(_msg)
        return value
