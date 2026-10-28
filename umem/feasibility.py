"""Capped development-only access probes, separate from policy experiments.

Unknown account quotas stay unknown. Local controls here are conservative
ceilings, not claims about the project's actual entitlements.
"""
from dataclasses import asdict, dataclass, replace
from decimal import Decimal
import hashlib
import json
from pathlib import Path
import statistics
import time

from .benchmark import Family
from .budget import AttemptStatus, ErrorCategory, LedgerError, utc_now
from .config import DecodingConfig, Stage, canonical_json, load_config
from .contracts import MemoryBank, Selection
from .evaluation_contracts import QueryTruth
from .evaluator import evaluate_response, parse_prediction
from .prompts import render_prompt
from .provider import InferenceRequest, ProviderFailure
from .retrieval import nearest_selection
from .runtime import Quotas
from .storage import RunStore, writer_lock
from .stream_io import load_evaluator_bundle

VERSION = "feasibility-v1"
# Free text inference documented at the official pricing URL on 2026-10-28.
# Ordered before access probes; no search across models for favorable accuracy.
CANDIDATES = ("gemini-3.5-flash-lite", "gemini-3.1-flash-lite", "gemini-2.5-flash-lite")
CONDITIONS = ("no_memory", "clean", "corrupted")
PRICING_URL = "https://ai.google.dev/gemini-api/docs/pricing"
LIMITS_URL = "https://ai.google.dev/gemini-api/docs/rate-limits"
LOCAL_LIMITS = Quotas(None, None, 1, 20000, 40, False, "unverified")


def digest(value):
    return hashlib.sha256(canonical_json(value).encode()).hexdigest()


@dataclass(frozen=True)
class Probe:
    label: str
    prompt: str
    target: float
    condition: str
    query_step: int | None = None
    selected_ids: tuple[str, ...] = ()
    changed_examples: int = 0


def design(root: Path):
    """First six sealed development queries, fixed before viewing responses."""
    config = load_config(root / "configs/phase0.json")
    bundle = load_evaluator_bundle(root, Family.DEVELOPMENT, 0)
    stream, truth = bundle.public, bundle.evaluator
    clean_outputs = {m.memory_id: m.true_output for m in truth.memories}
    clean = MemoryBank(tuple(replace(m, stored_output=clean_outputs[m.memory_id]) for m in stream.bank.entries))
    basics = [Probe("access", "Return exactly the number 7. No explanation or formatting.", 7., "basic"),
              Probe("numeric-negative", "Compute -2.5 * 4. Return exactly one number, no explanation or formatting.", -10., "basic"),
              Probe("numeric-decimal", "Compute 1.25 + 2.5. Return exactly one number, no explanation or formatting.", 3.75, "basic")]
    comparisons = []
    for index, query in enumerate(stream.queries[:6]):
        selection = nearest_selection(query, stream.bank, stream.retrieval_count)
        # Rotate condition order deterministically to reduce time/order confounding.
        for condition in CONDITIONS[index % 3:] + CONDITIONS[:index % 3]:
            bank = clean if condition == "clean" else stream.bank
            chosen = Selection(()) if condition == "no_memory" else selection
            prompt = render_prompt(query, bank, chosen, input_decimals=stream.input_decimals,
                                   retrieval_count=stream.retrieval_count, allow_no_memory=True)
            changed = sum(clean_outputs[m.memory_id] != m.stored_output for m in stream.bank.entries
                          if m.memory_id in {s.memory_id for s in chosen.entries})
            comparisons.append(Probe(f"query-{index}-{condition}", prompt.text, truth.queries[index].target,
                                     condition, query.step_id, tuple(s.memory_id for s in prompt.selection.entries), changed))
    plan = {"version": VERSION, "candidates": CANDIDATES, "local_controls": asdict(LOCAL_LIMITS),
            "actual_project_quotas": {"rpm": None, "input_tpm": None, "rpd": None},
            "quota_source": "unknown; account-specific AI Studio limits not available",
            "free_tier_evidence": {"source": PRICING_URL, "checked_date": "2026-10-28",
                                   "account_tier": "user-provided free-tier key; billing not changed"},
            "stream": stream.stream_id, "recipe_sha256": hashlib.sha256(bundle.recipe_json.encode()).hexdigest(),
            "baseline_tolerance": config.benchmark.success_tolerance,
            "decoding": {"temperature": 0., "max_output_tokens": 1024, "thinking_budget": None},
            "memory_effect_rule": "paired mean absolute-error difference >= 0.25 * baseline tolerance for both no_memory vs clean and corrupted vs clean",
            "parse_gate": .95, "interface_repair": "none; stop and document invalid numeric outputs",
            "adjustment_rule": "If all three conditions have zero successes, rescore once at tolerance 2; if all have six successes, rescore once at tolerance 0.1. No extra calls. Otherwise no adjustment.",
            "basics": [asdict(p) for p in basics], "comparisons": [asdict(p) for p in comparisons]}
    return plan


