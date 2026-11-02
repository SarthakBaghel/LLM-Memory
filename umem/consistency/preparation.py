"""Offline protocol preparation and immutable original-study inventory."""
from contextlib import contextmanager
import fcntl
import hashlib
from importlib.metadata import version
import json
import os
from pathlib import Path
import platform
import sqlite3
import stat


class PreparationError(RuntimeError):
    pass


CONFIG = "configs/consistency/extension.json"
BASELINE = "reports/consistency/original_baseline.json"
SEEN = "reports/consistency/stream_inventory.json"
FREEZE = "reports/consistency/phase80_freeze.json"
PRIVATE = "runs/consistency/phase80-private-inventory.json"
REPORT = "reports/consistency/phase80_verification.json"
PLAN = "docs/consistency_retrieval_test_plan.md"
GUIDE = "docs/consistency_retrieval_execution_phases.md"
PROTOCOL = "docs/consistency_protocol.md"
PREPARATION_FILES = (
    CONFIG, PROTOCOL, "umem/consistency/__init__.py",
    "umem/consistency/preparation.py", "scripts/consistency/phase80.py",
    "tests/consistency/test_preparation.py", "tests/consistency/README.md",
)


def require(condition, message):
    if not condition:
        raise PreparationError(message)


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False)


def digest(value):
    return hashlib.sha256(canonical(value).encode()).hexdigest()


