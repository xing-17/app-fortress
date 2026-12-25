"""Command line: `fortress start [--setting settings/node.yaml]`, or `python -m fortress_app start`."""

from __future__ import annotations

import argparse
import os
import secrets
import sys
from typing import ClassVar


class FortressCommand:
    """
    The `fortress` command.

    Methods:
    ----------
        run(argv: list[str] | None = None) -> int:
            `start` serves what the setting describes, `secret` prints a new node secret.

    """

    # ---------- Class variables ----------
    _default_setting: ClassVar[str] = "settings/node.yaml"

    # ---------- Class methods ----------
    @classmethod
    def run(
        cls,
        argv: list[str] | None = None,
    ) -> int:
        _parser: argparse.ArgumentParser = argparse.ArgumentParser(
            prog="fortress",
            description="Fortress node, and on the primary node its web console and MCP",
        )
        _commands = _parser.add_subparsers(
            dest="command",
            required=True,
        )
        _start = _commands.add_parser(
            "start",
            help="serve what the setting describes",
        )
        _start.add_argument(
            "--setting",
            default=cls._default_setting,
            help=f"setting file, default {cls._default_setting}",
        )
        _commands.add_parser(
            "secret",
            help="print a new node secret",
        )
        _args: argparse.Namespace = _parser.parse_args(argv)
        if _args.command == "secret":
            print(secrets.token_hex(32))
            return 0
        return cls._serve(_args.setting)

    # ---------- Private methods ----------
    @classmethod
    def _serve(
        cls,
        path: str,
    ) -> int:
        if hasattr(os, "geteuid") and os.geteuid() == 0:
            print("refusing to run as root, run as a normal user (the service user)", file=sys.stderr)
            return 1

        # Imported here so `--help` is quick
        from fortress_app.service.stack import NodeStack
        from fortress_app.setting import NodeSetting

        try:
            NodeStack(NodeSetting.load(path)).serve()
        except (ValueError, OSError) as e:
            print(str(e), file=sys.stderr)
            return 1
        return 0


def main() -> int:
    return FortressCommand.run()


if __name__ == "__main__":
    raise SystemExit(main())
