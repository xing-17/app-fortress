from __future__ import annotations

import argparse
import sys

# Start order: hosts come after the node they front
_SERVICES = ("node", "mcphost", "webhost")


# --------------------------------------------------
# fortress auth new
# --------------------------------------------------


def _auth_new(args: argparse.Namespace) -> int:
    import secrets

    print(secrets.token_hex(32))
    return 0


# --------------------------------------------------
# One service, runs in its own process
# --------------------------------------------------


def _serve(name: str, setting_path: str | None) -> int:
    # Imported here so `--help` and `auth` work without the service extras
    from app.service._common._settings import ServiceSettings

    _settings = ServiceSettings.load(setting_path)
    _services = _settings.services

    try:
        if name == "node":
            from app.internal.logstream import LogStream
            from app.resource.vault import Vault
            from app.service._common.auth import TokenAuth
            from app.service.machine.service.service import MachineService
            from app.service.node.service.http import serve
            from app.service.node.service.service import NodeService

            _system = _settings.system
            _root_log = LogStream.from_setting(_system.log)
            _vaults = {_v.name: Vault.load(_system, _v.name, log_stream=_root_log) for _v in _system.vaults}
            serve(
                service=NodeService(
                    setting=_services.node,
                    vaults=_vaults,
                    machine=MachineService(_services.machine),
                    node=_system.node,
                    system_log=_root_log,
                ),
                auth=TokenAuth(_services.node.auth),
                host=None,
                port=None,
            )
        elif name == "mcphost":
            from app.service._common.auth import TokenAuth
            from app.service.mcphost.service.http import serve
            from app.service.mcphost.service.service import McpHostService

            serve(
                service=McpHostService(_services.mcphost, node=None, auth=TokenAuth(_services.mcphost.auth)),
                host=None,
                port=None,
                log_level="info",
            )
        else:
            from app.service.webhost.service.http import serve
            from app.service.webhost.service.service import WebHostService

            serve(service=WebHostService(_services.webhost), host=None, port=None, log_level="info")
    except (ValueError, OSError, RuntimeError) as e:
        print(str(e), file=sys.stderr)
        return 1
    return 0


def _serve_process(name: str, setting_path: str | None) -> None:
    raise SystemExit(_serve(name, setting_path))


# --------------------------------------------------
# fortress start
# --------------------------------------------------


def _start(args: argparse.Namespace) -> int:
    import multiprocessing
    import os
    import signal
    import socket
    import time

    if hasattr(os, "geteuid") and os.geteuid() == 0:
        print("refusing to start as root, run as a normal user (the service user)", file=sys.stderr)
        return 1

    from app.service._common._settings import ServiceSettings

    _services = ServiceSettings.load(args.setting_path).services
    _names = [_n for _n in _SERVICES if getattr(_services, _n).enabled]
    if not _names:
        print("no service to start, set `enabled: true` in services.yaml", file=sys.stderr)
        return 1

    _ctx = multiprocessing.get_context("spawn")
    _procs: list[multiprocessing.process.BaseProcess] = []

    def _stop(*_: object) -> None:
        for _p in _procs:
            if _p.is_alive():
                _p.terminate()

    # The node recovers runs and writes the manifests before it listens, which grows with the data
    def _wait_port(host: str, port: int, timeout: float = 300.0) -> bool:
        _end = time.monotonic() + timeout
        while time.monotonic() < _end:
            try:
                with socket.create_connection((host, port), timeout=1):
                    return True
            except OSError:
                time.sleep(0.3)
        return False

    def _spawn(name: str) -> None:
        _p = _ctx.Process(target=_serve_process, args=(name, args.setting_path), name=name)
        _p.start()
        _procs.append(_p)

    signal.signal(signal.SIGINT, _stop)
    signal.signal(signal.SIGTERM, _stop)

    # Hosts reach the node over HTTP, so a local node has to be listening first
    if "node" in _names:
        _spawn("node")
        if not _wait_port(_services.node.host, _services.node.port):
            _stop()
            print("node did not come up", file=sys.stderr)
            return 1
    for _name in _names:
        if _name != "node":
            _spawn(_name)

    # Any process exiting stops the others
    while all(_p.is_alive() for _p in _procs):
        time.sleep(0.5)
    _stop()
    for _p in _procs:
        _p.join()
    # Negative codes are our own SIGTERM, not a failure
    return max((_p.exitcode or 0 for _p in _procs if (_p.exitcode or 0) > 0), default=0)


# --------------------------------------------------
# Parser
# --------------------------------------------------


def _build_cline() -> argparse.ArgumentParser:
    _parser = argparse.ArgumentParser(
        prog="fortress",
        description="Fortress command line",
    )
    _groups = _parser.add_subparsers(
        dest="group",
        required=True,
    )

    _start_cmd = _groups.add_parser(
        "start",
        help="start every service enabled in services.yaml",
    )
    _start_cmd.add_argument(
        "--setting-path",
        default=None,
        help="settings directory, default settings/",
    )
    _start_cmd.set_defaults(handler=_start)

    _auth = _groups.add_parser(
        "auth",
        help="create tokens",
    )
    _auth_cmds = _auth.add_subparsers(
        dest="command",
        required=True,
    )
    _new = _auth_cmds.add_parser(
        "new",
        help="print a random token, put it in the `tokens` of services.yaml",
    )
    _new.set_defaults(handler=_auth_new)

    return _parser


def main(argv: list[str] | None = None) -> int:
    _args = _build_cline().parse_args(argv)
    return _args.handler(_args)


if __name__ == "__main__":
    raise SystemExit(main())
