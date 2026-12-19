from __future__ import annotations

import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, ClassVar

import polars as pl
import requests

from app.internal.constant.sourceprovider import SourceProvider
from app.internal.util.clock import IClock
from app.protocol.constant.constant import WriteMode
from app.protocol.metadata.column_annotation import ColumnAnnotation
from app.resource._client.web.client import WebClient
from app.resource.accessory.jitter.jitter import Jitter
from app.resource.accessory.retry.retry import Retry
from app.resource.source._common._dataset import BaseDataset


@dataclass(kw_only=True)
class ABSDataset(BaseDataset):
    """
    Base class for ABS datasets, constructed via `ABSSource.dataset()`

    Every run pulls the whole dataflow through the ABS SDMX REST API as CSV
    and stores it as one `snapshotdate` partition (dated in UTC),
    revisions are left to downstream models.

    Args:
    ----------
        provider (SourceProvider):
            Source provider, fixed to SourceProvider.ABS
        name (str):
            Dataset name, declared by the subclass
        partitions (list[str]):
            Partition keys of the dataset, declared by the subclass
        frequency (FrequencyOption):
            Update frequency, declared by the subclass
        write_mode (WriteMode):
            Fixed to WriteMode.OVERWRITE, a run of the same day replaces the snapshot
        description (str):
            Dataset description, default is ""
        column_annotations (list[ColumnAnnotation]):
            Columns shared by every dataflow, subclasses append their own dimensions
        dataflow_id (str):
            ABS dataflow id, e.g. "JV", declared by the subclass
        agency_id (str):
            SDMX agency id, default is "ABS"
        version (str | None):
            Dataflow version, e.g. "2.0.0", default is None (the latest version)
        key (str):
            SDMX series key, default is "all"
        low_memory (bool):
            Read every column but `OBS_VALUE` as Categorical instead of String, for a dataflow too big to hold as
            strings (millions of rows); the stored dtypes follow, default is False
        base_url (str):
            ABS SDMX REST API root
        jitter (Jitter):
            Random sleep before the request, default is 0 ~ 0.2 seconds
        retry (Retry):
            Retry policy of the request, default is 5 retries with exponential backoff
        client (WebClient):
            HTTP client shared by the source
        timeout_seconds (float):
            Timeout of a single request, shared by the source
        log_stream (LogStream):
            Log stream shared by the source

    Methods:
    ----------
        fetch(params: dict | None = None) -> pl.DataFrame:
            Fetch the dataflow as CSV, `params` are passed as query string (e.g. startPeriod).
            A "NoRecordsFound" reply is an empty frame, any other error is raised.
        transform(df: pl.DataFrame) -> pl.DataFrame:
            Cast `OBS_VALUE` to float and add `snapshotdate`, subclasses may extend it.

    """

    # Enforced public class variables
    provider: ClassVar[SourceProvider] = SourceProvider.ABS
    write_mode: ClassVar[WriteMode] = WriteMode.OVERWRITE
    # [Inherited] name: ClassVar[str] = ?
    # [Inherited] partitions: ClassVar[list[str]] = ?
    # [Inherited] frequency: ClassVar[FrequencyOption] = ?
    # [Inherited] description: ClassVar[str] = ""
    dataflow_id: ClassVar[str]
    agency_id: ClassVar[str] = "ABS"
    version: ClassVar[str | None] = None
    # Columns shared by every dataflow, subclasses append the ones of their own
    column_annotations: ClassVar[list[ColumnAnnotation]] = [
        ColumnAnnotation(
            name="DATAFLOW",
            description="Dataflow reference in the form ABS:<dataflow id>(<version>), e.g. ABS:JV(1.0).",
        ),
        ColumnAnnotation(
            name="TIME_PERIOD",
            description="Reference period of the observation, as text: YYYY for annual, YYYY-Qn for quarterly and YYYY-MM for monthly data, e.g. 2025, 2026-Q3, 2026-09.",
        ),
        ColumnAnnotation(
            name="OBS_VALUE",
            description=(
                "Observed value of the series in the reference period. "
                "Its unit is UNIT_MEASURE, multiplied by 10^UNIT_MULT in dataflows that carry UNIT_MULT. "
                "It is null when the value is not available or not published, see OBS_STATUS."
            ),
            unit="see UNIT_MEASURE",
        ),
        ColumnAnnotation(
            name="UNIT_MEASURE",
            description="Unit code of OBS_VALUE, e.g. NUM number, PSNS persons, AUD Australian dollars, PCT percent, PCT_PTS percentage points, IN index numbers, NA not applicable.",
        ),
        ColumnAnnotation(
            name="OBS_STATUS",
            description=(
                "Observation status flag, null for a regular value. "
                "p preliminary and subject to revision, r revised, k estimate, q not available, s break in time series, "
                "u not applicable, o nil or rounded to zero, "
                "w/x/y/z sampling variability from too high to relative standard error above 50%, to be used with caution or not at all."
            ),
        ),
        ColumnAnnotation(
            name="OBS_COMMENT",
            description="Free-text comment ABS attaches to the observation, null for most rows.",
        ),
        ColumnAnnotation(
            name="snapshotdate",
            description="Date the dataflow was pulled, in UTC. It is the partition key, not an ABS field.",
        ),
    ]
    key: ClassVar[str] = "all"
    low_memory: ClassVar[bool] = False
    base_url: ClassVar[str] = "https://data.api.abs.gov.au/rest"
    jitter: ClassVar[Jitter] = Jitter(
        min_seconds=0.5,
        max_seconds=1.5,
    )
    # The API is flaky, 4xx other than 429 never recovers by retrying
    retry: ClassVar[Retry] = Retry(
        max_retries=5,
        interval=5,
        backoff_rate=2.0,
        critical_error_exprs=[
            "400 Client Error*",
            "401 Client Error*",
            "403 Client Error*",
            "404 Client Error*",
            "422 Client Error*",
        ],
    )

    # Enforced private class variables
    _no_records_body: ClassVar[str] = "NoRecordsFound"

    # Enforced instance variables
    # [Inherited] log_stream: LogStream
    client: WebClient = field(repr=False)
    timeout_seconds: float = 60

    def __post_init__(self) -> None:
        if self.timeout_seconds <= 0:
            raise ValueError("timeout_seconds must be greater than 0")

    def _data_url(self) -> str:
        if self.version is None:
            _ref: str = self.dataflow_id
        else:
            _ref: str = f"{self.agency_id},{self.dataflow_id},{self.version}"
        return f"{self.base_url}/data/{_ref}/{self.key}"

    def _request(
        self,
        params: dict[str, Any],
    ) -> pl.DataFrame:
        try:
            _response: requests.Response = self.client.request(
                "GET",
                self._data_url(),
                params=params,
                stream=True,
                timeout=self.timeout_seconds,
            )
        except requests.HTTPError as e:
            # ABS answers 404 for an empty result too
            # only its body tells it from an unknown dataflow
            _failed: requests.Response | None = e.response
            _is_none: bool = _failed is None
            _is_404: bool = _failed.status_code == 404
            _is_no_rec: bool = _failed.text.strip() == self._no_records_body
            if not _is_none and _is_404 and _is_no_rec:
                return pl.DataFrame()
            raise

        # The body goes to disk, a big dataflow is over a gigabyte and must not sit in memory as bytes
        with tempfile.TemporaryDirectory() as _dir:
            _path: Path = Path(_dir) / "data.csv"
            try:
                with _path.open("wb") as _file:
                    for _chunk in _response.iter_content(chunk_size=1024 * 1024):
                        _file.write(_chunk)
            finally:
                _response.close()
            if _path.stat().st_size <= 4096 and not _path.read_bytes().strip():
                return pl.DataFrame()
            return self._read_csv(_path)

    def _read_csv(
        self,
        path: Path,
    ) -> pl.DataFrame:
        # Everything is read as string
        # `transform` owns the typing
        if not self.low_memory:
            return pl.read_csv(path, infer_schema=False)

        _columns: list[str] = pl.read_csv(path, n_rows=1, infer_schema=False).columns
        _schema: dict[str, Any] = {_c: pl.String if _c == "OBS_VALUE" else pl.Categorical for _c in _columns}
        return pl.read_csv(path, schema_overrides=_schema, low_memory=True)

    def _fetch(
        self,
        params: dict[str, Any],
    ) -> pl.DataFrame:
        _retry: Retry = self.retry.clone(logstream=self.log_stream)
        for _attempt in _retry.attempts():
            with _attempt:
                return self._request(params)
        _msg: str = f"ABS request failed after dataflow={self.dataflow_id}, params={params}"
        raise RuntimeError(_msg)

    def fetch(
        self,
        params: dict[str, Any] | None = None,
    ) -> pl.DataFrame:
        _params: dict[str, Any] = {**(params or {}), "format": "csv"}
        if self.jitter:
            self.jitter.run()
        _df: pl.DataFrame = self._fetch(_params)
        if _df.is_empty():
            _msg: str = f"ABS dataflow '{self.dataflow_id}' returned no records, params={params}"
            self.log_stream.warning(_msg)
        else:
            _msg: str = f"Fetch '{self.dataflow_id}' row={_df.height} OK"
            self.log_stream.debug(_msg)
        return _df

    def transform(
        self,
        df: pl.DataFrame,
    ) -> pl.DataFrame:
        if df.is_empty():
            return df
        _res: pl.DataFrame = df
        if "OBS_VALUE" in df.columns:
            _res = df.with_columns(pl.col("OBS_VALUE").cast(pl.Float64, strict=False))
            _lost: int = _res["OBS_VALUE"].null_count() - df["OBS_VALUE"].null_count()
            if _lost > 0:
                _msg: str = f"{_lost} unparsable values of 'OBS_VALUE' set null"
                self.log_stream.warning(_msg)
        return self._col_add_snapshotdate(_res)

    def _col_add_snapshotdate(
        self,
        frame: pl.DataFrame,
    ) -> pl.DataFrame:
        _snapshotdate: str = IClock.current_snapshotdate()
        return frame.with_columns(pl.lit(_snapshotdate).alias("snapshotdate"))
