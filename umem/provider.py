"""One-call Gemini boundary. No credentials or client are read at import time."""

from dataclasses import asdict, dataclass
import hashlib
import hmac
from importlib.metadata import version
import json
import logging
import os
import re
from pathlib import Path
import stat
import time
from typing import Callable, Protocol

from .budget import ErrorCategory, LedgerError
from .config import DecodingConfig, canonical_json
from .contracts import finite, integer
from .runtime import RuntimeConfig, validate_thinking
from .security import SafeFormatter


@dataclass(frozen=True, slots=True)
class InferenceRequest:
    prompt: str
    decoding: DecodingConfig
    thinking_budget: int | None = None
    thinking_level: str | None = None

    def __post_init__(self):
        if type(self.prompt) is not str or not self.prompt or type(self.decoding) is not DecodingConfig or self.decoding.model_id is None:
            raise ValueError("Inference requires text and an explicit model")
        if self.thinking_budget is not None:
            integer(self.thinking_budget)
        validate_thinking(self.thinking_budget, self.thinking_level)
        if self.decoding.model_id.removeprefix("models/").startswith("gemma-") and (
                self.thinking_budget is not None or self.thinking_level not in {None, "minimal", "high"}):
            raise ValueError("Gemma supports only enabled/high or disabled/minimal thinking")

    def fingerprint(self, namespace: str) -> str:
        payload = {"provider_namespace": namespace, "prompt": self.prompt,
                   "decoding": asdict(self.decoding), "thinking_budget": self.thinking_budget}
        # Preserve legacy fingerprints when the new optional control is absent.
        if self.thinking_level is not None:
            payload["thinking_level"] = self.thinking_level
        return hashlib.sha256(canonical_json(payload).encode()).hexdigest()


@dataclass(frozen=True, slots=True)
class ProviderResponse:
    text: str | None
    input_tokens: int | None = None
    output_tokens: int | None = None
    thinking_tokens: int | None = None
    total_tokens: int | None = None
    latency_ms: float = 0
    finish_reason: str | None = None
    cached_input_tokens: int | None = None
    tool_input_tokens: int | None = None

    def __post_init__(self):
        if self.text is not None and type(self.text) is not str:
            raise ValueError("Provider text must be a string or null")
        for value in (self.input_tokens, self.output_tokens, self.thinking_tokens, self.total_tokens,
                      self.cached_input_tokens, self.tool_input_tokens):
            if value is not None:
                integer(value)
        finite(self.latency_ms)
        if self.latency_ms < 0:
            raise ValueError("Negative response latency")


class ProviderFailure(RuntimeError):
    def __init__(self, category: ErrorCategory, retry_after: float | None = None, *, status_code=None, quota_evidence=()):
        if type(category) is not ErrorCategory:
            raise ValueError("Unknown provider failure category")
        if retry_after is not None:
            finite(retry_after)
            if retry_after < 0:
                raise ValueError("Negative retry delay")
        self.category = category
        self.retry_after = retry_after
        if status_code is not None and (type(status_code) is not int or not 100 <= status_code <= 599):
            raise ValueError("Invalid HTTP status")
        self.status_code = status_code
        # Allowlisted structured fields only, never raw server messages or dimensions.
        self.quota_evidence = tuple(quota_evidence)
        for quota_id, limit in self.quota_evidence:
            if (type(quota_id) is not str or not re.fullmatch(r"[A-Za-z0-9_.-]{1,160}", quota_id)
                    or "AIza" in quota_id or (limit is not None and (type(limit) is not int or limit < 0))):
                raise ValueError("Invalid sanitized quota evidence")
        # Never retain the SDK exception, response body, headers, or message.
        super().__init__(category.value)


class DispatchTicket:
    """The database callback atomically claims one committed dispatch, once."""
    def __init__(self, namespace: str, request_sha256: str, claim: Callable[[], None]):
        self.namespace, self.request_sha256, self._claim = namespace, request_sha256, claim

    def consume(self, request: InferenceRequest, namespace: str):
        if namespace != self.namespace or request.fingerprint(namespace) != self.request_sha256:
            raise LedgerError("Dispatch ticket does not match provider/request")
        self._claim()


