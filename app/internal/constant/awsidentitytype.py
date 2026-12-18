from __future__ import annotations

from enum import StrEnum


class AWSIdentityType(StrEnum):
    """
    AWS identity type enumeration.

    Values:
    ----------
        CHAIN: Default boto3 credential chain (env vars, shared profile, container/instance role)
        AK: Static access key, optionally with a session token

    """

    CHAIN = "chain"
    AK = "ak"
