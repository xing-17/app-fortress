from __future__ import annotations

from importlib import import_module
from typing import ClassVar

from fortress_app.setting import TaskSetting
from fortress_app.task._common._base import BaseTaskProbe


class TaskProbeFactory:
    """
    Probe classes by platform, imported on first use.

    Methods:
    ----------
        load(setting: TaskSetting) -> BaseTaskProbe:
            The probe of the platform.

    """

    # ---------- Class variables ----------
    _registry: ClassVar[dict[str, str]] = {
        "aliyun": "fortress_app.task.aliyun.probe:AliyunTaskProbe",
        "aws": "fortress_app.task.aws.probe:AwsTaskProbe",
    }

    # ---------- Class methods ----------
    @classmethod
    def load(
        cls,
        setting: TaskSetting,
    ) -> BaseTaskProbe:
        _module: str
        _klass: str
        _module, _klass = cls._registry[setting.provider].split(":")
        return getattr(import_module(_module), _klass)(setting)
