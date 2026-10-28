"""Write-once, hash-sealed public streams and separate evaluator sidecars.

Seals detect changes; they are integrity records, not a protocol-freeze claim or
protection against a user deliberately rewriting both content and seal.
"""

from dataclasses import asdict
import json
import os
from pathlib import Path
import tempfile

from .benchmark import (Family, GeneratedStream, GeneratorConfig, PublicStream,
                        generate_stream, stream_name, content_sha256, validate_truth)
from .config import BenchmarkConfig, Seeds, canonical_json
from .contracts import Memory, MemoryBank, Query


def _keys(data, expected):
    if type(data) is not dict or set(data) != set(expected):
        raise ValueError("Stream record has missing or unknown fields")


def _read(path: Path) -> dict:
    def unique(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise ValueError("Duplicate stream JSON field")
            result[key] = value
        return result
    return json.loads(path.read_text(), object_pairs_hook=unique)


def public_payload(stream: PublicStream) -> dict:
    return {
        "schema_version": 1, "generator_version": "regagent-v1", "stream_id": stream.stream_id,
        "family": stream.family.value, "input_decimals": stream.input_decimals,
        "retrieval_count": stream.retrieval_count,
        "memories": [asdict(m) for m in stream.bank.entries],
        "queries": [asdict(q) for q in stream.queries],
    }


def evaluator_payload(stream: GeneratedStream) -> dict:
    return {
        "schema_version": 1, "stream_id": stream.public.stream_id,
        "recipe": json.loads(stream.recipe_json), "mapping": asdict(stream.evaluator.mapping),
        "memories": [asdict(m) for m in stream.evaluator.memories],
        "queries": [asdict(q) for q in stream.evaluator.queries],
    }


def _checked_path(root: Path, relative: str) -> Path:
    path = root
    for part in Path(relative).parts:
        if part in {"..", "."} or Path(part).is_absolute():
            raise ValueError("Unsafe stream path")
        path /= part
        if path.is_symlink():
            raise ValueError("Stream paths must not traverse symbolic links")
    return path


def bundle_paths(root: Path, family: Family, index: int) -> dict[str, Path]:
    root = Path(root).resolve()
    name = stream_name(family, index)
    return {
        "public": _checked_path(root, f"manifests/{family.value}/{name}.json"),
        "evaluator": _checked_path(root, f"runs/streams/{family.value}/{name}/evaluator.json"),
        "seal": _checked_path(root, f"manifests/{family.value}/{name}.seal.json"),
    }


def _write_new(path: Path, data: dict, private: bool):
    # The final file appears complete and cannot overwrite an existing file,
    # including when two commands race to publish the same stream.
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700 if private else 0o755)
    if private:
        os.chmod(path.parent, 0o700)
    fd, temporary = tempfile.mkstemp(dir=path.parent, prefix=".stream-", suffix=".tmp")
    try:
        with os.fdopen(fd, "w") as handle:
            handle.write(canonical_json(data) + "\n")
            handle.flush()
            os.fsync(handle.fileno())
            os.fchmod(handle.fileno(), 0o600 if private else 0o644)
        os.link(temporary, path)
    finally:
        os.unlink(temporary)


def export_bundle(root: Path, stream: GeneratedStream, index: int) -> dict:
    root = Path(root).resolve()
    validate_truth(stream.public, stream.evaluator)
    if stream.public.stream_id != stream_name(stream.public.family, index):
        raise ValueError("Export stream index disagrees with stream identity")
    paths = bundle_paths(root, stream.public.family, index)
    if any(path.exists() for path in paths.values()):
        raise FileExistsError("Stream artifacts already exist; verify or choose a new stream identity")
    public, private = public_payload(stream.public), evaluator_payload(stream)
    seal = {
        "schema_version": 1, "stream_id": stream.public.stream_id,
        "public_path": paths["public"].relative_to(root).as_posix(),
        "evaluator_path": paths["evaluator"].relative_to(root).as_posix(),
        "public_sha256": content_sha256(public), "evaluator_sha256": content_sha256(private),
        "recipe_sha256": content_sha256(json.loads(stream.recipe_json)),
    }
    created = []
    try:
        for key, data, is_private in (("evaluator", private, True), ("public", public, False), ("seal", seal, False)):
            _write_new(paths[key], data, is_private)
            created.append(paths[key])
    except BaseException:
        # Only files published by this invocation are removed; preexisting
        # bundles are never overwritten or removed. A seal is published last.
        for path in reversed(created):
            path.unlink()
        raise
    return seal


