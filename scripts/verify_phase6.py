#!/usr/bin/env python3
"""Read-only main-study integrity/coverage audit; performance waits for Phase 7."""
import argparse
from collections import Counter
from dataclasses import asdict, replace
import json
from pathlib import Path
import sqlite3
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from phase6_support import (atomic_json, descriptors, load_frozen_main, main_attempt_counts,
                            main_provenance, schedule)
from umem.benchmark import content_sha256
from umem.config import canonical_json
from umem.evaluator import evaluate_response
from umem.phase0 import deny_network
from umem.policies import make_policy
from umem.policies.core import state_sha256
from umem.policies.state_io import selection_to_json, state_to_json
from umem.prompts import PROMPT_VERSION, render_prompt
from umem.provider import InferenceRequest
from umem.recovery import file_hash, sha
from umem.storage import pacific_day
from umem.stream_io import public_payload, evaluator_payload


def verify_run(db, frozen, execution, config, runtime, quotas, streams, d):
    name = d["run_id"]
    stream = streams[d["stream_index"]]
    policy = make_policy(d["policy"], config.policy, config.benchmark.retrieval_count, config.seeds.policy)
    state = policy.initialize(stream.public.bank, stream.public.stream_id)
    row = db.execute("SELECT * FROM runner_runs WHERE run_id=?", (name,)).fetchone()
    errors = []
    if row is None:
        return {**d, "committed": 0, "planned": 100, "complete": False, "replayed": 0,
                "parse_failures": 0, "errors": ["missing_run"]}
    manifest = json.loads(row["manifest_json"])
    expected_runtime = asdict(replace(runtime, feedback_mode="exact" if d["feedback"] == "exact" else "stored"))
    expected = {"runner_version": 1, "config": config.to_dict(), "runtime": expected_runtime,
                "quotas": asdict(quotas), "policy_sha256": policy.signature, "policy": asdict(policy),
                "provider_namespace": execution["provider_namespace"], "mock": quotas.source == "mock",
                "public_sha256": content_sha256(public_payload(stream.public)),
                "evaluator_sha256": content_sha256(evaluator_payload(stream)), "prompt_version": PROMPT_VERSION,
                "provenance": main_provenance(frozen, execution)}
    if canonical_json(manifest) != canonical_json(expected):
        errors.append("frozen_manifest_mismatch")
    registration = db.execute("SELECT * FROM experiment_runs WHERE run_id=?", (name,)).fetchone()
    if (registration is None or registration["config_sha256"] != sha(manifest)
            or registration["stage"] != "main" or registration["model_id"] != config.decoding.model_id):
        errors.append("run_registration_mismatch")
    rows = db.execute("SELECT * FROM runner_episodes WHERE run_id=? AND committed=1 ORDER BY step_id", (name,)).fetchall()
    parsed = flips = replayed = cached = 0
    for step, episode in enumerate(rows):
        if step >= 100:
            errors.append("too_many_episodes"); break
        query = stream.public.queries[step]
        selection = policy.select(query, stream.public.bank, state)
        rendered = render_prompt(query, stream.public.bank, selection,
                                 input_decimals=config.benchmark.input_decimals, retrieval_count=config.benchmark.retrieval_count)
        if (episode["step_id"] != step or episode["selection_json"] != selection_to_json(rendered.selection)
                or episode["prompt"] != rendered.text or episode["state_before_sha"] != state_sha256(state)):
            errors.append(f"selection_prompt_or_prior_state:{step}")
        request = InferenceRequest(rendered.text, config.decoding, runtime.thinking_budget, runtime.thinking_level)
        key = request.fingerprint(manifest["provider_namespace"])
        origin = db.execute("""SELECT a.run_id,a.status,a.model_id,a.request_sha256,d.namespace,d.request_key,r.response_json
            FROM attempts a JOIN request_dispatches d USING(attempt_id) JOIN provider_responses r USING(attempt_id)
            WHERE a.attempt_id=?""", (episode["response_attempt"],)).fetchone()
        if origin is None:
            errors.append(f"missing_saved_response:{step}"); break
        if (episode["request_key"] != key or origin["request_sha256"] != key or origin["request_key"] != key
                or origin["namespace"] != manifest["provider_namespace"] or origin["model_id"] != config.decoding.model_id
                or origin["status"] != "succeeded"):
            errors.append(f"response_identity:{step}")
        if not episode["cache_hit"]:
            own = db.execute("SELECT run_id,step_id FROM episode_attempts WHERE attempt_id=?", (episode["response_attempt"],)).fetchone()
            if own is None or tuple(own) != (name, step):
                errors.append(f"own_attempt_linkage:{step}")
        truth = stream.evaluator.queries[step]
        if d["feedback"] == "exact":
            truth = replace(truth, flip_feedback=False)
        score = evaluate_response(json.loads(origin["response_json"])["text"], truth, config.benchmark.success_tolerance)
        if canonical_json(asdict(score)) != episode["result_json"]:
            errors.append(f"score_or_feedback_mask:{step}")
        update = policy.observe(rendered.selection, score.observed_feedback, state)
        if canonical_json([asdict(e) for e in update.events]) != episode["events_json"]:
            errors.append(f"policy_events:{step}")
        state = update.state
        parsed += score.parse_error is None
        flips += score.true_success != score.observed_feedback.success
        cached += episode["cache_hit"]
        replayed += 1
    if state_to_json(state) != row["state_json"]:
        errors.append("final_state_replay")
    if len(rows) == 100 and row["status"] != "completed":
        errors.append("full_run_not_completed")
    return {**d, "committed": len(rows), "planned": 100, "complete": len(rows) == 100,
            "replayed": replayed, "parse_failures": replayed - parsed, "feedback_disagreements": flips,
            "cached_predictions": cached, "status": row["status"], "reason": row["reason"],
            "wake_at_unix": row["wake_at"], "errors": errors}


