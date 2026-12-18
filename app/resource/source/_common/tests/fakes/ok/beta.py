from __future__ import annotations

from typing import ClassVar

from app.protocol.metadata.column_annotation import ColumnAnnotation
from app.resource.source._common.tests.fakes.base import FakeDataset


class BetaDataset(FakeDataset):
    name: ClassVar[str] = "beta"
    partitions: ClassVar[list[str]] = ["year"]
    column_annotations: ClassVar[list[ColumnAnnotation]] = [
        ColumnAnnotation(name="a", description="First column", unit="kg"),
        ColumnAnnotation(name="b", description="Second column"),
    ]
