from __future__ import annotations

import argparse
import sys
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from app.setting.service import McpHostServiceSetting, NodeServiceSetting, WebHostServiceSetting

# Start order of `fortress up`: hosts come after the node they front
_SERVICES = ("node", "mcphost", "webhost")


def _load_node_setting(args: argparse.Namespace) -> NodeServiceSetting:
    # Imported here so `--help` does not load the resource layer
    from app.resource._global.setting import GlobalSetting

    GlobalSetting.load(args.setting_path)
    _res: NodeServiceSetting = GlobalSetting.get_services().node
    return _res


def _load_mcphost_setting(args: argparse.Namespace) -> McpHostServiceSetting:
    from app.resource._global.setting import GlobalSetting

    GlobalSetting.load(args.setting_path)
    _res: McpHostServiceSetting = GlobalSetting.get_services().mcphost
    return _res


def _load_webhost_setting(args: argparse.Namespace) -> WebHostServiceSetting:
    from app.resource._global.setting import GlobalSetting

    GlobalSetting.load(args.setting_path)
    _res: WebHostServiceSetting = GlobalSetting.get_services().webhost
    return _res


# --------------------------------------------------
# fortress auth
# --------------------------------------------------


def _auth_new(args: argparse.Namespace) -> int:
    import secrets

    print(secrets.token_hex(32))
    return 0


# --------------------------------------------------
# fortress node
# --------------------------------------------------


def _node_start(args: argparse.Namespace) -> int:
    # Imported here so `fortress auth` works
    # without the node extra (uvicorn, duckdb)
    from app.resource._global.setting import GlobalSetting
    from app.service._common.auth import TokenAuth
    from app.service.machine.service.service import MachineService
    from app.service.node.service.http import serve
    from app.service.node.service.service import NodeService

    _setting = _load_node_setting(args)
    _auth = TokenAuth(_setting.auth)
    _machine = MachineService(GlobalSetting.get_services().machine)
    serve(
        service=NodeService(
            setting=_setting,
            machine=_machine,
            node=GlobalSetting.get_system().node,
        ),
        auth=_auth,
        host=args.host,
        port=args.port,
    )
    return 0


# --------------------------------------------------
# fortress mcphost
# --------------------------------------------------


def _mcphost_start(args: argparse.Namespace) -> int:
    # Imported here so the other commands work without the mcphost extra (mcp, httpx)
    from app.service._common.auth import TokenAuth
    from app.service.mcphost.service.http import serve
    from app.service.mcphost.service.service import McpHostService

    _setting = _load_mcphost_setting(args)
    try:
        _auth = TokenAuth(_setting.auth)
        _service = McpHostService(_setting, node=args.node, auth=_auth)
        serve(
            service=_service,
            host=args.host,
            port=args.port,
            log_level=args.log_level,
        )
    except (ValueError, OSError, RuntimeError) as e:
        print(str(e), file=sys.stderr)
        return 1
    return 0


# --------------------------------------------------
# fortress webhost
# --------------------------------------------------


def _webhost_start(args: argparse.Namespace) -> int:
    # Imported here so the other commands work without the webhost extra (jinja2, httpx)
    from app.service.webhost.service.http import serve
    from app.service.webhost.service.service import WebHostService

    _setting = _load_webhost_setting(args)
    try:
        _service = WebHostService(_setting)
        serve(
            service=_service,
            host=args.host,
            port=args.port,
            log_level=args.log_level,
        )
    except (ValueError, OSError, RuntimeError) as e:
        print(str(e), file=sys.stderr)
        return 1
    return 0


# --------------------------------------------------
# All service control
# --------------------------------------------------


def _selected_services(args: argparse.Namespace) -> list[str]:
    from app.resource._global.setting import GlobalSetting

    # `--only` overrides the `enabled` flags of services.yaml
    if args.only:
        return [_s for _s in _SERVICES if _s in args.only]
    GlobalSetting.load(args.setting_path)
    _services = GlobalSetting.get_services()
    return [_s for _s in _SERVICES if getattr(_services, _s).enabled]


