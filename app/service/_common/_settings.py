from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from app.internal.util.environ import IEnviron
from app.internal.util.path import IPath
from app.setting.service import ServicesSetting
from app.setting.system import SystemSetting

SYSTEM_FILE_NAME: str = "system.yaml"
SERVICES_FILE_NAME: str = "services.yaml"
DEFAULT_SETTING_PATH: Path = Path(__file__).resolve().parents[3] / "settings"


@dataclass(frozen=True, kw_only=True)
class ServiceSettings:
    """
    What a server process starts from: the system and the services setting of one settings folder.

    Attributes:
    ----------
        path (Path):
            The settings folder
        system (SystemSetting):
            settings/system.yaml
        services (ServicesSetting):
            settings/services.yaml, defaults when the file does not exist, a host without `nodes` is bound
            to the node of this machine

    """

    path: Path
    system: SystemSetting
    services: ServicesSetting

    @classmethod
    def load(
        cls,
        setting_path: Path | str | None = None,
    ) -> ServiceSettings:
        _path: Path = IPath.resolve(
            value=setting_path,
            default=DEFAULT_SETTING_PATH,
            validate=True,
        )

        # Local only: the cloud has no .env, its variables come from the environment
        IEnviron.load_dotenv(_path / ".env")

        _system: SystemSetting = SystemSetting.from_yaml(IPath.validate_yaml(_path / SYSTEM_FILE_NAME))
        _services_file: Path = _path / SERVICES_FILE_NAME
        if _services_file.exists():
            _services: ServicesSetting = ServicesSetting.from_yaml(IPath.validate_yaml(_services_file))
        else:
            _services = ServicesSetting()
        _services.bind_local_node(_system.node)
        return cls(path=_path, system=_system, services=_services)
