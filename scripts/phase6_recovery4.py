"""Fourth explicitly authorized extra attempt; all three previous grants stay immutable."""
from datetime import datetime
import json
import sqlite3
import time

from phase6_support import checkpoint, main_attempt_counts, progress
from umem.budget import AttemptStatus, ErrorCategory, LedgerError
from umem.config import canonical_json
from umem.policies.core import state_sha256
from umem.policies.state_io import selection_to_json
from umem.prompts import render_prompt
from umem.provider import InferenceRequest, ProviderFailure
from umem.recovery import file_hash, sha
from umem.storage import RunStore, writer_lock
from umem.stream_io import _write_new
from phase6_recovery3 import validate_amendment as validate_prior_amendment

TARGET = "main-v1-evaluation-000-noisy-reversible"
STEP = 91
ORDINAL = 2200
SOURCES = ("scripts/phase6_recovery4.py", "scripts/continue_phase6_v4.py", "scripts/verify_phase6_recovery4.py")
PLAN_PATH = "runs/phase6-recovery4-one-shot.json"


def prefix_records(db):
    return [dict(r) for r in db.execute("""SELECT e.* FROM phase6_schedule s JOIN runner_episodes e
        ON e.run_id=s.run_id AND e.step_id=s.step_id WHERE s.ordinal<? AND e.committed=1 ORDER BY s.ordinal""", (ORDINAL,))]


def old_attempts(db):
    return [dict(r) for r in db.execute("""SELECT a.* FROM episode_attempts e JOIN attempts a USING(attempt_id)
        WHERE e.run_id=? AND e.step_id=? ORDER BY a.reserved_at,a.attempt_id LIMIT 3""", (TARGET, STEP))]


def target_episode(db):
    row = db.execute("SELECT * FROM runner_episodes WHERE run_id=? AND step_id=?", (TARGET, STEP)).fetchone()
    if row is None:
        raise LedgerError("Authorized recovery episode is missing")
    return row


def validate_amendment(root, db):
    p = json.loads((root / PLAN_PATH).read_text())
    validate_prior_amendment(root, db)
    if p["prior_recovery_amendment_sha256"] != file_hash(root / "runs/phase6-recovery3-one-shot.json"):
        raise LedgerError("The prior authorized recovery amendment changed")
    if (p["target"] != {"run_id": TARGET, "step_id": STEP, "schedule_ordinal": ORDINAL}
            or p["additional_attempt_limit"] != 1 or p["ordinary_attempt_limit"] != 3 or p["target_attempt_limit"] != 4
            or p["cooldown_seconds"] != 300):
        raise LedgerError("Recovery authority differs from the single-query exception")
    if (p["original_execution_sha256"] != file_hash(root / "runs/phase6-execution.json")
            or p["frozen_protocol_sha256"] != file_hash(root / "reports/protocol_freeze.json")
            or any(file_hash(root / name) != value for name, value in p["source_sha256"].items())):
        raise LedgerError("Recovery source or original protocol changed")
    rows = db.execute("SELECT identity,protocol_json FROM phase6_recovery4_amendment").fetchall()
    if len(rows) != 1 or tuple(rows[0]) != (sha(p), canonical_json(p)):
        raise LedgerError("Recovery amendment and ledger differ")
    episode = target_episode(db)
    if (episode["request_key"] != p["request_key"] or sha(episode["prompt"]) != p["prompt_sha256"]
            or sha(episode["selection_json"]) != p["selection_sha256"]
            or episode["state_before_sha"] != p["state_before_sha256"]):
        raise LedgerError("Authorized request bytes or prior state changed")
    prior = old_attempts(db)
    if sha(prior) != p["prior_attempt_records_sha256"] or [r["attempt_id"] for r in prior] != p["prior_attempt_ids"]:
        raise LedgerError("Original three attempts changed")
    if len(prefix_records(db)) != ORDINAL or sha(prefix_records(db)) != p["saved_prefix_records_sha256"]:
        raise LedgerError("Saved pre-recovery episodes changed")
    manifests = [tuple(r) for r in db.execute("""SELECT r.run_id,r.manifest_json FROM runner_runs r
        JOIN experiment_runs e USING(run_id) WHERE e.stage='main' ORDER BY r.run_id""")]
    if sha(manifests) != p["original_run_manifests_sha256"]:
        raise LedgerError("Original main manifests changed")
    control = db.execute("SELECT * FROM phase6_recovery4_dispatch WHERE identity=?", (sha(p),)).fetchone()
    if control is None:
        raise LedgerError("Recovery dispatch control is missing")
    attempts = db.execute("SELECT attempt_id FROM episode_attempts WHERE run_id=? AND step_id=?", (TARGET, STEP)).fetchall()
    additional = {r[0] for r in attempts} - set(p["prior_attempt_ids"])
    if len(additional) > 1 or additional != ({control["attempt_id"]} if control["attempt_id"] else set()):
        raise LedgerError("An unauthorized extra recovery attempt exists")
    if episode["committed"] and episode["response_attempt"] != control["attempt_id"]:
        raise LedgerError("Recovered episode did not use its authorized response")
    return p


