"""Episode/response persistence in the same SQLite database as request budgets."""

from contextlib import contextmanager
from dataclasses import asdict
from datetime import datetime, timedelta, timezone
import fcntl
import json
import os
from pathlib import Path
from zoneinfo import ZoneInfo

from .budget import AttemptStatus, ErrorCategory, LedgerError
from .config import canonical_json
from .policies.core import sha256, state_sha256
from .policies.state_io import state_to_json, state_from_json
from .provider import DispatchTicket, ProviderResponse


class WriterBusy(RuntimeError):
    pass


@contextmanager
def writer_lock(directory: Path):
    path = directory / "runner.lock"
    fd = os.open(path, os.O_CREAT | os.O_RDWR | getattr(os, "O_NOFOLLOW", 0), 0o600)
    try:
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise WriterBusy("Another runner owns this workspace ledger") from None
        yield
    finally:
        os.close(fd)


def pacific_day(now):
    return datetime.fromtimestamp(now, timezone.utc).astimezone(ZoneInfo("America/Los_Angeles")).date().isoformat()


def next_pacific_midnight(now):
    local = datetime.fromtimestamp(now, timezone.utc).astimezone(ZoneInfo("America/Los_Angeles"))
    return datetime.combine(local.date()+timedelta(days=1), datetime.min.time(), local.tzinfo).timestamp()