def probes(plan, section):
    return [Probe(**{**p, "selected_ids": tuple(p["selected_ids"])}) for p in plan[section]]


class ProbeSession:
    """One persisted call per probe identity; failures never silently retry.

    A response saved before a crash is reused. A dispatched call with no saved
    response is charged and marked ambiguous; resuming stops at that probe.
    The enclosing orchestration must stop on quota/permission/network failures.
    """
    def __init__(self, ledger, provider, plan, *, now=time.time, verified_quotas=None):
        self.ledger, self.provider, self.plan, self.now = ledger, provider, plan, now
        self.store = RunStore(ledger)
        self.identity = digest({"plan": plan, "namespace": provider.namespace, "mock": provider.is_mock})
        self.verified_quotas = verified_quotas
        self.controls = LOCAL_LIMITS
        if verified_quotas is not None:
            verified_quotas.require_live(plan["candidates"][0])
            self.controls = replace(verified_quotas, requests_per_minute=min(5, verified_quotas.requests_per_minute),
                                    input_tokens_per_minute=min(50000, verified_quotas.input_tokens_per_minute),
                                    requests_per_day=min(40, verified_quotas.requests_per_day))
        self.ledger.db.executescript("""
          CREATE TABLE IF NOT EXISTS feasibility_plans (
            identity TEXT PRIMARY KEY, plan_json TEXT NOT NULL);
          CREATE TABLE IF NOT EXISTS feasibility_probes (
            identity TEXT NOT NULL REFERENCES feasibility_plans(identity), model TEXT NOT NULL,
            label TEXT NOT NULL, request_key TEXT NOT NULL,
            attempt_id TEXT NOT NULL REFERENCES attempts(attempt_id), failure_json TEXT,
            PRIMARY KEY(identity,model,label));
          CREATE TABLE IF NOT EXISTS feasibility_controls (
            identity TEXT NOT NULL REFERENCES feasibility_plans(identity), recorded_at TEXT NOT NULL,
            after_reserved_units INTEGER NOT NULL, record_json TEXT NOT NULL);
        """)
        with ledger.transaction():
            ledger.db.execute("INSERT OR IGNORE INTO feasibility_plans VALUES(?,?)", (self.identity, canonical_json(plan)))
            # Scheduling metadata may improve as account evidence arrives; the
            # scientific plan/request identities remain immutable. Every change
            # is appended with its effective request count.
            record = canonical_json({"local_controls": asdict(self.controls),
                                     "verified_project_quotas": asdict(verified_quotas) if verified_quotas else None})
            latest = ledger.db.execute("SELECT record_json FROM feasibility_controls WHERE identity=? ORDER BY rowid DESC LIMIT 1", (self.identity,)).fetchone()
            if latest is None and verified_quotas is not None and ledger.db.execute(
                    "SELECT COUNT(*) FROM feasibility_probes WHERE identity=?", (self.identity,)).fetchone()[0]:
                initial = canonical_json({"local_controls": plan["local_controls"], "verified_project_quotas": None,
                                          "note": "Initial controls reconstructed from immutable plan; recorded when verified quota evidence became available."})
                ledger.db.execute("INSERT INTO feasibility_controls VALUES(?,?,?,?)", (self.identity, utc_now(), 0, initial))
            if latest is None or latest[0] != record:
                ledger.db.execute("INSERT INTO feasibility_controls VALUES(?,?,?,?)",
                                  (self.identity, utc_now(), ledger.summary().reserved_units, record))

    def call(self, model, probe):
        if model not in self.plan["candidates"]:
            raise ValueError("Model is outside the prespecified free-tier candidate list")
        if self.verified_quotas is not None and model != self.verified_quotas.verified_model_id:
            raise ValueError("Verified pacing controls apply only to their model")
        expected = {p.label: p for section in ("basics", "comparisons") for p in probes(self.plan, section)}
        if expected.get(probe.label) != probe:
            raise ValueError("Probe differs from frozen development design")
        request = InferenceRequest(probe.prompt, DecodingConfig(model, self.plan["decoding"]["temperature"], self.plan["decoding"]["max_output_tokens"]),
                                   self.plan["decoding"]["thinking_budget"])
        if len(probe.prompt.encode()) > 16000:
            raise ValueError("Probe exceeds input bound")
        key = request.fingerprint(self.provider.namespace)
        db = self.ledger.db
        row = db.execute("SELECT * FROM feasibility_probes WHERE identity=? AND model=? AND label=?",
                         (self.identity, model, probe.label)).fetchone()
        if row:
            if row["request_key"] != key:
                raise LedgerError("Frozen probe request changed")
            attempt = self.ledger.get_attempt(row["attempt_id"])
            response = self.store.response(attempt.attempt_id)
            if response is not None:
                return {"status": "succeeded", "attempt_id": attempt.attempt_id, "response": asdict(response), "reused": True}
            if attempt.status is AttemptStatus.DISPATCHED:
                self.ledger.transition(attempt.attempt_id, AttemptStatus.AMBIGUOUS, error=ErrorCategory.INTERRUPTED)
                attempt = self.ledger.get_attempt(attempt.attempt_id)
            if attempt.status is not AttemptStatus.RESERVED:
                return {"status": attempt.status.value, "attempt_id": attempt.attempt_id,
                        "failure": json.loads(row["failure_json"]) if row["failure_json"] else {"category": "interrupted"}}
        # Global conservative pacing applies across candidate models as well.
        latest = db.execute("SELECT MAX(dispatched_unix) FROM request_dispatches").fetchone()[0]
        interval = 60 / self.controls.requests_per_minute
        if latest is not None and self.now() < latest + interval:
            return {"status": "paused", "wake_at": latest + interval, "reason": "local_request_pacing"}
        reason, wake = self.store.rate_gate(model, self.controls, self.now(), len(probe.prompt.encode()) + 128)
        if reason:
            return {"status": "paused", "reason": reason, "wake_at": wake}
        if not row:
            run_id = "phase4-" + self.identity[:16] + "-" + model
            with self.ledger.transaction():
                self.ledger.register_run(run_id, Stage.FEASIBILITY, self.identity, model)
                attempt = self.ledger.reserve(run_id, key)
                db.execute("INSERT INTO feasibility_probes VALUES(?,?,?,?,?,NULL)",
                           (self.identity, model, probe.label, key, attempt.attempt_id))
        ticket = self.store.dispatch(attempt, self.provider.namespace, key, self.now(), len(probe.prompt.encode()) + 128)
        try:
            response = self.provider.generate(request, ticket)
        except ProviderFailure as exc:
            failure = {"category": exc.category.value, "status_code": exc.status_code,
                       "retry_after_seconds": exc.retry_after, "quota_evidence": exc.quota_evidence}
            with self.ledger.transaction():
                self.ledger.transition(attempt.attempt_id, AttemptStatus.FAILED, error=exc.category)
                db.execute("UPDATE feasibility_probes SET failure_json=? WHERE identity=? AND model=? AND label=?",
                           (canonical_json(failure), self.identity, model, probe.label))
            return {"status": "failed", "attempt_id": attempt.attempt_id, "failure": failure}
        self.store.save_response(attempt.attempt_id, key, response)
        return {"status": "succeeded", "attempt_id": attempt.attempt_id, "response": asdict(response), "reused": False}

    def records(self):
        result = []
        for row in self.ledger.db.execute("SELECT * FROM feasibility_probes WHERE identity=? ORDER BY rowid", (self.identity,)):
            attempt = self.ledger.get_attempt(row["attempt_id"])
            response = self.store.response(attempt.attempt_id)
            result.append({"model": row["model"], "label": row["label"], "attempt_id": attempt.attempt_id,
                           "status": attempt.status.value, "reserved_at": attempt.reserved_at,
                           "response": asdict(response) if response else None,
                           "failure": json.loads(row["failure_json"]) if row["failure_json"] else None})
        return result