def prepare_amendment(root, ledger, *, simulation=False):
    """Freeze before dispatch. Existing amendments are checked, never extended."""
    if (root / PLAN_PATH).exists():
        return validate_amendment(root, ledger.db)
    from verify_phase6_recovery3 import audit_recovery as audit
    original = audit(root, simulation=simulation)
    if not original["integrity_passed"] or original["committed_predictions"] != ORDINAL:
        raise LedgerError("Recovery requires the intact 2200-record interrupted prefix")
    with writer_lock(ledger.path.parent):
        db = ledger.db
        validate_prior_amendment(root, db)
        current = db.execute("SELECT * FROM runner_runs WHERE run_id=?", (TARGET,)).fetchone()
        episode = target_episode(db)
        prior = old_attempts(db)
        count = db.execute("SELECT COUNT(*) FROM episode_attempts WHERE run_id=? AND step_id=?", (TARGET, STEP)).fetchone()[0]
        frontier = db.execute("SELECT run_id,step_id FROM phase6_schedule WHERE ordinal=?", (ORDINAL,)).fetchone()
        if (tuple(frontier) != (TARGET, STEP) or current["status"] != "stopped" or current["reason"] != "attempt_limit"
                or episode["committed"] or count != 3 or len(prior) != 3
                or any(r["status"] != "ambiguous" or r["error_category"] != "timeout" for r in prior)):
            raise LedgerError("Recovery is limited to the specified three-timeout stop")
        manifests = [tuple(r) for r in db.execute("""SELECT r.run_id,r.manifest_json FROM runner_runs r
            JOIN experiment_runs e USING(run_id) WHERE e.stage='main' ORDER BY r.run_id""")]
        p = {"version": "phase6-single-query-recovery-v4", "authorized_on": "2026-11-01",
             "authorization": "User requested 'add recovery decision' after being told evaluation-000/noisy/reversible query 92 exhausted three timeout attempts. This authorizes one delayed fourth attempt for that exact episode only, with unchanged prompt/model/settings and all previous charges retained. Recording this authority does not itself dispatch a request or resume automatic continuation.",
             "target": {"run_id": TARGET, "step_id": STEP, "schedule_ordinal": ORDINAL},
             "additional_attempt_limit": 1, "ordinary_attempt_limit": 3, "target_attempt_limit": 4,
             "cooldown_seconds": 300,
             "not_before_unix": max(datetime.fromisoformat(r["updated_at"]).timestamp() for r in prior) + 300,
             "request_key": episode["request_key"], "prompt_sha256": sha(episode["prompt"]),
             "selection_sha256": sha(episode["selection_json"]), "state_before_sha256": episode["state_before_sha"],
             "prior_attempt_ids": [r["attempt_id"] for r in prior], "prior_attempt_records_sha256": sha(prior),
             "saved_prefix_records_sha256": sha(prefix_records(db)), "original_run_manifests_sha256": sha(manifests),
             "starting_global_requests": ledger.summary().reserved_units,
             "starting_main_attempts": main_attempt_counts(db),
             "original_execution_sha256": file_hash(root / "runs/phase6-execution.json"),
             "prior_recovery_amendment_sha256": file_hash(root / "runs/phase6-recovery3-one-shot.json"),
             "frozen_protocol_sha256": file_hash(root / "reports/protocol_freeze.json"),
             "source_sha256": {name: file_hash(root / name) for name in SOURCES},
             "accounting": "The fourth attempt uses the existing shared 100-extra allowance and daily/global caps. No refunds, counter resets, fifth attempts, outcome repairs, extra probes or grants to other queries.",
             "unchanged": "Scientific sources, run manifests, prompt/model/thinking/decoding/timeout, policy state history, schedule and all other retry limits.",
             "failure_rule": "If the single additional dispatch fails or is ambiguous without a saved response, stop for review. Do not automatically retry it again.",
             "verification": "Original replay plus an explicit narrowly validated exception for this query's fourth linked attempt; retain the original-rule deviation in the amended report. No main performance analysis."}
        db.executescript("""CREATE TABLE IF NOT EXISTS phase6_recovery4_amendment(identity TEXT PRIMARY KEY,protocol_json TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS phase6_recovery4_dispatch(identity TEXT PRIMARY KEY,attempt_id TEXT UNIQUE,outcome TEXT NOT NULL);""")
        with ledger.transaction():
            if db.execute("SELECT COUNT(*) FROM phase6_recovery4_amendment").fetchone()[0]:
                raise LedgerError("Another recovery amendment already exists")
            _write_new(root / PLAN_PATH, p, True)
            db.execute("INSERT INTO phase6_recovery4_amendment VALUES(?,?)", (sha(p), canonical_json(p)))
            db.execute("INSERT INTO phase6_recovery4_dispatch VALUES(?,NULL,'pending')", (sha(p),))
        _write_new(root / "reports/phase6_recovery4_amendment.json", p, False)
        return p


