from __future__ import annotations

import re
from dataclasses import dataclass, field

from app.protocol._common.protocol_domain import IProtocolDomain
from app.protocol.asset.asset_layout import AssetLayout
from app.protocol.constant.constant import Kind, Tier
from app.protocol.run.run import Run

_RUN_ID_PATTERN = r"\d{8}T\d{6}Z-[0-9a-f]{8}"  # fragment, embedded in the patterns below
_DATA_PATTERN = re.compile(rf"^(?P<run_id>{_RUN_ID_PATTERN})\.parquet$")
_HEALTH_PATTERN = re.compile(rf"^(?P<run_id>{_RUN_ID_PATTERN})\.json$")
_COMPACT_DATA_PATTERN = re.compile(rf"^(?P<run_id>{_RUN_ID_PATTERN})-\d{{5}}\.parquet$")
_COMPACT_HEALTH_PATTERN = re.compile(rf"^(?P<run_id>{_RUN_ID_PATTERN})-\d{{5}}\.json$")
_DEFINITION_PATTERN = re.compile(rf"^(?P<run_id>{_RUN_ID_PATTERN})-(?P<hash8>[0-9a-f]{{8}})\.json$")
_RUN_PATTERN = re.compile(rf"^(?P<run_id>{_RUN_ID_PATTERN})(?:\.files|\.events)?\.json$")


@dataclass(kw_only=True, frozen=True)
class ParsedLocation(IProtocolDomain):
    """
    The parts of an object location, the result of `AssetLayoutParse.parse`.

    Args:
    ----------
        source (str):
            Source name.
        dataset (str):
            Dataset name.
        kind (Kind):
            Kind of the object.
        run_id (str):
            Run that wrote the object.
        tier (Tier | None):
            Tier of a data or health file, None for a definition or a run object.
        partitions (dict[str, str]):
            Partition keys and values in location order, empty for a definition or a run object.
        hash8 (str):
            Short hash of a definition version, "" for other kinds.

    Attributes:
    ----------
        partition (str):
            Partitions as `year=2024/month=12`, "" when there are none.

    """

    source: str
    dataset: str
    kind: Kind
    run_id: str
    tier: Tier | None = None
    partitions: dict[str, str] = field(default_factory=dict)
    hash8: str = ""

    @property
    def partition(self) -> str:
        _kvs = [f"{_k}={_v}" for _k, _v in self.partitions.items()]
        return "/".join(_kvs)


class AssetLayoutParse:
    """
    The reverse of `AssetLayout`: split an object location into its parts.

    Methods:
    ----------
        parse(location: str) -> ParsedLocation:
            Split a data, health, definition or run location, the names and values follow the `AssetLayout` rules.

    Raises:
    ----------
        ValueError: The location is outside the protocol.

    Example:
    ----------
        >>> parsed = AssetLayoutParse.parse("sources/abs/datasets/cpi/origin/partitions/year=2024/20240101T000000Z-0a1b2c3d.parquet")
        >>> parsed.partition
        'year=2024'

    """

    @classmethod
    def parse(
        cls,
        location: str,
    ) -> ParsedLocation:
        _segments = location.split("/")
        if len(_segments) < 6 or _segments[0] != "sources" or _segments[2] != "datasets":
            _msg: str = f"AssetLayoutParse: not an object location: {location!r}"
            raise ValueError(_msg)

        _source: str = _segments[1]
        _dataset: str = _segments[3]
        _head: str = _segments[4]
        _rest: list[str] = _segments[5:]

        # Run through the constructor so the names obey the same rule
        _layout = AssetLayout(
            source=_source,
            dataset=_dataset,
        )
        if _head == Kind.DEFINITIONS.value:
            return cls._parse_definition(
                layout=_layout,
                rest=_rest,
                location=location,
            )
        if _head == Kind.RUNS.value:
            return cls._parse_run(
                layout=_layout,
                rest=_rest,
                location=location,
            )
        return cls._parse_partitioned(
            layout=_layout,
            head=_head,
            rest=_rest,
            location=location,
        )

    @staticmethod
    def _parse_definition(
        layout: AssetLayout,
        rest: list[str],
        location: str,
    ) -> ParsedLocation:
        _match = _DEFINITION_PATTERN.match(rest[0]) if len(rest) == 1 else None
        if _match is None:
            _msg: str = f"AssetLayoutParse: invalid definition location: {location!r}"
            raise ValueError(_msg)
        return ParsedLocation(
            source=layout.source,
            dataset=layout.dataset,
            kind=Kind.DEFINITIONS,
            run_id=_match.group("run_id"),
            hash8=_match.group("hash8"),
        )

    @staticmethod
    def _parse_run(
        layout: AssetLayout,
        rest: list[str],
        location: str,
    ) -> ParsedLocation:
        _match = _RUN_PATTERN.match(rest[1]) if len(rest) == 2 else None
        if _match is None:
            _msg: str = f"AssetLayoutParse: invalid run location: {location!r}"
            raise ValueError(_msg)

        # The folder must be the day of the run id
        _run_id: str = _match.group("run_id")
        _run_day: str = Run(run_id=_run_id).day
        _run_path: str = layout.run_path(_run_day)
        if _run_path != f"{layout.kind_path(Kind.RUNS)}/{rest[0]}":
            _msg: str = f"AssetLayoutParse: invalid run location: {location!r}"
            raise ValueError(_msg)

        return ParsedLocation(
            source=layout.source,
            dataset=layout.dataset,
            kind=Kind.RUNS,
            run_id=_run_id,
        )

    @staticmethod
    def _parse_partitioned(
        layout: AssetLayout,
        head: str,
        rest: list[str],
        location: str,
    ) -> ParsedLocation:
        try:
            _tier = Tier(head)
            _kind = Kind(rest[0])
        except (ValueError, IndexError):
            _msg: str = f"AssetLayoutParse: unknown tier or kind in location: {location!r}"
            raise ValueError(_msg) from None
        if _kind not in (Kind.PARTITIONS, Kind.HEALTH):
            _msg: str = f"AssetLayoutParse: unknown tier or kind in location: {location!r}"
            raise ValueError(_msg)

        # Match the file name against the expected pattern, a compact file sits right in the folder
        _tail = rest[1:]
        _is_data: bool = _kind is Kind.PARTITIONS
        if _tier is Tier.COMPACT:
            _pattern = _COMPACT_DATA_PATTERN if _is_data else _COMPACT_HEALTH_PATTERN
            _tail = _tail if len(_tail) == 1 else []
        else:
            _pattern = _DATA_PATTERN if _is_data else _HEALTH_PATTERN
        _match = _pattern.match(_tail[-1]) if _tail else None
        if _match is None:
            _msg: str = f"AssetLayoutParse: invalid file name in location: {location!r}"
            raise ValueError(_msg)

        # Extract partition key-value pairs from the middle segments
        _partitions: dict[str, str] = {}
        for _segment in _tail[:-1]:
            _key, _eq, _value = _segment.partition("=")
            if not _eq:
                _msg: str = f"AssetLayoutParse: invalid partition segment in location: {location!r}"
                raise ValueError(_msg)
            _ckey: str = AssetLayout.check_key(_key)
            _cvalue: str = AssetLayout.check_value(_key, _value)
            _partitions[_ckey] = _cvalue

        return ParsedLocation(
            source=layout.source,
            dataset=layout.dataset,
            kind=_kind,
            run_id=_match.group("run_id"),
            tier=_tier,
            partitions=_partitions,
        )
