"""Linked, durable extension accounting. No provider construction or network I/O."""
from contextlib import contextmanager
from dataclasses import asdict, dataclass
from datetime import datetime, timedelta, timezone
from decimal import Decimal, localcontext
import fcntl
import json
import math
import os
from pathlib import Path
import sqlite3
import stat
import uuid
from zoneinfo import ZoneInfo

from ..budget import ErrorCategory, LedgerError
from ..contracts import identifier
from ..evaluator import EvaluationResult, parse_prediction
from ..provider import DispatchTicket, InferenceRequest, ProviderResponse
from .preparation import PreparationError, canonical, digest, file_hash, inside, original_worker_exclusion, read_json, write_new

ACTIVATION = "runs/consistency/activation.json"
JOURNAL = "runs/consistency/extension-ledger.sqlite3"
BIRTH = "runs/consistency/journal-birth.json"
MOCK_LINK = "runs/consistency/mock-link.json"
PACIFIC = ZoneInfo("America/Los_Angeles")
RETRYABLE = frozenset((ErrorCategory.TRANSIENT, ErrorCategory.THROTTLED, ErrorCategory.DAILY_QUOTA,
                       ErrorCategory.TIMEOUT, ErrorCategory.NETWORK, ErrorCategory.INTERRUPTED))


class AccountingError(LedgerError):
    pass


class PermanentStop(AccountingError):
    pass


class WorkerBusy(AccountingError):
    pass


class QuotaPause(AccountingError):
    def __init__(self, reason, wake):
        self.reason, self.wake = reason, wake
        super().__init__(reason)


def need(condition, message):
    if not condition:
        raise AccountingError(message)


def pacific_day(now):
    return datetime.fromtimestamp(now, timezone.utc).astimezone(PACIFIC).date().isoformat()


def next_midnight(now):
    local = datetime.fromtimestamp(now, timezone.utc).astimezone(PACIFIC)
    return datetime.combine(local.date() + timedelta(days=1), datetime.min.time(), PACIFIC).timestamp()


def original_fingerprints(root):
    base = root / "runs/experiment-ledger.sqlite3"
    return {suffix or "database": file_hash(Path(str(base) + suffix)) for suffix in ("", "-wal")
            if Path(str(base) + suffix).exists()}


@dataclass(frozen=True, slots=True)
class Authority:
    root: Path
    mode: str
    namespace: str
    config_json: str
    original_count: int
    original_files_json: str
    bindings_json: str
    identity: str

    def check(self):
        bindings = json.loads(self.bindings_json)
        need(not any(p.startswith((".cache/","secrets/",".secrets/")) or Path(p).name.startswith(".env")
                     or Path(p).name.endswith(".local.json") for p in bindings), "Credentials/local quota files cannot be source bindings")
        need(all(file_hash(inside(self.root, p)) == h for p, h in bindings.items()), "Authority/source identity changed")
        need(original_fingerprints(self.root) == json.loads(self.original_files_json), "Original ledger prefix changed")
        c = sqlite3.connect((self.root / "runs/experiment-ledger.sqlite3").as_uri() + "?mode=ro", uri=True)
        try:
            need(c.execute("SELECT COUNT(*) FROM attempts").fetchone()[0] == self.original_count,
                 "Original charged count changed")
            need(c.execute("SELECT global_limit FROM budget_metadata WHERE singleton=1").fetchone()[0] == 3000,
                 "Original global ceiling changed")
        finally:
            c.close()
        if self.mode == "live":
            private = read_json(self.root / "runs/consistency/phase80-private-inventory.json")
            for name, expected in private["access_metadata_only"].items():
                s = inside(self.root,name).lstat()
                actual = {"inode":s.st_ino,"size":s.st_size,"mtime_ns":s.st_mtime_ns,
                          "mode":stat.S_IMODE(s.st_mode),"is_symlink":stat.S_ISLNK(s.st_mode)}
                need(actual == expected, "Access-file metadata changed")

    def history(self):
        model = json.loads(self.config_json)["decoding"]["model_id"].removeprefix("models/")
        c = sqlite3.connect((self.root / "runs/experiment-ledger.sqlite3").as_uri() + "?mode=ro", uri=True)
        c.row_factory = sqlite3.Row
        try:
            return [dict(r) for r in c.execute("SELECT * FROM request_dispatches WHERE model_key=?", (model,))]
        finally:
            c.close()


