"""Phase 7 audited export, deterministic artifacts, and public-only bundle."""
from dataclasses import asdict
from datetime import datetime
import csv
import gzip
import hashlib
import io
import json
import os
from pathlib import Path
import sqlite3
import tarfile
import tempfile

import numpy as np

from umem.analysis import (FEEDBACK, LABELS, POLICIES, analyze_public, digest, require)
from umem.config import canonical_json
from umem.recovery import file_hash


def ledger_fingerprint(root):
    base = root / "runs/experiment-ledger.sqlite3"
    return {suffix or "database": file_hash(Path(str(base)+suffix))
            for suffix in ("", "-wal") if Path(str(base)+suffix).exists()}


def export_input(root, *, audit_function=None, simulation=False):
    if audit_function is None:
        from verify_phase6_recovery4 import audit_recovery
        audit_function = audit_recovery
    checked = audit_function(root, simulation=simulation)
    require(checked["integrity_passed"] and checked["status"] == "completed" and checked["committed_predictions"] == 2400,
            "Complete amended Phase 6 integrity gate required")
    db = sqlite3.connect(f"file:{root/'runs/experiment-ledger.sqlite3'}?mode=ro", uri=True)
    db.row_factory = sqlite3.Row
    try:
        db.execute("BEGIN")
        protocol = json.loads((root / "reports/protocol_freeze.json").read_text())
        rows = db.execute("""SELECT a.*,e.stage FROM attempts a JOIN experiment_runs e USING(run_id)
            ORDER BY a.reserved_at,a.attempt_id""").fetchall()
        aliases = {row["attempt_id"]: f"attempt-{i:05d}" for i, row in enumerate(rows, 1)}
        attempts = []
        for row in rows:
            response = db.execute("SELECT response_json FROM provider_responses WHERE attempt_id=?", (row["attempt_id"],)).fetchone()
            response = json.loads(response[0]) if response else None
            dispatch = db.execute("SELECT day_key FROM request_dispatches WHERE attempt_id=?", (row["attempt_id"],)).fetchone()
            attempts.append({"alias": aliases[row["attempt_id"]], "run_id": row["run_id"],
                "stage": row["stage"], "model_id": row["model_id"], "request_sha256": row["request_sha256"], "status": row["status"],
                "error_category": row["error_category"], "reserved_at_utc": row["reserved_at"],
                "dispatched_at_utc": row["dispatched_at"], "terminal_at_utc": row["updated_at"],
                "pacific_day": dispatch[0] if dispatch else None,
                "wall_seconds": (datetime.fromisoformat(row["updated_at"])-datetime.fromisoformat(row["reserved_at"])).total_seconds(),
                **{k: response.get(k) if response else None for k in
                   ("input_tokens", "output_tokens", "thinking_tokens", "total_tokens", "latency_ms")}})
        runs = []
        for index in range(3):
            for feedback in FEEDBACK:
                for policy in POLICIES:
                    name = f"main-v1-evaluation-{index:03d}-{feedback}-{policy}"
                    record = db.execute("SELECT * FROM runner_runs WHERE run_id=?", (name,)).fetchone()
                    manifest = json.loads(record["manifest_json"])
                    episodes = []
                    for e in db.execute("SELECT * FROM runner_episodes WHERE run_id=? AND committed=1 ORDER BY step_id", (name,)):
                        result = json.loads(e["result_json"])
                        episodes.append({"step": e["step_id"], "prediction": result["prediction"],
                            "parse_error": result["parse_error"], "selection_sha256": digest(e["selection_json"]),
                            "prior_state_sha256": e["state_before_sha"], "score_sha256": digest(result),
                            "events_sha256": digest(json.loads(e["events_json"])), "request_key": e["request_key"],
                            "response_alias": aliases[e["response_attempt"]], "cache_hit": bool(e["cache_hit"])})
                    runs.append({"run_id": name, "stream_index": index, "policy": policy, "feedback": feedback,
                        "provider_namespace": manifest["provider_namespace"], "episodes": episodes,
                        "final_state_sha256": digest(record["state_json"])})
        return {"version": "phase7-public-replay-v1", "protocol": protocol, "runs": runs, "attempts": attempts,
            "provenance": {"protocol_file_sha256": file_hash(root/"reports/protocol_freeze.json"),
                "phase6_execution_sha256": checked["execution_sha256"],
                "recovery_amendments": checked.get("recovery_amendments", []),
                "normalized_responses": True, "raw_response_text_exported": False,
                "note": "Synthetic parsed decimal predictions/error classes; private ledger and evaluator sidecars excluded."}}
    finally:
        db.close()