def recover_once(root, ledger, runner, *, clock=time.time, fault=lambda _: None):
    """At most one additional reservation/dispatch. No SDK retry or model probe."""
    with writer_lock(ledger.path.parent):
        p = validate_amendment(root, ledger.db)
        if runner.run_id != TARGET:
            raise LedgerError("Recovery runner differs from authorized target")
        store, db = runner.store, ledger.db
        control = db.execute("SELECT * FROM phase6_recovery4_dispatch WHERE identity=?", (sha(p),)).fetchone()
        episode = target_episode(db)
        if episode["committed"]:
            if episode["response_attempt"] != control["attempt_id"]:
                raise LedgerError("Recovered episode has an unexpected response origin")
            db.execute("UPDATE phase6_recovery4_dispatch SET outcome='completed' WHERE identity=?", (sha(p),))
            # Idempotent queries must not clear a later stop or quota pause.
            return progress(ledger, status="batch_complete", reason="recovery_already_applied")
        else:
            completed = False
        if not completed:
            state = store.state(TARGET)
            if state.step != STEP or state_sha256(state) != p["state_before_sha256"]:
                raise LedgerError("Recovery policy state changed before completion")
            rendered = render_prompt(runner.stream.public.queries[STEP], runner.stream.public.bank,
                runner.policy.select(runner.stream.public.queries[STEP], runner.stream.public.bank, state),
                input_decimals=runner.config.benchmark.input_decimals, retrieval_count=runner.policy.retrieval_count)
            req = InferenceRequest(rendered.text, runner.config.decoding, runner.runtime.thinking_budget, runner.runtime.thinking_level)
            if (rendered.text != episode["prompt"] or selection_to_json(rendered.selection) != episode["selection_json"]
                    or req.fingerprint(runner.provider.namespace) != p["request_key"]):
                raise LedgerError("Recovery request differs from original bytes/settings")
            attempt = ledger.get_attempt(control["attempt_id"]) if control["attempt_id"] else None
            if attempt and attempt.status is AttemptStatus.DISPATCHED:
                ledger.transition(attempt.attempt_id, AttemptStatus.AMBIGUOUS, error=ErrorCategory.INTERRUPTED)
                attempt = ledger.get_attempt(attempt.attempt_id)
            response = store.response(attempt.attempt_id) if attempt else None
            if attempt and response is None and attempt.status is not AttemptStatus.RESERVED:
                db.execute("UPDATE phase6_recovery4_dispatch SET outcome='exhausted' WHERE identity=?", (sha(p),))
                exhausted = True
            else:
                exhausted = False
            if not exhausted and response is None:
                if clock() < p["not_before_unix"]:
                    return {"status": "paused", "reason": "recovery_cooldown", "wake_at_unix": p["not_before_unix"]}
                bound = len(req.prompt.encode()) + runner.runtime.input_token_overhead
                reason, wake = store.rate_gate(req.decoding.model_id, runner.quotas, clock(), bound)
                if reason:
                    return {"status": "paused" if wake else "stopped", "reason": reason, "wake_at_unix": wake}
                if attempt is None:
                    with ledger.transaction():
                        attempt = store.reserve(TARGET, STEP, p["request_key"])
                        db.execute("UPDATE phase6_recovery4_dispatch SET attempt_id=?,outcome='reserved' WHERE identity=?", (attempt.attempt_id, sha(p)))
                fault("after_recovery_reserve")
                ticket = store.dispatch(attempt, runner.provider.namespace, p["request_key"], clock(), bound)
                try:
                    response = runner.provider.generate(req, ticket)
                except ProviderFailure as exc:
                    ledger.transition(attempt.attempt_id,
                        AttemptStatus.AMBIGUOUS if exc.category in {ErrorCategory.TIMEOUT, ErrorCategory.NETWORK} else AttemptStatus.FAILED,
                        error=exc.category)
                    db.execute("UPDATE phase6_recovery4_dispatch SET outcome='exhausted' WHERE identity=?", (sha(p),))
                    exhausted = True
                if not exhausted:
                    fault("after_recovery_provider_return")
                    store.save_response(attempt.attempt_id, p["request_key"], response)
                    db.execute("UPDATE phase6_recovery4_dispatch SET outcome='response_saved' WHERE identity=?", (sha(p),))
                    fault("after_recovery_response_persist")
            if exhausted:
                # Keep the original run stopped; never grant a fifth attempt.
                pass
            else:
                # The original runner reads its exact cache before checking its
                # normal attempt cap. Commit below after releasing its lock.
                completed = True
    if not completed:
        return checkpoint(root, ledger, status="stopped", reason="one_shot_recovery_exhausted", active_run=TARGET)
    # Original manifests/runtime remain intact. This call cannot dispatch: the
    # authorized response must already be persisted under the exact key.
    saved = runner.store.cached(p["request_key"])
    authorized = ledger.db.execute("SELECT attempt_id FROM phase6_recovery4_dispatch WHERE identity=?", (sha(p),)).fetchone()[0]
    if saved is None or saved[0] != authorized:
        raise LedgerError("Recovery response is not available for exact replay")
    result = runner.run(max_steps=STEP + 1, retry_stopped=True)
    fault("after_recovery_state_commit")
    if result["committed_steps"] != STEP + 1:
        raise LedgerError("Recovery did not commit exactly the interrupted episode")
    ledger.db.execute("UPDATE phase6_recovery4_dispatch SET outcome='completed' WHERE identity=?", (sha(p),))
    if result["status"] == "stopped":
        return checkpoint(root, ledger, status="stopped", reason=result["reason"], active_run=TARGET)
    return checkpoint(root, ledger, status="batch_complete", reason="one_shot_recovery_applied")
