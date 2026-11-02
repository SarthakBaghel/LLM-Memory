"""Offline Phase 7 replay and prespecified descriptive analysis. No provider calls."""
from collections import Counter
from dataclasses import asdict, replace
from datetime import datetime
import hashlib
import json
import math
import statistics

import numpy as np

from .benchmark import Family, GeneratorConfig, content_sha256, generate_stream
from .config import canonical_json, from_dict
from .contracts import Eligibility, Role
from .evaluator import ParseError, evaluate_response
from .policies import make_policy
from .policies.core import state_sha256
from .policies.state_io import selection_to_json, state_to_json
from .prompts import render_prompt
from .provider import InferenceRequest
from .retrieval import ranked_candidates
from .stream_io import public_payload, evaluator_payload

POLICIES = ("similarity", "history_delete", "utility_ucb", "reversible")
FEEDBACK = ("exact", "noisy")
LABELS = ("Similarity", "History deletion", "Utility-UCB", "Reversible")


def digest(value):
    return hashlib.sha256(canonical_json(value).encode()).hexdigest()


def require(condition, message):
    if not condition:
        raise ValueError(message)


def ratio(numerator, denominator):
    return numerator / denominator if denominator else None


def mean(values):
    return statistics.mean(values) if values else None


def response_for(record):
    """Preserve Decimal precision; replace invalid free text by its error class."""
    error = record["parse_error"]
    if error is None:
        require(type(record["prediction"]) is str, "Missing parsed decimal prediction")
        return record["prediction"]
    require(record["prediction"] is None, "Invalid output cannot have a prediction")
    return {ParseError.MISSING: None, ParseError.TOO_LONG: "X" * 257,
            ParseError.FORMAT: "INVALID", ParseError.NONFINITE: "NaN",
            ParseError.RANGE: "1e9999"}[ParseError(error)]


def paired_bootstrap(effects):
    require(len(effects) == 3 and all(math.isfinite(x) for x in effects), "Exactly three paired stream effects required")
    values = np.asarray(effects, dtype=float)
    draws = np.random.default_rng(777).integers(0, 3, size=(10000, 3))
    low, high = np.quantile(values[draws].mean(axis=1), [.025, .975], method="linear")
    return {"stream_effects": list(effects), "mean": float(values.mean()),
            "exploratory_95_percentile_interval": [float(low), float(high)],
            "n_streams": 3, "resamples": 10000, "seed": 777,
            "warning": "Exploratory n=3 paired-stream bootstrap; weak coverage, no significance or power claim."}


class MemoryAccounting:
    """Pre-query original-bank opportunities and right-censored epoch episodes."""
    def __init__(self, correct_ids):
        self.correct = set(correct_ids)
        self.active = {}
        self.intervals = []
        self.events = []
        self.correct_suppressed = set()
        self.correct_deleted = set()
        self.suppression_counts = Counter()
        self.correct_opportunities = self.correct_suppressed_opportunities = 0
        self.relevant_suppressed_opportunities = self.probation_eligible_tasks = 0

    def before(self, state, relevant, due):
        evidence = {e.memory_id: e for e in state.evidence}
        suppressed = {mid for mid in relevant if evidence[mid].eligibility is Eligibility.SUPPRESSED}
        self.correct_opportunities += len(set(relevant) & self.correct)
        self.correct_suppressed_opportunities += len(suppressed & self.correct)
        self.relevant_suppressed_opportunities += len(suppressed)
        self.probation_eligible_tasks += int(due and bool(suppressed))
        for mid in suppressed:
            key = (mid, evidence[mid].epoch)
            require(key in self.active, "Suppression episode missing before opportunity")
            self.active[key]["relevant_opportunities"] += 1

    def after(self, events, step):
        for event in events:
            mid = event.memory_id
            kind = event.kind.value
            self.events.append({"step": step + 1, "memory_id": mid, "kind": kind,
                                "corrupted": mid not in self.correct if mid else None})
            if kind == "suppressed":
                key = (mid, event.after.epoch)
                require(key not in self.active, "Duplicate suppression episode")
                self.suppression_counts[mid] += 1
                self.active[key] = {"memory_id": mid, "epoch": event.after.epoch,
                    "corrupted": mid not in self.correct, "start_query": step + 1,
                    "relevant_opportunities": 0}
                if mid in self.correct:
                    self.correct_suppressed.add(mid)
            elif kind == "deleted" and mid in self.correct:
                self.correct_deleted.add(mid)
            elif kind == "restored":
                key = (mid, event.before.epoch)
                require(key in self.active, "Restoration without suppression")
                item = self.active.pop(key)
                require(item["relevant_opportunities"] == event.before.relevant_opportunities,
                        "Restoration opportunity tally differs from frozen state")
                self.intervals.append({**item, "end_query": step + 1,
                    "task_delay": step + 1 - item["start_query"], "censored": False})

    def finish(self, queries):
        intervals = self.intervals + [{**item, "end_query": None, "task_delay": None,
                                     "censor_query": queries, "censored": True}
                                    for item in self.active.values()]
        return sorted(intervals, key=lambda x: (x["start_query"], x["memory_id"], x["epoch"]))