def write_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, indent=2, allow_nan=False)+"\n")


def write_csv(path, rows, fields=None):
    fields = fields or (list(rows[0]) if rows else ["run_id", "step", "memory_id", "kind"])
    with path.open("w", newline="") as out:
        writer = csv.DictWriter(out, fieldnames=fields, lineterminator="\n")
        writer.writeheader(); writer.writerows(rows)


def write_figures(out, result):
    os.environ.setdefault("MPLCONFIGDIR", str(Path(tempfile.gettempdir())/"umem-phase7-matplotlib"))
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    plt.rcParams.update({"svg.hashsalt": "phase7-v1", "font.family": "DejaVu Sans", "font.size": 9})
    colors = ["#64748b", "#d97706", "#2563eb", "#059669"]
    figure_dir = out / "figures"; figure_dir.mkdir(exist_ok=True)
    def save(fig, name):
        fig.savefig(figure_dir/f"{name}.png", dpi=160, metadata={"Software": "U-Mem Phase 7"})
        fig.savefig(figure_dir/f"{name}.svg", metadata={"Date": None, "Creator": "U-Mem Phase 7"})
        svg = figure_dir/f"{name}.svg"
        svg.write_text("\n".join(line.rstrip() for line in svg.read_text().splitlines())+"\n")
        plt.close(fig)
    fig, axes = plt.subplots(1, 2, figsize=(11, 4), layout="constrained")
    for j, feedback in enumerate(FEEDBACK):
        rows = [g for g in result["groups"] if g["feedback"] == feedback]
        for ax, field in zip(axes, ("true_success_rate", "pooled_valid_mae")):
            ax.bar(np.arange(4)+(j-.5)*.34, [g[field] for g in rows], .32,
                   label=feedback.title(), color="#2563eb" if j == 0 else "#d97706", alpha=.85)
    for ax, title, ylabel in zip(axes, ("True task success", "Absolute error on valid outputs"),
                                  ("Successes / 100 planned tasks", "Pooled valid-prediction MAE")):
        ax.set(title=title, ylabel=ylabel, xticks=range(4), xticklabels=LABELS)
        ax.tick_params(axis="x", labelrotation=15); ax.grid(axis="y", alpha=.2); ax.legend()
    axes[0].set_ylim(0, 1)
    fig.suptitle("Main comparison · three matched streams; summaries are descriptive")
    save(fig, "phase7_summary")
    fig, axes = plt.subplots(1, 3, figsize=(12, 3.5), layout="constrained", sharey=True)
    for ax, key, title in zip(axes, result["contrasts"], ("Primary: noisy feedback", "Secondary: exact feedback", "Secondary: noise interaction")):
        item = result["contrasts"][key]
        ax.axhline(0, color="#64748b", linewidth=1)
        ax.scatter(range(3), np.array(item["stream_effects"])*100, color="#059669", zorder=3)
        ax.axhline(item["mean"]*100, color="#059669", linestyle="--", label="Mean")
        ax.set(title=title, xticks=range(3), xticklabels=["000", "001", "002"], xlabel="Independent stream")
        ax.grid(alpha=.2)
    axes[0].set_ylabel("Paired success effect (percentage points)")
    axes[0].legend(fontsize=8)
    fig.suptitle("All paired effects · n=3; exploratory bootstrap intervals are in the tables")
    save(fig, "phase7_paired")
    fig, axes = plt.subplots(2, 2, figsize=(11, 7), layout="constrained")
    for column, feedback in enumerate(FEEDBACK):
        for policy, label, color in zip(POLICIES, LABELS, colors):
            runs = [r for r in result["runs"] if r["summary"]["feedback"] == feedback and r["summary"]["policy"] == policy]
            for row, field in enumerate(("cumulative_success", "cumulative_valid_mae")):
                curves = [[p[field] if p[field] is not None else np.nan for p in r["trajectory"]] for r in runs]
                with np.errstate(invalid="ignore"):
                    values = np.nanmean(curves, axis=0)
                axes[row, column].plot(range(1, 101), values, color=color, label=label)
                axes[row, column].set(title=feedback.title()+" feedback", xlabel="Completed query", xlim=(1, 100))
                axes[row, column].grid(alpha=.2)
        axes[0, column].set_ylim(0, 1)
    axes[0, 0].set_ylabel("Mean stream cumulative success")
    axes[1, 0].set_ylabel("Mean stream cumulative valid MAE")
    axes[0, 1].legend(fontsize=8)
    fig.suptitle("Descriptive trajectories · no pointwise significance claims")
    save(fig, "phase7_trajectories")
    fig, axes = plt.subplots(1, 4, figsize=(14, 4), layout="constrained")
    for j, feedback in enumerate(FEEDBACK):
        rows = [g for g in result["groups"] if g["feedback"] == feedback]
        for ax, field in zip(axes, ("corrupted_exposure_fraction", "correct_suppression_fraction", "correct_deletion_fraction", "correct_suppressed_opportunity_fraction")):
            ax.bar(np.arange(4)+(j-.5)*.34, [g[field] for g in rows], .32, label=feedback.title(),
                   color="#2563eb" if j == 0 else "#d97706", alpha=.85)
    for ax, title in zip(axes, ("Corrupted-memory\nexposure", "Correct entries\never suppressed", "Correct entries\never deleted", "Correct relevant opportunities\nspent suppressed")):
        ax.set(title=title, xticks=range(4), xticklabels=LABELS, ylabel="Mean stream fraction", ylim=(0, 1))
        ax.tick_params(axis="x", labelrotation=20); ax.grid(axis="y", alpha=.2)
    axes[0].legend()
    fig.suptitle("Memory diagnostics · correctness does not establish causal usefulness")
    save(fig, "phase7_memory")
    intervals = [{**r["summary"], **i} for r in result["runs"] for i in r["restoration_intervals"]]
    fig, ax = plt.subplots(figsize=(12, max(4, .26*len(intervals)+1.5)), layout="constrained")
    if not intervals:
        ax.text(.5, .5, "No suppression episodes", transform=ax.transAxes, ha="center")
    for n, item in enumerate(intervals):
        end = item["end_query"] or item["censor_query"]
        color = "#d97706" if item["corrupted"] else "#2563eb"
        ax.plot([item["start_query"], end], [n, n], color=color, linewidth=2)
        ax.scatter([end], [n], marker=">" if item["censored"] else "o", color=color, s=25)
        ax.text(end+.5, n, f"{item['relevant_opportunities']} opp.", va="center", fontsize=7)
    ax.set(yticks=range(len(intervals)), yticklabels=[f"{x['feedback']} / {x['stream_index']:03d} / {x['memory_id']} e{x['epoch']}" for x in intervals],
           xlabel="Query index (suppression occurs after the starting query)", xlim=(0, 112),
           title="Suppression episodes: circle = restored; arrow = right-censored\nBlue = correct stored output; orange = corrupted; labels count relevant opportunities")
    ax.grid(axis="x", alpha=.2)
    save(fig, "phase7_restoration")


