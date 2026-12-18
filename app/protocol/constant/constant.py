from __future__ import annotations

from enum import StrEnum

# Columns every data file carries, the prefix is reserved for the protocol
RESERVED_PREFIX = "_frts_"
COLUMN_RUN_DATETIME = "_frts_run_datetime"
COLUMN_RUN_ID = "_frts_run_id"
RESERVED_COLUMNS = (COLUMN_RUN_DATETIME, COLUMN_RUN_ID)


class Kind(StrEnum):
    """
    Kind of an object stored for a dataset, the value is the directory name.

    Values:
    ----------
        PARTITIONS: Data files, under a tier.
        HEALTH: PartitionHealth of a data file, one to one with it, under a tier.
        DEFINITIONS: Versions of the dataset definition, beside the tiers.
        RUNS: Run records, beside the tiers.

    """

    PARTITIONS = "partitions"
    HEALTH = "health"
    DEFINITIONS = "definitions"
    RUNS = "runs"


class Tier(StrEnum):
    """
    Tier of a dataset, the two tiers are independent assets.

    Values:
    ----------
        ORIGIN: Written by the producer only, the truth.
        COMPACT: Written by the compactor only, can be rebuilt.

    """

    ORIGIN = "origin"
    COMPACT = "compact"


class WriteMode(StrEnum):
    """
    How a write treats the files already in the partition.

    Values:
    ----------
        APPEND: Add the new file only.
        OVERWRITE: After the new file is written, delete the files of older runs in the partition.

    """

    APPEND = "append"
    OVERWRITE = "overwrite"


class EventLevel(StrEnum):
    """
    Severity of an event.

    Values:
    ----------
        INFO: Worth knowing, nothing is wrong.
        WARNING: The data was written but looks off.
        ERROR: Something failed.

    """

    INFO = "info"
    WARNING = "warning"
    ERROR = "error"
