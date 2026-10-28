"""Defense-in-depth redaction. Configuration and ledgers do not accept raw credentials."""

import logging
import re


def redact(text: str) -> str:
    text = re.sub(r"-----BEGIN [^-\r\n]*PRIVATE KEY-----.*?-----END [^-\r\n]*PRIVATE KEY-----", "[REDACTED PRIVATE KEY]", text, flags=re.S)
    text = re.sub(r"AIza[A-Za-z0-9_-]{20,}", "[REDACTED API KEY]", text)
    text = re.sub(r"(?i)(Bearer\s+)[A-Za-z0-9._~+/=-]+", r"\1[REDACTED]", text)
    text = re.sub(r'''(?i)(["']?(?:api[_-]?key|access[_-]?token|refresh[_-]?token)["']?\s*[=:]\s*)(?:"[^"]*"|'[^']*'|[^\s,;]+)''', r"\1[REDACTED]", text)
    return text


class SafeFormatter(logging.Formatter):
    def format(self, record):
        # Redact after formatting, including interpolated args and exception text.
        return redact(super().format(record))
