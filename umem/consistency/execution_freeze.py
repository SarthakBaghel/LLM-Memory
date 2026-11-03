"""Seal reserved streams and verify execution bindings without evaluating them."""
from dataclasses import asdict
from importlib.metadata import version
import platform
import stat

from ..benchmark import Family, GeneratorConfig, PublicStream, generate_stream
from ..config import BenchmarkConfig, Seeds
from ..contracts import Memory, MemoryBank, Query
from ..evaluation_contracts import QueryTruth
from ..stream_io import _checked_path, _write_new, evaluator_payload, public_payload
from .accounting import original_fingerprints
from .preparation import BASELINE, CONFIG, FREEZE, digest, file_hash, load_config, read_json, require
from .runner import schedule

SOURCE_SEAL = "reports/consistency/phase83_sources.json"
EXECUTION = "reports/consistency/phase83_execution.json"
PREREQUISITES = (FREEZE, "reports/consistency/phase81_manifest.json",
                 "reports/consistency/phase82_manifest.json")
SOURCES = ("umem/consistency/runner.py", "umem/consistency/execution_freeze.py",
           "umem/consistency/execution_mock.py", "scripts/consistency/phase83.py",
           "docs/consistency_execution.md")


def stream_ids(config):
    return [stream for spec in config["stages"].values() for stream in spec["streams"]]


def paths(root, stream):
    require(stream in stream_ids(load_config(root)), "Stream is outside the reserved inventory")
    return (_checked_path(root, f"manifests/consistency/{stream}.json"),
            _checked_path(root, f"runs/consistency/streams/{stream}/evaluator.json"))


def generate(config, family, index):
    generator = dict(config["generator"])
    generator["mixture_centers"] = tuple(generator["mixture_centers"])
    return generate_stream(BenchmarkConfig(**config["benchmark"]), GeneratorConfig(**generator),
                           Seeds(**config["seeds"]), family, index, 100)


def source_record(root):
    bindings = {p: file_hash(root / p) for p in (*SOURCES, *PREREQUISITES, CONFIG)}
    for name in PREREQUISITES:
        for path, expected in read_json(root / name)["sha256"].items():
            require(file_hash(root / path) == expected, "Prerequisite source changed")
            bindings[path] = expected
    return {"phase": "8.3", "sha256": bindings}


def check_original(root):
    baseline = read_json(root / BASELINE)
    require(digest(baseline) == read_json(root / FREEZE)["baseline_sha256"], "Original baseline changed")
    require(original_fingerprints(root) == baseline["ledger"]["file_sha256"], "Original ledger changed")
    for path, expected in {**baseline["frozen_sources"], **baseline["preserved_records"]}.items():
        require(file_hash(root / path) == expected, "Original source or record changed")
    require(platform.python_version() == baseline["python"] and
            all(version(name) == pin for name, pin in baseline["dependency_pins"].items()),
            "Execution environment differs from the original pins")
    return baseline


def seal_streams(root, config):
    for stream in stream_ids(config):
        public, evaluator = paths(root, stream)
        family, index = stream.split("-")
        data = generate(config, Family(family), int(index))
        _write_new(evaluator, evaluator_payload(data), True)
        _write_new(public, public_payload(data.public), False)


def execution_record(root, config):
    files = {}
    for stream in stream_ids(config):
        public, evaluator = paths(root, stream)
        require(stat.S_IMODE(evaluator.stat().st_mode) == 0o600, "Evaluator permissions differ")
        for path in (public, evaluator):
            files[path.relative_to(root).as_posix()] = file_hash(path)
    return {"phase": "8.3", "source_seal_sha256": file_hash(root / SOURCE_SEAL),
            "stream_files_sha256": files, "stream_ids": stream_ids(config),
            "schedule_sha256": {stage: digest([asdict(slot) for slot in schedule(config, stage)])
                                for stage in config["stages"]},
            "allocation": {"development": 220, "confirmation": 630, "extension": 850, "global": 3000},
            "namespace": f"gemini-developer-v1beta:google-genai-{version('google-genai')}:adapter-v1"}


def verify_freeze(root):
    config = load_config(root)
    baseline = check_original(root)
    require(read_json(root / SOURCE_SEAL) == source_record(root), "Execution sources changed")
    execution = read_json(root / EXECUTION)
    require(execution == execution_record(root, config), "Execution freeze or sealed stream changed")
    return config, baseline, execution


def sealed_inputs(root):
    public_cache = {}
    truth_cache = {}

    def public(stream):
        if stream not in public_cache:
            row = read_json(paths(root, stream)[0])
            public_cache[stream] = PublicStream(
                row["stream_id"], Family(row["family"]), row["input_decimals"], row["retrieval_count"],
                MemoryBank(tuple(Memory(m["memory_id"], tuple(m["features"]), m["stored_output"])
                                 for m in row["memories"])),
                tuple(Query(q["stream_id"], q["step_id"], tuple(q["features"])) for q in row["queries"]))
        return public_cache[stream]

    def truth(stream, step):
        if stream not in truth_cache:
            row = read_json(paths(root, stream)[1])
            truth_cache[stream] = tuple(QueryTruth(**q) for q in row["queries"])
        return truth_cache[stream][step]

    return public, truth