def write_report(out, result):
    c = result["contrasts"]
    primary = c["primary_noisy"]
    consistent = all(x > 0 for x in primary["stream_effects"])
    recommendation = ("Continue only with limited independent validation: the three primary effects are positive, but this small synthetic result does not establish general superiority. No extension is run here."
                      if consistent else "Simplify: retain utility-UCB as the practical default. The primary comparison does not show a consistent advantage for the more complex reversible controller; further validation would require a separate extension decision.")
    fmt = lambda x: "NA" if x is None else f"{x:.4f}"
    group = {(g['feedback'],g['policy']):g for g in result['groups']}
    r_noisy,u_noisy=group['noisy','reversible'],group['noisy','utility_ucb']
    r_exact,u_exact=group['exact','reversible'],group['exact','utility_ucb']
    intervals=[i for r in result['runs'] for i in r['restoration_intervals']]
    lines = ["# U-Mem: final report", "", "## Question and scope", "",
        "Does reversible, evidence-sensitive memory suppression improve sequential numerical prediction under imperfect feedback relative to utility-UCB retrieval? This is a scaled RegAgent-inspired six-dimensional synthetic reconstruction, not a reproduction of published scores or a general-agent robustness result. The [memory-management study](https://arxiv.org/abs/2505.16067v2) motivates experience-quality/deletion questions. [RetroAgent / SimUtil-UCB](https://arxiv.org/abs/2603.08561v6) motivates relevance/utility/exploration retrieval; its RL training and published benchmark scores are not reproduced.", "",
        "The frozen design is four policies × three independent streams × exact/noisy feedback × 100 tasks = **2,400 committed predictions**. Each bank has 24 memories, five corrupted outputs, and six demonstrations per task. Noisy feedback flips 20 of 100 outcomes. Gemini 3.5 Flash-Lite, medium thinking, temperature 0, 8,192 output tokens, and the frozen policy parameters remain unchanged. Clean-memory feasibility and parameter choices used development data before the main freeze.", "",
        "Reversible retrieval combines bounded smoothed utility, conservative suppression with a six-entry active floor, and fresh-evidence reconsideration/restoration in ordinary prompt slots. It is compared with similarity, irreversible history deletion, and utility-UCB. Shared task outcomes are associational evidence for all selected memories, not calibrated causal confidence.", "",
        "## Primary paired comparison", "",
        "Positive values favor reversible retrieval. The independent units are the three matched streams, not the 100 adaptive tasks. The primary denominator is all 100 tasks per run; invalid text remains failure.", "",
        "| Contrast (percentage points) | Stream 000 | Stream 001 | Stream 002 | Mean | Exploratory 95% bootstrap interval |", "|---|---:|---:|---:|---:|---|" ]
    for name, item in c.items():
        lo, hi = item["exploratory_95_percentile_interval"]
        lines.append(f"| {name} | "+" | ".join(f"{100*x:.2f}" for x in item["stream_effects"])+f" | {100*item['mean']:.2f} | [{100*lo:.2f}, {100*hi:.2f}] |")
    lines += ["", "The predeclared bootstrap uses 10,000 paired-stream resamples, seed 777, percentile endpoints. With **n=3**, its support and coverage are weak. It is exploratory, not a significance test, power claim, or strong precision statement. Exact-feedback and noise-interaction contrasts are secondary; interaction is noisy minus exact within stream.", "",
        "## Success and numeric error", "", "| Feedback | Policy | Successes / 300 | Valid / 300 | Invalid | Pooled valid MAE | Median error |", "|---|---|---:|---:|---:|---:|---:|"]
    for g in result["groups"]:
        lines.append(f"| {g['feedback']} | {g['policy']} | {g['true_successes']} | {g['valid_outputs']} | {g['invalid_outputs']} | {fmt(g['pooled_valid_mae'])} | {fmt(g['pooled_valid_median_error'])} |")
    lines += ["", f"On the primary noisy condition, reversible achieved **{r_noisy['true_successes']}/300 ({100*r_noisy['true_success_rate']:.2f}%)**, versus **{u_noisy['true_successes']}/300 ({100*u_noisy['true_success_rate']:.2f}%)** for utility-UCB. The paired mean difference is **{100*primary['mean']:.2f} percentage points**. Under exact feedback, the corresponding rates are {100*r_exact['true_success_rate']:.2f}% and {100*u_exact['true_success_rate']:.2f}% (secondary contrast).",
        "", "MAE/median exclude invalid numerical outputs; success includes them as failures. Every per-stream result and denominator is retained in `main_results.csv`. Group errors pool valid predictions, whereas trajectories show mean stream curves descriptively.", "",
        "![Success and error](figures/phase7_summary.png)", "![All stream effects](figures/phase7_paired.png)", "![Descriptive trajectories](figures/phase7_trajectories.png)", "",
        "## Memory-state evidence", "", "| Feedback | Stream | Policy | Correct IDs suppressed / 19 | Correct IDs deleted / 19 | Suppression episodes | Restored | Censored | Probation slots / eligible scheduled tasks |", "|---|---:|---|---:|---:|---:|---:|---:|---:|"]
    for r in result["run_table"]:
        if r["policy"] in ("reversible", "history_delete"):
            lines.append(f"| {r['feedback']} | {r['stream_index']:03d} | {r['policy']} | {r['correct_entries_ever_suppressed']} | {r['correct_entries_ever_deleted']} | {r['suppression_episodes']} | {r['restored_episodes']} | {r['censored_episodes']} | {r['probation_slots']} / {r['probation_eligible_tasks']} |")
    lines += ["", f"The reversible runs contain **{len(intervals)} suppression episodes**, of which **{sum(not i['censored'] for i in intervals)} were restored** and **{sum(i['censored'] for i in intervals)} remain censored**. Correct stored outputs were suppressed for an average {100*r_noisy['correct_suppression_fraction']:.2f}% of originally correct entries under noisy feedback and {100*r_exact['correct_suppression_fraction']:.2f}% under exact feedback. These state transitions show that the mechanism operated; they do not establish that restoration improved predictions or that a suppressed entry caused a failure.",
        "", "Relevant opportunities use the original bank's top-12 similarity order before eligibility changes. Suppression begins after its triggering task. Restoration intervals count subsequent relevant opportunities, including the restoration task; zero-opportunity and unrestored episodes remain right-censored. `restoration.csv` retains every interval, and `events.csv` retains suppression/reconsideration/restoration/deletion/floor events. Correct-entry deletion and suppressed-opportunity fractions are separate columns in the run table. A drop in corrupted exposure, or suppression of a correct entry, alone does not establish a task benefit or causal harm.", "",
        "![Exposure and suppression](figures/phase7_memory.png)", "![Recovery and censoring](figures/phase7_restoration.png)", "",
        "## Requests, tokens, and runtime", "",
        "Each physical attempt is counted once by its owning run. Cached logical uses do not duplicate token charges. The four recovery responses were generated once, persisted, and committed; they remain charged physical attempts. The audited runner does not mark those own-response recovery commits as cache hits. Unknown token/latency fields, including lost responses, remain unknown. Known token sums are lower bounds. Provider latency is distinct from reservation-to-terminal wall time, which includes sleep and interruptions.", "",
        "| Stage | All charged attempts | Succeeded | Ambiguous | Failed | Other states | Known total tokens | Attempts with unknown tokens |", "|---|---:|---:|---:|---:|---:|---:|---:|"]
    for r in result["resources"]:
        other=r['physical_attempts']-sum(r.get(k,0) for k in ('succeeded','ambiguous','failed'))
        lines.append(f"| {r['stage']} | {r['physical_attempts']} | {r.get('succeeded',0)} | {r.get('ambiguous',0)} | {r.get('failed',0)} | {other} | {r['total_tokens']['known_sum']} | {r['total_tokens']['unknown_attempts']} |")
    lines += ["", "`attempts.csv` retains all stages' attempts with aliased references, model, status/error category, timestamps, token fields, provider latency and wall time. `resources.json` retains known sums, missingness, median/p95 latency and counts. All 24 main runs completed; no unmatched or stopped run is omitted. Four narrowly authorized fourth attempts followed three charged timeouts each; every other episode retained three attempts, no fifth was permitted, and all charges remain in the original ledger.", "",
        f"The main stage used **{result['resource_overview']['main_physical_attempts']} physical attempts**, with **{result['resource_overview']['main_saved_responses']} saved responses**. Recorded cache-hit flags total **{result['resource_overview']['recorded_cache_hit_flags']}**: **{result['resource_overview']['same_run_response_replay_flags']}** are same-run response replays and **{result['resource_overview']['other_run_response_reuse_flags']}** reuse another run's exact response. Same-run replay flags must not be counted as avoided physical attempts.", "",
        "## Recommendation and limits", "", recommendation,
        "", f"Similarity achieved {100*group['noisy','similarity']['true_success_rate']:.2f}% success under noisy feedback and remains an important simple reference. The primary contrast against UCB does not establish that UCB is globally best. No extra inference or post-result parameter change is used to reverse the observed result.",
        "", *[f"- {x}" for x in result["limitations"]], "",
        "## Reproduction", "",
        "`phase7_reproducibility.tar.gz` includes allowlisted code, pinned requirements, public configurations/manifests, normalized synthetic predictions/error categories, and checksummed expected artifacts. It excludes credentials, local quota records, the ledger, raw response caches and evaluator sidecars. `scripts/replay_phase7.py --input data/phase7_input.json --out regenerated` regenerates evaluator truth from frozen seeds, replays all selections/scores/events/final states, and recreates these artifacts offline. Invalid free text is replaced only by a canonical member of the same parser-error category; original private response records were checked by the complete Phase 6 audit. Public hashes detect changes but do not independently authenticate an unavailable original API service.", "",
        "The separate Phase 7 verification report records extraction/replay, artifact checksum comparisons, the fresh-environment/mock restart check, and zero new production attempts. No additional inference, method tuning, ablation or Phase 8 experiment is part of Phase 7."]
    (out/"final_report.md").write_text("\n".join(lines)+"\n")


