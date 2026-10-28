"""Durable, serialized reservation ledger. Reservations are never refunded.

This module never sends requests. A future provider must mark a reservation
dispatched immediately before sending. Ambiguous attempts remain charged.
"""

from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timezone
from enum import StrEnum
from pathlib import Path
import os
import re
import sqlite3
import uuid

from .config import BudgetConfig, HARD_REQUEST_LIMIT, Stage, validate_model
from .contracts import identifier, integer


class BudgetExceeded(RuntimeError):
    pass


class LedgerError(RuntimeError):
    pass


class AttemptStatus(StrEnum):
    RESERVED = "reserved"
    DISPATCHED = "dispatched"
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    AMBIGUOUS = "ambiguous"
    CANCELLED = "cancelled"


class ErrorCategory(StrEnum):
    PERMISSION = "permission"
    DAILY_QUOTA = "daily_quota"
    THROTTLED = "throttled"
    TRANSIENT = "transient"
    TIMEOUT = "timeout"
    INVALID_OUTPUT = "invalid_output"
    INTERRUPTED = "interrupted"
    CANCELLED = "cancelled"
    QUOTA_UNKNOWN = "quota_unknown"
    INVALID_REQUEST = "invalid_request"
    NETWORK = "network"


@dataclass(frozen=True, slots=True)
class Attempt:
    attempt_id: str
    run_id: str
    request_sha256: str
    model_id: str
    status: AttemptStatus
    reserved_at: str
    updated_at: str
    input_tokens: int | None
    output_tokens: int | None
    thinking_tokens: int | None
    error_category: ErrorCategory | None


@dataclass(frozen=True, slots=True)
class BudgetSummary:
    global_limit: int
    reserved_units: int
    dispatched_attempts: int
    remaining_units: int


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="microseconds")


def validate_sha256(value: str) -> None:
    if not isinstance(value, str) or not re.fullmatch(r"[a-f0-9]{64}", value):
        raise ValueError("Expected a SHA-256 hexadecimal digest")


