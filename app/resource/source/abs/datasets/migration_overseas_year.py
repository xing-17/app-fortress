from __future__ import annotations

from typing import ClassVar

from app.internal.constant.frequencyoption import FrequencyOption
from app.protocol.metadata.column_annotation import ColumnAnnotation
from app.resource.source.abs.dataset import ABSDataset


class MigrationOverseasYearDataset(ABSDataset):
    """
    ABS Net Overseas Migration (dataflow NOM_FY), partitioned by snapshotdate

    Args:
    ----------
        name (str):
            Dataset name, fixed to "migration_overseas_year"
        partitions (list[str]):
            Partition keys of the dataset, fixed to ["snapshotdate"]
        frequency (FrequencyOption):
            Update frequency, fixed to FrequencyOption.YEAR
        dataflow_id (str):
            ABS dataflow id, fixed to "NOM_FY"

    """

    name: ClassVar[str] = "migration_overseas_year"
    partitions: ClassVar[list[str]] = ["snapshotdate"]
    frequency: ClassVar[FrequencyOption] = FrequencyOption.YEAR
    description: ClassVar[str] = (
        "Annual net overseas migration (NOM) by financial year, "
        "broken down by age, sex and state/territory. "
        "Geographic coverage: Australia/State."
    )
    dataflow_id: ClassVar[str] = "NOM_FY"
    column_annotations: ClassVar[list[ColumnAnnotation]] = [
        *ABSDataset.column_annotations,
        ColumnAnnotation(
            name="MEASURE",
            description="What is counted: 1 NOM arrivals, 2 NOM departures, 3 Net Overseas Migration.",
        ),
        ColumnAnnotation(
            name="AGE",
            description="Age: TOT All ages, single years such as 45, or five-year groups coded A<first age> such as A40 for 40-44 and A50 for 50-54, and 6599 for 65 and over.",
        ),
        ColumnAnnotation(
            name="SEX",
            description="Sex: 1 Males, 2 Females, 3 Persons.",
        ),
        ColumnAnnotation(
            name="REGION",
            description=(
                "State or territory: AUS Australia, 1 New South Wales, 2 Victoria, 3 Queensland, 4 South Australia, "
                "5 Western Australia, 6 Tasmania, 7 Northern Territory, 8 Australian Capital Territory, 9 Other Territories."
            ),
        ),
        ColumnAnnotation(
            name="FREQ",
            description="Frequency of the series: A annual, Q quarterly, M monthly.",
        ),
        ColumnAnnotation(
            name="REPYEAREND",
            description="Year end of the reporting period, e.g. 30-6 Year Ending 30 June, 31-12 Year Ending 31 December.",
        ),
    ]
