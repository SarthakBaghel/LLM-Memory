"""Prespecified two-model Phase 4 amendment; one shared failure allowance."""
from dataclasses import asdict, replace
from datetime import datetime
from decimal import Decimal
import hashlib
from importlib.metadata import version
import json
from pathlib import Path
import statistics
import time

from .benchmark import Family
from .budget import AttemptStatus, BudgetExceeded, ErrorCategory, LedgerError
from .config import DecodingConfig, Stage, canonical_json, load_config
from .contracts import MemoryBank, Selection
from .evaluation_contracts import QueryTruth
from .evaluator import evaluate_response, parse_prediction
from .provider import InferenceRequest, ProviderFailure
from .prompts import render_prompt
from .retrieval import nearest_selection
from .runtime import Quotas, RuntimeConfig
from .storage import RunStore
from .stream_io import load_evaluator_bundle, public_payload, evaluator_payload

MODELS = ("gemini-3.5-flash-lite", "gemma-4-31b-it")
CONDITIONS = ("no_memory", "clean", "corrupted")
VERSION = "phase4-recovery-v1"
ORIGINALS = ("reports/feasibility.md", "reports/phase4_verification.md", "reports/phase4_verification.json",
             "reports/phase4_checks.json", "reports/phase4_tests.xml", "reports/phase4_quota_evidence.json",
             "runs/feasibility-plan.json")
RETRYABLE = {ErrorCategory.TRANSIENT, ErrorCategory.TIMEOUT, ErrorCategory.NETWORK,
             ErrorCategory.THROTTLED, ErrorCategory.INTERRUPTED}


def sha(value):
    return hashlib.sha256(canonical_json(value).encode()).hexdigest()


