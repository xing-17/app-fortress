from __future__ import annotations

import os
import re
from pathlib import Path

from app.internal.abstract.utility import IAbstractUtility

_DOTENV_LINE = re.compile(r"^(?:export\s+)?([A-Za-z_][A-Za-z0-9_]*)\s*=\s*(.*)$")


class IEnviron(IAbstractUtility):
    """
    Utility class for interacting with env vars.

    Methods:
    ----------
        get_variable(name: str | None, default: str | None = None) -> str | None:
            Retrieves the value of an environment variable, returning the default if not set.
        set_variable(name: str, value: str) -> None:
            Sets the value of an environment variable.
        load_dotenv(path: Path | str) -> int:
            Loads `KEY=VALUE` lines of a file into the environment, a variable already set wins.
            Returns how many variables were set, 0 when the file does not exist (the cloud has none).

    """

    @staticmethod
    def get_variable(
        name: str | None,
        default: str | None = None,
    ) -> str | None:
        # No variable name to look up (e.g. optional osenv_* setting unset) -> just use the default
        if name is None:
            return default
        return os.getenv(name, default)

    @staticmethod
    def set_variable(
        name: str,
        value: str,
    ) -> None:
        os.environ[name] = value

    @staticmethod
    def load_dotenv(path: Path | str) -> int:
        _path = Path(path)
        if not _path.is_file():
            return 0
        _count = 0
        for _line in _path.read_text(encoding="utf-8").splitlines():
            _match = _DOTENV_LINE.match(_line.strip())
            if _match is None:
                continue
            _name, _value = _match.group(1), _match.group(2).strip()
            if len(_value) >= 2 and _value[0] == _value[-1] and _value[0] in "\"'":
                _value = _value[1:-1]
            elif " #" in _value:
                _value = _value.split(" #", 1)[0].rstrip()
            if _name not in os.environ:
                os.environ[_name] = _value
                _count += 1
        return _count
