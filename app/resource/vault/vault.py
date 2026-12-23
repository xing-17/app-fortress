from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from app.internal.abstract.domain import IAbstractDomain
from app.internal.logstream import LogStream
from app.protocol.run.run import Run
from app.protocol.run.run_file import RunFile
from app.protocol.run.run_record import RunRecord
from app.protocol.storage.storage import Storage
from app.resource.identity._common._factory import IdentityFactory
from app.resource.identity._common._identity import BaseIdentity
from app.resource.source._common._dataset import BaseDataset
from app.resource.source._common._factory import SourceFactory
from app.resource.source._common._source import BaseSource
from app.resource.vault.storage import build_storage, resolve_identity
from app.setting._vault import AbstractVaultSetting
from app.setting.system import SystemSetting


@dataclass(kw_only=True)
class Vault(IAbstractDomain):
    """
    One data lake: its storage and the sources that write into it, the place a run is located by.

    A vault is what a compute or an entrypoint builds first, then it picks a source and a dataset by name.
    Nothing here recovers the runs a dead process left running, `BaseDataset.fail_interrupted` does it on call.

    Args:
    ----------
        name (str):
            Vault name, unique in the system
        description (str):
            Vault description
        storage (Storage):
            Where the vault is
        sources (dict[str, BaseSource]):
            Sources of the vault by name, all write through the storage
        setting (AbstractVaultSetting | None):
            The setting the vault was built from, a consumer that reads the vault by other means than the
            storage (a query engine) finds where it is here, default is None
        identity (BaseIdentity | None):
            Identity the vault is accessed with, None for a local vault or a vault built without a setting

    Methods:
    ----------
        from_setting(setting: AbstractVaultSetting, identity: BaseIdentity | None = None, log_stream: LogStream | None = None, owner: str | None = None) -> Vault:
            Build the storage and the sources of a vault setting, a source gets a log cloned from `log_stream`.
        load(system: SystemSetting, name: str, log_stream: LogStream | None = None, owner: str | None = None) -> Vault:
            Build the vault `name` of the system: its identity is resolved by name, the owner is the node unless given.
        source(name: str) -> BaseSource:
            A source of the vault.
        dataset(source: str, dataset: str) -> BaseDataset:
            A dataset of a source of the vault.
        run_dataset(source: str, dataset: str, params: dict[str, Any] | None = None, run: Run | None = None) -> RunRecord:
            Run a dataset once and return the finished record, pass an earlier `run` to redrive it.
        compact_dataset(source: str, dataset: str, full: bool = False) -> list[RunFile]:
            Compact what changed in the origin of a dataset and return the compact files, `full` packs everything again.
        export() -> dict[str, Any]:
            Name, filesystem and source names, the storage is not exported.

    Raises:
    ----------
        ValueError: A source or dataset is not in the vault, or the vault or its identity is not in the system.

    """

    name: str
    description: str = ""
    storage: Storage = field(repr=False)
    sources: dict[str, BaseSource] = field(default_factory=dict, repr=False)
    setting: AbstractVaultSetting | None = field(default=None, repr=False)
    identity: BaseIdentity | None = field(default=None, repr=False)

    @classmethod
    def from_setting(
        cls,
        setting: AbstractVaultSetting,
        identity: BaseIdentity | None = None,
        log_stream: LogStream | None = None,
        owner: str | None = None,
    ) -> Vault:
        _identity: BaseIdentity | None = resolve_identity(setting, identity)
        _storage: Storage = build_storage(setting, _identity)
        _sources: dict[str, BaseSource] = {}
        for _setting in setting.sources:
            _log: LogStream | None = None
            if log_stream is not None:
                _log = log_stream.clone(_setting.name, subdir=_setting.name)
            _sources[_setting.name] = SourceFactory.load(
                _setting,
                log_stream=_log,
                storage=_storage,
                owner=owner,
            )
        return cls(
            name=setting.name,
            description=setting.description,
            storage=_storage,
            sources=_sources,
            setting=setting,
            identity=_identity,
        )

    @classmethod
    def load(
        cls,
        system: SystemSetting,
        name: str,
        log_stream: LogStream | None = None,
        owner: str | None = None,
    ) -> Vault:
        _setting: AbstractVaultSetting | None = next((_v for _v in system.vaults if _v.name == name), None)
        if _setting is None:
            _msg: str = f"Vault '{name}' not found, the system has: {', '.join(_v.name for _v in system.vaults)}"
            raise ValueError(_msg)

        _identity: BaseIdentity | None = None
        if isinstance(_setting.identity, str):
            _named = next((_i for _i in system.identities if _i.name == _setting.identity), None)
            if _named is None:
                _msg = f"Vault '{name}': identity '{_setting.identity}' not found in the system identities"
                raise ValueError(_msg)
            _identity = IdentityFactory.load(_named)

        return cls.from_setting(
            _setting,
            identity=_identity,
            log_stream=log_stream if log_stream is not None else LogStream.from_setting(system.log),
            owner=owner or system.node,
        )

    def source(
        self,
        name: str,
    ) -> BaseSource:
        _source: BaseSource | None = self.sources.get(name)
        if _source is None:
            _msg: str = f"Source '{name}' not found in vault '{self.name}', it has: {', '.join(self.sources)}"
            raise ValueError(_msg)
        return _source

    def dataset(
        self,
        source: str,
        dataset: str,
    ) -> BaseDataset:
        return self.source(source).dataset(dataset)

    def run_dataset(
        self,
        source: str,
        dataset: str,
        params: dict[str, Any] | None = None,
        run: Run | None = None,
    ) -> RunRecord:
        return self.dataset(source, dataset).run(params=params, run=run)

    def compact_dataset(
        self,
        source: str,
        dataset: str,
        full: bool = False,
    ) -> list[RunFile]:
        return self.dataset(source, dataset).compact(full=full)

    def export(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "description": self.description,
            "sources": sorted(self.sources),
        }
