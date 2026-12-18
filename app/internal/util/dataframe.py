from __future__ import annotations

import hashlib
from io import BytesIO

import polars as pl
import polars.datatypes as pldt

from app.internal.abstract.utility import IAbstractUtility


class IDataframe(IAbstractUtility):
    """
    Dataframe Utility for Polars operations.

    Methods:
    ----------
        stringify_column_type(type: pl.DataType) -> str:
            Convert a Polars DataType to its string representation.
        resolve_column_type(name: str) -> pl.DataType:
            Resolve a column type name to its corresponding Polars DataType.
        to_parquet_bytes(df: pl.DataFrame, compression: str = "zstd", metadata: dict[str, str] | None = None) -> bytes:
            Convert a Polars DataFrame to Parquet bytes with optional compression and metadata.
        to_fingerprint(data: bytes | memoryview, length: int | None = None) -> str:
            Generate a SHA-256 fingerprint of the given data, optionally truncated to the specified length.

    """

    @staticmethod
    def _datatype_namespace() -> dict[str, type]:
        _result: dict[str, type] = {}
        for _name, _obj in vars(pldt).items():
            if isinstance(_obj, type) and issubclass(_obj, pl.DataType):
                _result[_name] = _obj
        return _result

    @staticmethod
    def stringify_column_type(type: pl.DataType) -> str:
        return str(type)

    @staticmethod
    def resolve_column_type(name: str) -> pl.DataType:
        _namespace = IDataframe._datatype_namespace()
        _obj = _namespace.get(name)
        if _obj is None:
            raise ValueError(f"Unknown column type: {name!r}")
        if isinstance(_obj, type) and issubclass(_obj, pl.DataType):
            return _obj()
        if isinstance(_obj, pl.DataType):
            return _obj
        raise ValueError(f"Not a polars DataType: {name!r}")

    @staticmethod
    def to_parquet_bytes(
        df: pl.DataFrame,
        compression: str = "zstd",
        metadata: dict[str, str] | None = None,
    ) -> bytes:
        with BytesIO() as buf:
            df.write_parquet(
                buf,
                compression=compression,
                use_pyarrow=False,
                metadata=metadata,
            )
            return buf.getvalue()

    @staticmethod
    def to_fingerprint(
        data: bytes | memoryview,
        length: int | None = None,
    ) -> str:
        _res: str = hashlib.sha256(data).hexdigest()
        if length is not None:
            if length > 0 and length < len(_res):
                _res = _res[:length]
        return _res