def load_authority(root, namespace, *, mock=False):
    """Production authority must be explicitly created by the later Phase 8.3."""
    root = Path(root).resolve()
    path = MOCK_LINK if mock else ACTIVATION
    if mock:
        need(not (root / "reports/consistency/phase80_freeze.json").exists(), "Mock journal cannot use the real study workspace")
        need(namespace.startswith("mock:"), "Mock tickets require a mock provider namespace")
    need((root / path).is_file(), "Explicit accounting authority is missing; do not initialize or reset")
    record = read_json(root / path)
    config = read_json(root / "configs/consistency/extension.json")
    need([(s["logical_predictions"], s["extra_attempts"], s["attempt_cap"])
          for s in config["stages"].values()] == [(200, 20, 220), (600, 30, 630)]
         and config["accounting"]["maximum_attempts_per_episode"] == 3
         and config["accounting"]["extension_attempt_cap"] == 850
         and config["accounting"]["global_limit"] == 3000, "Frozen accounting allocations differ")
    need(record["version"] == "consistency-accounting-authority-v1"
         and record["mode"] == ("mock" if mock else "live") and record["namespace"] == namespace,
         "Accounting authority mode/namespace differs")
    need(record["workspace"] == [root.stat().st_dev, root.stat().st_ino], "Authority belongs to another workspace")
    need(file_hash(root / "configs/consistency/extension.json") == record["config_sha256"], "Scientific config changed")
    if not mock:
        need(record["phase"] == "8.3" and record["activated"] is True, "Live allocation is not activated")
        need(record["original_count"] == 1944 and namespace.startswith("gemini-developer-v1beta:"), "Live original/provider identity differs")
        for name in ("phase80_freeze.json", "phase81_manifest.json", "phase82_manifest.json"):
            need("reports/consistency/" + name in record["source_sha256"], "Missing prerequisite authority binding")
        from .preparation import expected_config
        need(canonical(config) == canonical(expected_config(read_json(root / "reports/protocol_freeze.json"))),
             "Live scientific specification changed")
    prerequisite_bindings = {}
    if not mock:
        for name in ("phase80_freeze.json", "phase81_manifest.json", "phase82_manifest.json"):
            prerequisite_bindings.update(read_json(root / ("reports/consistency/" + name))["sha256"])
        baseline = read_json(root / "reports/consistency/original_baseline.json")
        prior_freeze = read_json(root / "reports/consistency/phase80_freeze.json")
        need(digest(baseline) == prior_freeze["baseline_sha256"], "Original baseline authority changed")
        need(record["original_files"] == baseline["ledger"]["file_sha256"], "Activation original prefix differs")
        prerequisite_bindings.update(baseline["frozen_sources"])
        private = read_json(root / "runs/consistency/phase80-private-inventory.json")
        need(digest(private) == prior_freeze["private_inventory_sha256"], "Original private inventory authority changed")
        prerequisite_bindings.update(private["checkpoints_sha256"])
        for p in ("reports/consistency/original_baseline.json","runs/consistency/phase80-private-inventory.json"):
            prerequisite_bindings[p] = file_hash(root / p)
        need(all(p not in prerequisite_bindings or prerequisite_bindings[p] == h
                 for p,h in record["source_sha256"].items()), "Activation cannot override prerequisite hashes")
    bindings = {**prerequisite_bindings, **record["source_sha256"], path: file_hash(root / path),
                "configs/consistency/extension.json": record["config_sha256"]}
    authority = Authority(root, record["mode"], namespace, canonical(config), record["original_count"],
                          canonical(record["original_files"]), canonical(bindings), digest(record))
    authority.check()
    return authority


@dataclass(frozen=True, slots=True)
class SavedResponse:
    attempt_id: str
    response: ProviderResponse
    cache_hit: bool


