from __future__ import annotations

import copy
import dataclasses
import hashlib
import json
import types
from datetime import date, datetime
from enum import Enum
from functools import lru_cache
from pathlib import Path
from typing import (
    Any,
    Literal,
    Self,
    Union,
    get_args,
    get_origin,
    get_type_hints,
)

SECRET_MASK: str = "**********"


def secret_field(**kwargs: Any) -> Any:
    # A field hidden from repr and masked in export
    metadata: dict = dict(kwargs.pop("metadata", None) or {})
    metadata["secret"] = True
    return dataclasses.field(
        repr=False,
        metadata=metadata,
        **kwargs,
    )


@lru_cache(maxsize=None)
def _hints(cls: type) -> dict[str, Any]:
    try:
        return get_type_hints(cls)
    except NameError:
        # A locally defined class, its annotations cannot be resolved
        return {}


def _coerce(
    tp: Any,
    value: Any,
) -> Any:
    # Build a typed value from its plain form: nested domain, enum, datetime, path
    if value is None:
        return None
    origin = get_origin(tp)
    args = get_args(tp)
    if origin in (Union, types.UnionType):
        for arg in args:
            if arg is type(None):
                continue
            try:
                return _coerce(arg, value)
            except (TypeError, ValueError, KeyError):
                continue
        return value
    if origin is Literal:
        for arg in args:
            if arg == value:
                return arg
            if isinstance(arg, Enum) and not isinstance(value, Enum) and arg.value == value:
                return arg
        return value
    if origin in (list, set, frozenset, tuple) and isinstance(value, (list, tuple, set, frozenset)):
        _items = [_coerce(args[0], v) for v in value] if args else list(value)
        return origin(_items)
    if origin is dict and isinstance(value, dict):
        if len(args) == 2:
            return {k: _coerce(args[1], v) for k, v in value.items()}
        return dict(value)
    if isinstance(tp, type):
        if issubclass(tp, IAbstractDomain) and isinstance(value, dict):
            return tp.from_dict(value)
        if issubclass(tp, Enum) and not isinstance(value, tp):
            return tp(value)
        if tp is datetime and isinstance(value, str):
            return datetime.fromisoformat(value)
        if tp is date and isinstance(value, str):
            return date.fromisoformat(value)
        if tp is Path and isinstance(value, str):
            return Path(value)
    return value


def _export(value: Any) -> Any:
    if isinstance(value, IAbstractDomain):
        return value.export()
    if dataclasses.is_dataclass(value) and not isinstance(value, type):
        _res: dict[str, Any] = {}
        for f in dataclasses.fields(value):
            _res[f.name] = _export(getattr(value, f.name))
        return _res
    if isinstance(value, Enum):
        return _export(value.value)
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    if isinstance(value, Path):
        return str(value)
    if isinstance(value, dict):
        return {str(k): _export(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_export(v) for v in value]
    if isinstance(value, (set, frozenset)):
        return sorted((_export(v) for v in value), key=str)
    return value


class IAbstractDomain:
    """
    Abstract domain class for fortress, the base of every resource and record.

    A subclass is a standard dataclass declared with `@dataclass(kw_only=True)`,
    add `frozen=True` for an immutable one. The base itself declares no field.
    Validation is a `__post_init__` raising ValueError, there is no runtime type check.

    Methods:
    ----------
        from_dict(value: dict | Self) -> Self:
            Create an instance from a dict or an existing instance, unknown keys are ignored.
            A key with a None value falls back to the field default unless the field accepts None.
            Nested domains, enums, datetimes and paths are rebuilt from their plain form.
        sha256() -> str:
            Return the SHA256 hash of the JSON representation of the instance.
        clone(**updates) -> Self:
            Create a deep copy with optional field updates.
        export() -> dict:
            Export the instance to a JSON-serializable dictionary, secret fields are masked
            and fields named with a leading underscore are left out.
        describe() -> str:
            Return a JSON string representation of the instance.

    """

    @classmethod
    def from_dict(
        cls,
        value: dict | Self,
    ) -> Self:
        if isinstance(value, cls):
            return value
        if not isinstance(value, dict):
            _msg: str = f"{cls.__name__}.from_dict expects a dict, got {type(value).__name__}"
            raise TypeError(_msg)

        _hints_map = _hints(cls)
        _kwargs: dict[str, Any] = {}
        for _f in dataclasses.fields(cls):  # type: ignore[arg-type]
            if not _f.init or _f.name not in value:
                continue
            _value = value[_f.name]
            _tp = _hints_map.get(_f.name, Any)
            _has_default = _f.default is not dataclasses.MISSING or _f.default_factory is not dataclasses.MISSING
            if _value is None and _has_default and type(None) not in get_args(_tp):
                continue
            _kwargs[_f.name] = _coerce(_tp, _value)
        return cls(**_kwargs)

    @property
    def cls_name(self) -> str:
        return str(self.__class__.__name__).lower()

    def sha256(self) -> str:
        _encoded = self.describe().encode("utf-8")
        return hashlib.sha256(_encoded).hexdigest()

    def clone(
        self,
        **updates: Any,
    ) -> Self:
        _copy = copy.deepcopy(self)
        _res = dataclasses.replace(_copy, **updates)  # type: ignore[type-var]
        # replace() rebuilds init fields only,
        # carry the private state over
        for _f in dataclasses.fields(_copy):  # type: ignore[arg-type]
            if not _f.init:
                object.__setattr__(_res, _f.name, getattr(_copy, _f.name))
        return _res

    def export(self) -> dict:
        _res: dict[str, Any] = {}
        for _f in dataclasses.fields(self):  # type: ignore[arg-type]
            if _f.name.startswith("_"):
                continue
            _value = getattr(self, _f.name)
            if _f.metadata.get("secret") and _value is not None:
                _res[_f.name] = SECRET_MASK
            else:
                _res[_f.name] = _export(_value)
        return _res

    def describe(self) -> str:
        return json.dumps(
            self.export(),
            indent=4,
            ensure_ascii=False,
            sort_keys=True,
        )