def audit(root, *, simulation=False):
    frozen, config, runtime, quotas, streams = load_frozen_main(root, simulation=simulation)
    execution = json.loads((root / "runs/phase6-execution.json").read_text())
    if (execution["frozen_protocol_file_sha256"] != file_hash(root / "reports/protocol_freeze.json")
            or execution["phase5_result_file_sha256"] != file_hash(root / "reports/phase5_verification.json")
            or any(file_hash(root / p) != h for p, h in execution["source_sha256"].items())):
        raise ValueError("Frozen Phase 6 execution inputs changed")
    db = sqlite3.connect(f"file:{root / 'runs/experiment-ledger.sqlite3'}?mode=ro", uri=True)
    db.row_factory = sqlite3.Row
    try:
        db.execute("BEGIN")
        errors = []
        records = db.execute("SELECT identity,protocol_json FROM phase6_protocol").fetchall()
        if len(records) != 1 or tuple(records[0]) != (sha(execution), canonical_json(execution)):
            errors.append("execution_protocol_ledger")
        slots = tuple(tuple(r) for r in db.execute("SELECT ordinal,run_id,step_id FROM phase6_schedule ORDER BY ordinal"))
        if slots != schedule() or sha(slots) != execution["schedule_sha256"]:
            errors.append("schedule_integrity")
        registered = {r[0] for r in db.execute("SELECT run_id FROM experiment_runs WHERE stage='main'")}
        if registered != {d["run_id"] for d in descriptors()}:
            errors.append("main_run_grid")
        runs = [verify_run(db, frozen, execution, config, runtime, quotas, streams, d) for d in descriptors()]
        completed = [r[0] for r in db.execute("""SELECT s.ordinal FROM phase6_schedule s JOIN runner_episodes e
            ON e.run_id=s.run_id AND e.step_id=s.step_id WHERE e.committed=1 ORDER BY s.ordinal""")]
        if completed != list(range(len(completed))):
            errors.append("schedule_coverage_gap")
        attempts = db.execute("SELECT a.* FROM attempts a JOIN experiment_runs e USING(run_id) WHERE e.stage='main'").fetchall()
        counts = main_attempt_counts(db)
        total = db.execute("SELECT COUNT(*) FROM attempts").fetchone()[0]
        if (total > execution["global_limit"] or counts["physical_attempts"] > execution["main_physical_attempt_limit"]
                or counts["first_attempts"] > execution["normal_first_attempt_limit"]
                or counts["extra_attempts"] > execution["extra_attempt_limit"] or counts["unlinked_attempts"]
                or total - counts["physical_attempts"] != execution["starting_global_requests"]):
            errors.append("budget_or_episode_linkage")
        groups = db.execute("""SELECT e.run_id,e.step_id,COUNT(*) n FROM episode_attempts e
            JOIN experiment_runs r ON e.run_id=r.run_id WHERE r.stage='main' GROUP BY e.run_id,e.step_id""").fetchall()
        if any(r["n"] > runtime.max_attempts_per_episode for r in groups):
            errors.append("episode_attempt_limit")
        dispatches = [dict(r) for r in db.execute("SELECT * FROM request_dispatches WHERE model_key=? ORDER BY dispatched_unix", (config.decoding.model_id.removeprefix("models/"),))]
        main_ids = {r["attempt_id"] for r in attempts}
        by_id = {r["attempt_id"]: r for r in dispatches}
        for a in attempts:
            dispatched = by_id.get(a["attempt_id"])
            if (a["status"] != "reserved" and (dispatched is None or dispatched["claimed"] != 1)
                    or dispatched and dispatched["day_key"] != pacific_day(dispatched["dispatched_unix"])):
                errors.append("dispatch_ticket_or_day_identity"); break
        days = {r["day_key"] for r in dispatches if r["attempt_id"] in main_ids}
        daily = {day: sum(r["day_key"] == day for r in dispatches) for day in sorted(days)}
        if any(n > quotas.requests_per_day for n in daily.values()):
            errors.append("daily_quota_cap")
        for n, row in enumerate(dispatches):
            if row["attempt_id"] not in main_ids:
                continue
            recent = [r for r in dispatches[:n + 1] if r["dispatched_unix"] > row["dispatched_unix"] - 60]
            if len(recent) > quotas.requests_per_minute or sum(r["input_bound"] for r in recent) > quotas.input_tokens_per_minute:
                errors.append("minute_rate_or_input_cap"); break
        saved = []
        for a in attempts:
            response = db.execute("SELECT response_json FROM provider_responses WHERE attempt_id=?", (a["attempt_id"],)).fetchone()
            saved.append(json.loads(response[0]) if response else None)
        usage = {key: {"known_sum": sum(r[key] for r in saved if r and r[key] is not None),
                       "unknown_attempts": sum(r is None or r[key] is None for r in saved)}
                 for key in ("input_tokens", "output_tokens", "thinking_tokens", "total_tokens")}
        checkpoint = db.execute("SELECT summary_json FROM phase6_checkpoint WHERE singleton=1").fetchone()
        checkpoint = json.loads(checkpoint[0]) if checkpoint else None
        committed = sum(r["committed"] for r in runs)
        complete = len(runs) == 24 and all(r["complete"] for r in runs)
        unresolved = sum(a["status"] in {"reserved", "dispatched"} for a in attempts)
        if complete and unresolved:
            errors.append("completed_with_unresolved_attempts")
        valid = not errors and all(not r["errors"] for r in runs)
        return {"version": "phase6-integrity-v1", "integrity_passed": valid,
                "status": "completed" if complete and valid else "incomplete" if valid else "integrity_failed",
                "planned_predictions": 2400, "committed_predictions": committed, "missing_predictions": 2400 - committed,
                "runs": runs, "errors": errors, "checkpoint": checkpoint,
                "main_attempts": counts, "attempt_statuses": dict(Counter(a["status"] for a in attempts)),
                "unresolved_main_attempts": unresolved, "cumulative_requests": total, "global_limit": 3000,
                "global_remaining": 3000 - total, "recorded_project_model_dispatches_by_pacific_day": daily,
                "token_usage": usage, "frozen_protocol_file_sha256": execution["frozen_protocol_file_sha256"],
                "execution_sha256": sha(execution), "performance_analysis_deferred_to_phase7": True,
                "quota_note": "Recorded workspace usage only; external project activity is handled through classified API quota responses."}
    finally:
        db.close()