def write_artifacts(out, payload, result):
    out.mkdir(parents=True, exist_ok=True)
    write_json(out/"phase7_results.json", result)
    write_json(out/"resources.json", result["resources"])
    write_csv(out/"main_results.csv", result["run_table"])
    write_csv(out/"group_results.csv", result["groups"])
    paired = [{"contrast": k, "stream_index": i, "effect": x, "mean": v["mean"],
               "exploratory_low": v["exploratory_95_percentile_interval"][0], "exploratory_high": v["exploratory_95_percentile_interval"][1]}
              for k, v in result["contrasts"].items() for i, x in enumerate(v["stream_effects"])]
    write_csv(out/"paired_differences.csv", paired)
    for name, key in (("trajectories", "trajectory"), ("events", "events"), ("restoration", "restoration_intervals")):
        rows = [{**{k: r["summary"][k] for k in ("run_id", "stream_index", "feedback", "policy")}, **item}
                for r in result["runs"] for item in r[key]]
        fields = list(dict.fromkeys(k for row in rows for k in row)) if rows else None
        if name == "restoration":
            fields = ["run_id", "stream_index", "feedback", "policy", "memory_id", "epoch", "corrupted", "start_query", "relevant_opportunities", "end_query", "task_delay", "censor_query", "censored"]
        write_csv(out/f"{name}.csv", rows, fields)
    write_csv(out/"attempts.csv", payload["attempts"])
    write_figures(out, result)
    write_report(out, result)


