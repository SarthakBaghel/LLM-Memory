#!/usr/bin/env python3
"""Verify fixtures and the Phase B scorer without opening a model client."""
from dataclasses import asdict
import hashlib
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from umem.repair_pilot.benchmark import fixtures, prompt
from umem.repair_pilot.scorer import score


def main():
    config = json.loads((ROOT / "configs/repair_pilot/phase_b.json").read_text())
    tasks = fixtures()
    splits = {name: [t for t in tasks if t.split == name]
              for name in ("memory", "calibration", "evaluation")}
    families = {name: sorted({t.family for t in group}) for name, group in splits.items()}
    assert sum(map(len, families.values())) == len(set().union(*map(set, families.values())))
    assert len({t.task_id for t in tasks}) == len(tasks)
    assert [len(group) for group in splits.values()] == [12, 20, 30]
    for task in tasks:
        buggy = score(task.buggy, task.cases)
        fixed = score(task.reference, task.cases)
        assert buggy["valid_patch"] and buggy["passed"] < buggy["total"], task.task_id
        assert fixed["valid_patch"] and fixed["passed"] == fixed["total"], task.task_id
        if task.split != "memory":
            rendered = prompt(task, splits["memory"][:3], config)
            assert task.reference not in rendered
    for invalid in ('import os\ndef repair(xs): return 0',
                    'def repair(xs): return xs.__class__',
                    'def repair(xs): return open(0)',
                    'def repair(xs): return eval(xs)'):
        assert not score(invalid, tasks[0].cases)["valid_patch"]
    loop = score("def repair(xs):\n    for i in range(999999999):\n        x = i\n    return 0", [((), 0)])
    assert loop["passed"] == 0
    sources = ("configs/repair_pilot/phase_b.json", "umem/repair_pilot/benchmark.py",
               "umem/repair_pilot/scorer.py", "scripts/repair_pilot/phase_b.py")
    fixture_hashes = {
        task.task_id: hashlib.sha256(json.dumps(asdict(task), sort_keys=True).encode()).hexdigest()
        for task in tasks
    }
    print(json.dumps({"phase": "B", "status": "passed", "families": families,
                      "tasks": {k: len(v) for k, v in splits.items()},
                      "buggy_fixtures_failed": len(tasks), "reference_fixtures_passed": len(tasks),
                      "checks_per_fixture": 8, "fixture_sha256": fixture_hashes, "forbidden_patch_cases_rejected": 4,
                      "resource_limit_case_passed": True, "model_requests_added": 0,
                      "source_sha256": {p: hashlib.sha256((ROOT / p).read_bytes()).hexdigest()
                                        for p in sources}}, indent=2))


if __name__ == "__main__":
    main()