class Provider(Protocol):
    namespace: str
    is_mock: bool
    def generate(self, request: InferenceRequest, ticket: DispatchTicket) -> ProviderResponse: ...


def _classify(code: int, details: dict) -> ErrorCategory:
    if code in {401, 403}:
        return ErrorCategory.PERMISSION
    if code == 429:
        # Inspect only structured quota identifiers, never persist raw messages.
        payload = details.get("error", details) if type(details) is dict else {}
        identifiers = []
        detail_rows = payload.get("details", []) if type(payload) is dict else []
        for row in detail_rows if type(detail_rows) is list else []:
            if type(row) is dict:
                violations = row.get("violations", [])
                for item in violations if type(violations) is list else []:
                    if type(item) is dict:
                        if str(item.get("quotaValue", "")) == "0":
                            return ErrorCategory.QUOTA_UNKNOWN
                        identifiers.append(str(item.get("quotaId", "")).lower())
        if any("perday" in value or "per_day" in value for value in identifiers):
            return ErrorCategory.DAILY_QUOTA
        if identifiers and all("perminute" in value or "per_minute" in value for value in identifiers):
            return ErrorCategory.THROTTLED
        return ErrorCategory.QUOTA_UNKNOWN
    if code in {408, 504}:
        return ErrorCategory.TIMEOUT
    if code in {500, 502, 503}:
        return ErrorCategory.TRANSIENT
    return ErrorCategory.INVALID_REQUEST


def _retry_delay(details, response):
    values = []
    if response is not None:
        values.append(response.headers.get("Retry-After"))
    payload = details.get("error", details) if type(details) is dict else {}
    rows = payload.get("details", []) if type(payload) is dict else []
    for row in rows if type(rows) is list else []:
        if type(row) is dict and str(row.get("@type", "")).endswith("RetryInfo"):
            values.append(str(row.get("retryDelay", "")).removesuffix("s"))
    for value in values:
        try:
            delay = float(value)
            if 0 <= delay <= 86400:
                return delay
        except (TypeError, ValueError):
            pass
    return None


def _quota_evidence(details):
    payload = details.get("error", details) if type(details) is dict else {}
    rows = payload.get("details", []) if type(payload) is dict else []
    result = []
    for row in rows if type(rows) is list else []:
        if type(row) is not dict:
            continue
        items = row.get("violations", [])
        for item in items if type(items) is list else []:
            if type(item) is not dict:
                continue
            name, value = item.get("quotaId"), str(item.get("quotaValue", ""))
            if (type(name) is str and re.fullmatch(r"[A-Za-z0-9_.-]{1,160}", name) and "AIza" not in name):
                result.append((name, int(value) if value.isascii() and value.isdigit() and len(value) <= 12 else None))
    return tuple(result[:20])


def _read_key(path: Path) -> str:
    fd = os.open(path, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0))
    with os.fdopen(fd) as handle:
        info = os.fstat(handle.fileno())
        if not stat.S_ISREG(info.st_mode) or stat.S_IMODE(info.st_mode) != 0o600:
            raise ValueError("Key file must be regular and owner-only")
        value = handle.read(257).strip()
    if not 16 <= len(value) <= 256 or any(c.isspace() for c in value):
        raise ValueError("Invalid key file; value not recorded")
    return value


def key_matches_masked_suffix(path: Path, suffix: str) -> bool:
    """Compare an AI Studio masked identifier inside the secret boundary.

    Returns a Boolean only; never return, hash, or print credential material.
    """
    if type(suffix) is not str or re.fullmatch(r"[A-Za-z0-9_-]{4}", suffix) is None:
        raise ValueError("Expected a four-character masked key identifier")
    return hmac.compare_digest(_read_key(path)[-4:], suffix)