def replay_run(record, stream, config, runtime):
    kind, feedback = record["policy"], record["feedback"]
    policy = make_policy(kind, config.policy, config.benchmark.retrieval_count, config.seeds.policy)
    state = policy.initialize(stream.public.bank, stream.public.stream_id)
    require(len(record["episodes"]) == 100, "Incomplete run cannot be analyzed")
    correct = {m.memory_id for m in stream.evaluator.memories if not m.corrupted}
    memory = MemoryAccounting(correct)
    scores, trajectory = [], []
    exposure = Counter()
    for step, episode in enumerate(record["episodes"]):
        require(episode["step"] == step, "Episode order differs from frozen stream")
        query = stream.public.queries[step]
        selected = policy.select(query, stream.public.bank, state)
        rendered = render_prompt(query, stream.public.bank, selected,
            input_decimals=config.benchmark.input_decimals, retrieval_count=config.benchmark.retrieval_count)
        require(digest(selection_to_json(rendered.selection)) == episode["selection_sha256"], "Selection replay mismatch")
        require(state_sha256(state) == episode["prior_state_sha256"], "Prior-state replay mismatch")
        request = InferenceRequest(rendered.text, config.decoding, runtime["thinking_budget"], runtime["thinking_level"])
        require(request.fingerprint(record["provider_namespace"]) == episode["request_key"], "Prompt/request replay mismatch")
        truth = stream.evaluator.queries[step]
        if feedback == "exact":
            truth = replace(truth, flip_feedback=False)
        score = evaluate_response(response_for(episode), truth, config.benchmark.success_tolerance)
        require(score.prediction == episode["prediction"] and score.parse_error == episode["parse_error"], "Normalized response changed parsing")
        require(digest(asdict(score)) == episode["score_sha256"], "Score/feedback replay mismatch")
        update = policy.observe(rendered.selection, score.observed_feedback, state)
        require(digest([asdict(e) for e in update.events]) == episode["events_sha256"], "Policy-event replay mismatch")
        relevant = [e.memory_id for e in ranked_candidates(query, stream.public.bank)[:config.policy.reconsider_nearest]]
        memory.before(state, relevant, selected.context.probation_due)
        memory.after(update.events, step)
        ids = [e.memory_id for e in rendered.selection.entries]
        exposure.update(ids)
        probation = sum(e.role is Role.PROBATION for e in rendered.selection.entries)
        scores.append({"step": step + 1, "true_success": score.true_success,
            "observed_success": score.observed_feedback.success,
            "absolute_error": float(score.absolute_error) if score.absolute_error is not None else None,
            "parse_error": score.parse_error, "corrupted_selected": sum(mid not in correct for mid in ids),
            "probation_slots": probation, "cache_hit": episode["cache_hit"], "response_alias": episode["response_alias"]})
        state = update.state
        valid = [s["absolute_error"] for s in scores if s["absolute_error"] is not None]
        trajectory.append({"step": step + 1, "cumulative_success": sum(s["true_success"] for s in scores)/(step + 1),
            "cumulative_valid_mae": mean(valid), "valid_outputs": len(valid),
            **{e.value: sum(item.eligibility is e for item in state.evidence) for e in Eligibility}})
    require(digest(state_to_json(state)) == record["final_state_sha256"], "Final-state replay mismatch")
    intervals = memory.finish(100)
    for interval in intervals:
        if interval["censored"]:
            evidence = next(e for e in state.evidence if (e.memory_id, e.epoch) == (interval["memory_id"], interval["epoch"]))
            require(interval["relevant_opportunities"] == evidence.relevant_opportunities,
                    "Censored opportunity tally differs from frozen state")
    valid = [s["absolute_error"] for s in scores if s["absolute_error"] is not None]
    events = Counter(e["kind"] for e in memory.events)
    probation = [s for s in scores if s["probation_slots"]]
    metadata = {k: record[k] for k in ("run_id", "stream_index", "policy", "feedback")}
    summary = {**metadata, "planned": 100, "committed": 100,
        "true_successes": sum(s["true_success"] for s in scores),
        "true_success_rate": sum(s["true_success"] for s in scores)/100,
        "observed_success_rate": sum(s["observed_success"] for s in scores)/100,
        "valid_outputs": len(valid), "invalid_outputs": 100-len(valid),
        "mae": mean(valid), "median_absolute_error": statistics.median(valid) if valid else None,
        "selected_slots": sum(exposure.values()), "corrupted_slots": sum(s["corrupted_selected"] for s in scores),
        "corrupted_exposure_fraction": ratio(sum(s["corrupted_selected"] for s in scores), sum(exposure.values())),
        "correct_bank_entries": len(correct), "correct_entries_ever_suppressed": len(memory.correct_suppressed),
        "correct_suppression_fraction": ratio(len(memory.correct_suppressed), len(correct)),
        "correct_entries_ever_deleted": len(memory.correct_deleted),
        "correct_deletion_fraction": ratio(len(memory.correct_deleted), len(correct)),
        "correct_relevant_opportunities": memory.correct_opportunities,
        "correct_suppressed_opportunities": memory.correct_suppressed_opportunities,
        "correct_suppressed_opportunity_fraction": ratio(memory.correct_suppressed_opportunities, memory.correct_opportunities),
        "suppression_episodes": len(intervals), "restored_episodes": sum(not i["censored"] for i in intervals),
        "censored_episodes": sum(i["censored"] for i in intervals),
        "restoration_fraction": ratio(sum(not i["censored"] for i in intervals), len(intervals)),
        "repeated_suppressions": sum(max(0, n-1) for n in memory.suppression_counts.values()),
        "relevant_suppressed_opportunities": memory.relevant_suppressed_opportunities,
        "probation_eligible_tasks": memory.probation_eligible_tasks, "probation_slots": len(probation),
        "probation_true_successes": sum(s["true_success"] for s in probation),
        "probation_observed_successes": sum(s["observed_success"] for s in probation),
        "recorded_cache_hit_flags": sum(s["cache_hit"] for s in scores),
        **{f"events_{name}": events[name] for name in ("suppressed", "restored", "reconsidered", "deleted", "floor_guard")}}
    return {"summary": summary, "scores": scores, "trajectory": trajectory,
            "events": memory.events, "restoration_intervals": intervals,
            "exposure_counts": dict(sorted(exposure.items()))}


