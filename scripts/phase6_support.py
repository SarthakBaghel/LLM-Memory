"""Operational main-study scheduling around the unchanged frozen runner."""
from contextlib import contextmanager
from dataclasses import asdict, replace
from importlib.metadata import version
import fcntl
import json
import os
from pathlib import Path
import platform
import tempfile
import time

from umem.benchmark import Family, generate_stream, load_generator_config
from umem.budget import BudgetExceeded, LedgerError, utc_now
from umem.config import Stage, canonical_json, from_dict
from umem.policies import make_policy
from umem.recovery import file_hash, sha
from umem.runner import ExperimentRunner
from umem.runtime import Quotas, RuntimeConfig
from umem.storage import RunStore, WriterBusy, writer_lock
from umem.stream_io import _write_new, bundle_paths, load_evaluator_bundle

POLICIES = ("similarity", "history_delete", "utility_ucb", "reversible")
FEEDBACK = ("exact", "noisy")
STREAMS = (0, 1, 2)
EXECUTOR_SOURCES = ("scripts/phase6_support.py", "scripts/run_phase6.py", "scripts/verify_phase6.py")


def run_id(index, feedback, policy):
    return f"main-v1-evaluation-{index:03d}-{feedback}-{policy}"


def descriptors():
    return tuple({"run_id": run_id(i, f, p), "stream_index": i, "feedback": f, "policy": p}
                 for i in STREAMS for f in FEEDBACK for p in POLICIES)


def schedule():
    """Every 24-slot prefix contains all conditions; rotate all three axes."""
    slots = []
    for step in range(100):
        streams = STREAMS[step % 3:] + STREAMS[:step % 3]
        feedback = FEEDBACK if step % 2 == 0 else FEEDBACK[::-1]
        policies = POLICIES[step % 4:] + POLICIES[:step % 4]
        for i in streams:
            for f in feedback:
                for p in policies:
                    slots.append((len(slots), run_id(i, f, p), step))
    return tuple(slots)


def load_frozen_main(root, *, simulation=False):
    """No key access, inference, fitting, or final-performance diagnostics."""
    frozen = json.loads((root / "reports/protocol_freeze.json").read_text())
    if frozen.get("status") != "frozen":
        raise LedgerError("Phase 5 has not frozen the main protocol")
    config = from_dict(frozen["config"])
    config.require_live()
    runtime = RuntimeConfig(**frozen["runtime"])
    quotas = Quotas(**frozen["configured_controls"])
    if simulation:
        if quotas.source != "mock" or config.decoding.model_id != "gemini-mock":
            raise LedgerError("Simulation requires explicitly mocked model and quotas")
    else:
        quotas.require_live(config.decoding.model_id)
    if (config.stage is not Stage.MAIN or frozen["selected_model"] != config.decoding.model_id
            or tuple(frozen["policies"]) != POLICIES
            or frozen["main_design"] != {"policies": 4, "independent_streams": 3, "queries_per_stream": 100,
                                          "feedback_flip_rates": [0., .2], "normal_predictions": 2400}
            or frozen["budget"] != {"global_ceiling": 3000, "pilot_ceiling": 500,
                                    "main_normal_predictions": 2400, "remaining_extra_main_allowance": 100}):
        raise LedgerError("Main grid or budget differs from the frozen design")
    sources = {**frozen["policy_provenance"]["source_sha256"], **frozen["execution_provenance"],
               "scripts/analyze_phase5.py": frozen["analysis_source_sha256"]}
    if any(file_hash(root / p) != h for p, h in sources.items()):
        raise LedgerError("A frozen scientific, pilot executor, or analysis source changed")
    if platform.python_version() != frozen["policy_provenance"]["python"] or any(
            version(name) != v for name, v in frozen["policy_provenance"]["dependencies"].items()):
        raise LedgerError("Frozen Python/dependency versions differ")
    execution = json.loads((root / "runs/phase5-execution.json").read_text())
    if sha(execution) != frozen["phase5_execution_sha256"]:
        raise LedgerError("The Phase 5 execution record changed")
    pilot_result = json.loads((root / "reports/phase5_verification.json").read_text())
    if not pilot_result["freeze_decision"]["passed"] or not all(pilot_result["freeze_decision"]["checks"].values()):
        raise LedgerError("The saved pilot decision does not pass its gates")
    if json.loads((root / "configs/benchmark.json").read_text()) != frozen["task_generator"]:
        raise LedgerError("The frozen task generator changed")
    generator = load_generator_config(root / "configs/benchmark.json")
    streams = {}
    for i, expected_seal in zip(STREAMS, frozen["evaluation_seals"], strict=True):
        if json.loads(bundle_paths(root, Family.EVALUATION, i)["seal"].read_text()) != expected_seal:
            raise LedgerError("An evaluation seal differs from the frozen protocol")
        stream = load_evaluator_bundle(root, Family.EVALUATION, i)
        if stream != generate_stream(config.benchmark, generator, config.seeds, Family.EVALUATION, i, 100):
            raise LedgerError("Evaluation bundle does not regenerate exactly")
        streams[i] = stream
    return frozen, config, runtime, quotas, streams


