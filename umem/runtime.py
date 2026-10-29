"""Provider/runner controls and explicitly verified local quota metadata."""

from dataclasses import dataclass, fields
from datetime import datetime
import json
from pathlib import Path

from .config import validate_model
from .contracts import finite, integer


@dataclass(frozen=True, slots=True)
class RuntimeConfig:
    timeout_seconds: float = 30
    max_attempts_per_episode: int = 3
    backoff_base_seconds: float = 1
    max_backoff_seconds: float = 15
    max_prompt_bytes: int = 16000
    input_token_overhead: int = 128
    thinking_budget: int | None = None
    feedback_mode: str = "stored"
    thinking_level: str | None = None

    def __post_init__(self):
        for value in (self.timeout_seconds, self.backoff_base_seconds, self.max_backoff_seconds):
            finite(value)
            if value <= 0:
                raise ValueError("Runtime time controls must be positive")
        for value in (self.max_attempts_per_episode, self.max_prompt_bytes, self.input_token_overhead):
            integer(value, 1)
        if self.timeout_seconds > 60 or self.max_backoff_seconds > 60 or self.max_attempts_per_episode > 5:
            raise ValueError("Runtime retry/timeout bounds exceed initial-study controls")
        if self.thinking_budget is not None:
            integer(self.thinking_budget)
        validate_thinking(self.thinking_budget, self.thinking_level)
        if self.feedback_mode not in {"stored", "exact"}:
            raise ValueError("Unknown feedback mode")


def validate_thinking(budget, level):
    if level is not None and (type(level) is not str or level not in {"minimal", "low", "medium", "high"}):
        raise ValueError("Unknown thinking level")
    if budget is not None and level is not None:
        raise ValueError("Thinking budget and level are mutually exclusive")


@dataclass(frozen=True, slots=True)
class Quotas:
    verified_model_id: str | None
    verified_at_utc: str | None
    requests_per_minute: int | None
    input_tokens_per_minute: int | None
    requests_per_day: int | None
    free_tier_confirmed: bool
    source: str

    def __post_init__(self):
        validate_model(self.verified_model_id)
        if type(self.free_tier_confirmed) is not bool:
            raise ValueError("Free-tier status must be Boolean")
        for value in (self.requests_per_minute, self.input_tokens_per_minute, self.requests_per_day):
            if value is not None:
                integer(value, 1)
        if self.source not in {"unverified", "ai_studio", "mock"}:
            raise ValueError("Unknown quota verification source")
        if self.verified_at_utc is not None:
            parsed = datetime.fromisoformat(self.verified_at_utc.replace("Z", "+00:00"))
            if parsed.utcoffset() is None:
                raise ValueError("Quota verification requires a timezone")

    def require_live(self, model: str):
        if (not self.free_tier_confirmed or self.source != "ai_studio" or self.verified_at_utc is None
                or self.verified_model_id is None or self.verified_model_id.removeprefix("models/") != model.removeprefix("models/")
                or any(v is None for v in (self.requests_per_minute, self.input_tokens_per_minute, self.requests_per_day))):
            raise ValueError("Live requests require recorded free-tier confirmation and model-specific quota limits")


def load_record(path: Path, cls):
    def unique(pairs):
        data = {}
        for k, v in pairs:
            if k in data:
                raise ValueError("Duplicate runtime/quota field")
            data[k] = v
        return data
    data = json.loads(path.read_text(), object_pairs_hook=unique)
    if type(data) is not dict or set(data) != {f.name for f in fields(cls)}:
        raise ValueError("Runtime/quota configuration has missing or unknown fields")
    return cls(**data)


def mock_quotas(model="gemini-mock"):
    return Quotas(model, None, 1000000, 1000000000, 1000000, False, "mock")