def resource_summary(attempts):
    require(len({a["alias"] for a in attempts}) == len(attempts), "Duplicate physical attempt")
    result = []
    for stage in sorted({a["stage"] for a in attempts}):
        rows = [a for a in attempts if a["stage"] == stage]
        record = {"stage": stage, "physical_attempts": len(rows),
                  **dict(Counter(a["status"] for a in rows))}
        for key in ("input_tokens", "output_tokens", "thinking_tokens", "total_tokens", "latency_ms", "wall_seconds"):
            known = [a[key] for a in rows if a[key] is not None]
            record[key] = {"known_sum": sum(known), "unknown_attempts": len(rows)-len(known),
                           "known_count": len(known), "known_mean": mean(known),
                           "known_median": statistics.median(known) if known else None,
                           "known_p95": float(np.quantile(known, .95)) if known else None}
        result.append(record)
    return result


def summarize_runs(runs):
    table = [r["summary"] for r in runs]
    require(len(table) == 24 and len({r["run_id"] for r in table}) == 24, "Complete unique 24-run grid required")
    by = {(r["stream_index"], r["feedback"], r["policy"]): r for r in table}
    require(set(by) == {(s, f, p) for s in range(3) for f in FEEDBACK for p in POLICIES}, "Run grid differs from protocol")
    noisy = [by[s, "noisy", "reversible"]["true_success_rate"]-by[s, "noisy", "utility_ucb"]["true_success_rate"] for s in range(3)]
    exact = [by[s, "exact", "reversible"]["true_success_rate"]-by[s, "exact", "utility_ucb"]["true_success_rate"] for s in range(3)]
    effects = {"primary_noisy": paired_bootstrap(noisy), "secondary_exact": paired_bootstrap(exact),
               "secondary_noise_interaction": paired_bootstrap([n-e for n, e in zip(noisy, exact)])}
    groups = []
    for feedback in FEEDBACK:
        for policy in POLICIES:
            selected = [r for r in runs if r["summary"]["feedback"] == feedback and r["summary"]["policy"] == policy]
            errors = [s["absolute_error"] for r in selected for s in r["scores"] if s["absolute_error"] is not None]
            group = {"feedback": feedback, "policy": policy, "independent_streams": 3,
                "planned": 300, "true_successes": sum(r["summary"]["true_successes"] for r in selected),
                "true_success_rate": mean([r["summary"]["true_success_rate"] for r in selected]),
                "valid_outputs": len(errors), "invalid_outputs": 300-len(errors),
                "pooled_valid_mae": mean(errors), "pooled_valid_median_error": statistics.median(errors) if errors else None}
            for name in ("corrupted_exposure_fraction", "correct_suppression_fraction", "correct_deletion_fraction", "correct_suppressed_opportunity_fraction"):
                group[name] = mean([r["summary"][name] for r in selected])
            groups.append(group)
    return table, groups, effects