@contextmanager
def main_worker_lock(directory):
    """Whole-invocation lock; the existing runner retains its episode lock."""
    fd = os.open(directory / "phase6-worker.lock", os.O_CREAT | os.O_RDWR | getattr(os, "O_NOFOLLOW", 0), 0o600)
    try:
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise WriterBusy("Another Phase 6 worker is running") from None
        yield
    finally:
        os.close(fd)


def atomic_json(path, payload):
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary = tempfile.mkstemp(dir=path.parent, prefix=".phase6-", suffix=".tmp")
    try:
        with os.fdopen(fd, "w") as out:
            json.dump(payload, out, indent=2); out.write("\n"); out.flush(); os.fsync(out.fileno())
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def prepare_execution(root, ledger, frozen, *, provider_namespace=None):
    """Durably earmark capacity without creating fictitious request attempts."""
    RunStore(ledger)
    with writer_lock(ledger.path.parent):
        ledger.db.executescript("""
            CREATE TABLE IF NOT EXISTS phase6_protocol(identity TEXT PRIMARY KEY,protocol_json TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS phase6_schedule(
                ordinal INTEGER PRIMARY KEY,run_id TEXT NOT NULL,step_id INTEGER NOT NULL,UNIQUE(run_id,step_id));
            CREATE TABLE IF NOT EXISTS phase6_checkpoint(
                singleton INTEGER PRIMARY KEY CHECK(singleton=1),summary_json TEXT NOT NULL);
        """)
        path = root / "runs/phase6-execution.json"
        old = json.loads(path.read_text()) if path.exists() else None
        start = old["starting_global_requests"] if old else ledger.summary().reserved_units
        expected_namespace = f"gemini-developer-v1beta:google-genai-{version('google-genai')}:adapter-v1"
        namespace = provider_namespace or expected_namespace
        if frozen["configured_controls"]["source"] != "mock" and namespace != expected_namespace:
            raise LedgerError("Live provider namespace differs from the frozen adapter")
        protocol = {"version": "phase6-v1", "frozen_protocol_file_sha256": file_hash(root / "reports/protocol_freeze.json"),
                    "provider_namespace": namespace,
                    "phase5_result_file_sha256": file_hash(root / "reports/phase5_verification.json"),
                    "source_sha256": {p: file_hash(root / p) for p in EXECUTOR_SOURCES},
                    "starting_global_requests": start, "normal_first_attempt_limit": 2400, "extra_attempt_limit": 100,
                    "main_physical_attempt_limit": 2500, "global_limit": 3000,
                    "schedule_sha256": sha(schedule()), "runs": descriptors(),
                    "schedule_rule": "At each query index 0..99, rotate streams by index%3, reverse feedback order on odd indices, rotate policies by index%4. Finish all 24 slots before the next query index.",
                    "quota_rule": "Unchanged frozen quotas; include all recorded project/model dispatches by Pacific calendar day. Stop on provider daily quota and resume the identical next slot after reset.",
                    "monitoring": "Completeness, parsing, hashes, replay and accounting only. No main success/MAE curves, method selection, model changes or tuning.",
                    "allocation_note": "Reserve an earmark of 2400 normal first attempts plus 100 extras, not billable placeholder requests. Cache savings and unused pilot allowance are not reassigned."}
        if old is not None and canonical_json(old) != canonical_json(protocol):
            raise LedgerError("Frozen Phase 6 execution changed")
        if old is None:
            if ledger.db.execute("SELECT COUNT(*) FROM experiment_runs WHERE stage='main'").fetchone()[0]:
                raise LedgerError("Unregistered main-stage runs already exist")
            if start + 2500 > ledger.limits.global_limit:
                raise BudgetExceeded("Insufficient headroom for the frozen main earmark")
            _write_new(path, protocol, True)
        identity = sha(protocol)
        with ledger.transaction():
            records = ledger.db.execute("SELECT identity,protocol_json FROM phase6_protocol").fetchall()
            if records and (len(records) != 1 or records[0][0] != identity or records[0][1] != canonical_json(protocol)):
                raise LedgerError("Phase 6 ledger protocol changed")
            ledger.db.execute("INSERT OR IGNORE INTO phase6_protocol VALUES(?,?)", (identity, canonical_json(protocol)))
            stored = tuple(tuple(r) for r in ledger.db.execute("SELECT ordinal,run_id,step_id FROM phase6_schedule ORDER BY ordinal"))
            if stored and stored != schedule():
                raise LedgerError("Persisted balanced schedule changed")
            if not stored:
                ledger.db.executemany("INSERT INTO phase6_schedule VALUES(?,?,?)", schedule())
    return protocol