def file_hash(path):
    h = hashlib.sha256()
    with Path(path).open("rb") as source:
        for chunk in iter(lambda: source.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def read_json(path):
    def unique(pairs):
        result = {}
        for key, value in pairs:
            require(key not in result, "Duplicate JSON field")
            result[key] = value
        return result
    def invalid(_):
        raise PreparationError("Non-finite JSON value")
    return json.loads(Path(path).read_text(), object_pairs_hook=unique, parse_constant=invalid)


def inside(root, relative):
    relative = Path(relative)
    require(not relative.is_absolute() and ".." not in relative.parts, "Path escapes project")
    path = root / relative
    require(path.resolve().is_relative_to(root.resolve()), "Path resolves outside project")
    return path


def expected_config(original):
    return {
        "schema_version": 1, "experiment_id": "consistency-v1",
        "phase80": {"live_dispatch_implemented": False, "allocation_activated": False,
                    "final_execution_freeze_phase": "8.3"},
        "arms": ["similarity", "consistency_filtered_similarity"],
        "benchmark": original["config"]["benchmark"],
        "generator": original["task_generator"], "seeds": original["config"]["seeds"],
        "decoding": original["config"]["decoding"], "runtime": original["runtime"],
        "sdk_attempts_per_dispatch": 1, "feedback_used_by_arms": False,
        "filter": {"dtype": "float64", "bank_order": "memory_id_ascending", "rng": "PCG64",
                   "seed_per_bank": 1729, "draws": 128, "subset_size": 6,
                   "replace_within_draw": False, "repeat_subsets_across_draws": True,
                   "max_condition_2norm": 1e8, "objective": "median_absolute_residual_all_bank_rows",
                   "tie_break": "first_minimum_in_draw_order", "relative_residual_threshold": 1e-7,
                   "residual_scale": "max(1,max(abs(public_stored_outputs)))",
                   "minimum_inliers": 6, "minimum_consensus_rank": 6,
                   "refit": "least_squares_diagnostic_only_no_mask_expansion",
                   "fallback": "unchanged_similarity_six_original_memories"},
        "prompt": {"version": "regagent-prompt-v1", "source": "umem/prompts.py",
                   "retrieval_source": "umem/retrieval.py", "demonstrations": 6,
                   "stored_outputs_unchanged": True, "solver_outputs_allowed": False},
        "scoring": {"source": "umem/evaluator.py", "strict_numeric_parser": True,
                    "inclusive_absolute_error_tolerance": 1, "invalid_completed_output": "failure_no_retry",
                    "success_denominator": "all_planned_queries_per_stream",
                    "paired_mae": "pooled_queries_valid_in_both_arms", "feedback_conditions": 1},
        "stages": {
            "development": {"phase": "8.4", "streams": ["development-120", "development-121"],
                "generated_queries": 100, "query_start": 0, "evaluated_queries": 50,
                "logical_predictions": 200, "extra_attempts": 20, "attempt_cap": 220,
                "schedule": "step_ascending;stream_order_reversed_on_odd_step;arm_order_reversed_on_odd_step"},
            "confirmation": {"phase": "8.5", "streams": ["evaluation-003", "evaluation-004", "evaluation-005"],
                "generated_queries": 100, "query_start": 0, "evaluated_queries": 100,
                "logical_predictions": 600, "extra_attempts": 30, "attempt_cap": 630,
                "schedule": "step_ascending;stream_order_rotated_left_by_step_mod_3;arm_order_reversed_on_odd_step"}},
        "run_id_format": "{experiment_id}-{stage}-{stream_id}-{arm}",
        "advancement": {"minimum_valid_rate_per_arm": 0.95, "positive_success_effect_every_stream": True,
                        "minimum_mean_success_gain_percentage_points": 5,
                        "candidate_paired_mae_no_worse": True, "maximum_bank_fallbacks": 0,
                        "complete_coverage_and_integrity_required": True,
                        "confirmation_requires_development_pass": True, "retuning_allowed": False},
        "analysis": {"unit": "independent_paired_stream", "primary": "filtered_minus_similarity_true_success",
                     "stream_weighting": "equal", "bootstrap_resamples": 10000, "bootstrap_seed": 777,
                     "percentiles": [2.5, 97.5], "percentile_method": "linear", "inference": "exploratory_n3",
                     "development_and_confirmation_pooled": False},
        "accounting": {"original_ledger": "runs/experiment-ledger.sqlite3", "original_attempts": 1944,
                       "global_limit": 3000, "extension_attempt_cap": 850,
                       "maximum_attempts_per_episode": 3, "fourth_attempt_exceptions": [],
                       "unused_extras_transferable": False, "cache_savings_reallocated": False,
                       "count_all_reservations": True, "original_prefix_must_remain_immutable": True},
        "quotas": {"requests_per_pacific_day": 450, "requests_per_minute": 3,
                   "bounded_input_tokens_per_minute": 12000, "timezone": "America/Los_Angeles",
                   "prior_usage_included": True, "provider_daily_quota": "checkpoint_and_pause_no_probe"},
        "paths": {"source": "umem/consistency", "scripts": "scripts/consistency", "tests": "tests/consistency",
                  "configuration": "configs/consistency", "reports": "reports/consistency",
                  "public_manifests": "manifests/consistency", "private_state": "runs/consistency",
                  "extension_journal": "runs/consistency/extension-ledger.sqlite3",
                  "original_worker_lock": "runs/phase6-worker.lock",
                  "original_episode_lock": "runs/runner.lock",
                  "extension_worker_lock": "runs/consistency/worker.lock"},
    }


def load_config(root):
    config = read_json(root / CONFIG)
    require(canonical(config) == canonical(expected_config(read_json(root / "reports/protocol_freeze.json"))),
            "Extension scientific configuration differs from the fixed plan")
    for path in config["paths"].values():
        inside(root, path)
    require(1944 + sum(s["attempt_cap"] for s in config["stages"].values()) == 2794 <= 3000,
            "Allocation arithmetic differs")
    return config


def ledger_snapshot(path):
    """Read-only, content-based identity; never export rows or provider text."""
    before = {suffix or "database": file_hash(Path(str(path) + suffix))
              for suffix in ("", "-wal") if Path(str(path) + suffix).exists()}
    db = sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)
    db.row_factory = sqlite3.Row
    try:
        db.execute("BEGIN")
        schema = [tuple(r) for r in db.execute(
            "SELECT type,name,tbl_name,sql FROM sqlite_master WHERE name NOT LIKE 'sqlite_%' ORDER BY type,name")]
        tables = {}
        for row in db.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name"):
            name = row[0]
            quoted = '"' + name.replace('"', '""') + '"'
            encoded = sorted(canonical([{"sqlite_blob_hex": v.hex()} if isinstance(v, bytes) else v for v in r])
                             for r in db.execute(f"SELECT * FROM {quoted}"))
            tables[name] = {"rows": len(encoded), "sha256": digest(encoded)}
        attempts = db.execute("SELECT COUNT(*) FROM attempts").fetchone()[0]
        statuses = dict(db.execute("SELECT status,COUNT(*) FROM attempts GROUP BY status"))
        limit = db.execute("SELECT global_limit FROM budget_metadata WHERE singleton=1").fetchone()[0]
        coverage = {r[0]: r[1] for r in db.execute("""SELECT e.run_id,COUNT(*) FROM runner_episodes e
            JOIN experiment_runs r USING(run_id) WHERE r.stage='main' AND e.committed=1 GROUP BY e.run_id""")}
        run_statuses = dict(db.execute("""SELECT rr.run_id,rr.status FROM runner_runs rr
            JOIN experiment_runs r USING(run_id) WHERE r.stage='main'"""))
        checkpoint = read_json_text(db.execute("SELECT summary_json FROM phase6_checkpoint WHERE singleton=1").fetchone()[0])
        identity = {"schema_sha256": digest(schema), "tables": tables}
        result = {"logical_sha256": digest(identity), **identity, "file_sha256": before,
                  "charged_attempts": attempts, "global_limit": limit, "attempt_statuses": statuses,
                  "main_coverage": coverage, "main_statuses": run_statuses, "checkpoint_sha256": digest(checkpoint),
                  "checkpoint_status": checkpoint["status"]}
    finally:
        db.close()
    after = {suffix or "database": file_hash(Path(str(path) + suffix)) for suffix in ("", "-wal")
             if Path(str(path) + suffix).exists()}
    require(before == after, "Original ledger changed during read-only inventory")
    return result


