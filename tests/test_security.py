import io
import logging

import pytest

from umem.security import SafeFormatter, redact


@pytest.mark.parametrize("text,secret", [
    ("failure api_key=example-secret", "example-secret"),
    ('{"api_key": "example secret"}', "example secret"),
    ("Authorization: Bearer abc.def", "abc.def"),
    ("response " + "AIza" + "x" * 35, "AIza" + "x" * 35),
    ("-----BEGIN OPENSSH PRIVATE KEY-----\nprivate-content\n-----END OPENSSH PRIVATE KEY-----", "private-content"),
])
def test_recognized_credentials_are_redacted(text, secret):
    assert secret not in redact(text)


def test_formatted_args_and_exception_traceback_are_redacted():
    output = io.StringIO()
    handler = logging.StreamHandler(output)
    handler.setFormatter(SafeFormatter("%(levelname)s %(message)s"))
    logger = logging.Logger("phase0-synthetic-redaction-test")
    logger.addHandler(handler)
    secret = "AIza" + "x" * 35
    try:
        raise ValueError(secret)
    except ValueError:
        logger.exception("Failure for %s", secret)
    assert secret not in output.getvalue()
    assert "[REDACTED API KEY]" in output.getvalue()
