"""Read-only descriptive calculations for the U-Mem paper brief. Standard library only."""

from collections import Counter
import json
from math import isclose
from pathlib import Path
from statistics import mean, median


REPORTS = Path(__file__).resolve().parents[2] / "reports"


def load(name):
    return json.loads((REPORTS / (name + ".json")).read_text(encoding="utf-8"))


def check(condition, message):
    if not condition:
        raise ValueError(message)


def main_study():
    data = load("phase7_results")
    runs = {(r["summary"]["feedback"], r["summary"]["policy"], r["summary"]["stream_index"]): r
            for r in data["runs"]}
    check(len(runs) == len(data["runs"]) == 24, "Incomplete or duplicate main runs")
    check(sum(s["cache_hit"] for r in runs.values() for s in r["scores"]) == 841,
          "Cache count changed")
    for feedback in ("noisy", "exact"):
        print("\n", feedback.upper())
        by_policy = {}
        for policy in ("similarity", "history_delete", "utility_ucb", "reversible"):
            group = [runs[feedback, policy, i] for i in range(3)]
            scores = [s for r in group for s in r["scores"]]
            by_policy[policy] = scores
            for run in group:
                check([s["step"] for s in run["scores"]] == list(range(1, 101)), "Unpaired steps")
                flips = sum(s["true_success"] != s["observed_success"] for s in run["scores"])
                check(flips == (20 if feedback == "noisy" else 0), "Feedback count changed")
            errors = [s["absolute_error"] for s in scores if s["absolute_error"] is not None]
            result = next(g for g in data["groups"] if (g["feedback"], g["policy"]) == (feedback, policy))
            true = sum(s["true_success"] for s in scores)
            observed = sum(s["observed_success"] for s in scores)
            damaged = sum(s["corrupted_selected"] for s in scores)
            check(true == result["true_successes"] and len(errors) == result["valid_outputs"]
                  and isclose(mean(errors), result["pooled_valid_mae"])
                  and isclose(median(errors), result["pooled_valid_median_error"])
                  and isclose(damaged / 1800, result["corrupted_exposure_fraction"]), policy)
            per_stream = [sum(s["true_success"] for s in r["scores"]) for r in group]
            print(f"{policy}: {per_stream}, true {true}, observed {observed}, valid {len(errors)}, "
                  f"MAE {mean(errors):.4f}, median {median(errors):.4f}, corrupted slots {damaged}")
            if policy == "history_delete":
                print("  first post-query six-entry floor",
                      [next(t["step"] for t in r["trajectory"] if t["active"] == 6) for r in group])
                print("  correct IDs deleted", sum(r["summary"]["correct_entries_ever_deleted"] for r in group))
            if policy == "reversible":
                suppression_summary(group)

        pairs = Counter((a["true_success"], b["true_success"])
                        for a, b in zip(by_policy["reversible"], by_policy["utility_ucb"], strict=True))
        print("  both, reversible only, UCB only, neither",
              [pairs[x] for x in ((True, True), (True, False), (False, True), (False, False))])


def suppression_summary(group):
    intervals = [(r["summary"]["stream_index"], e) for r in group for e in r["restoration_intervals"]]
    # A restored ID may reappear in a later epoch. Scope uniqueness to each bank.
    unique = Counter(damaged for _, _, damaged in
                     {(i, e["memory_id"], e["corrupted"]) for i, e in intervals})
    restored = [(i, e["start_query"], e["end_query"], e["relevant_opportunities"], e["corrupted"])
                for i, e in intervals if not e["censored"]]
    check(unique[False] == sum(r["summary"]["correct_entries_ever_suppressed"] for r in group),
          "Unique IDs disagree")
    print("  correct and corrupted IDs ever suppressed", unique[False], unique[True])
    print("  episodes, censored, zero opportunities", len(intervals), len(intervals) - len(restored),
          sum(e["relevant_opportunities"] == 0 for _, e in intervals))
    print("  restorations (stream, start, end, opportunities, corrupted)", restored)
    for run in group:
        stream = run["summary"]["stream_index"]
        for event in run["events"]:
            score = run["scores"][event["step"] - 1]
            flipped = score["true_success"] and not score["observed_success"]
            if event["kind"] == "suppressed" and not event["corrupted"] and flipped:
                print("  correct suppression after flipped success", stream, event["step"],
                      event["memory_id"], round(score["absolute_error"], 4))
            if stream == 0 and run["summary"]["feedback"] == "noisy" and event["memory_id"] == "m-016":
                print("  recovery example", event["step"], event["kind"], score["observed_success"])
    print("  probation slots", sum(s["probation_slots"] for r in group for s in r["scores"]))
    print("  mean correct opportunity suppression",
          f'{mean(r["summary"]["correct_suppressed_opportunity_fraction"] for r in group):.2%}')


def follow_ups():
    screen = load("consistency/phase84_results")
    readers = load("consistency/phase_a_reader_ablation")
    check(screen["audit"]["integrity_passed"] and not screen["confirmation_authorized"]
          and not screen["decision"]["passed"], "Check development status")
    print("\nREADER DIAGNOSTIC (queries, corrupted slots, Gemini, least squares)")
    for name, arms in readers["groups"].items():
        for arm, results in arms.items():
            print(name, arm, results["queries"], results["corrupted_slots"],
                  results["gemini"]["successes"], results["least_squares"]["successes"])
    calibration = load("repair_pilot/phase_c_results")
    difficulty = load("repair_pilot/difficulty_results")
    for pairs, n, tests in [(calibration["calibration_pairs"], 20, 8), (difficulty["pairs"], 12, 12)]:
        check(len(pairs) == n and all(p[arm]["valid_patch"] and p[arm]["passed"] == p[arm]["total"] == tests
                                     for p in pairs for arm in ("baseline", "swap")), "Check repair scores")
        print(f"Repair: {n} pairs, {n * tests} tests passed per arm, zero differing pairs")
    check(not any(calibration["selector"]["weights"]) and not calibration["selector"]["intercept"]
          and not difficulty["development_gate_passed"], "Check repair decision")
    charges = {r["stage"]: r["physical_attempts"] for r in load("resources")}
    check(sum(charges.values()) == screen["audit"]["original_charged_attempts"], "Original accounting")
    charges["filter"] = screen["audit"]["extension_charged_attempts"]
    check(sum(charges.values()) == readers["aggregate_charged_attempts"], "Extension accounting")
    charges["calibration"] = calibration["charged_attempts"]
    check(sum(charges.values()) == calibration["aggregate_charges"], "Calibration accounting")
    charges["difficulty"] = difficulty["charged_attempts"]
    check(sum(charges.values()) == difficulty["aggregate_charges"], "Difficulty accounting")
    print("Charged attempts", charges, "total", sum(charges.values()))


if __name__ == "__main__":
    main_study()
    follow_ups()