def file_hash(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def recovery_design(root, quotas):
    config = load_config(root / "configs/phase0.json")
    bundle = load_evaluator_bundle(root, Family.DEVELOPMENT, 1)
    public, truth = bundle.public, bundle.evaluator
    clean_targets = {m.memory_id: m.true_output for m in truth.memories}
    clean = MemoryBank(tuple(replace(m, stored_output=clean_targets[m.memory_id]) for m in public.bank.entries))
    candidates = []
    for model, thinking in zip(MODELS, ("medium", "high")):
        quota = quotas[model]
        quota.require_live(model)
        # Leave room for account activity; per-model token windows persist.
        controls = replace(quota, requests_per_minute=min(3, quota.requests_per_minute),
                           input_tokens_per_minute=min(12000, quota.input_tokens_per_minute),
                           requests_per_day=min(40, quota.requests_per_day))
        candidates.append({"model": model, "thinking_level": thinking,
                           "decoding": asdict(DecodingConfig(model, 0., 8192)),
                           "quotas": asdict(quota), "controls": asdict(controls)})
    probes = []
    for index, query in enumerate(public.queries[:3]):
        selected = nearest_selection(query, public.bank, 6)
        order = CONDITIONS[index:] + CONDITIONS[:index]
        changed = sum(m.memory_id in {s.memory_id for s in selected.entries} and m.corrupted for m in truth.memories)
        for cindex, condition in enumerate(order):
            bank = clean if condition == "clean" else public.bank
            selection = Selection(()) if condition == "no_memory" else selected
            prompt = render_prompt(query, bank, selection, input_decimals=public.input_decimals,
                                   retrieval_count=6, allow_no_memory=True)
            model_order = MODELS if (index + cindex) % 2 == 0 else MODELS[::-1]
            for model in model_order:
                probes.append({"probe_id": f"q{index}-{condition}-{model}", "model": model,
                               "query_step": query.step_id, "condition": condition, "prompt": prompt.text,
                               "selected_ids": [s.memory_id for s in prompt.selection.entries],
                               "target": truth.queries[index].target, "changed_examples": changed if condition != "no_memory" else 0})
    return {"version": VERSION, "amendment": "User-authorized reasoning/model comparison after original gate failure; original results retained",
            "initial_reserved_units": 21, "normal_requests": 18, "additional_limit": 19,
            "shared_retry_allowance": 1, "stream": public.stream_id,
            "public_sha256": sha(public_payload(public)), "truth_sha256": sha(evaluator_payload(bundle)),
            "benchmark": asdict(config.benchmark), "runtime": asdict(RuntimeConfig(timeout_seconds=60)),
            "candidates": candidates, "probes": probes,
            "gates": {"valid_rate": .95, "clean_mae_improvement": .25, "absolute_corruption_mae_difference": .25,
                      "maximum_success_latency_ms": 60000, "maximum_total_tokens_per_response": 16000},
            "scoring": "Exact targets and unchanged tolerance 1; no rescore, prompt, seed, or task adjustment",
            "selection": "Among passing candidates, lowest clean MAE; exact ties use listed candidate order",
            "retry_rule": "At most one extra physical attempt across both candidates, only transient/network/timeout/minute-throttle/interrupted failures; never repair a completed numeric answer",
            "sdk_version": version("google-genai"),
            "source_sha256": {p: file_hash(root/p) for p in ("umem/recovery.py", "scripts/recover_phase4.py", "umem/provider.py",
                "umem/config.py", "umem/runtime.py", "umem/budget.py", "umem/storage.py", "umem/evaluator.py", "umem/prompts.py", "umem/retrieval.py")},
            "original_sha256": {p: file_hash(root / p) for p in ORIGINALS}}


def request_for(plan, probe):
    candidate = next(c for c in plan["candidates"] if c["model"] == probe["model"])
    return InferenceRequest(probe["prompt"], DecodingConfig(**candidate["decoding"]),
                            thinking_level=candidate["thinking_level"])


class RecoverySession:
    def __init__(self, ledger, provider, plan, *, now=time.time, fault=lambda point: None):
        self.ledger, self.provider, self.plan, self.now, self.fault = ledger, provider, plan, now, fault
        self.store, self.db = RunStore(ledger), ledger.db
        if plan["version"] != VERSION or plan["normal_requests"] != 18 or plan["additional_limit"] != 19:
            raise ValueError("Unexpected recovery protocol limits")
        if len(plan["probes"]) != 18 or len({p["probe_id"] for p in plan["probes"]}) != 18:
            raise ValueError("Recovery requires exactly eighteen distinct tasks")
        self.identity = sha({"plan": plan, "provider": provider.namespace, "mock": provider.is_mock})
        self._plan_json = canonical_json(plan)
        self._namespace, self._mock = provider.namespace, provider.is_mock
        self.db.executescript("""
          CREATE TABLE IF NOT EXISTS recovery_protocols(identity TEXT PRIMARY KEY, plan_json TEXT NOT NULL);
          CREATE TABLE IF NOT EXISTS recovery_attempts(
            identity TEXT NOT NULL REFERENCES recovery_protocols(identity), probe_id TEXT NOT NULL,
            attempt_id TEXT UNIQUE NOT NULL REFERENCES attempts(attempt_id), failure_json TEXT,
            PRIMARY KEY(identity,probe_id,attempt_id));
          CREATE TABLE IF NOT EXISTS recovery_stops(
            identity TEXT NOT NULL REFERENCES recovery_protocols(identity), model TEXT NOT NULL, reason TEXT NOT NULL,
            PRIMARY KEY(identity,model));
        """)
        with ledger.transaction():
            old = self.db.execute("SELECT plan_json FROM recovery_protocols WHERE identity=?", (self.identity,)).fetchone()
            if old is None:
                if ledger.summary().reserved_units != plan["initial_reserved_units"]:
                    raise LedgerError("New recovery must start at the frozen initial budget count")
                if self.db.execute("SELECT COUNT(*) FROM recovery_protocols").fetchone()[0]:
                    raise LedgerError("Recovery protocol cannot be replaced to reset retry allowances")
                self.db.execute("INSERT INTO recovery_protocols VALUES(?,?)", (self.identity, canonical_json(plan)))

    def stop(self, model, reason):
        with self.ledger.transaction():
            models = MODELS if reason == ErrorCategory.PERMISSION.value else (model,)
            for item in models:
                self.db.execute("INSERT OR IGNORE INTO recovery_stops VALUES(?,?,?)", (self.identity, item, reason))

    def attempts(self, probe_id=None):
        sql = "SELECT r.*,a.status,a.error_category,a.updated_at FROM recovery_attempts r JOIN attempts a USING(attempt_id) WHERE r.identity=?"
        return self.db.execute(sql + (" AND r.probe_id=?" if probe_id else "") + " ORDER BY r.rowid",
                               (self.identity, probe_id) if probe_id else (self.identity,)).fetchall()

    def retry_used(self):
        rows = self.attempts()
        return len(rows) - len({r["probe_id"] for r in rows})

    def next_probe(self):
        stopped = {r[0] for r in self.db.execute("SELECT model FROM recovery_stops WHERE identity=?", (self.identity,))}
        for probe in self.plan["probes"]:
            if probe["model"] in stopped:
                continue
            rows = self.attempts(probe["probe_id"])
            if not rows or not any(self.store.response(r["attempt_id"]) is not None for r in rows):
                return probe
        return None

    def call(self, probe):
        if canonical_json(self.plan) != self._plan_json or self.provider.namespace != self._namespace or self.provider.is_mock != self._mock:
            raise LedgerError("Frozen recovery inputs changed after construction")
        expected = next((p for p in self.plan["probes"] if p["probe_id"] == probe["probe_id"]), None)
        if expected != probe:
            raise LedgerError("Recovery probe differs from frozen protocol")
        model, probe_id = probe["model"], probe["probe_id"]
        request = request_for(self.plan, probe)
        key = request.fingerprint(self.provider.namespace)
        rows = self.attempts(probe_id)
        for row in rows:
            response = self.store.response(row["attempt_id"])
            if response is not None:
                return {"status": "succeeded", "reused": True, "probe_id": probe_id}
        if self.db.execute("SELECT 1 FROM recovery_stops WHERE identity=? AND model=?", (self.identity, model)).fetchone():
            return {"status": "stopped", "reason": "candidate_stopped"}
        pending = self.ledger.get_attempt(rows[-1]["attempt_id"]) if rows else None
        if pending is not None and pending.request_sha256 != key:
            raise LedgerError("Pending recovery request changed")
        if pending is not None and pending.status is AttemptStatus.DISPATCHED:
            self.ledger.transition(pending.attempt_id, AttemptStatus.AMBIGUOUS, error=ErrorCategory.INTERRUPTED)
            pending = self.ledger.get_attempt(pending.attempt_id)
        if pending is not None and pending.status is not AttemptStatus.RESERVED:
            if pending.error_category not in RETRYABLE or self.retry_used() >= 1:
                self.stop(model, pending.error_category.value if pending.error_category else "attempt_failed")
                return {"status": "stopped", "reason": "failure_or_retry_limit"}
            failure = json.loads(rows[-1]["failure_json"]) if rows[-1]["failure_json"] else {}
            wake = failure.get("wake_at", datetime.fromisoformat(pending.updated_at).timestamp() + 2)
            if self.now() < wake:
                return {"status": "paused", "wake_at": wake, "reason": "bounded_retry_delay"}
            pending = None
        candidate = next(c for c in self.plan["candidates"] if c["model"] == model)
        quotas = Quotas(**candidate["controls"])
        if not self.provider.is_mock:
            Quotas(**candidate["quotas"]).require_live(model)
        bound = len(probe["prompt"].encode()) + 128
        if bound > 16128:
            raise ValueError("Recovery prompt exceeds frozen input size")
        latest = self.db.execute("SELECT MAX(dispatched_unix) FROM request_dispatches").fetchone()[0]
        if latest is not None and self.now() < latest + 20:
            return {"status": "paused", "wake_at": latest + 20, "reason": "local_pacing"}
        reason, wake = self.store.rate_gate(model, quotas, self.now(), bound)
        if reason:
            return {"status": "paused", "wake_at": wake, "reason": reason}
        if pending is None:
            if len(self.attempts()) >= 19:
                raise BudgetExceeded("Recovery's shared additional ceiling reached")
            with self.ledger.transaction():
                run_id = "phase4-recovery-" + self.identity[:16] + "-" + model
                self.ledger.register_run(run_id, Stage.FEASIBILITY, self.identity, model)
                pending = self.ledger.reserve(run_id, key)
                self.db.execute("INSERT INTO recovery_attempts VALUES(?,?,?,NULL)", (self.identity, probe_id, pending.attempt_id))
        self.fault("after_reservation")
        ticket = self.store.dispatch(pending, self.provider.namespace, key, self.now(), bound)
        try:
            response = self.provider.generate(request, ticket)
        except ProviderFailure as exc:
            failure = {"category": exc.category.value, "status_code": exc.status_code, "quota_evidence": exc.quota_evidence,
                       "retry_after": exc.retry_after, "wake_at": self.now() + max(2., exc.retry_after or 0.)}
            ambiguous = exc.category in {ErrorCategory.NETWORK, ErrorCategory.TIMEOUT}
            with self.ledger.transaction():
                self.ledger.transition(pending.attempt_id, AttemptStatus.AMBIGUOUS if ambiguous else AttemptStatus.FAILED, error=exc.category)
                self.db.execute("UPDATE recovery_attempts SET failure_json=? WHERE attempt_id=?", (canonical_json(failure), pending.attempt_id))
            return {"status": "failed", "probe_id": probe_id, "failure": failure}
        self.fault("after_provider_return")
        self.store.save_response(pending.attempt_id, key, response)
        self.fault("after_response_persist")
        if response.input_tokens is not None and response.input_tokens > bound:
            self.stop(model, "input_bound_exceeded")
        return {"status": "succeeded", "probe_id": probe_id, "reused": False,
                "visible_text": response.text, "latency_ms": response.latency_ms, "total_tokens": response.total_tokens}

    def records(self):
        probes = {p["probe_id"]: p for p in self.plan["probes"]}
        result = []
        for row in self.attempts():
            response = self.store.response(row["attempt_id"])
            p = probes[row["probe_id"]]
            result.append({"probe_id": row["probe_id"], "model": p["model"], "condition": p["condition"],
                           "query_step": p["query_step"], "attempt_id": row["attempt_id"], "status": row["status"],
                           "response": asdict(response) if response else None,
                           "failure": json.loads(row["failure_json"]) if row["failure_json"] else None})
        return result


def analyze_recovery(plan, records, stops=()):
    results = {}
    probes = {p["probe_id"]: p for p in plan["probes"]}
    for model in MODELS:
        attempts = [r for r in records if r["model"] == model]
        responses = [r for r in attempts if r["response"] is not None]
        valid = sum(parse_prediction(r["response"]["text"]).error is None for r in responses)
        scores = []
        for r in responses:
            p = probes[r["probe_id"]]
            score = evaluate_response(r["response"]["text"], QueryTruth(plan["stream"], p["query_step"], p["target"], False),
                                      plan["benchmark"]["success_tolerance"])
            scores.append({"probe_id": p["probe_id"], "condition": p["condition"], "query_step": p["query_step"],
                           "target": p["target"], "prediction": score.prediction, "absolute_error": score.absolute_error,
                           "success": score.true_success, "parse_error": score.parse_error,
                           "changed_examples": p["changed_examples"]})
        stats = {}
        for condition in CONDITIONS:
            group = [s for s in scores if s["condition"] == condition]
            errors = [float(s["absolute_error"]) for s in group if s["absolute_error"] is not None]
            stats[condition] = {"responses": len(group), "valid": len(errors), "successes": sum(s["success"] for s in group),
                                "mae": statistics.mean(errors) if errors else None}
        complete = len({r["probe_id"] for r in responses}) == 9
        comparable = complete and valid == 9
        clean_delta = stats["no_memory"]["mae"] - stats["clean"]["mae"] if comparable else None
        corrupt_delta = stats["corrupted"]["mae"] - stats["clean"]["mae"] if comparable else None
        floor_ceiling = complete and (all(s["successes"] == 0 for s in stats.values()) or all(s["successes"] == 3 for s in stats.values()))
        # Overall provider total includes prompt + thinking + visible output.
        # 16k permits the bounded 8k generation plus the small frozen prompts.
        usage_ok = bool(responses) and all(r["response"]["total_tokens"] is not None and r["response"]["total_tokens"] <= plan["gates"]["maximum_total_tokens_per_response"]
                                         and r["response"]["latency_ms"] <= plan["gates"]["maximum_success_latency_ms"]
                                         and "MAX_TOKENS" not in (r["response"]["finish_reason"] or "") for r in responses)
        parse_rate = valid / len(responses) if responses else None
        gates = {"complete": complete, "parse": parse_rate is not None and parse_rate >= .95,
                 "clean_signal": clean_delta is not None and clean_delta >= .25,
                 "corruption_effect": corrupt_delta is not None and abs(corrupt_delta) >= .25,
                 "not_floor_or_ceiling": complete and not floor_ceiling, "manageable_usage_latency": usage_ok,
                 "no_operational_stop": model not in {s["model"] for s in stops}}
        fields = ("input_tokens", "output_tokens", "thinking_tokens", "total_tokens")
        tokens = {f: {"known_sum": sum(r["response"][f] for r in responses if r["response"][f] is not None),
                      "unknown_attempts": sum(r["response"] is None or r["response"][f] is None for r in attempts)} for f in fields}
        results[model] = {"passed": all(gates.values()), "gates": gates, "requests": len(attempts),
                          "valid_numeric_rate": parse_rate, "conditions": stats, "clean_mae_improvement": clean_delta,
                          "corrupted_minus_clean_mae": corrupt_delta, "token_usage": tokens, "scores": scores,
                          "median_latency_ms": statistics.median(r["response"]["latency_ms"] for r in responses) if responses else None}
    passing = [m for m in MODELS if results[m]["passed"]]
    selected = min(passing, key=lambda m: (results[m]["conditions"]["clean"]["mae"], MODELS.index(m))) if passing else None
    return {"decision": "proceed_to_pilot" if selected else "stop_live_experiments", "selected_model": selected,
            "candidates": results, "normal_requests": 18, "actual_attempts": len(records), "stops": list(stops),
            "interpretation": "Three paired development queries per model; engineering feasibility and development selection only, no significance or superiority claim."}


def write_recovery_report(root, session):
    stops = [dict(r) for r in session.db.execute("SELECT model,reason FROM recovery_stops WHERE identity=?", (session.identity,))]
    records = session.records()
    result = analyze_recovery(session.plan, records, stops)
    result.update({"protocol_sha256": sha(session.plan), "mock": session.provider.is_mock,
                   "budget": asdict(session.ledger.summary()), "attempts": records,
                   "original_results_preserved": all(file_hash(root/p) == h for p,h in session.plan["original_sha256"].items())})
    reports = root / "reports"
    reports.mkdir(exist_ok=True)
    (reports / "phase4_recovery.json").write_text(json.dumps(result, indent=2)+"\n")
    lines = ["# Phase 4 recovery comparison", "", f"Decision: **{result['decision']}**. Selected model: `{result['selected_model']}`.",
             f"Original result files preserved: {result['original_results_preserved']}. Shared ledger: {result['budget']}.", "",
             "The user authorized this separate amendment after the original failure. Task dimension, six demonstrations, tolerance 1, and scoring thresholds are unchanged. The first three queries of development-001 are shared across candidates; corrupted contexts contain 1, 2, and 2 damaged examples. No evaluation stream is opened.",
             "Gemini 3.5 Flash-Lite uses medium thinking; Gemma 4 31B uses high/enabled thinking. Temperature 0, 8,192 generation tokens including thinking, 60-second timeout. Both use the same prompts. No additional access or repair calls; one shared transport-failure retry allowance.", "",
             "| Model | Condition | Successes / 3 | MAE |", "|---|---|---:|---:|"]
    for model, candidate in result["candidates"].items():
        for condition, stats in candidate["conditions"].items():
            lines.append(f"| {model} | {condition} | {stats['successes']} | {stats['mae']} |")
        lines += ["", f"`{model}` gates: `{candidate['gates']}`. Valid numeric rate: {candidate['valid_numeric_rate']}. Median latency: {candidate['median_latency_ms']} ms.",
                  f"Clean MAE improvement: {candidate['clean_mae_improvement']}; corrupted-minus-clean MAE: {candidate['corrupted_minus_clean_mae']}.",
                  "Token accounting (missing counters remain unknown):", "", "```json", json.dumps(candidate["token_usage"], indent=2), "```", ""]
    lines += [result["interpretation"], "", "The original failed feasibility report remains authoritative for the initial settings; this report describes a separate recovery. A passing candidate permits the development pilot only. Neither candidate passing closes Phase 4 unsuccessfully and blocks pilot requests.", "",
              "Rebuild from saved data without reading the key: `.venv/bin/python scripts/recover_phase4.py --report-only`."]
    (reports / "phase4_recovery.md").write_text("\n".join(lines)+"\n")
    return result