def read_json_text(text):
    return json.loads(text)


def original_inventory(root):
    original = read_json(root / "reports/protocol_freeze.json")
    execution = read_json(root / "runs/phase6-execution.json")
    require(file_hash(root / "reports/protocol_freeze.json") == execution["frozen_protocol_file_sha256"],
            "Original scientific protocol changed")
    sources = {**original["policy_provenance"]["source_sha256"], **original["execution_provenance"],
               "scripts/analyze_phase5.py": original["analysis_source_sha256"], **execution["source_sha256"]}
    for suffix in ("", "2", "3", "4"):
        amendment = read_json(root / f"runs/phase6-recovery{suffix}-one-shot.json")
        sources.update(amendment["source_sha256"])
    require(all(file_hash(inside(root, p)) == h for p, h in sources.items()), "Original frozen source changed")
    evidence = read_json(root / "reports/phase6_recovery4_verification.json")
    reproduction = read_json(root / "reports/phase7_verification.json")
    require(evidence["integrity_passed"] and evidence["status"] == "completed"
            and evidence["committed_predictions"] == 2400, "Saved original completion gate failed")
    require(reproduction["phase7_verification"] == "passed" and reproduction["all_artifacts_byte_identical"]
            and reproduction["model_requests_added"] == 0, "Saved original reproduction gate failed")
    require(file_hash(root / "reports/phase7_reproducibility.tar.gz") == reproduction["archive_sha256"],
            "Original reproduction archive changed")
    pins = dict(line.split("==") for line in (root / "requirements.lock.txt").read_text().splitlines()
                if line and not line.startswith("#"))
    require(platform.python_version() == original["policy_provenance"]["python"], "Original Python pin differs")
    require(all(version(package) == pin for package, pin in pins.items()), "An installed dependency pin differs")
    snapshot = ledger_snapshot(root / "runs/experiment-ledger.sqlite3")
    require(snapshot["charged_attempts"] == evidence["cumulative_requests"] == 1944
            and snapshot["global_limit"] == 3000, "Original budget baseline differs; do not rebase")
    require(not any(snapshot["attempt_statuses"].get(s, 0) for s in ("reserved", "dispatched")),
            "Original unresolved attempts exist")
    expected_runs = {f"main-v1-evaluation-{i:03d}-{feedback}-{policy}" for i in range(3)
                     for feedback in ("exact", "noisy")
                     for policy in ("similarity", "history_delete", "utility_ucb", "reversible")}
    require(set(snapshot["main_coverage"]) == set(snapshot["main_statuses"]) == expected_runs
            and all(n == 100 for n in snapshot["main_coverage"].values())
            and set(snapshot["main_statuses"].values()) == {"completed"}
            and snapshot["checkpoint_status"] == "completed", "Original main coverage is incomplete")
    progress = read_json(root / "runs/phase6-progress.json")
    require(progress["status"] == "completed" and progress["committed_predictions"] == 2400,
            "Original file checkpoint is incomplete")
    resource_total = sum(r["physical_attempts"] for r in read_json(root / "reports/resources.json"))
    require(resource_total == snapshot["charged_attempts"], "Saved resource accounting differs")
    records = {p.relative_to(root).as_posix(): file_hash(p)
               for pattern in ("reports/**/*", "docs/phase6*", "docs/phase7*",
                               "manifests/development/*.json", "manifests/evaluation/*.json")
               for p in root.glob(pattern) if p.is_file() and not p.is_relative_to(root / "reports/consistency")}
    for name in ("reports/protocol_freeze.json", "reports/final_report.md", "reports/resources.json",
                 "requirements.lock.txt", "configs/benchmark.json", "runs/phase5-execution.json",
                 "runs/phase6-execution.json", "runs/phase6-progress.json", PLAN, GUIDE):
        records[name] = file_hash(root / name)
    for suffix in ("", "2", "3", "4"):
        name = f"runs/phase6-recovery{suffix}-one-shot.json"
        records[name] = file_hash(root / name)
    return {"version": "consistency-original-baseline-v1", "ledger": snapshot, "frozen_sources": sources,
            "preserved_records": records, "python": platform.python_version(), "dependency_pins": pins,
            "global_remaining": 1056, "extension_maximum": 850, "worst_case_cumulative": 2794,
            "unallocated_reserve": 206, "saved_completion_and_reproduction_checked": True,
            "historical_verifiers_or_report_writers_rerun": False}