class BudgetLedger:
    """One database shared by every experiment in a workspace.

    ``path`` is explicit for isolated tests. Production commands must use
    ``open_project_ledger`` so config/run IDs cannot choose a fresh budget.
    Stage ceilings and global limits are persisted, not caller overrides.
    """

    def __init__(self, path: Path, limits: BudgetConfig):
        self.path = Path(path)
        self.limits = limits
        if self.path.is_symlink():
            raise LedgerError("Ledger must not be a symbolic link")
        self.path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        # Create the SQLite file privately before sqlite3 opens it.
        fd = os.open(self.path, os.O_CREAT | os.O_RDWR | getattr(os, "O_NOFOLLOW", 0), 0o600)
        os.close(fd)
        os.chmod(self.path, 0o600)
        self.db = sqlite3.connect(self.path, timeout=15, isolation_level=None)
        self.db.row_factory = sqlite3.Row
        try:
            self.db.execute("PRAGMA foreign_keys=ON")
            self.db.execute("PRAGMA busy_timeout=15000")
            self.db.execute("PRAGMA synchronous=FULL")
            # Rollback journal + BEGIN IMMEDIATE is sufficient for small, single-writer runs.
            self.db.executescript("""
                CREATE TABLE IF NOT EXISTS budget_metadata (
                    singleton INTEGER PRIMARY KEY CHECK(singleton=1),
                    schema_version INTEGER NOT NULL CHECK(schema_version=1),
                    global_limit INTEGER NOT NULL CHECK(global_limit BETWEEN 1 AND 3000),
                    feasibility_limit INTEGER NOT NULL CHECK(feasibility_limit BETWEEN 1 AND 40),
                    pilot_limit INTEGER NOT NULL CHECK(pilot_limit BETWEEN 1 AND 500)
                );
                CREATE TABLE IF NOT EXISTS experiment_runs (
                    run_id TEXT PRIMARY KEY,
                    stage TEXT NOT NULL CHECK(stage IN ('offline','feasibility','pilot','main')),
                    config_sha256 TEXT NOT NULL,
                    model_id TEXT,
                    created_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS attempts (
                    attempt_id TEXT PRIMARY KEY,
                    run_id TEXT NOT NULL REFERENCES experiment_runs(run_id),
                    request_sha256 TEXT NOT NULL,
                    model_id TEXT NOT NULL,
                    status TEXT NOT NULL CHECK(status IN ('reserved','dispatched','succeeded','failed','ambiguous','cancelled')),
                    reserved_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    dispatched_at TEXT,
                    input_tokens INTEGER CHECK(input_tokens IS NULL OR input_tokens>=0),
                    output_tokens INTEGER CHECK(output_tokens IS NULL OR output_tokens>=0),
                    thinking_tokens INTEGER CHECK(thinking_tokens IS NULL OR thinking_tokens>=0),
                    error_category TEXT
                );
            """)
            with self.transaction():
                stored = self.db.execute("SELECT * FROM budget_metadata WHERE singleton=1").fetchone()
                desired = (limits.global_limit, limits.feasibility_limit, limits.pilot_limit)
                if stored is None:
                    self.db.execute("INSERT INTO budget_metadata VALUES(1,1,?,?,?)", desired)
                elif (stored["schema_version"] != 1 or
                      tuple(stored[k] for k in ("global_limit", "feasibility_limit", "pilot_limit")) != desired):
                    raise LedgerError("Persisted budget limits differ; changing config cannot reset or enlarge the budget")
        except BaseException:
            self.db.close()
            raise

    @contextmanager
    def transaction(self):
        nested = self.db.in_transaction
        savepoint = "umem_" + uuid.uuid4().hex
        self.db.execute(f"SAVEPOINT {savepoint}" if nested else "BEGIN IMMEDIATE")
        try:
            yield
            self.db.execute(f"RELEASE SAVEPOINT {savepoint}" if nested else "COMMIT")
        except BaseException:
            if nested:
                self.db.execute(f"ROLLBACK TO SAVEPOINT {savepoint}")
                self.db.execute(f"RELEASE SAVEPOINT {savepoint}")
            else:
                self.db.execute("ROLLBACK")
            raise

    def close(self):
        self.db.close()

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.close()

    def register_run(self, run_id: str, stage: Stage, config_sha256: str, model_id: str | None):
        identifier(run_id)
        validate_sha256(config_sha256)
        validate_model(model_id)
        if type(stage) is not Stage:
            raise ValueError("Invalid stage")
        if stage is not Stage.OFFLINE and model_id is None:
            raise ValueError("Live-stage registration requires an explicit model")
        with self.transaction():
            old = self.db.execute("SELECT * FROM experiment_runs WHERE run_id=?", (run_id,)).fetchone()
            if old:
                if (old["stage"], old["config_sha256"], old["model_id"]) != (stage.value, config_sha256, model_id):
                    raise LedgerError("Existing run identity cannot change")
                return
            self.db.execute("INSERT INTO experiment_runs VALUES(?,?,?,?,?)",
                            (run_id, stage.value, config_sha256, model_id, utc_now()))

    def summary(self) -> BudgetSummary:
        row = self.db.execute("SELECT COUNT(*) n, COUNT(dispatched_at) d FROM attempts").fetchone()
        return BudgetSummary(self.limits.global_limit, row["n"], row["d"], self.limits.global_limit-row["n"])

    def reserve(self, run_id: str, request_sha256: str, attempt_id: str | None = None) -> Attempt:
        identifier(run_id)
        validate_sha256(request_sha256)
        attempt_id = attempt_id or uuid.uuid4().hex
        identifier(attempt_id)
        with self.transaction():
            run = self.db.execute("SELECT * FROM experiment_runs WHERE run_id=?", (run_id,)).fetchone()
            if run is None:
                raise LedgerError("Run must be registered first")
            stage = Stage(run["stage"])
            cap = {Stage.OFFLINE: 0, Stage.FEASIBILITY: self.limits.feasibility_limit,
                   Stage.PILOT: self.limits.pilot_limit, Stage.MAIN: self.limits.global_limit}[stage]
            used = self.db.execute("SELECT COUNT(*) FROM attempts").fetchone()[0]
            if used >= min(cap, self.limits.global_limit, HARD_REQUEST_LIMIT):
                raise BudgetExceeded("Cumulative request ceiling reached; reservation refused")
            now = utc_now()
            try:
                self.db.execute("""INSERT INTO attempts
                    (attempt_id,run_id,request_sha256,model_id,status,reserved_at,updated_at)
                    VALUES(?,?,?,?,?,?,?)""", (attempt_id, run_id, request_sha256, run["model_id"], "reserved", now, now))
            except sqlite3.IntegrityError:
                raise LedgerError("Attempt identity already exists or reservation is invalid") from None
        return self.get_attempt(attempt_id)

    def get_attempt(self, attempt_id: str) -> Attempt:
        identifier(attempt_id)
        row = self.db.execute("SELECT * FROM attempts WHERE attempt_id=?", (attempt_id,)).fetchone()
        if row is None:
            raise LedgerError("Attempt does not exist")
        return Attempt(row["attempt_id"], row["run_id"], row["request_sha256"], row["model_id"],
                       AttemptStatus(row["status"]), row["reserved_at"], row["updated_at"],
                       row["input_tokens"], row["output_tokens"], row["thinking_tokens"],
                       ErrorCategory(row["error_category"]) if row["error_category"] else None)

    def transition(self, attempt_id: str, status: AttemptStatus, *, error: ErrorCategory | None = None,
                   input_tokens: int | None = None, output_tokens: int | None = None,
                   thinking_tokens: int | None = None) -> Attempt:
        identifier(attempt_id)
        if type(status) is not AttemptStatus or (error is not None and type(error) is not ErrorCategory):
            raise ValueError("Invalid status or error category")
        for tokens in (input_tokens, output_tokens, thinking_tokens):
            if tokens is not None:
                integer(tokens)
        if status in {AttemptStatus.FAILED, AttemptStatus.AMBIGUOUS, AttemptStatus.CANCELLED} and error is None:
            raise ValueError("Unsuccessful attempt requires a categorized reason")
        if status in {AttemptStatus.DISPATCHED, AttemptStatus.SUCCEEDED} and error is not None:
            raise ValueError("Unexpected error category for status")
        if status not in {AttemptStatus.SUCCEEDED, AttemptStatus.FAILED} and any(t is not None for t in (input_tokens, output_tokens, thinking_tokens)):
            raise ValueError("Token usage requires a completed response or categorized failure")
        allowed = {AttemptStatus.RESERVED: {AttemptStatus.DISPATCHED, AttemptStatus.CANCELLED},
                   AttemptStatus.DISPATCHED: {AttemptStatus.SUCCEEDED, AttemptStatus.FAILED, AttemptStatus.AMBIGUOUS}}
        with self.transaction():
            current = self.get_attempt(attempt_id)
            if status not in allowed.get(current.status, set()):
                raise LedgerError("Invalid or repeated attempt transition")
            now = utc_now()
            self.db.execute("""UPDATE attempts SET status=?,updated_at=?,
                dispatched_at=CASE WHEN ?='dispatched' THEN ? ELSE dispatched_at END,
                error_category=?,input_tokens=?,output_tokens=?,thinking_tokens=? WHERE attempt_id=?""",
                (status.value, now, status.value, now, error.value if error else None,
                 input_tokens, output_tokens, thinking_tokens, attempt_id))
        return self.get_attempt(attempt_id)


def open_project_ledger(root: Path, limits: BudgetConfig) -> BudgetLedger:
    """Canonical global budget location, independent of stage and run ID."""
    root = Path(root).resolve()
    directory = root / "runs"
    if directory.is_symlink():
        raise LedgerError("Project runs directory must not be a symbolic link")
    directory.mkdir(parents=True, exist_ok=True, mode=0o700)
    os.chmod(directory, 0o700)
    return BudgetLedger(directory / "experiment-ledger.sqlite3", limits)