def analyze(plan, records):
    """Transport failures have no prediction or task score; never coerce to zero."""
    success = [r for r in records if r["response"] is not None]
    by_label = {p["label"]: p for section in ("basics", "comparisons") for p in plan[section]}
    valid = sum(parse_prediction(r["response"]["text"]).error is None for r in success)
    model = next((r["model"] for r in success if r["label"] == "access"), None)
    rows = []
    for r in success:
        p = by_label[r["label"]]
        truth = QueryTruth(plan["stream"], p["query_step"] or 0, p["target"], False)
        score = evaluate_response(r["response"]["text"], truth, plan["baseline_tolerance"])
        rows.append({"model": r["model"], "label": p["label"], "condition": p["condition"],
                     "query_step": p["query_step"], "target": p["target"],
                     "prediction": score.prediction, "absolute_error": score.absolute_error,
                     "success": score.true_success, "parse_error": score.parse_error,
                     "changed_examples": p["changed_examples"]})
    paired = {c: [r for r in rows if r["condition"] == c and r["model"] == model] for c in CONDITIONS}
    complete = all(len(group) == 6 for group in paired.values())
    effective_tolerance, adjustment = plan["baseline_tolerance"], None
    if complete and all(not r["success"] for group in paired.values() for r in group):
        effective_tolerance, adjustment = 2., "all conditions at floor: one development-only tolerance adjustment to 2"
    elif complete and all(r["success"] for group in paired.values() for r in group):
        effective_tolerance, adjustment = .1, "all conditions at ceiling: one development-only tolerance adjustment to 0.1"
    stats = {}
    for condition, group in paired.items():
        errors = [float(r["absolute_error"]) for r in group if r["absolute_error"] is not None]
        stats[condition] = {"responses": len(group), "valid": len(errors),
                            "successes_at_baseline": sum(r["success"] for r in group),
                            "successes_at_effective_tolerance": sum(Decimal(r["absolute_error"]) <= Decimal(str(effective_tolerance))
                                for r in group if r["absolute_error"] is not None),
                            "mean_absolute_error": statistics.mean(errors) if errors else None}
    effect, clean_signal, corruption_effect, deltas = False, False, False, {}
    if complete and all(stats[c]["valid"] == 6 for c in CONDITIONS):
        clean = stats["clean"]["mean_absolute_error"]
        deltas = {c: stats[c]["mean_absolute_error"] - clean for c in ("no_memory", "corrupted")}
        # Useful clean signal and sensitivity to damaged demonstrations, both required.
        clean_signal = deltas["no_memory"] >= .25 * plan["baseline_tolerance"]
        corruption_effect = abs(deltas["corrupted"]) >= .25 * plan["baseline_tolerance"]
        effect = clean_signal and corruption_effect
    basic = [r for r in rows if r["condition"] == "basic" and r["model"] == model]
    basic_ok = len(basic) == 3 and all(r["absolute_error"] is not None and float(r["absolute_error"]) < 1e-6 for r in basic)
    parse_rate = valid/len(success) if success else None
    at_boundary = complete and (all(stats[c]["successes_at_effective_tolerance"] == 0 for c in CONDITIONS)
                               or all(stats[c]["successes_at_effective_tolerance"] == 6 for c in CONDITIONS))
    passed = complete and basic_ok and parse_rate >= .95 and effect and not at_boundary
    failures = []
    if model is None:
        failures.append("No successful model access check")
    if not basic_ok:
        failures.append("Three basic numeric checks have not all passed")
    if not complete:
        failures.append("The prespecified paired comparison is incomplete")
    if parse_rate is None or parse_rate < .95:
        failures.append("Fewer than 95% of successful inference responses have valid numeric outputs")
    if not clean_signal:
        failures.append("Clean examples have not improved MAE over no memory by the required amount")
    if not corruption_effect:
        failures.append("Corrupted versus clean MAE has not changed by the required amount")
    if at_boundary:
        failures.append("All conditions remain at floor or ceiling after the allowed development adjustment")
    token_fields = ("input_tokens", "output_tokens", "thinking_tokens", "total_tokens")
    tokens = {name: {"known_sum": sum(r["response"][name] for r in success if r["response"][name] is not None),
                     "unknown_attempts": sum(r["response"] is None or r["response"][name] is None for r in records)} for name in token_fields}
    return {"decision": "proceed_to_pilot" if passed else "stop_live_experiments", "gate_failures": failures,
            "model_id": model, "comparison_complete": complete, "numeric_basics_pass": basic_ok,
            "successful_inferences": len(success), "valid_numeric_outputs": valid, "valid_output_rate": parse_rate,
            "conditions": stats, "paired_mean_error_delta_vs_clean": deltas, "memory_effect_pass": effect,
            "clean_signal_pass": clean_signal, "corruption_effect_pass": corruption_effect,
            "baseline_tolerance": plan["baseline_tolerance"], "effective_tolerance": effective_tolerance,
            "development_adjustment": adjustment, "still_at_floor_or_ceiling": at_boundary,
            "token_usage": tokens, "scores": rows,
            "latency_ms_median": statistics.median(r["response"]["latency_ms"] for r in success) if success else None}