def stream_inventory(root, config):
    existing = sorted(p.stem for p in (root / "manifests").glob("*/*.json") if not p.name.endswith(".seal.json"))
    seen = sorted(set(existing) | {f"development-{i:03d}" for i in range(100, 120)})
    reserved = [s for stage in config["stages"].values() for s in stage["streams"]]
    require(not set(reserved) & set(seen), "A reserved stream is already seen")
    for stream in reserved:
        require(not any((root / "manifests").rglob(stream + "*")), "Reserved stream artifact already exists")
        require(not any((root / "runs/streams").glob(f"*/{stream}")),
                "Reserved stream private artifact already exists")
    return {"version": "consistency-stream-inventory-v1", "existing_public_manifests": existing,
            "seen_streams": seen, "seen_in_memory_only": [f"development-{i:03d}" for i in range(100, 120)],
            "in_memory_provenance": "Previously reported exploratory CPU diagnostic; not regenerated in Phase 8.0",
            "reserved_streams": reserved, "generated_in_phase80": [],
            "freshness_limit": "Recorded manifests and chat-disclosed seen data; no claim of unrelated-session search"}


def private_inventory(root):
    paths = [p for pattern in ("runs/phase6*.json", "runs/*/manifest.json", "runs/*/state.json",
                               "runs/streams/**/evaluator.json")
             for p in root.glob(pattern) if p.is_file()]
    checkpoints = {p.relative_to(root).as_posix(): file_hash(p) for p in paths}
    metadata = {}
    for directory in (".cache/umem-secrets", ".cache/colab-state"):
        for p in sorted((root / directory).rglob("*")):
            if p.is_file() and not p.name.endswith(".lock"):
                s = p.lstat()
                metadata[p.relative_to(root).as_posix()] = {
                    "inode": s.st_ino, "size": s.st_size, "mtime_ns": s.st_mtime_ns,
                    "mode": stat.S_IMODE(s.st_mode), "is_symlink": stat.S_ISLNK(s.st_mode)}
    for required in (".cache/umem-secrets/gemini_api_key", ".cache/colab-state/ssh/id_ed25519"):
        require(required in metadata, "Required private access file is missing")
    return {"checkpoints_sha256": checkpoints, "access_metadata_only": metadata,
            "credential_contents_read": False, "credential_contents_hashed": False}


@contextmanager
def original_worker_exclusion(root):
    descriptors = []
    try:
        for name in ("runs/phase6-worker.lock", "runs/runner.lock"):
            fd = os.open(root / name, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0))
            descriptors.append(fd)
            try:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                raise PreparationError("An original experiment worker owns a required lock") from None
        yield
    finally:
        for fd in reversed(descriptors):
            os.close(fd)


def write_new(root, relative, payload, private=False):
    path = inside(root, relative)
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700 if private else 0o755)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0),
                 0o600 if private else 0o644)
    with os.fdopen(fd, "w") as out:
        out.write(json.dumps(payload, indent=2, allow_nan=False) + "\n")
        out.flush()
        os.fsync(out.fileno())