class GeminiProvider:
    is_mock = False

    def __init__(self, key_path: Path, runtime: RuntimeConfig, *, httpx_client=None):
        from google import genai
        from google.genai import types
        self.namespace = f"gemini-developer-v1beta:google-genai-{version('google-genai')}:adapter-v1"
        self.runtime = runtime
        self._types = types
        options = types.HttpOptions(base_url="https://generativelanguage.googleapis.com", api_version="v1beta",
                                    timeout=int(runtime.timeout_seconds*1000), retry_options=types.HttpRetryOptions(attempts=1),
                                    client_args={"trust_env": False, "follow_redirects": False}, httpx_client=httpx_client)
        self._client = genai.Client(api_key=_read_key(key_path), vertexai=False, enterprise=False, http_options=options)
        logging.getLogger("google.genai").setLevel(logging.WARNING)

    def close(self):
        self._client.close()

    def generate(self, request: InferenceRequest, ticket: DispatchTicket) -> ProviderResponse:
        from google.genai import errors
        import httpx
        ticket.consume(request, self.namespace)
        settings = self._types.GenerateContentConfig(temperature=request.decoding.temperature,
                    max_output_tokens=request.decoding.max_output_tokens, automatic_continuation=False,
                    automatic_function_calling=self._types.AutomaticFunctionCallingConfig(disable=True))
        if request.thinking_budget is not None:
            settings.thinking_config = self._types.ThinkingConfig(thinking_budget=request.thinking_budget)
        elif request.thinking_level is not None:
            settings.thinking_config = self._types.ThinkingConfig(thinking_level=request.thinking_level)
        started = time.monotonic()
        try:
            response = self._client.models.generate_content(model=request.decoding.model_id, contents=request.prompt, config=settings)
            # Read visible text only; thought/tool parts are not task answers.
            parts = response.candidates[0].content.parts if response.candidates and response.candidates[0].content else []
            text_parts = [p.text for p in (parts or []) if p.text is not None and not p.thought]
            usage = response.usage_metadata
            def count(name, fallback=None):
                value = getattr(usage, name, None) if usage else None
                if value is None and fallback:
                    value = getattr(usage, fallback, None) if usage else None
                return value
            return ProviderResponse("".join(text_parts) if text_parts else None,
                count("prompt_token_count"), count("response_token_count", "candidates_token_count"),
                count("thoughts_token_count"), count("total_token_count"), (time.monotonic()-started)*1000,
                str(response.candidates[0].finish_reason) if response.candidates else None,
                count("cached_content_token_count"), count("tool_use_prompt_token_count"))
        except errors.APIError as exc:
            category = _classify(exc.code, exc.details)
            raise ProviderFailure(category, _retry_delay(exc.details, exc.response),
                                  status_code=exc.code, quota_evidence=_quota_evidence(exc.details)) from None
        except httpx.TimeoutException:
            raise ProviderFailure(ErrorCategory.TIMEOUT) from None
        except httpx.TransportError:
            raise ProviderFailure(ErrorCategory.NETWORK) from None
        except (ValueError, TypeError, AttributeError):
            raise ProviderFailure(ErrorCategory.INVALID_REQUEST) from None


class MockProvider:
    is_mock = True

    def __init__(self, outcomes=(ProviderResponse("0", 4, 1, 0, 5),), *, label="constant-zero-v1"):
        self.outcomes = tuple(outcomes)
        if not self.outcomes or any(not isinstance(x, (ProviderResponse, ProviderFailure)) for x in self.outcomes):
            raise ValueError("Mock provider requires responses or categorized failures")
        identity = [asdict(x) if isinstance(x, ProviderResponse) else {"error": x.category.value} for x in self.outcomes]
        self.namespace = "mock:" + hashlib.sha256(canonical_json([label, identity]).encode()).hexdigest()
        self.calls = 0

    def generate(self, request: InferenceRequest, ticket: DispatchTicket) -> ProviderResponse:
        ticket.consume(request, self.namespace)
        item = self.outcomes[min(self.calls, len(self.outcomes)-1)]
        self.calls += 1
        if isinstance(item, ProviderFailure):
            raise item
        return item