def main_provenance(frozen, execution):
    return {**frozen["policy_provenance"], "phase6_execution_sha256": sha(execution),
            "frozen_protocol_file_sha256": execution["frozen_protocol_file_sha256"]}


def make_runners(ledger, frozen, execution, config, runtime, quotas, streams, provider):
    if provider.namespace != execution["provider_namespace"] or provider.is_mock != (quotas.source == "mock"):
        raise LedgerError("Provider differs from the main execution identity")
    runners = {}
    for d in descriptors():
        policy = make_policy(d["policy"], config.policy, config.benchmark.retrieval_count, config.seeds.policy)
        runner = ExperimentRunner(ledger, d["run_id"], config,
            replace(runtime, feedback_mode="exact" if d["feedback"] == "exact" else "stored"),
            quotas, policy, streams[d["stream_index"]], provider, main_provenance(frozen, execution))
        with writer_lock(ledger.path.parent):
            runner.store.initialize(d["run_id"], config, runner.manifest,
                                    policy.initialize(runner.stream.public.bank, runner.stream.public.stream_id))
        runners[d["run_id"]] = runner
    return runners


def main_attempt_counts(db):
    rows = db.execute("""SELECT a.run_id,e.step_id,COUNT(*) n FROM attempts a
        JOIN experiment_runs r ON r.run_id=a.run_id LEFT JOIN episode_attempts e USING(attempt_id)
        WHERE r.stage='main' GROUP BY a.run_id,e.step_id""").fetchall()
    return {"first_attempts": len(rows), "extra_attempts": sum(r["n"] - 1 for r in rows),
            "physical_attempts": sum(r["n"] for r in rows),
            "unlinked_attempts": sum(r["n"] for r in rows if r["step_id"] is None)}


def install_main_guard(ledger, execution):
    identity = sha(execution)
    if getattr(ledger, "_phase6_guard_identity", None) == identity:
        return
    reserve = ledger.reserve
    allowed = {d["run_id"] for d in descriptors()}
    def guarded(run, key, attempt_id=None):
        with ledger.transaction():
            record = ledger.db.execute("SELECT stage FROM experiment_runs WHERE run_id=?", (run,)).fetchone()
            if record and record[0] == "main":
                if run not in allowed:
                    raise LedgerError("Main run is outside the frozen grid")
                episode = ledger.db.execute("SELECT step_id FROM runner_episodes WHERE run_id=? AND request_key=? AND committed=0", (run, key)).fetchone()
                if episode is None:
                    raise LedgerError("Main reservation requires a prepared frozen-grid episode")
                counts = main_attempt_counts(ledger.db)
                if counts["unlinked_attempts"]:
                    raise LedgerError("Main attempts lost their episode linkage")
                if ledger.summary().reserved_units - counts["physical_attempts"] != execution["starting_global_requests"]:
                    raise LedgerError("Non-main consumption changed after the main earmark")
                own = ledger.db.execute("SELECT COUNT(*) FROM episode_attempts WHERE run_id=? AND step_id=?", (run, episode[0])).fetchone()[0]
                if (counts["physical_attempts"] >= execution["main_physical_attempt_limit"]
                        or (own and counts["extra_attempts"] >= execution["extra_attempt_limit"])
                        or (not own and counts["first_attempts"] >= execution["normal_first_attempt_limit"])):
                    raise BudgetExceeded("Frozen main first/extra-attempt allocation exhausted")
            return reserve(run, key, attempt_id)
    ledger.reserve = guarded
    ledger._phase6_guard_identity = identity