class ExtensionJournal:
    """Hold all worker locks for this object's entire context-managed lifetime."""
    def __init__(self, authority, *, now, fault=lambda _: None, initialize=False):
        need(type(authority) is Authority, "Validated accounting authority required")
        self.authority, self.now, self.fault = authority, now, fault
        self.root, self.namespace = authority.root, authority.namespace
        self.config = json.loads(authority.config_json)
        self.db, self.active, self._locks, self._original_reader = None, False, None, None
        self.epoch = uuid.uuid4().hex
        self._initialize = initialize

    def __enter__(self):
        self.authority.check()  # Before creating any new state or lock file.
        self._locks = original_worker_exclusion(self.root)
        try:
            try:
                self._locks.__enter__()
            except PreparationError:
                raise WorkerBusy("An original experiment worker owns the shared locks") from None
            self._original_reader = sqlite3.connect((self.root / "runs/experiment-ledger.sqlite3").as_uri() + "?mode=ro", uri=True)
            self._original_reader.execute("BEGIN")
            self._original_reader.execute("SELECT COUNT(*) FROM attempts").fetchone()
            lock = inside(self.root, "runs/consistency/worker.lock")
            lock.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
            self._fd = os.open(lock, os.O_CREAT | os.O_RDWR | getattr(os, "O_NOFOLLOW", 0), 0o600)
            try:
                fcntl.flock(self._fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                raise WorkerBusy("Another extension worker owns the journal") from None
            self._open()
            self.active = True
            from .accounting_audit import audit_journal
            checked = audit_journal(self.authority)
            if not checked["integrity_passed"]:
                self.stop("integrity_failure")
                raise AccountingError("Journal integrity audit failed before recovery")
            self._recover()
            return self
        except BaseException:
            self.__exit__(None, None, None)
            raise

    def __exit__(self, *_):
        self.active = False
        if self.db is not None:
            self.db.close()
            self.db = None
        if self._original_reader is not None:
            self._original_reader.close()
            self._original_reader = None
        if hasattr(self, "_fd"):
            os.close(self._fd)
            del self._fd
        if self._locks is not None:
            self._locks.__exit__(None, None, None)
            self._locks = None

    @contextmanager
    def transaction(self):
        need(not self.db.in_transaction, "Nested/unfinished accounting transaction")
        self.db.execute("BEGIN IMMEDIATE")
        try:
            yield
            self.db.commit()
        except BaseException:
            self.db.rollback()
            raise

    def _open(self):
        path, birth = inside(self.root, JOURNAL), inside(self.root, BIRTH)
        need(path.exists() == birth.exists(), "Journal or birth marker missing; refuse a budget reset")
        fresh = not birth.exists()
        need(not fresh or self._initialize, "Journal state missing; refuse a budget reset on resume")
        need(not self._initialize or fresh, "One-time initialization cannot replace existing accounting")
        if fresh:
            write_new(self.root, BIRTH, {"authority": self.authority.identity, "journal_id": uuid.uuid4().hex}, True)
            fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY | getattr(os, "O_NOFOLLOW", 0), 0o600)
            os.close(fd)
        need(not path.is_symlink(), "Journal cannot be a symbolic link")
        marker = read_json(birth)
        need(marker["authority"] == self.authority.identity, "Birth authority differs")
        self.db = sqlite3.connect(path, isolation_level=None, timeout=10)
        self.db.row_factory = sqlite3.Row
        self.db.execute("PRAGMA foreign_keys=ON")
        self.db.execute("PRAGMA synchronous=FULL")
        if fresh:
            self.db.executescript('''
              CREATE TABLE metadata(singleton INTEGER PRIMARY KEY CHECK(singleton=1), identity TEXT NOT NULL,
                journal_id TEXT NOT NULL, config_json TEXT NOT NULL);
              CREATE TABLE control(singleton INTEGER PRIMARY KEY CHECK(singleton=1),epoch TEXT NOT NULL,
                status TEXT NOT NULL,reason TEXT,wake REAL,confirmation_json TEXT);
              CREATE TABLE episodes(run_id TEXT NOT NULL,step INTEGER NOT NULL,stage TEXT NOT NULL,
                request_key TEXT NOT NULL,request_json TEXT NOT NULL,input_bound INTEGER NOT NULL,
                context_json TEXT NOT NULL,result_json TEXT,response_attempt TEXT,cache_hit INTEGER,
                PRIMARY KEY(run_id,step));
              CREATE TABLE attempts(attempt_id TEXT PRIMARY KEY,run_id TEXT NOT NULL,step INTEGER NOT NULL,
                ordinal INTEGER NOT NULL,status TEXT NOT NULL,request_key TEXT NOT NULL,reserved_at REAL NOT NULL,
                retry_at REAL,error TEXT,UNIQUE(run_id,step,ordinal),
                FOREIGN KEY(run_id,step) REFERENCES episodes(run_id,step));
              CREATE TABLE dispatches(attempt_id TEXT PRIMARY KEY REFERENCES attempts(attempt_id),
                epoch TEXT NOT NULL,dispatched_unix REAL NOT NULL,day_key TEXT NOT NULL,input_bound INTEGER NOT NULL,
                claimed INTEGER NOT NULL DEFAULT 0);
              CREATE TABLE responses(attempt_id TEXT PRIMARY KEY REFERENCES attempts(attempt_id),
                request_key TEXT NOT NULL,response_json TEXT NOT NULL,sha256 TEXT NOT NULL);
              CREATE TABLE cache(request_key TEXT PRIMARY KEY,attempt_id TEXT NOT NULL REFERENCES responses(attempt_id));
              CREATE TABLE events(seq INTEGER PRIMARY KEY,kind TEXT NOT NULL,payload_json TEXT NOT NULL,
                previous TEXT NOT NULL,sha256 TEXT NOT NULL);
            ''')
            with self.transaction():
                self.db.execute("INSERT INTO metadata VALUES(1,?,?,?)", (self.authority.identity, marker["journal_id"], self.authority.config_json))
                self.db.execute("INSERT INTO control VALUES(1,?,'ready',NULL,NULL,NULL)", (self.epoch,))
                self._event("birth", {"authority": self.authority.identity})
        row = self.db.execute("SELECT * FROM metadata WHERE singleton=1").fetchone()
        need(row is not None and (row["identity"], row["journal_id"], row["config_json"]) ==
             (self.authority.identity, marker["journal_id"], self.authority.config_json), "Journal identity/config differs")

    def _event(self, kind, payload):
        last = self.db.execute("SELECT seq,sha256 FROM events ORDER BY seq DESC LIMIT 1").fetchone()
        seq, previous = (last[0] + 1, last[1]) if last else (1, "0" * 64)
        data = {"seq": seq, "kind": kind, "payload": payload, "previous": previous}
        self.db.execute("INSERT INTO events VALUES(?,?,?,?,?)", (seq, kind, canonical(payload), previous, digest(data)))

    def _recover(self):
        with self.transaction():
            self.db.execute("UPDATE control SET epoch=? WHERE singleton=1", (self.epoch,))
            for row in self.db.execute("SELECT * FROM attempts WHERE status='dispatched'").fetchall():
                self.db.execute("UPDATE attempts SET status='ambiguous',error='interrupted',retry_at=? WHERE attempt_id=?",
                                (self.now() + 1, row["attempt_id"]))
                self._event("orphaned_dispatch", {"attempt_id": row["attempt_id"]})

    def _guard(self):
        need(self.active and self.db is not None and not self.db.in_transaction, "Worker is closed or transaction unfinished")
        try:
            self.authority.check()
            need(canonical(self.config) == self.authority.config_json, "In-memory scientific config changed")
        except (OSError, ValueError, sqlite3.Error, AccountingError):
            self.stop("integrity_failure")
            raise
        row = self.db.execute("SELECT * FROM control WHERE singleton=1").fetchone()
        need(row["epoch"] == self.epoch, "Stale worker epoch")
        stop = self.db.execute("SELECT payload_json FROM events WHERE kind='stop' ORDER BY seq LIMIT 1").fetchone()
        if stop is not None:
            reason = json.loads(stop[0])["reason"]
            need(row["status"] == "stopped" and row["reason"] == reason, "Permanent stop record changed")
            raise PermanentStop(reason)
        need(row["status"] in {"ready","paused"}, "Control status has no valid transition")
        need(self.db.execute("SELECT COUNT(*) FROM attempts").fetchone()[0] ==
             self.db.execute("SELECT COUNT(*) FROM events WHERE kind='reserve'").fetchone()[0],
             "Reservation history/count mismatch")
        if row["status"] == "stopped":
            raise PermanentStop(row["reason"])
        if row["status"] == "paused":
            if self.now() < row["wake"]:
                raise QuotaPause(row["reason"], row["wake"])
            with self.transaction():
                self.db.execute("UPDATE control SET status='ready',reason=NULL,wake=NULL WHERE singleton=1")
                self._event("resume", {"at": self.now()})

    def stop(self, reason):
        with self.transaction():
            row = self.db.execute("SELECT status FROM control WHERE singleton=1").fetchone()
            if row[0] != "stopped":
                self.db.execute("UPDATE control SET status='stopped',reason=?,wake=NULL WHERE singleton=1", (reason,))
                self._event("stop", {"reason": reason})

    def _pause(self, reason, wake):
        with self.transaction():
            self.db.execute("UPDATE control SET status='paused',reason=?,wake=? WHERE singleton=1", (reason, wake))
            self._event("pause", {"reason": reason, "wake": wake})
        raise QuotaPause(reason, wake)

    def _fatal(self, reason):
        self.stop(reason)
        raise PermanentStop(reason)

    def descriptors(self):
        return {self.config["run_id_format"].format(experiment_id=self.config["experiment_id"], stage=stage,
                stream_id=stream, arm=arm): (stage, spec["evaluated_queries"], stream, arm)
                for stage, spec in self.config["stages"].items() for stream in spec["streams"] for arm in self.config["arms"]}

    def episode(self, run_id, step):
        return self.db.execute("SELECT * FROM episodes WHERE run_id=? AND step=?", (run_id, step)).fetchone()

    def prepare_episode(self, run_id, step, request, *, context):
        self._guard()
        need(run_id in self.descriptors(), "Run ID is outside the reserved grid")
        stage, count, _, _ = self.descriptors()[run_id]
        need(type(step) is int and 0 <= step < count, "Query is outside the reserved prefix")
        if stage == "confirmation":
            need(self.db.execute("SELECT confirmation_json FROM control").fetchone()[0] is not None,
                 "Confirmation requires a completed passing development decision")
        need(type(request) is InferenceRequest and asdict(request.decoding) == self.config["decoding"]
             and request.thinking_level == self.config["runtime"]["thinking_level"]
             and request.thinking_budget == self.config["runtime"]["thinking_budget"], "Request model/settings differ")
        size = len(request.prompt.encode())
        need(size <= self.config["runtime"]["max_prompt_bytes"], "Prompt exceeds frozen byte limit")
        need(isinstance(context, dict) and type(context.get("fallback")) is bool, "Selection fallback audit required")
        key, request_json = request.fingerprint(self.namespace), canonical(asdict(request))
        values = (stage, key, request_json, size + self.config["runtime"]["input_token_overhead"], canonical(context))
        with self.transaction():
            old = self.episode(run_id, step)
            if old is not None:
                need(tuple(old[k] for k in ("stage", "request_key", "request_json", "input_bound", "context_json")) == values,
                     "Existing episode request/context changed")
            else:
                completed = self.db.execute("SELECT COUNT(*) FROM episodes WHERE run_id=? AND result_json IS NOT NULL", (run_id,)).fetchone()[0]
                need(completed == step, "Run steps must commit sequentially")
                self.db.execute("INSERT INTO episodes VALUES(?,?,?,?,?,?,?,NULL,NULL,NULL)", (run_id, step, *values))
                self._event("episode", {"run_id": run_id, "step": step, "request_key": key, "context_sha256": digest(context)})
        return self.episode(run_id, step)

    def saved_response(self, run_id, step):
        ep = self.episode(run_id, step)
        need(ep is not None, "Episode is not prepared")
        row = self.db.execute("""SELECT r.* FROM attempts a JOIN responses r USING(attempt_id)
            WHERE a.run_id=? AND a.step=? ORDER BY a.ordinal LIMIT 1""", (run_id, step)).fetchone()
        own = row is not None
        if row is None:
            row = self.db.execute("SELECT r.* FROM cache c JOIN responses r USING(attempt_id) WHERE c.request_key=?", (ep["request_key"],)).fetchone()
        return SavedResponse(row["attempt_id"], ProviderResponse(**json.loads(row["response_json"])), not own) if row else None

    def _rate_gate(self, bound, *, exclude_attempt=None):
        now = self.now()
        need(type(now) in (int, float) and math.isfinite(now), "Clock must be finite")
        rows = self.authority.history() + [dict(r) for r in self.db.execute("SELECT * FROM dispatches")
                                           if r["attempt_id"] != exclude_attempt]
        if bound > 12000:
            self._fatal("request_exceeds_token_window")
        if sum(r["day_key"] == pacific_day(now) for r in rows) >= 450:
            self._pause("daily_quota", next_midnight(now))
        if rows and now < max(r["dispatched_unix"] for r in rows) + 20:
            self._pause("pacing", max(r["dispatched_unix"] for r in rows) + 20)
        recent = [r for r in rows if r["dispatched_unix"] > now - 60]
        if len(recent) >= 3 or sum(r["input_bound"] for r in recent) + bound > 12000:
            self._pause("rate_window", min(r["dispatched_unix"] for r in recent) + 60)

    def reserve(self, run_id, step):
        self._guard()
        ep = self.episode(run_id, step)
        need(ep is not None and ep["result_json"] is None, "Episode is missing or already committed")
        need(self.saved_response(run_id, step) is None, "Saved response must be committed without another attempt")
        rows = self.db.execute("SELECT * FROM attempts WHERE run_id=? AND step=? ORDER BY ordinal", (run_id, step)).fetchall()
        if rows and rows[-1]["status"] == "reserved":
            return rows[-1]["attempt_id"]
        if rows and rows[-1]["status"] == "dispatched":
            raise AccountingError("Pending dispatch requires completion or worker recovery")
        if rows and rows[-1]["error"] not in {e.value for e in RETRYABLE}:
            self._fatal("nonretryable_attempt")
        if len(rows) >= 3:
            self._fatal("episode_attempt_limit")
        if rows and self.now() < rows[-1]["retry_at"]:
            self._pause("retry_delay", rows[-1]["retry_at"])
        need(not self.db.execute("SELECT 1 FROM attempts WHERE status IN ('reserved','dispatched')").fetchone(),
             "Resolve the existing in-flight attempt first")
        self._rate_gate(ep["input_bound"])
        stage = ep["stage"]
        counts = self.counts()
        spec = self.config["stages"][stage]
        if (self.authority.original_count + counts["charged"] >= 3000 or counts["charged"] >= 850
                or counts[stage]["charged"] >= spec["attempt_cap"]):
            self._fatal("allocation_exhausted")
        if rows and counts[stage]["extras"] >= spec["extra_attempts"]:
            self._fatal("shared_extras_exhausted")
        aid = uuid.uuid4().hex
        with self.transaction():
            self.db.execute("INSERT INTO attempts VALUES(?,?,?,?, 'reserved',?,?,NULL,NULL)",
                            (aid, run_id, step, len(rows) + 1, ep["request_key"], self.now()))
            self._event("reserve", {"attempt_id": aid, "run_id": run_id, "step": step, "ordinal": len(rows) + 1})
        self.fault("after_reservation")
        return aid

    def dispatch(self, attempt_id):
        self._guard()
        row = self.db.execute("SELECT * FROM attempts WHERE attempt_id=?", (attempt_id,)).fetchone()
        need(row is not None and row["status"] == "reserved", "Attempt is not reserved")
        ep = self.episode(row["run_id"], row["step"])
        self._rate_gate(ep["input_bound"])
        with self.transaction():
            self.db.execute("UPDATE attempts SET status='dispatched' WHERE attempt_id=?", (attempt_id,))
            self.db.execute("INSERT INTO dispatches VALUES(?,?,?,?,?,0)",
                            (attempt_id, self.epoch, self.now(), pacific_day(self.now()), ep["input_bound"]))
            self._event("dispatch", {"attempt_id": attempt_id, "at": self.now(), "input_bound": ep["input_bound"]})
        self.fault("after_dispatch_commit")
        def claim():
            self._guard()
            current = self.db.execute("SELECT * FROM dispatches WHERE attempt_id=?", (attempt_id,)).fetchone()
            need(current is not None and current["epoch"] == self.epoch and current["claimed"] == 0,
                 "Ticket is stale or already consumed")
            if self.now() < current["dispatched_unix"]:
                self._pause("clock_reversed", current["dispatched_unix"])
            self._rate_gate(ep["input_bound"],exclude_attempt=attempt_id)
            with self.transaction():
                need(self.db.execute("SELECT status FROM attempts WHERE attempt_id=?", (attempt_id,)).fetchone()[0] == "dispatched",
                     "Dispatch is no longer pending")
                changed = self.db.execute("UPDATE dispatches SET claimed=1,dispatched_unix=?,day_key=? WHERE attempt_id=? AND claimed=0",
                                          (self.now(),pacific_day(self.now()),attempt_id)).rowcount
                need(changed == 1, "Ticket already consumed")
                self._event("claim", {"attempt_id": attempt_id,"at":self.now()})
        return DispatchTicket(self.namespace, row["request_key"], claim)

    def save_response(self, attempt_id, response):
        self._guard()
        need(type(response) is ProviderResponse, "Provider response contract required")
        row = self.db.execute("""SELECT a.*,d.claimed FROM attempts a JOIN dispatches d USING(attempt_id)
            WHERE attempt_id=?""", (attempt_id,)).fetchone()
        need(row is not None and row["status"] == "dispatched" and row["claimed"] == 1,
             "Response has no pending claimed dispatch")
        payload = canonical(asdict(response))
        with self.transaction():
            self.db.execute("INSERT INTO responses VALUES(?,?,?,?)", (attempt_id, row["request_key"], payload, digest(asdict(response))))
            self.db.execute("UPDATE attempts SET status='succeeded' WHERE attempt_id=?", (attempt_id,))
            self.db.execute("INSERT OR IGNORE INTO cache VALUES(?,?)", (row["request_key"], attempt_id))
            if response.input_tokens is not None:
                self.db.execute("UPDATE dispatches SET input_bound=MAX(input_bound,?) WHERE attempt_id=?", (response.input_tokens, attempt_id))
            self._event("response", {"attempt_id": attempt_id, "sha256": digest(asdict(response))})
        self.fault("after_response_persist")

    def fail(self, attempt_id, category, retry_after=None):
        self._guard()
        need(type(category) is ErrorCategory, "Failure category required")
        row = self.db.execute("SELECT * FROM attempts WHERE attempt_id=?", (attempt_id,)).fetchone()
        need(row is not None and row["status"] == "dispatched", "Failure has no pending dispatch")
        need(retry_after is None or (type(retry_after) in (float, int) and math.isfinite(retry_after) and retry_after >= 0), "Invalid retry delay")
        ambiguous = category in (ErrorCategory.TIMEOUT, ErrorCategory.NETWORK, ErrorCategory.INTERRUPTED)
        wake = self.now() + max(min(15, 2 ** (row["ordinal"] - 1)), retry_after or 0)
        with self.transaction():
            self.db.execute("UPDATE attempts SET status=?,error=?,retry_at=? WHERE attempt_id=?",
                            ("ambiguous" if ambiguous else "failed", category.value, wake, attempt_id))
            self._event("failure", {"attempt_id": attempt_id, "category": category.value})
        if category not in RETRYABLE:
            self._fatal(category.value)
        if row["ordinal"] >= 3:
            self._fatal("episode_attempt_limit")
        if category is ErrorCategory.DAILY_QUOTA:
            self._pause("provider_daily_quota", max(next_midnight(self.now()), wake))

    def cancel_reserved(self, attempt_id):
        self._guard()
        with self.transaction():
            need(self.db.execute("UPDATE attempts SET status='cancelled',error='cancelled' WHERE attempt_id=? AND status='reserved'",
                                 (attempt_id,)).rowcount == 1, "Only an undispatched reservation can be cancelled")
            self._event("cancel", {"attempt_id": attempt_id})
        self._fatal("cancelled")

    def commit(self, run_id, step, result):
        self._guard()
        ep = self.episode(run_id, step)
        need(ep is not None and ep["result_json"] is None, "Episode missing or already committed")
        saved = self.saved_response(run_id, step)
        need(saved is not None and type(result) is EvaluationResult, "Saved response and scoring contract required")
        parsed = parse_prediction(saved.response.text)
        need(result.prediction == (str(parsed.value) if parsed.value is not None else None)
             and result.parse_error == parsed.error, "Scored prediction differs from saved response")
        need(type(result.true_success) is bool, "Success outcome must be Boolean")
        if parsed.value is None:
            need(result.absolute_error is None and not result.true_success, "Invalid output must be a scored failure")
        else:
            error = Decimal(result.absolute_error)
            need(error.is_finite() and error >= 0 and result.true_success == (error <= 1), "Scored error/success is inconsistent")
        with self.transaction():
            self.db.execute("UPDATE episodes SET result_json=?,response_attempt=?,cache_hit=? WHERE run_id=? AND step=?",
                            (canonical(asdict(result)), saved.attempt_id, int(saved.cache_hit), run_id, step))
            self._event("commit", {"run_id": run_id, "step": step, "result_sha256": digest(asdict(result)),
                                   "response_attempt": saved.attempt_id, "cache_hit": saved.cache_hit})
            self.fault("during_commit")
        self.fault("after_commit")

    def authorize_confirmation(self):
        self._guard()
        decision = development_decision(self.db, self.config, self.descriptors())
        need(decision["passed"], "Development did not pass every frozen gate")
        with self.transaction():
            old = self.db.execute("SELECT confirmation_json FROM control").fetchone()[0]
            need(old is None or old == canonical(decision), "Development decision cannot change")
            if old is None:
                self.db.execute("UPDATE control SET confirmation_json=?", (canonical(decision),))
                self._event("confirmation_authorized", {"decision_sha256": digest(decision)})
        return decision

    def counts(self):
        counts = {"charged": self.db.execute("SELECT COUNT(*) FROM attempts").fetchone()[0]}
        for stage in self.config["stages"]:
            groups = [r[0] for r in self.db.execute("""SELECT COUNT(*) FROM attempts a JOIN episodes e
                ON a.run_id=e.run_id AND a.step=e.step WHERE e.stage=? GROUP BY a.run_id,a.step""", (stage,))]
            counts[stage] = {"charged": sum(groups), "firsts": len(groups), "extras": sum(n - 1 for n in groups)}
        counts["aggregate_charged"] = self.authority.original_count + counts["charged"]
        return counts


