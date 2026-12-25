from __future__ import annotations

import math
import statistics
import time
from datetime import datetime, tzinfo
from typing import Any, ClassVar

from fortress_app.web.shape import Shape


class MachineChart:
    """
    Machine snapshots as tiles and SVG curves.

    Methods:
    ----------
        view(snapshots, zone, now=None) -> dict | None:
            Tiles, charts and the data behind the cursor, None when there is nothing to show.
        axis(values, zero, limit, minimum) -> tuple[float, float]:
            Ends of a chart, a zero based one shows the level, a fitted one zooms into the movement.

    """

    # ---------- Class variables ----------
    hours: ClassVar[tuple[int, ...]] = (1, 3, 6, 12)
    default_hours: ClassVar[int] = 6
    _width: ClassVar[int] = 1000
    _height: ClassVar[int] = 240
    _ticks: ClassVar[int] = 4
    _fit_pad: ClassVar[float] = 0.25
    _long_window_seconds: ClassVar[int] = 20 * 3600
    # id, title, size, unit, zero based, upper limit, smallest span, lines of (label, class, mode, key)
    # "raw" is a gauge, "rate" a counter since boot read per minute
    _charts: ClassVar[tuple[tuple[Any, ...], ...]] = (
        ("cpu", "CPU", "large", "%", True, 100.0, 10.0, (("machine", "s0", "raw", "cpu_percent"),)),
        ("mem", "Memory", "large", "%", False, 100.0, 4.0, (("machine", "s0", "raw", "mem_percent"),)),
        (
            "proc_cpu",
            "Process CPU",
            "small",
            "% of a core",
            True,
            None,
            10.0,
            (("process", "s0", "raw", "proc_cpu_percent"),),
        ),
        ("proc_mem", "Process memory", "small", "MB", True, None, 16.0, (("process", "s0", "raw", "proc_mem_mb"),)),
        (
            "net",
            "Network",
            "small",
            "MB/min",
            True,
            None,
            1.0,
            (("received", "s0", "rate", "net_recv_mb"), ("sent", "s1", "rate", "net_sent_mb")),
        ),
        ("disk", "Disk", "small", "%", False, 100.0, 4.0, (("root", "s0", "raw", "disk_percent"),)),
    )

    # ---------- Class methods ----------
    @classmethod
    def view(
        cls,
        snapshots: list[dict[str, Any]],
        zone: tzinfo,
        now: float | None = None,
    ) -> dict[str, Any] | None:
        _snaps: list[dict[str, Any]] = [_s for _s in snapshots if cls._number(_s, "timestamp") is not None]
        if not _snaps:
            return None
        _stamps: list[float] = [float(_s["timestamp"]) for _s in _snaps]
        _span: float = _stamps[-1] - _stamps[0]
        _fractions: list[float] = [(_t - _stamps[0]) / _span if _span > 0 else 0.0 for _t in _stamps]

        _charts: list[dict[str, Any]] = []
        if len(_snaps) >= 2:
            _times: list[dict[str, Any]] = cls._time_ticks(_stamps[0], _stamps[-1], zone)
            _charts = [_c for _spec in cls._charts if (_c := cls._chart(_spec, _snaps, _fractions, _times)) is not None]

        _gaps: list[float] = [_b - _a for _a, _b in zip(_stamps, _stamps[1:])]
        _now: float = time.time() if now is None else now
        return {
            "tiles": cls._tiles(_snaps[-1]),
            "large": [_c for _c in _charts if _c["size"] == "large"],
            "small": [_c for _c in _charts if _c["size"] != "large"],
            "data": {
                "t": [round(_f, 5) for _f in _fractions],
                "labels": [Shape.local_text(_t, zone) for _t in _stamps],
                "charts": {
                    _c["id"]: {
                        "unit": _c["unit"],
                        "series": [{_k: _s[_k] for _k in ("label", "cls", "values")} for _s in _c["series"]],
                    }
                    for _c in _charts
                },
            },
            "info": [
                ("samples", str(len(_snaps))),
                ("every", Shape.duration(statistics.median(_gaps)) if _gaps else "-"),
                ("window", Shape.duration(_span)),
                ("last sample", f"{Shape.duration(max(_now - _stamps[-1], 0))} ago"),
            ],
        }

    @classmethod
    def axis(
        cls,
        values: list[float],
        zero: bool,
        limit: float | None,
        minimum: float,
    ) -> tuple[float, float]:
        if not values:
            return 0.0, limit if limit is not None else minimum
        _lo, _hi = min(values), max(values)
        if zero:
            _lo, _hi = 0.0, max(_hi * 1.1, minimum)
        else:
            _pad: float = max(_hi - _lo, minimum) * cls._fit_pad
            _lo, _hi = max(_lo - _pad, 0.0), _hi + _pad
        _step: float = cls._nice_step((_hi - _lo) / cls._ticks)
        _lo = 0.0 if zero else math.floor(_lo / _step) * _step
        _hi = math.ceil(_hi / _step) * _step
        if limit is not None:
            _hi = min(_hi, limit)
        if _hi <= _lo:
            _hi = _lo + _step
        return _lo, _hi

    # ---------- Private methods ----------
    @classmethod
    def _number(
        cls,
        snapshot: dict[str, Any],
        key: str,
    ) -> float | None:
        _value: Any = snapshot.get(key)
        if isinstance(_value, bool) or not isinstance(_value, (int, float)):
            return None
        return float(_value)

    @classmethod
    def _values(
        cls,
        snapshots: list[dict[str, Any]],
        mode: str,
        key: str,
    ) -> list[float | None]:
        if mode == "raw":
            return [cls._number(_s, key) for _s in snapshots]
        # None where unknown or the counter went back (a reboot)
        _result: list[float | None] = [None]
        for _prev, _cur in zip(snapshots, snapshots[1:]):
            _a, _b = cls._number(_prev, key), cls._number(_cur, key)
            _span: float = float(_cur["timestamp"]) - float(_prev["timestamp"])
            _result.append(None if _a is None or _b is None or _b < _a or _span <= 0 else (_b - _a) / _span * 60)
        return _result

    @classmethod
    def _nice_step(
        cls,
        raw: float,
    ) -> float:
        if raw <= 0:
            return 1.0
        _base: float = 10 ** math.floor(math.log10(raw))
        return next((_m * _base for _m in (1, 2, 2.5, 5) if raw <= _m * _base), 10 * _base)

    @classmethod
    def _text(
        cls,
        value: float | None,
    ) -> str:
        if value is None:
            return "-"
        if abs(value) >= 100:
            return f"{value:.0f}"
        _digits: int = 1 if abs(value) >= 10 else 2
        return f"{value:.{_digits}f}".rstrip("0").rstrip(".") or "0"

    @classmethod
    def _paths(
        cls,
        fractions: list[float],
        values: list[float | None],
        lo: float,
        hi: float,
    ) -> tuple[list[str], list[str]]:
        # Points of the line and of the area under it, one per unbroken run of readings
        _runs: list[list[tuple[float, float]]] = [[]]
        for _f, _v in zip(fractions, values):
            if _v is None:
                _runs.append([])
                continue
            _y: float = cls._height - (min(max(_v, lo), hi) - lo) / (hi - lo) * cls._height
            _runs[-1].append((_f * cls._width, _y))
        _lines: list[str] = []
        _areas: list[str] = []
        for _run in _runs:
            if len(_run) < 2:
                continue
            _points: str = " ".join(f"{_x:.1f},{_y:.1f}" for _x, _y in _run)
            _lines.append(_points)
            _areas.append(f"{_points} {_run[-1][0]:.1f},{cls._height} {_run[0][0]:.1f},{cls._height}")
        return _lines, _areas

    @classmethod
    def _time_ticks(
        cls,
        first: float,
        last: float,
        zone: tzinfo,
    ) -> list[dict[str, Any]]:
        _format: str = "%m-%d %H:%M" if last - first >= cls._long_window_seconds else "%H:%M"
        return [
            {
                "text": datetime.fromtimestamp(first + (last - first) * _i / cls._ticks, tz=zone).strftime(_format),
                "left": _i / cls._ticks * 100,
            }
            for _i in range(cls._ticks + 1)
        ]

    @classmethod
    def _chart(
        cls,
        spec: tuple[Any, ...],
        snapshots: list[dict[str, Any]],
        fractions: list[float],
        times: list[dict[str, Any]],
    ) -> dict[str, Any] | None:
        _id, _title, _size, _unit, _zero, _limit, _minimum, _lines = spec
        _columns: list[tuple[str, str, list[float | None]]] = []
        for _label, _cls, _mode, _key in _lines:
            _values: list[float | None] = cls._values(snapshots, _mode, _key)
            if any(_v is not None for _v in _values):
                _columns.append((_label, _cls, _values))
        if not _columns:
            return None

        _lo, _hi = cls.axis(
            [_v for _, _, _vs in _columns for _v in _vs if _v is not None],
            _zero,
            _limit,
            _minimum,
        )
        _series: list[dict[str, Any]] = []
        for _label, _cls, _values in _columns:
            _known: list[float] = [_v for _v in _values if _v is not None]
            _line_points, _areas = cls._paths(fractions, _values, _lo, _hi)
            _series.append(
                {
                    "label": _label,
                    "cls": _cls,
                    "lines": _line_points,
                    "areas": _areas,
                    "last": cls._text(_known[-1]),
                    "min": cls._text(min(_known)),
                    "avg": cls._text(statistics.fmean(_known)),
                    "max": cls._text(max(_known)),
                    "values": [None if _v is None else round(_v, 2) for _v in _values],
                }
            )
        _shares: list[float] = [_i / cls._ticks for _i in range(cls._ticks + 1)]
        return {
            "id": _id,
            "title": _title,
            "size": _size,
            "unit": _unit,
            "series": _series,
            "ticks": [
                {"text": cls._text(_lo + (_hi - _lo) * _s), "top": (1 - _s) * 100, "y": (1 - _s) * cls._height}
                for _s in _shares
            ],
            "times": times,
        }

    @classmethod
    def _tiles(
        cls,
        last: dict[str, Any],
    ) -> list[dict[str, Any]]:
        _tiles: list[dict[str, Any]] = []

        def _add(
            label: str,
            value: str,
            detail: str = "",
            pct: float | None = None,
        ) -> None:
            _tiles.append({"label": label, "value": value, "detail": detail, "pct": pct})

        for _label, _key, _used, _total in (
            ("cpu", "cpu_percent", "", ""),
            ("memory", "mem_percent", "mem_used_mb", "mem_total_mb"),
            ("swap", "swap_percent", "", ""),
            ("disk /", "disk_percent", "disk_used_mb", "disk_total_mb"),
        ):
            _pct: float | None = cls._number(last, _key)
            if _pct is not None:
                _detail: str = f"{Shape.mb(last.get(_used))} / {Shape.mb(last.get(_total))}" if _used else ""
                _add(_label, f"{_pct:.0f}%", _detail, _pct)
        if cls._number(last, "proc_mem_mb") is not None:
            _add("process memory", Shape.mb(last["proc_mem_mb"]))
        if cls._number(last, "proc_cpu_percent") is not None:
            _add("process cpu", f"{cls._text(last['proc_cpu_percent'])}%", "100% is one full core")
        return _tiles