def _up(args: argparse.Namespace) -> int:
    import signal
    import socket
    import subprocess
    import time

    _base = [sys.executable, "-m", "app.cline"]
    _common = ["--setting-path", args.setting_path] if args.setting_path else []
    _procs: list[subprocess.Popen] = []

    def _wait_port(host: str, port: int, timeout: float = 30.0) -> bool:
        _end = time.monotonic() + timeout
        while time.monotonic() < _end:
            try:
                with socket.create_connection((host, port), timeout=1):
                    return True
            except OSError:
                time.sleep(0.3)
        return False

    def _stop(*_: object) -> None:
        for _p in _procs:
            if _p.poll() is None:
                _p.send_signal(signal.SIGINT)

    signal.signal(signal.SIGINT, _stop)
    signal.signal(signal.SIGTERM, _stop)

    _names = _selected_services(args)
    if not _names:
        print("no service to start, enable one in services.yaml or pass --only", file=sys.stderr)
        return 1

    # Hosts reach the node over HTTP, so a local node has to be listening first
    if "node" in _names:
        _node_setting = _load_node_setting(args)
        _procs.append(subprocess.Popen([*_base, "node", "start", *_common]))
        if not _wait_port(_node_setting.host, _node_setting.port):
            _stop()
            print("node did not come up", file=sys.stderr)
            return 1
    for _name in _names:
        if _name != "node":
            _procs.append(subprocess.Popen([*_base, _name, "start", *_common]))

    # 任何一个退出就带停另一个
    while all(_p.poll() is None for _p in _procs):
        time.sleep(0.5)
    _stop()
    return max((_p.wait() for _p in _procs), default=0)


# --------------------------------------------------
# Parser
# --------------------------------------------------


def _build_cline() -> argparse.ArgumentParser:
    _common = argparse.ArgumentParser(add_help=False)
    _common.add_argument(
        "--setting-path",
        default=None,
        help="settings directory, default as the node",
    )

    # Build the main parser for the fortress CLI
    _parser = argparse.ArgumentParser(
        prog="fortress",
        description="Fortress command line",
    )
    _groups = _parser.add_subparsers(
        dest="group",
        required=True,
    )

    # Auth group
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

    # Node group
    _node = _groups.add_parser(
        "node",
        help="run the data node",
    )
    _node_cmds = _node.add_subparsers(
        dest="command",
        required=True,
    )
    _start = _node_cmds.add_parser(
        "start",
        parents=[_common],
        help="start the node until interrupted",
    )
    _start.add_argument(
        "--host",
        default=None,
        help="listen host, default from the setting",
    )
    _start.add_argument(
        "--port",
        type=int,
        default=None,
        help="listen port, default from the setting",
    )
    _start.set_defaults(handler=_node_start)

    # Mcphost group
    _mcphost = _groups.add_parser(
        "mcphost",
        help="run the MCP host in front of a node",
    )
    _mcphost_cmds = _mcphost.add_subparsers(
        dest="command",
        required=True,
    )
    _mcphost_run = _mcphost_cmds.add_parser(
        "start",
        parents=[_common],
        help="start the MCP host until interrupted",
    )
    _mcphost_run.add_argument(
        "--node",
        default=None,
        help="serve only this node of the setting, default all of them",
    )
    _mcphost_run.add_argument(
        "--host",
        default=None,
        help="listen host, default from the setting",
    )
    _mcphost_run.add_argument(
        "--port",
        type=int,
        default=None,
        help="listen port, default from the setting",
    )
    _mcphost_run.add_argument(
        "--log-level",
        default="info",
        choices=["critical", "error", "warning", "info", "debug"],
        help="log level of the HTTP server",
    )
    _mcphost_run.set_defaults(handler=_mcphost_start)

    # Webhost group
    _webhost = _groups.add_parser(
        "webhost",
        help="run the web console in front of the nodes",
    )
    _webhost_cmds = _webhost.add_subparsers(
        dest="command",
        required=True,
    )
    _webhost_run = _webhost_cmds.add_parser(
        "start",
        parents=[_common],
        help="start the web console until interrupted",
    )
    _webhost_run.add_argument(
        "--host",
        default=None,
        help="listen host, default from the setting",
    )
    _webhost_run.add_argument(
        "--port",
        type=int,
        default=None,
        help="listen port, default from the setting",
    )
    _webhost_run.add_argument(
        "--log-level",
        default="info",
        choices=["critical", "error", "warning", "info", "debug"],
        help="log level of the HTTP server",
    )
    _webhost_run.set_defaults(handler=_webhost_start)

    # Up command
    _up_cmd = _groups.add_parser(
        "up",
        parents=[_common],
        help="start all services together",
    )
    _up_cmd.add_argument(
        "--only",
        nargs="+",
        choices=_SERVICES,
        default=None,
        help="start just these services, default the ones enabled in services.yaml",
    )
    _up_cmd.set_defaults(handler=_up)

    return _parser


def main(argv: list[str] | None = None) -> int:
    _args = _build_cline().parse_args(argv)
    return _args.handler(_args)


if __name__ == "__main__":
    raise SystemExit(main())
