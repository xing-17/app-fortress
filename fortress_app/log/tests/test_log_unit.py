from __future__ import annotations

import json
from pathlib import Path

import pytest

from fortress_app.log import NodeLog


class TestNodeLog:
    @pytest.mark.parametrize(
        "text",
        [
            "LINE 1: CREATE OR REPLACE SECRET s (TYPE s3, KEY_ID 'hidden-1', SECRET 'hidden''2')",
            "LINE 1: ..., SESSION_TOKEN 'hidden-cut-off",
            "GET https://b.s3/a?X-Amz-Signature=hidden-3&x-amz-security-token=hidden-4",
            "{'access_key_secret': 'hidden-5', 'password': 'hidden-6'}",
            "<Error><AWSAccessKeyId>hidden-7</AWSAccessKeyId></Error>",
            "Authorization: Bearer hidden-0123456789abcdef",
            "no such key LTAIhidden0123456789",
        ],
    )
    def test_quoted_credentials_are_masked_everywhere(
        self,
        tmp_path: Path,
        text: str,
    ):
        _log: NodeLog = NodeLog(tmp_path)
        try:
            raise RuntimeError(text)
        except RuntimeError as e:
            _log.logger.error(
                str(e),
                extra={"metadata": {"message": str(e), "nested": [str(e)]}},
                exc_info=True,
            )
        (_row,) = _log.tail()
        _log.close()
        assert "hidden" not in json.dumps(_row)
        assert "Traceback" in _row["exception"] and "***" in _row["exception"]

    def test_ordinary_errors_are_kept_as_they_are(
        self,
        tmp_path: Path,
    ):
        _text: str = "cannot refresh credentials: ClientError; SignatureDoesNotMatch: missing bearer token"
        _log: NodeLog = NodeLog(tmp_path)
        _log.logger.info(_text)
        (_row,) = _log.tail()
        _log.close()
        assert _row["message"] == _text