def development_decision(db, config, descriptors):
    rows = db.execute("SELECT * FROM episodes WHERE stage='development' AND result_json IS NOT NULL").fetchall()
    complete = len(rows) == 200
    by_key = {(descriptors[r["run_id"]][2], descriptors[r["run_id"]][3], r["step"]): json.loads(r["result_json"]) for r in rows}
    valid = {arm: sum(v["prediction"] is not None for (stream, a, step), v in by_key.items() if a == arm) for arm in config["arms"]}
    effects, differences, baseline_error, candidate_error, paired = [], [], Decimal(0), Decimal(0), 0
    for stream in config["stages"]["development"]["streams"]:
        successes = []
        for arm in config["arms"]:
            successes.append(sum(v["true_success"] for (s, a, step), v in by_key.items() if s == stream and a == arm))
        differences.append(successes[1] - successes[0])
        effects.append(differences[-1] / 50)
        for step in range(50):
            pair = [by_key.get((stream, a, step)) for a in config["arms"]]
            if all(v is not None and v["prediction"] is not None for v in pair):
                with localcontext() as precision:
                    precision.prec = 80
                    baseline_error += Decimal(pair[0]["absolute_error"])
                    candidate_error += Decimal(pair[1]["absolute_error"])
                paired += 1
    checks = {"complete": complete, "valid": all(n >= 95 for n in valid.values()),
              "positive_every_stream": all(d > 0 for d in differences), "mean_gain": sum(differences) >= 5,
              "paired_mae_no_worse": paired > 0 and candidate_error <= baseline_error,
              "no_fallback": not any(json.loads(r["context_json"])["fallback"] for r in rows)}
    return {"passed": all(checks.values()), "checks": checks, "valid_counts": valid,
            "effects": effects, "paired_valid_queries": paired,
            "baseline_paired_mae": str(baseline_error / paired) if paired else None,
            "candidate_paired_mae": str(candidate_error / paired) if paired else None}
