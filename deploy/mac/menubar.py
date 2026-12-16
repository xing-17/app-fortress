"""Menu bar shell for `fortress start` on macOS, for personal use."""

import os
import signal
import subprocess
import sys
import threading
from pathlib import Path

import rumps
from rumps.rumps import _nsimage_from_file

_HERE = Path(__file__).resolve().parent
_ROOT = _HERE.parents[1]
_ICON_ON = _HERE / "icon.png"
_ICON_OFF = _HERE / "icon-off.png"
_ICON_SIZE = (26, 18)
_FORTRESS = _ROOT / ".venv" / "bin" / "fortress"
_LOG = _ROOT / "logs" / "menubar.log"
_STOP_TIMEOUT = 15


class FortressMenu(rumps.App):
    def __init__(self) -> None:
        super().__init__("Fortress", quit_button=None)
        self._proc: subprocess.Popen | None = None
        self._stopping = False
        self._status = rumps.MenuItem("stopped")
        self._start = rumps.MenuItem("Start", callback=self._on_start)
        self._stop = rumps.MenuItem("Stop", callback=self._on_stop)
        self._restart = rumps.MenuItem("Restart", callback=self._on_restart)
        self.menu = [
            self._status,
            None,
            self._start,
            self._stop,
            self._restart,
            None,
            rumps.MenuItem("Open settings", callback=lambda _: self._open(_ROOT / "settings")),
            rumps.MenuItem("Open logs", callback=lambda _: self._open(_ROOT / "logs")),
            None,
            rumps.MenuItem("Quit", callback=self._on_quit),
        ]
        self._refresh()
        self._timer = rumps.Timer(lambda _: self._refresh(), 2)
        self._timer.start()
        self._spawn()

    # ---- process ----

    def _running(self) -> bool:
        return self._proc is not None and self._proc.poll() is None

    def _spawn(self) -> None:
        if self._running() or self._stopping:
            return
        _LOG.parent.mkdir(parents=True, exist_ok=True)
        with _LOG.open("ab") as _out:
            # New session so the whole process group can be signalled on stop
            self._proc = subprocess.Popen(
                [str(_FORTRESS), "start"],
                cwd=_ROOT,
                stdout=_out,
                stderr=subprocess.STDOUT,
                start_new_session=True,
            )

    def _terminate(self) -> None:
        _proc = self._proc
        if _proc is None or _proc.poll() is not None:
            return
        os.killpg(_proc.pid, signal.SIGTERM)
        try:
            _proc.wait(timeout=_STOP_TIMEOUT)
        except subprocess.TimeoutExpired:
            os.killpg(_proc.pid, signal.SIGKILL)
            _proc.wait()

    def _stop_async(self, then=None) -> None:
        if self._stopping:
            return
        self._stopping = True
        self._refresh()

        def _work() -> None:
            try:
                self._terminate()
            finally:
                self._stopping = False
            if then is not None:
                then()

        threading.Thread(target=_work, daemon=True).start()

    # ---- ui ----

    def _set_icon(self, path: Path) -> None:
        # rumps forces 20x20 on App.icon, which squashes the logo
        if self._icon != str(path):
            self._icon = str(path)
            self._icon_nsimage = _nsimage_from_file(str(path), dimensions=_ICON_SIZE, template=True)
            try:
                self._nsapp.setStatusBarIcon()
            except AttributeError:
                pass

    def _refresh(self) -> None:
        if self._stopping:
            _state, _icon, self.title = "stopping ...", _ICON_OFF, " …"
        elif self._running():
            _state, _icon, self.title = "running", _ICON_ON, None
        elif self._proc is not None and self._proc.returncode not in (None, 0, -signal.SIGTERM):
            _state, _icon, self.title = f"exited ({self._proc.returncode})", _ICON_OFF, " ⚠️"
        else:
            _state, _icon, self.title = "stopped", _ICON_OFF, None
        self._set_icon(_icon)
        self._status.title = f"Fortress: {_state}"
        _up = self._running()
        self._start.set_callback(None if _up or self._stopping else self._on_start)
        self._stop.set_callback(self._on_stop if _up and not self._stopping else None)
        self._restart.set_callback(self._on_restart if _up and not self._stopping else None)

    @staticmethod
    def _open(path: Path) -> None:
        subprocess.run(["open", str(path)], check=False)

    def _on_start(self, _: rumps.MenuItem) -> None:
        self._spawn()
        self._refresh()

    def _on_stop(self, _: rumps.MenuItem) -> None:
        self._stop_async()

    def _on_restart(self, _: rumps.MenuItem) -> None:
        self._stop_async(then=self._spawn)

    def _on_quit(self, _: rumps.MenuItem | None = None) -> None:
        self._timer.stop()
        self._terminate()
        rumps.quit_application()


def main() -> int:
    if not _FORTRESS.exists():
        print(f"{_FORTRESS} not found, run `make env` first", file=sys.stderr)
        return 1
    _app = FortressMenu()
    # launchd stops the shell with SIGTERM, the child lives in its own session so take it down too
    signal.signal(signal.SIGTERM, lambda *_: _app._on_quit())
    _app.run()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
