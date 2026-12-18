from __future__ import annotations

import json
import os
import re
from pathlib import Path
from typing import Any, Self, get_args

import yaml
from pydantic import BaseModel, model_validator
from pydantic_core import PydanticUndefined

_ENV_REF = re.compile(r"\$\{([A-Za-z_][A-Za-z0-9_]*)\}")


def _expand_env(value: Any) -> Any:
    # Replace `${NAME}` in every string of a loaded YAML
    # a name that is not set is an error
    if isinstance(value, str):

        def _sub(match: re.Match[str]) -> str:
            _name = match.group(1)
            _env = os.environ.get(_name)
            if _env is None:
                _msg: str = f"environment variable {_name} is not set"
                raise ValueError(_msg)
            return _env

        return _ENV_REF.sub(_sub, value)
    if isinstance(value, list):
        return [_expand_env(_v) for _v in value]
    if isinstance(value, dict):
        return {_k: _expand_env(_v) for _k, _v in value.items()}
    return value


class IAbstractSetting(BaseModel):
    """
    Abstract setting class for fortress.

    Methods:
    ----------
        from_yaml(path: str | Path) -> Self:
            Load settings from a YAML file, `${NAME}` is replaced by the environment variable.
        from_dict(data: dict) -> Self:
            Load settings from a dictionary.
        export() -> dict:
            Export settings to a dictionary.
        describe() -> str:
            Return a JSON string representation of the settings.

    """

    @classmethod
    def from_yaml(
        cls,
        path: str | Path,
    ) -> Self:
        resolved = Path(path).expanduser().resolve()
        if not resolved.is_file():
            raise FileNotFoundError(f"YAML not found: {resolved}")

        try:
            with resolved.open("r", encoding="utf-8") as f:
                data = yaml.safe_load(f)
        except yaml.YAMLError as e:
            raise ValueError(f"Failed to read YAML: {e}") from e

        try:
            data = _expand_env(data)
        except ValueError as e:
            raise ValueError(f"{resolved.name}: {e}") from e

        return cls(**data)

    @classmethod
    def from_dict(
        cls,
        data: dict,
    ) -> Self:
        return cls(**data)

    @model_validator(mode="before")
    @classmethod
    def _prepare(cls, data) -> dict:
        if isinstance(data, dict):
            data = dict(data)

            for name, field_info in cls.model_fields.items():
                if name not in data:
                    continue
                if data[name] is not None:
                    continue

                # Check if fields has a default value or default factory
                _has_factory = field_info.default_factory is not None
                _not_undefined = field_info.default is not PydanticUndefined
                _has_default = _has_factory or _not_undefined

                # Check if the field accepts None
                _accepts_none = type(None) in get_args(field_info.annotation)

                # Only remove the field if it has a default and does not accept None
                if _has_default and not _accepts_none:
                    del data[name]

        return data

    @property
    def cls_name(self) -> str:
        return str(self.__class__.__name__).lower()

    def export(self) -> dict:
        return self.model_dump(
            mode="json",
            round_trip=True,
        )

    def describe(self) -> str:
        return json.dumps(
            self.export(),
            indent=4,
            ensure_ascii=False,
            sort_keys=True,
        )