ARTIFACTS = ("phase7_results.json", "resources.json", "main_results.csv", "group_results.csv", "paired_differences.csv",
             "trajectories.csv", "events.csv", "restoration.csv", "attempts.csv", "final_report.md")
FIGURES = ("summary", "paired", "trajectories", "memory", "restoration")


def artifact_paths():
    return list(ARTIFACTS)+[f"figures/phase7_{name}.{ext}" for name in FIGURES for ext in ("png", "svg")]


def build_bundle(root, out):
    source = [p for p in (root/"umem").rglob("*.py") if "__pycache__" not in p.parts]
    source += [p for p in (root/"scripts").glob("*.py")]
    source += [root/p for p in ("requirements.lock.txt", "pyproject.toml", "README.md", "PROJECT_SCOPE.md", "IMPLEMENTATION_PLAN.md", "docs/phase7_protocol.md", "reports/protocol_freeze.json")]
    source += [p for p in (root/"configs").glob("*.json") if not p.name.endswith(".local.json")]
    source += list((root/"manifests/evaluation").glob("*.json"))
    entries = {str(p.relative_to(root)): p.read_bytes() for p in source}
    entries["data/phase7_input.json"] = (out/"phase7_input.json").read_bytes()
    entries.update({"expected/"+name: (out/name).read_bytes() for name in artifact_paths()})
    instructions = """# Offline Phase 7 reproduction\n\nUse Python >=3.12 and the exact dependencies in requirements.lock.txt (verified runtime: CPython 3.13.2).\n\n```sh\npython3 -m venv .venv\n.venv/bin/python -m pip install -r requirements.lock.txt\n.venv/bin/python scripts/replay_phase7.py --input data/phase7_input.json --out regenerated\n.venv/bin/python scripts/replay_phase7.py --smoke --out smoke\n```\n\nBoth replay commands block network and never load an API key. Do not run historical report writers against the original study. Compare regenerated files with expected/ using manifest.json. Exact plot bytes require the pinned rendering environment; CSV/JSON and all audit hashes must match. This archive contains normalized synthetic predictions, not original HTTP logs, ledger, credentials, evaluator sidecars, or response caches. Evaluation truth is regenerated in memory from public frozen recipes. The smoke run creates only an isolated mock ledger in its output folder.\n"""
    entries["REPRODUCE.md"] = instructions.encode()
    require(all(not name.startswith(("runs/", ".cache/", "/")) and ".." not in Path(name).parts and not name.endswith(".local.json") for name in entries), "Private or unsafe bundle member")
    manifest = {"version": "phase7-reproducibility-v1", "sha256": {name: hashlib.sha256(data).hexdigest() for name, data in sorted(entries.items())},
                "expected_artifacts": artifact_paths(), "normalized_response_replay": True}
    entries["manifest.json"] = (json.dumps(manifest, indent=2)+"\n").encode()
    archive = out/"phase7_reproducibility.tar.gz"
    with archive.open("wb") as raw, gzip.GzipFile(fileobj=raw, mode="wb", filename="", mtime=0) as zipped, tarfile.open(fileobj=zipped, mode="w") as tar:
        for name, data in sorted(entries.items()):
            info = tarfile.TarInfo(name); info.size = len(data); info.mode = 0o644; info.mtime = 0
            tar.addfile(info, io.BytesIO(data))
    write_json(out/"phase7_manifest.json", {"archive_sha256": file_hash(archive), **manifest})
    return manifest