def write_report(root, result):
    atomic_json(root / "reports/phase6_verification.json", result)
    lines = ["# Phase 6 main-experiment verification", "",
             f"Status: **{result['status']}**; integrity checks passed: **{result['integrity_passed']}**.", "",
             f"Coverage: **{result['committed_predictions']}/2400** committed predictions across 24 independently initialized runs. "
             f"Missing: {result['missing_predictions']}. Performance analysis is deferred to Phase 7.", "",
             "| Run | Committed / planned | Parse failures | State | Replay errors |", "|---|---:|---:|---|---|"]
    for r in result["runs"]:
        lines.append(f"| {r['run_id']} | {r['committed']}/100 | {r['parse_failures']} | {r.get('status','missing')} | {r['errors']} |")
    lines += ["", f"Global errors: `{result['errors']}`.", "",
              f"Cumulative requests: {result['cumulative_requests']}/3000; remaining: {result['global_remaining']}. "
              f"Main first/extra/total attempts: `{result['main_attempts']}`. States: `{result['attempt_statuses']}`.", "",
              f"Recorded project/model daily dispatches (Pacific): `{result['recorded_project_model_dispatches_by_pacific_day']}`.", "",
              "Source/dependency checks, evaluation regeneration and seals, manifest identities, ordered schedule coverage, "
              "every saved prompt/selection/score/feedback/event and final state, attempt linkage, daily/minute quotas, "
              "and cumulative subcaps are checked offline. The policy receives public memory and observed feedback only. "
              "Invalid completed answers remain failures; failed/ambiguous requests remain charged.", "",
              "An incomplete report is an interruption/coverage report, not a completed matched comparison. "
              "Resume the same canonical ledger; retain all partial runs. No main success rates, MAE curves or policy comparisons "
              "are inspected to tune settings during execution.", "", "Current checkpoint:", "", "```json",
              json.dumps({k: result['checkpoint'].get(k) for k in ('status','reason','wake_at_unix','balanced_prefix','furthest_prefix')} if result['checkpoint'] else None, indent=2),
              "```", "", "Resume: `.venv/bin/python scripts/run_phase6.py --live`.", "",
              "Audit: `.venv/bin/python scripts/verify_phase6.py`; require full coverage with `--require-complete`."]
    (root / "reports/phase6_verification.md").write_text("\n".join(lines) + "\n")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--require-complete", action="store_true")
    args = parser.parse_args()
    sys.addaudithook(deny_network)
    result = audit(ROOT)
    write_report(ROOT, result)
    print(json.dumps({k: result[k] for k in ("status", "integrity_passed", "committed_predictions", "missing_predictions", "cumulative_requests", "errors")}))
    return 0 if result["integrity_passed"] and (not args.require_complete or result["status"] == "completed") else 2


if __name__ == "__main__":
    raise SystemExit(main())