class RunStore:
    def __init__(self, ledger):
        self.ledger, self.db = ledger, ledger.db
        self.db.executescript("""
          CREATE TABLE IF NOT EXISTS runner_runs (
            run_id TEXT PRIMARY KEY REFERENCES experiment_runs(run_id), manifest_json TEXT NOT NULL,
            state_json TEXT NOT NULL, status TEXT NOT NULL, reason TEXT, wake_at REAL);
          CREATE TABLE IF NOT EXISTS runner_episodes (
            run_id TEXT NOT NULL REFERENCES runner_runs(run_id), step_id INTEGER NOT NULL,
            selection_json TEXT NOT NULL, prompt TEXT NOT NULL, request_key TEXT NOT NULL,
            state_before_sha TEXT NOT NULL, pending_attempt TEXT REFERENCES attempts(attempt_id),
            result_json TEXT, events_json TEXT, response_attempt TEXT REFERENCES attempts(attempt_id),
            cache_hit INTEGER NOT NULL DEFAULT 0, committed INTEGER NOT NULL DEFAULT 0,
            PRIMARY KEY(run_id,step_id));
          CREATE TABLE IF NOT EXISTS episode_attempts (
            run_id TEXT NOT NULL, step_id INTEGER NOT NULL, attempt_id TEXT UNIQUE REFERENCES attempts(attempt_id),
            FOREIGN KEY(run_id,step_id) REFERENCES runner_episodes(run_id,step_id));
          CREATE TABLE IF NOT EXISTS request_dispatches (
            attempt_id TEXT PRIMARY KEY REFERENCES attempts(attempt_id), model_key TEXT NOT NULL,
            namespace TEXT NOT NULL, request_key TEXT NOT NULL, dispatched_unix REAL NOT NULL,
            day_key TEXT NOT NULL, input_bound INTEGER NOT NULL, claimed INTEGER NOT NULL DEFAULT 0);
          CREATE TABLE IF NOT EXISTS provider_responses (
            attempt_id TEXT PRIMARY KEY REFERENCES attempts(attempt_id), response_json TEXT NOT NULL);
          CREATE TABLE IF NOT EXISTS response_cache (
            request_key TEXT PRIMARY KEY, attempt_id TEXT NOT NULL REFERENCES provider_responses(attempt_id));
        """)

    def initialize(self, run_id, config, manifest, initial_state):
        identity = sha256(manifest)
        with self.ledger.transaction():
            self.ledger.register_run(run_id, config.stage, identity, config.decoding.model_id)
            old = self.run(run_id)
            if old is not None:
                if old["manifest_json"] != canonical_json(manifest):
                    raise LedgerError("Frozen run identity changed; use a separate run")
            else:
                self.db.execute("INSERT INTO runner_runs VALUES(?,?,?,'ready',NULL,NULL)",
                                (run_id, canonical_json(manifest), state_to_json(initial_state)))

    def run(self, run_id):
        return self.db.execute("SELECT * FROM runner_runs WHERE run_id=?", (run_id,)).fetchone()

    def state(self, run_id):
        return state_from_json(self.run(run_id)["state_json"])

    def pause(self, run_id, reason, wake_at=None, *, stopped=False):
        with self.ledger.transaction():
            self.db.execute("UPDATE runner_runs SET status=?,reason=?,wake_at=? WHERE run_id=?",
                            ("stopped" if stopped else "paused", reason, wake_at, run_id))

    def clear_pause(self, run_id):
        with self.ledger.transaction():
            self.db.execute("UPDATE runner_runs SET status='running',reason=NULL,wake_at=NULL WHERE run_id=?", (run_id,))

    def episode(self, run_id, step):
        return self.db.execute("SELECT * FROM runner_episodes WHERE run_id=? AND step_id=?", (run_id, step)).fetchone()

    def prepare(self, run_id, step, selection_json, prompt, request_key, state):
        with self.ledger.transaction():
            old = self.episode(run_id, step)
            if old is not None:
                if (old["selection_json"], old["prompt"], old["request_key"], old["state_before_sha"]) != (
                        selection_json, prompt, request_key, state_sha256(state)):
                    raise LedgerError("Pending episode differs from frozen request/state")
            else:
                self.db.execute("""INSERT INTO runner_episodes
                    (run_id,step_id,selection_json,prompt,request_key,state_before_sha) VALUES(?,?,?,?,?,?)""",
                    (run_id, step, selection_json, prompt, request_key, state_sha256(state)))
        return self.episode(run_id, step)

    def reserve(self, run_id, step, request_key):
        with self.ledger.transaction():
            attempt = self.ledger.reserve(run_id, request_key)
            self.db.execute("INSERT INTO episode_attempts VALUES(?,?,?)", (run_id, step, attempt.attempt_id))
            self.db.execute("UPDATE runner_episodes SET pending_attempt=? WHERE run_id=? AND step_id=?",
                            (attempt.attempt_id, run_id, step))
        return attempt

    def attempt_count(self, run_id, step):
        return self.db.execute("SELECT COUNT(*) FROM episode_attempts WHERE run_id=? AND step_id=?", (run_id, step)).fetchone()[0]

    def dispatch(self, attempt, namespace, request_key, now, input_bound):
        with self.ledger.transaction():
            self.ledger.transition(attempt.attempt_id, AttemptStatus.DISPATCHED)
            self.db.execute("INSERT INTO request_dispatches VALUES(?,?,?,?,?,?,?,0)",
                (attempt.attempt_id, attempt.model_id.removeprefix("models/"), namespace, request_key, now, pacific_day(now), input_bound))
        def claim():
            if self.db.in_transaction:
                raise LedgerError("Dispatch must occur after its reservation transaction commits")
            with self.ledger.transaction():
                actual = self.ledger.get_attempt(attempt.attempt_id)
                if actual.status is not AttemptStatus.DISPATCHED or actual.request_sha256 != request_key:
                    raise LedgerError("Dispatch is no longer pending")
                changed = self.db.execute("UPDATE request_dispatches SET claimed=1 WHERE attempt_id=? AND claimed=0 AND namespace=? AND request_key=?",
                                          (attempt.attempt_id, namespace, request_key)).rowcount
                if changed != 1:
                    raise LedgerError("A dispatch ticket can be consumed only once")
        return DispatchTicket(namespace, request_key, claim)

    def save_response(self, attempt_id, request_key, response):
        with self.ledger.transaction():
            self.db.execute("INSERT INTO provider_responses VALUES(?,?)", (attempt_id, canonical_json(asdict(response))))
            self.ledger.transition(attempt_id, AttemptStatus.SUCCEEDED, input_tokens=response.input_tokens,
                                   output_tokens=response.output_tokens, thinking_tokens=response.thinking_tokens)
            self.db.execute("INSERT OR IGNORE INTO response_cache VALUES(?,?)", (request_key, attempt_id))
            if response.input_tokens is not None:
                self.db.execute("UPDATE request_dispatches SET input_bound=MAX(input_bound,?) WHERE attempt_id=?",
                                (response.input_tokens, attempt_id))

    def response(self, attempt_id):
        row = self.db.execute("SELECT response_json FROM provider_responses WHERE attempt_id=?", (attempt_id,)).fetchone()
        return ProviderResponse(**json.loads(row[0])) if row else None

    def cached(self, request_key):
        row = self.db.execute("SELECT attempt_id FROM response_cache WHERE request_key=?", (request_key,)).fetchone()
        return (row[0], self.response(row[0])) if row else None

    def rate_gate(self, model, quotas, now, input_bound):
        if input_bound > quotas.input_tokens_per_minute:
            return "request_exceeds_token_window", None
        rows = self.db.execute("SELECT * FROM request_dispatches WHERE model_key=?", (model.removeprefix("models/"),)).fetchall()
        if sum(row["day_key"] == pacific_day(now) for row in rows) >= quotas.requests_per_day:
            return "daily_quota", next_pacific_midnight(now)
        recent = [row for row in rows if row["dispatched_unix"] > now-60]
        if len(recent) >= quotas.requests_per_minute or sum(row["input_bound"] for row in recent)+input_bound > quotas.input_tokens_per_minute:
            return "rate_window", min(row["dispatched_unix"] for row in recent)+60
        return None, None

    def commit_episode(self, run_id, step, previous_state, update, result, response_attempt, cache_hit, fault):
        with self.ledger.transaction():
            run = self.run(run_id)
            row = self.episode(run_id, step)
            if row["committed"] or run["state_json"] != state_to_json(previous_state):
                raise LedgerError("Episode already committed or state advanced")
            self.db.execute("""UPDATE runner_episodes SET result_json=?,events_json=?,response_attempt=?,cache_hit=?,committed=1
                WHERE run_id=? AND step_id=?""", (canonical_json(asdict(result)), canonical_json([asdict(e) for e in update.events]),
                                                  response_attempt, int(cache_hit), run_id, step))
            fault("during_state_commit")
            self.db.execute("UPDATE runner_runs SET state_json=?,status='running',reason=NULL,wake_at=NULL WHERE run_id=?",
                            (state_to_json(update.state), run_id))

    def finish(self, run_id):
        with self.ledger.transaction():
            self.db.execute("UPDATE runner_runs SET status='completed',reason=NULL,wake_at=NULL WHERE run_id=?", (run_id,))

    def summary(self, run_id):
        row = self.run(run_id)
        return {"run_id": run_id, "status": row["status"], "reason": row["reason"], "wake_at_unix": row["wake_at"],
                "committed_steps": self.state(run_id).step,
                "cached_episodes": self.db.execute("SELECT COUNT(*) FROM runner_episodes WHERE run_id=? AND committed=1 AND cache_hit=1", (run_id,)).fetchone()[0],
                "budget": asdict(self.ledger.summary())}