def analyze_public(payload):
    require(payload["version"] == "phase7-public-replay-v1", "Unsupported replay input")
    frozen = payload["protocol"]
    require(frozen["analysis_units"].startswith("Independent streams;") and "10000" in frozen["analysis_units"] and "777" in frozen["analysis_units"], "Frozen analysis specification differs")
    config = from_dict(frozen["config"])
    generator = GeneratorConfig(**{**frozen["task_generator"], "mixture_centers": tuple(frozen["task_generator"]["mixture_centers"])})
    streams = {i: generate_stream(config.benchmark, generator, config.seeds, Family.EVALUATION, i, 100) for i in range(3)}
    for i, seal in enumerate(frozen["evaluation_seals"]):
        require(content_sha256(public_payload(streams[i].public)) == seal["public_sha256"], "Regenerated public stream mismatch")
        require(content_sha256(evaluator_payload(streams[i])) == seal["evaluator_sha256"], "Regenerated evaluator mismatch")
    runs = [replay_run(r, streams[r["stream_index"]], config, frozen["runtime"]) for r in payload["runs"]]
    table, groups, effects = summarize_runs(runs)
    resources = resource_summary(payload["attempts"])
    aliases = {a["alias"]: a for a in payload["attempts"]}
    cache_flags = same_run_replays = other_run_reuses = 0
    for source, run in zip(payload["runs"], runs, strict=True):
        own = [a for a in payload["attempts"] if a["run_id"] == run["summary"]["run_id"]]
        run["summary"]["owned_physical_attempts"] = len(own)
        for episode in source["episodes"]:
            origin = aliases[episode["response_alias"]]
            require(origin["status"] == "succeeded" and origin["model_id"] == config.decoding.model_id
                    and origin["request_sha256"] == episode["request_key"], "Response origin/model/request mismatch")
            require(episode["cache_hit"] or origin["run_id"] == source["run_id"], "Uncached response belongs to another run")
            cache_flags += episode["cache_hit"]
            same_run_replays += bool(episode["cache_hit"] and origin["run_id"] == source["run_id"])
            other_run_reuses += bool(episode["cache_hit"] and origin["run_id"] != source["run_id"])
    main = [a for a in payload["attempts"] if a["stage"] == "main"]
    return {"version": "phase7-analysis-v1", "input_sha256": digest(payload),
            "protocol_sha256": payload["provenance"]["protocol_file_sha256"],
            "completed_runs": 24, "committed_predictions": 2400, "runs": runs,
            "run_table": table, "groups": groups, "contrasts": effects, "resources": resources,
            "resource_overview": {"all_stage_physical_attempts":len(payload["attempts"]),
                "main_physical_attempts":len(main),"main_saved_responses":sum(a['status']=='succeeded' for a in main),
                "recorded_cache_hit_flags":cache_flags,"same_run_response_replay_flags":same_run_replays,
                "other_run_response_reuse_flags":other_run_reuses},
            "recovery_amendments": payload["provenance"]["recovery_amendments"],
            "model_requests_added": 0, "limitations": ["Only three independent streams; exploratory intervals have weak coverage.",
                "Adaptive tasks and reused responses are not independent replications.",
                "Stored correctness and co-retrieval outcomes do not establish individual causal memory harm.",
                "Main experiment has fixed corrupted memory banks; no full crossed memory-quality study or new ablation.",
                "Public replay normalizes numeric outputs/error classes, not raw HTTP records; original ledger remains private.",
                "Four separately authorized fourth attempts followed charged timeouts; all deviations remain recorded."]}
