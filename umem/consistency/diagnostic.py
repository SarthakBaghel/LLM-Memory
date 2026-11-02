"""Evaluator-side CPU diagnostic on development 100–119, already seen data.

Numerical solver results are reported only as aggregate diagnostics. They never
enter the selector or model prompt and are not evidence of an LLM improvement.
"""
from dataclasses import asdict
import hashlib

import numpy as np

from ..benchmark import Family, GeneratorConfig, generate_stream
from ..config import BenchmarkConfig, Seeds, canonical_json
from ..evaluator import evaluate_response
from ..prompts import render_prompt
from ..retrieval import nearest_selection
from .selector import ConsistencySelector, selection_geometry


SEEN_INDICES = tuple(range(100, 120))


def _hash(value):
    return hashlib.sha256(canonical_json(value).encode()).hexdigest()


def _geometry_summary(values):
    finite_conditions = [v.condition_2norm for v in values if v.condition_2norm is not None]
    return {"selections": len(values), "rank_counts": {str(rank): sum(v.rank == rank for v in values)
            for rank in sorted({v.rank for v in values})},
            "nonfinite_condition_count": sum(v.condition_2norm is None for v in values),
            "finite_condition_max": max(finite_conditions) if finite_conditions else None,
            "finite_condition_median": float(np.median(finite_conditions)) if finite_conditions else None}


def run_seen_diagnostic(config):
    """Regenerate only the 20 disclosed exploratory banks in memory; write none."""
    benchmark = BenchmarkConfig(**config["benchmark"])
    generator_data = dict(config["generator"])
    generator_data["mixture_centers"] = tuple(generator_data["mixture_centers"])
    generator = GeneratorConfig(**generator_data)
    seeds = Seeds(**config["seeds"])
    rows = []
    for index in SEEN_INDICES:
        generated = generate_stream(benchmark, generator, seeds, Family.DEVELOPMENT, index, 100)
        public = generated.public
        selector = ConsistencySelector(public.bank)
        # Only after fitting: evaluator truth measures detection and numerical accuracy.
        eligible = frozenset(selector.audit.eligible_ids)
        corrupted = {m.memory_id for m in generated.evaluator.memories if m.corrupted}
        rejected = {m.memory_id for m in public.bank.entries} - eligible
        tp, fp, fn = len(rejected & corrupted), len(rejected - corrupted), len(corrupted - rejected)
        selected_rows = [m for m in sorted(public.bank.entries, key=lambda m: m.memory_id) if m.memory_id in eligible]
        x = np.asarray([m.features for m in selected_rows], dtype=np.float64)
        y = np.asarray([m.stored_output for m in selected_rows], dtype=np.float64)
        # Local solver is an evaluator-side diagnostic, never a model answer or selector output.
        diagnostic_weights = np.linalg.lstsq(x, y, rcond=None)[0]
        errors, numerical_successes = [], 0
        baseline_corrupted, candidate_corrupted, identical_prompts = 0, 0, 0
        baseline_geometry, candidate_geometry = [], []
        prompt_hashes = []
        for query, truth in zip(public.queries, generated.evaluator.queries, strict=True):
            candidate = selector.select(query)
            baseline = nearest_selection(query, public.bank, 6)
            filtered_prompt = selector.render(query)
            baseline_prompt = render_prompt(query, public.bank, baseline, input_decimals=3)
            identical_prompts += filtered_prompt.text == baseline_prompt.text
            prompt_hashes.append((baseline_prompt.sha256, filtered_prompt.sha256))
            baseline_corrupted += sum(m.memory_id in corrupted for m in baseline.entries)
            candidate_corrupted += sum(m.memory_id in corrupted for m in candidate.entries)
            baseline_geometry.append(selection_geometry(public.bank, baseline))
            candidate_geometry.append(selection_geometry(public.bank, candidate))
            prediction = float(np.asarray(query.features, dtype=np.float64) @ diagnostic_weights)
            result = evaluate_response(format(prediction, ".17g"), truth, benchmark.success_tolerance)
            numerical_successes += result.true_success
            if result.absolute_error is not None:
                errors.append(float(result.absolute_error))
        rows.append({"stream_id": public.stream_id, "bank_sha256": selector.audit.bank_sha256,
                     "recipe_sha256": hashlib.sha256(generated.recipe_json.encode()).hexdigest(),
                     "mask_sha256": _hash(asdict(selector.audit)), "fit_reason": selector.audit.reason,
                     "fallback": selector.audit.fallback, "eligible_count": len(eligible),
                     "rejected_count": len(rejected), "corrupted_count_evaluator_only": len(corrupted),
                     "true_positive_rejections": tp, "false_positive_rejections": fp,
                     "false_negative_rejections": fn,
                     "rejection_precision": tp / (tp + fp) if tp + fp else None,
                     "rejection_recall": tp / (tp + fn) if tp + fn else None,
                     "perfect_corruption_detection": rejected == corrupted,
                     "queries": len(public.queries), "local_numerical_successes": numerical_successes,
                     "local_numerical_valid_predictions": len(errors),
                     "local_numerical_max_absolute_error": max(errors) if errors else None,
                     "selected_slots_per_arm": len(public.queries) * 6,
                     "baseline_corrupted_selected_slots": baseline_corrupted,
                     "candidate_corrupted_selected_slots": candidate_corrupted,
                     "identical_prompt_pairs": identical_prompts, "prompt_pairs_sha256": _hash(prompt_hashes),
                     "baseline_geometry": _geometry_summary(baseline_geometry),
                     "candidate_geometry": _geometry_summary(candidate_geometry)})
    maxima = [r["local_numerical_max_absolute_error"] for r in rows
              if r["local_numerical_max_absolute_error"] is not None]
    return {"version": "consistency-phase81-seen-diagnostic-v1", "scope": "Exploratory CPU diagnostic on already seen data",
            "streams": rows, "banks": len(rows),
            "perfect_detection_banks": sum(r["perfect_corruption_detection"] for r in rows),
            "fallback_banks": sum(r["fallback"] for r in rows),
            "local_numerical_queries": sum(r["queries"] for r in rows),
            "local_numerical_successes": sum(r["local_numerical_successes"] for r in rows),
            "local_numerical_max_absolute_error": max(maxima) if maxima else None,
            "new_stream_ids_generated": [], "stream_manifests_or_evaluator_sidecars_written": False,
            "regenerated_seen_streams_in_memory": [r["stream_id"] for r in rows],
            "model_requests_added": 0, "llm_improvement_tested": False,
            "limitation": "Exploits known noiseless linear structure; no model predictions or live advancement gate tested"}
