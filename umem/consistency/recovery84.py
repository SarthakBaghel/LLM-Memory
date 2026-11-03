"""Versioned continuation for the one recorded claim timestamp defect."""
import fcntl
import json
import os
import sqlite3

from ..provider import DispatchTicket
from .accounting import ExtensionJournal, PermanentStop, QuotaPause, need, pacific_day
from .accounting_audit import audit_journal as original_audit
from .preparation import canonical, inside, original_worker_exclusion
from .recovery84_audit import audit_journal


class RecoveryJournal(ExtensionJournal):
    def __init__(self, authority, *, now, amendment):
        super().__init__(authority, now=now)
        self.amendment = amendment

    def __enter__(self):
        self.authority.check()
        self._locks = original_worker_exclusion(self.root)
        try:
            self._locks.__enter__()
            lock = inside(self.root, "runs/consistency/worker.lock")
            self._fd = os.open(lock, os.O_RDWR | os.O_NOFOLLOW)
            fcntl.flock(self._fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            self._original_reader = sqlite3.connect(
                (self.root / "runs/experiment-ledger.sqlite3").as_uri() + "?mode=ro", uri=True)
            self._original_reader.execute("BEGIN")
            self._original_reader.execute("SELECT COUNT(*) FROM attempts").fetchone()
            self._open()
            checked = audit_journal(self.authority, self.amendment)
            need(checked["integrity_passed"], "Recovery audit failed")
            self.active = True
            self._recover()
            return self
        except BaseException:
            self.__exit__(None, None, None)
            raise

    def _guard(self):
        need(self.active and self.db is not None and not self.db.in_transaction, "Worker closed or transaction unfinished")
        try:
            self.authority.check()
            need(canonical(self.config) == self.authority.config_json, "Scientific config changed")
        except Exception:
            self.stop("integrity_failure")
            raise
        row = self.db.execute("SELECT * FROM control").fetchone()
        need(row["epoch"] == self.epoch, "Stale worker epoch")
        stop = self.db.execute("SELECT 1 FROM events WHERE kind='stop' AND seq>?",
                               (self.amendment["stop_seq"],)).fetchone()
        if stop or row["status"] == "stopped":
            raise PermanentStop(row["reason"] or "recorded_stop")
        need(row["status"] in {"ready", "paused"}, "Invalid control status")
        need(self.db.execute("SELECT COUNT(*) FROM attempts").fetchone()[0] ==
             self.db.execute("SELECT COUNT(*) FROM events WHERE kind='reserve'").fetchone()[0],
             "Reservation history/count mismatch")
        if row["status"] == "paused":
            if self.now() < row["wake"]:
                raise QuotaPause(row["reason"], row["wake"])
            with self.transaction():
                self.db.execute("UPDATE control SET status='ready',reason=NULL,wake=NULL")
                self._event("resume", {"at": self.now()})

    def dispatch(self, attempt_id):
        self._guard()
        row = self.db.execute("SELECT * FROM attempts WHERE attempt_id=?", (attempt_id,)).fetchone()
        need(row is not None and row["status"] == "reserved", "Attempt is not reserved")
        bound = self.episode(row["run_id"], row["step"])["input_bound"]
        self._rate_gate(bound)
        with self.transaction():
            at = self.now()
            self.db.execute("UPDATE attempts SET status='dispatched' WHERE attempt_id=?", (attempt_id,))
            self.db.execute("INSERT INTO dispatches VALUES(?,?,?,?,?,0)",
                            (attempt_id, self.epoch, at, pacific_day(at), bound))
            self._event("dispatch", {"attempt_id": attempt_id, "at": at, "input_bound": bound})

        def claim():
            self._guard()
            current = self.db.execute("SELECT * FROM dispatches WHERE attempt_id=?", (attempt_id,)).fetchone()
            need(current is not None and current["epoch"] == self.epoch and not current["claimed"],
                 "Ticket stale or consumed")
            self._rate_gate(bound, exclude_attempt=attempt_id)
            with self.transaction():
                at = self.now()
                need(at >= current["dispatched_unix"], "Clock reversed before claim")
                need(self.db.execute("SELECT status FROM attempts WHERE attempt_id=?", (attempt_id,)).fetchone()[0]
                     == "dispatched", "Dispatch no longer pending")
                changed = self.db.execute(
                    "UPDATE dispatches SET claimed=1,dispatched_unix=?,day_key=? WHERE attempt_id=? AND claimed=0",
                    (at, pacific_day(at), attempt_id)).rowcount
                need(changed == 1, "Ticket already consumed")
                self._event("claim", {"attempt_id": attempt_id, "at": at})
        return DispatchTicket(self.namespace, row["request_key"], claim)


def amend(authority, amendment, now):
    """Append the recovery decision under the existing locks and transaction."""
    with original_worker_exclusion(authority.root):
        old = original_audit(authority)
        need(old["errors"] == ["actual_claim_time"] and old["status"] == "stopped"
             and old["extension_charged_attempts"] == 1 and old["committed_predictions"] == 0,
             "Stopped journal differs from the documented interruption")
        journal = ExtensionJournal(authority, now=now)
        journal._open()
        try:
            with journal.transaction():
                stop = journal.db.execute("SELECT * FROM events ORDER BY seq DESC LIMIT 1").fetchone()
                need(stop["seq"] == amendment["stop_seq"] and stop["sha256"] == amendment["stop_sha256"]
                     and stop["kind"] == "stop" and json.loads(stop["payload_json"])["reason"] == "integrity_failure",
                     "Stop anchor differs")
                journal._event("timestamp_recovery", amendment)
                journal.db.execute("UPDATE control SET status='ready',reason=NULL,wake=NULL")
        finally:
            journal.__exit__(None, None, None)