def _sealed_public(root: Path, family: Family, index: int):
    paths = bundle_paths(root, family, index)
    seal = _read(paths["seal"])
    _keys(seal, ("schema_version", "stream_id", "public_path", "evaluator_path", "public_sha256",
                 "evaluator_sha256", "recipe_sha256"))
    if type(seal["schema_version"]) is not int or seal["schema_version"] != 1:
        raise ValueError("Unsupported seal schema")
    for key, field in (("public", "public_path"), ("evaluator", "evaluator_path")):
        if seal[field] != paths[key].relative_to(Path(root).resolve()).as_posix():
            raise ValueError("Seal paths disagree with canonical stream paths")
    if seal["stream_id"] != stream_name(family, index):
        raise ValueError("Seal identity mismatch")
    public = _read(paths["public"])
    if content_sha256(public) != seal["public_sha256"]:
        raise ValueError("Public stream hash mismatch")
    _keys(public, ("schema_version", "generator_version", "stream_id", "family", "input_decimals",
                   "retrieval_count", "memories", "queries"))
    if type(public["schema_version"]) is not int or public["schema_version"] != 1 or public["generator_version"] != "regagent-v1":
        raise ValueError("Unsupported public stream schema/version")
    if public["stream_id"] != stream_name(family, index) or public["family"] != family.value:
        raise ValueError("Public stream identity mismatch")
    if type(public["memories"]) is not list or type(public["queries"]) is not list:
        raise ValueError("Invalid public row containers")
    memories, queries = [], []
    for row in public["memories"]:
        _keys(row, ("memory_id", "features", "stored_output"))
        if type(row["features"]) is not list:
            raise ValueError("Invalid memory features")
        memories.append(Memory(row["memory_id"], tuple(row["features"]), row["stored_output"]))
    for row in public["queries"]:
        _keys(row, ("stream_id", "step_id", "features"))
        if type(row["features"]) is not list:
            raise ValueError("Invalid query features")
        queries.append(Query(row["stream_id"], row["step_id"], tuple(row["features"])))
    stream = PublicStream(public["stream_id"], family, public["input_decimals"], public["retrieval_count"],
                          MemoryBank(tuple(memories)), tuple(queries))
    return paths, seal, public, stream


def load_public_stream(root: Path, family: Family, index: int) -> PublicStream:
    """Read only public artifacts. This does not open the evaluator sidecar."""
    return _sealed_public(root, family, index)[3]


def load_evaluator_bundle(root: Path, family: Family, index: int) -> GeneratedStream:
    """Privileged loader verifies both hashes and regeneration from provenance."""
    paths, seal, public_data, _ = _sealed_public(root, family, index)
    data = _read(paths["evaluator"])
    _keys(data, ("schema_version", "stream_id", "recipe", "mapping", "memories", "queries"))
    if content_sha256(data) != seal["evaluator_sha256"] or content_sha256(data["recipe"]) != seal["recipe_sha256"]:
        raise ValueError("Evaluator/recipe hash mismatch")
    recipe = data["recipe"]
    _keys(recipe, ("schema_version", "stream_id", "family", "query_count", "benchmark", "generator",
                   "exogenous_seeds", "numpy_version", "rng", "target", "feedback_count_rounding", "output_format"))
    _keys(recipe["exogenous_seeds"], ("mapping", "bank", "queries", "perturbations", "feedback"))
    g = dict(recipe["generator"])
    g["mixture_centers"] = tuple(g["mixture_centers"])
    regenerated = generate_stream(BenchmarkConfig(**recipe["benchmark"]), GeneratorConfig(**g),
                                  Seeds(**recipe["exogenous_seeds"], policy=0), family, index, recipe["query_count"])
    if (canonical_json(public_payload(regenerated.public)) != canonical_json(public_data) or
            canonical_json(evaluator_payload(regenerated)) != canonical_json(data)):
        raise ValueError("Saved stream disagrees with its generation recipe/runtime")
    return regenerated
