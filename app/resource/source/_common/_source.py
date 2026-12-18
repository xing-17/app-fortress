from __future__ import annotations

import importlib
import inspect
import pkgutil
import threading
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from pathlib import Path
from types import ModuleType
from typing import Any, ClassVar

from app.internal.abstract.domain import IAbstractDomain
from app.internal.constant.geocountry import GeoCountry
from app.internal.constant.sourceboard import SourceBoard
from app.internal.constant.sourceprovider import (
    SourceFetchType,
    SourceProvider,
    SourceProviderType,
)
from app.internal.logstream import LogStream
from app.protocol.storage.storage import Storage
from app.resource.source._common._dataset import BaseDataset
from app.setting._source import UnionSourceSetting


@dataclass(kw_only=True)
class BaseSource(
    IAbstractDomain,
    ABC,
):
    """
    Base class for data sources, each source owns a collection of datasets

    Args:
    ----------
        provider (SourceProvider):
            Source provider, declared by the subclass
        type (SourceProviderType):
            Source provider type, declared by the subclass
        board (SourceBoard):
            Source board, declared by the subclass
        country (GeoCountry):
            Source country, declared by the subclass
        name (str):
            Source name
        description (str | None):
            Source description
        max_threads (int):
            Datasets of the source a node runs at the same time, default is 1
        provision_path (Path | str | None):
            Folder of manual downloads, default is ./local/provision/source/<name>
        log_stream (LogStream | None):
            Source log stream, a stream named after the source is used when omitted
        storage (Storage | None):
            Where the vault of the source is, handed to its datasets, default is None (the datasets cannot run)
        owner (str | None):
            Who runs the datasets: the node name, or a label of the compute, default is the source name

    Methods:
    ----------
        list_dataset_classes() -> list[type[BaseDataset]]:
            Discover dataset classes under the subclass `_datasets_module`,
            raising TypeError if any of them is abstract.
        from_setting(setting: UnionSourceSetting, log_stream: LogStream | None = None, storage: Storage | None = None, owner: str | None = None) -> BaseSource:
            Build the source from its setting.
        list_dataset_names() -> list[str]:
            List the names of all discovered datasets.
        get_dataset_class(name: str) -> type[BaseDataset] | None:
            Get a discovered dataset class by name, None if not found.
        dataset(name: str) -> BaseDataset:
            Construct a dataset by name (once, then cached) with the source log stream, storage, name,
            owner and the provider kwargs. One instance per dataset.
        list_datasets() -> list[BaseDataset]:
            Construct (lazily, then cached) all datasets of the source.
        list_logs(limit: int | None = 500) -> list:
            Read the records of the source log stream.
        show() -> None:
            Log the source and its dataset names.
        export() -> dict[str, Any]:
            Export the source as a dictionary.

    """

    # Enforced public class variables
    provider: ClassVar[SourceProvider]
    type: ClassVar[SourceProviderType]
    board: ClassVar[SourceBoard]
    country: ClassVar[GeoCountry]
    fetch_type: ClassVar[SourceFetchType]

    # Enforced private class variables
    _datasets_module: ClassVar[str]
    _provision_base_path: ClassVar[Path] = Path("./local/provision/source")

    # Enforced public instance variables
    name: str
    description: str | None = None
    max_threads: int = 1
    provision_path: Path | str | None = None
    log_stream: LogStream | None = None
    storage: Storage | None = field(default=None, repr=False)
    owner: str | None = None

    # Enforced private instance variables
    _dataset_classes: list[type[BaseDataset]] = field(
        default_factory=list,
        init=False,
        repr=False,
        compare=False,
    )
    _datasets: dict[str, BaseDataset] = field(
        default_factory=dict,
        init=False,
        repr=False,
        compare=False,
    )
    _lock: threading.RLock = field(
        default_factory=threading.RLock,
        init=False,
        repr=False,
        compare=False,
    )

    def __post_init__(self) -> None:
        if self.max_threads < 1:
            raise ValueError("max_threads must be at least 1")
        if self.provision_path is None:
            _path: Path = self._provision_base_path / self.name
        else:
            _path = Path(self.provision_path)
        self.provision_path = _path.expanduser().resolve()
        if self.log_stream is None:
            self.log_stream = LogStream(name=self.name)
        if self.owner is None:
            self.owner = self.name
        self._dataset_classes = self.list_dataset_classes()

    @classmethod
    def list_dataset_classes(cls) -> list[type[BaseDataset]]:
        _package: ModuleType = importlib.import_module(cls._datasets_module)
        _result: list[type[BaseDataset]] = []
        _module_infos = pkgutil.iter_modules(
            path=_package.__path__,
            prefix=f"{_package.__name__}.",
        )
        for _module_info in _module_infos:
            _module = importlib.import_module(_module_info.name)
            for _, _member in inspect.getmembers(_module, inspect.isclass):
                if _member.__module__ != _module.__name__:
                    continue
                if not issubclass(_member, BaseDataset) or _member is BaseDataset:
                    continue
                if inspect.isabstract(_member):
                    # Raise if the dataset class is abstract
                    raise TypeError(
                        f"{_member.__module__}.{_member.__name__} is abstract, "
                        f"unimplemented: {sorted(_member.__abstractmethods__)}"
                    )
                _result.append(_member)
        return _result

    @classmethod
    @abstractmethod
    def from_setting(
        cls,
        setting: UnionSourceSetting,
        log_stream: LogStream | None = None,
        storage: Storage | None = None,
        owner: str | None = None,
    ) -> BaseSource: ...

    def _dataset_kwargs(
        self,
        klass: type[BaseDataset],
    ) -> dict[str, Any]:
        # Provider specific fields of the dataset class
        return {}

    def list_dataset_names(self) -> list[str]:
        return [_klass.name for _klass in self._dataset_classes]

    def get_dataset_class(
        self,
        name: str,
    ) -> type[BaseDataset] | None:
        for dataset_class in self._dataset_classes:
            if dataset_class.name == name:
                return dataset_class
        return None

    def dataset(
        self,
        name: str,
    ) -> BaseDataset:
        with self._lock:
            if name in self._datasets:
                return self._datasets[name]
            _klass: type[BaseDataset] | None = self.get_dataset_class(name)
            if not _klass:
                raise ValueError(f"Dataset '{name}' not found.")
            _dataset: BaseDataset = _klass(
                log_stream=self.log_stream,
                storage=self.storage,
                source=self.name,
                owner=self.owner,
                **self._dataset_kwargs(_klass),
            )
            self._datasets[name] = _dataset
            return _dataset

    def list_datasets(self) -> list[BaseDataset]:
        with self._lock:
            return [self.dataset(name=_klass.name) for _klass in self._dataset_classes]

    def list_logs(
        self,
        limit: int | None = 500,
    ) -> list:
        with self._lock:
            return list(self.log_stream.read(limit=limit))

    def show(self) -> None:
        self.log_stream.info(f"Source {self.provider} {self.name}")
        for dataset_name in self.list_dataset_names():
            self.log_stream.info(f" - Dataset {dataset_name}")

    def export(self) -> dict[str, Any]:
        return {
            "provider": str(self.provider),
            "type": str(self.type),
            "board": str(self.board),
            "country": str(self.country),
            "fetch_type": str(self.fetch_type),
            "name": self.name,
            "description": self.description,
            "max_threads": self.max_threads,
            "provision_path": str(self.provision_path),
        }