def prepare(root):
    if (root / FREEZE).exists():
        return verify(root)
    require(not any((root / p).exists() for p in (BASELINE, SEEN, PRIVATE)),
            "Partial preparation exists; refuse to replace its baseline")
    with original_worker_exclusion(root):
        config = load_config(root)
        require(not (root / config["paths"]["extension_journal"]).exists(),
                "Phase 8.0 cannot accept an existing extension journal")
        baseline = original_inventory(root)
        streams = stream_inventory(root, config)
        private = private_inventory(root)
        frozen = {"version": "consistency-phase80-scientific-freeze-v1", "phase": "8.0",
                  "scope": "Protocol and baseline only; final execution source freeze belongs to Phase 8.3",
                  "sha256": {p: file_hash(root / p) for p in (*PREPARATION_FILES, PLAN, GUIDE)},
                  "baseline_sha256": digest(baseline), "stream_inventory_sha256": digest(streams),
                  "private_inventory_sha256": digest(private),
                  "allocation_activated": False, "model_requests_added": 0,
                  "next_phase": "8.1", "live_phases": ["8.4", "8.5"]}
        require(original_inventory(root) == baseline and private_inventory(root) == private,
                "Original artifacts changed during preparation")
        for path, payload, secret in ((PRIVATE, private, True), (BASELINE, baseline, False),
                                      (SEEN, streams, False), (FREEZE, frozen, False)):
            write_new(root, path, payload, secret)
    return verify(root)


def verify(root):
    with original_worker_exclusion(root):
        config = load_config(root)
        frozen = read_json(root / FREEZE)
        require(frozen["version"] == "consistency-phase80-scientific-freeze-v1"
                and frozen["allocation_activated"] is False, "Phase 8.0 authority differs")
        require(set(frozen["sha256"]) == set((*PREPARATION_FILES, PLAN, GUIDE)),
                "Phase 8.0 freeze membership differs")
        require(all(file_hash(inside(root, p)) == h for p, h in frozen["sha256"].items()),
                "A Phase 8.0 frozen artifact changed")
        baseline = read_json(root / BASELINE)
        streams = read_json(root / SEEN)
        private = read_json(root / PRIVATE)
        require(digest(baseline) == frozen["baseline_sha256"] and baseline == original_inventory(root),
                "Original baseline identity changed; do not rebase")
        require(digest(streams) == frozen["stream_inventory_sha256"] and streams == stream_inventory(root, config),
                "Seen/reserved stream inventory changed")
        require(digest(private) == frozen["private_inventory_sha256"] and private == private_inventory(root),
                "Private checkpoint identity or access metadata changed")
        require(not (root / config["paths"]["extension_journal"]).exists(), "Phase 8.0 cannot activate an extension journal")
        require(stat.S_IMODE((root / PRIVATE).stat().st_mode) == 0o600, "Private inventory permissions differ")
        return {"phase": "8.0", "status": "passed", "scope": "Offline protocol preparation only",
                "config_sha256": file_hash(root / CONFIG), "freeze_sha256": file_hash(root / FREEZE),
                "original_baseline_logical_sha256": baseline["ledger"]["logical_sha256"],
                "original_frozen_sources_checked": len(baseline["frozen_sources"]),
                "original_preserved_records_checked": len(baseline["preserved_records"]),
                "original_committed_predictions": sum(baseline["ledger"]["main_coverage"].values()),
                "original_independent_runs": len(baseline["ledger"]["main_coverage"]),
                "canonical_charged_attempts": 1944, "global_remaining": 1056,
                "proposed_extension_cap": 850, "worst_case_cumulative": 2794, "unallocated_reserve": 206,
                "reserved_streams": streams["reserved_streams"], "new_streams_generated": 0,
                "private_checkpoints_checked": len(private["checkpoints_sha256"]),
                "access_files_metadata_preserved": len(private["access_metadata_only"]),
                "credential_contents_read_or_hashed": False, "historical_reports_rewritten": False,
                "network_disabled": True, "model_requests_added": 0, "allocation_activated": False,
                "selector_implemented": False, "live_executor_implemented": False, "next_phase": "8.1"}


def deny_network(event, _args):
    if event.startswith("socket."):
        raise PreparationError("Network is disabled for Phase 8.0")