def write_report(root, session):
    records = session.records()
    result = analyze(session.plan, records)
    dispatches = session.ledger.db.execute("""SELECT d.dispatched_unix FROM request_dispatches d
        JOIN feasibility_probes p USING(attempt_id) WHERE p.identity=? ORDER BY d.dispatched_unix""", (session.identity,)).fetchall()
    elapsed = dispatches[-1][0] - dispatches[0][0] if len(dispatches) > 1 else None
    source_files = sorted((root / "umem").rglob("*.py")) + [root / "scripts/check_feasibility.py", root / "requirements.lock.txt"]
    source_hashes = {p.relative_to(root).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest() for p in source_files if p.is_file()}
    result.update({"version": VERSION, "mock": session.provider.is_mock, "plan_sha256": digest(session.plan),
                   "source_sha256_at_report_generation": source_hashes,
                   "verified_project_quotas": asdict(session.verified_quotas) if session.verified_quotas else None,
                   "operational_control_history": [{"recorded_at": r["recorded_at"], "after_reserved_units": r["after_reserved_units"], **json.loads(r["record_json"])}
                       for r in session.ledger.db.execute("SELECT * FROM feasibility_controls WHERE identity=? ORDER BY rowid", (session.identity,))],
                   "budget": asdict(session.ledger.summary()), "attempts": records,
                   "dispatch_span_seconds": elapsed,
                   "observed_dispatches_per_minute": (len(dispatches)-1)*60/elapsed if elapsed else None,
                   "throughput_interpretation": "Observed with local pacing, including any logged scheduling changes. This measures this check's throughput, not sustained maximum capacity or a promised study duration."})
    reports = root / "reports"
    reports.mkdir(exist_ok=True)
    (reports / "phase4_verification.json").write_text(json.dumps(result, indent=2) + "\n")
    lines = ["# Phase 4 feasibility", "", f"Decision: **{result['decision']}**.",
             f"Gate failures: {'; '.join(result['gate_failures']) or 'none'}.", "",
             f"Model used successfully: `{result['model_id']}`. Mock execution: {result['mock']}.",
             (f"Verified project RPM/input TPM/RPD: **{session.verified_quotas.requests_per_minute} / {session.verified_quotas.input_tokens_per_minute} / {session.verified_quotas.requests_per_day}**, free tier, source AI Studio at {session.verified_quotas.verified_at_utc}." if session.verified_quotas else "Actual project RPM/input TPM/RPD: **unknown**."),
             f"Current local ceilings: {session.controls.requests_per_minute} requests/minute, {session.controls.input_tokens_per_minute} bounded input tokens/minute, {session.controls.requests_per_day}/day. Initial unknown-quota pacing was 1/minute; scheduling changes are recorded separately from the frozen scientific design.",
             f"Free-tier model evidence: [Google pricing]({PRICING_URL}) checked 2026-10-28. Account billing configuration was not changed.",
             f"Account evidence: `reports/phase4_quota_evidence.json` when available; [quota documentation]({LIMITS_URL}). Other software can consume shared project quota.", "",
             f"Shared ledger: {result['budget']['reserved_units']} reserved, {result['budget']['dispatched_attempts']} dispatched; {result['budget']['remaining_units']} of 3,000 remain. Phase 4 ceiling: 40, cumulative inside pilot 500.",
             f"Successful inference responses: {result['successful_inferences']}; valid numeric: {result['valid_numeric_outputs']}; rate: {result['valid_output_rate']} (gate ≥0.95).",
             f"Basic arithmetic gate: {result['numeric_basics_pass']}. Paired comparison complete: {result['comparison_complete']}. Memory effect gate: {result['memory_effect_pass']}.", "",
             "Prespecified: first six queries of sealed development-000; identical queries and nearest-six IDs in clean/corrupted conditions; condition order rotates. Clean outputs replace stored outputs using evaluator truth only. No evaluation streams are opened.",
             "Memory effect requires clean MAE to improve on no memory by ≥0.25×baseline tolerance and an absolute corrupted-versus-clean MAE difference of the same size. Six pairs support feasibility only.", "",
             "Two pairs contain zero corrupted retrieved examples and therefore have identical clean/corrupted prompt bytes. Their separate responses also expose generation variability, which can remain at temperature zero. Per-query corruption counts and prediction errors are retained in the JSON report; this check does not isolate a causal corruption effect or test significance.", "",
             "| Condition | Responses | Valid | Successes (original/effective tolerance) | MAE |",
             "|---|---:|---:|---:|---:|"]
    for condition, stats in result["conditions"].items():
        lines.append(f"| {condition} | {stats['responses']} | {stats['valid']} | {stats['successes_at_baseline']}/{stats['successes_at_effective_tolerance']} | {stats['mean_absolute_error']} |")
    lines += ["", f"Development adjustment: {result['development_adjustment'] or 'none'}. Effective tolerance: {result['effective_tolerance']}. Still at floor/ceiling: {result['still_at_floor_or_ceiling']}.",
              f"Paired mean-error deltas versus clean: `{result['paired_mean_error_delta_vs_clean']}`.", "",
              f"Observed dispatch span: {elapsed} seconds; rate: {result['observed_dispatches_per_minute']} requests/minute. {result['throughput_interpretation']}",
              f"Median successful-response latency: {result['latency_ms_median']} ms.", "", "Token totals (unknown usage stays unknown):", "", "```json", json.dumps(result["token_usage"], indent=2), "```", "", "Access attempts and sanitized errors:", ""]
    for record in records:
        response = record["response"]
        lines.append(f"- `{record['model']}` / `{record['label']}`: {record['status']}; " +
                     (f"text={response['text']!r}, finish={response['finish_reason']}, latency={response['latency_ms']:.1f} ms" if response else f"{record['failure']}"))
    if not records:
        lines.append("No live attempts yet.")
    lines += ["", "If stopped: do not start Phase 5. Resolve the recorded access/interface/task gate first, within the remaining shared allowance. No paid fallback, new key/project, or evaluation-seed search is authorized by this report.", "",
              "Reproduce offline analysis with `python scripts/check_feasibility.py --report-only --live`. Full records: `reports/phase4_verification.json`; frozen design: `runs/feasibility-plan.json`; request ledger: `runs/experiment-ledger.sqlite3`."]
    (reports / "feasibility.md").write_text("\n".join(lines) + "\n")
    return result