def progress(ledger, *, status, reason=None, wake=None, active_run=None):
    db = ledger.db
    runs = []
    for d in descriptors():
        rows = db.execute("SELECT result_json FROM runner_episodes WHERE run_id=? AND committed=1", (d["run_id"],)).fetchall()
        runs.append({**d, "committed": len(rows), "planned": 100,
                     "parse_failures": sum(json.loads(r[0])["parse_error"] is not None for r in rows)})
    committed = sum(r["committed"] for r in runs)
    return {"status": status, "reason": reason, "wake_at_unix": wake, "active_run": active_run,
            "committed_predictions": committed, "planned_predictions": 2400,
            "balanced_prefix": min(r["committed"] for r in runs), "furthest_prefix": max(r["committed"] for r in runs),
            "runs": runs, "main_attempts": main_attempt_counts(db), "budget": asdict(ledger.summary()),
            "updated_at_utc": utc_now(), "performance_analysis_deferred_to_phase7": True}


def checkpoint(root, ledger, **kwargs):
    result = progress(ledger, **kwargs)
    with ledger.transaction():
        ledger.db.execute("INSERT OR REPLACE INTO phase6_checkpoint VALUES(1,?)", (canonical_json(result),))
    atomic_json(root / "runs/phase6-progress.json", result)
    return result


class InvocationLimitReached(RuntimeError):
    pass


def run_batch(root, ledger, runners, *, prefix=100, max_new_attempts=None, clock=time.time, sleeper=time.sleep, emit=lambda _: None):
    if type(prefix) is not int or not 1 <= prefix <= 100:
        raise ValueError("Prefix must be 1..100")
    if max_new_attempts is not None and (type(max_new_attempts) is not int or max_new_attempts < 1):
        raise ValueError("Batch request cap must be positive")
    starting = ledger.summary().reserved_units
    reserve = ledger.reserve
    def bounded_reserve(run, key, attempt_id=None):
        if max_new_attempts is not None and ledger.summary().reserved_units - starting >= max_new_attempts:
            raise InvocationLimitReached(run)
        return reserve(run, key, attempt_id)
    ledger.reserve = bounded_reserve
    try:
        return _run_batch(root, ledger, runners, prefix=prefix, clock=clock, sleeper=sleeper, emit=emit)
    except InvocationLimitReached as error:
        return checkpoint(root, ledger, status="batch_complete", reason="invocation_request_cap", active_run=error.args[0])
    finally:
        ledger.reserve = reserve


def _run_batch(root, ledger, runners, *, prefix, clock, sleeper, emit):
    slots = ledger.db.execute("""SELECT s.*,COALESCE(e.committed,0) committed FROM phase6_schedule s
        LEFT JOIN runner_episodes e ON e.run_id=s.run_id AND e.step_id=s.step_id ORDER BY s.ordinal""").fetchall()
    completed = [r["ordinal"] for r in slots if r["committed"]]
    if completed != list(range(len(completed))):
        raise LedgerError("Main coverage has a gap in its frozen schedule")
    for name, runner in runners.items():
        saved = runner.store.run(name)
        if saved["status"] == "stopped":
            return checkpoint(root, ledger, status="stopped", reason=saved["reason"], active_run=name)
        # A crash can occur after the final state commit but before finish().
        if runner.store.state(name).step == 100 and saved["status"] != "completed":
            runner.store.finish(name)
    for slot in slots:
        if slot["step_id"] >= prefix:
            break
        if slot["committed"]:
            continue
        while True:
            runner = runners[slot["run_id"]]
            runner.clock, runner.sleeper = clock, sleeper
            result = runner.run(max_steps=slot["step_id"] + 1)
            if result["status"] == "stopped":
                return checkpoint(root, ledger, status="stopped", reason=result["reason"], active_run=slot["run_id"])
            if result["committed_steps"] == slot["step_id"] + 1:
                break
            wake = result["wake_at_unix"]
            if wake is None:
                return checkpoint(root, ledger, status="stopped", reason="unexplained_incomplete_step", active_run=slot["run_id"])
            delay = wake - clock()
            if delay > 60:
                return checkpoint(root, ledger, status="paused", reason=result["reason"], wake=wake, active_run=slot["run_id"])
            sleeper(max(0., min(delay, 10.)))
        emit({"ordinal": slot["ordinal"], "run_id": slot["run_id"], "committed_steps": result["committed_steps"],
              "reserved": ledger.summary().reserved_units})
        if (slot["ordinal"] + 1) % 24 == 0:
            checkpoint(root, ledger, status="running", reason="balanced_prefix_checkpoint")
    complete = prefix == 100
    return checkpoint(root, ledger, status="completed" if complete else "batch_complete", reason=None if complete else "prefix_limit")
