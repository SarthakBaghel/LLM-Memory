#!/usr/bin/env python3
"""Replay the Phase 8.4 retrieval × reader ablation offline."""
from collections import defaultdict
from contextlib import closing
from dataclasses import asdict
from decimal import Decimal, localcontext
import json
import sqlite3
import sys

import numpy as np

from recover_phase84 import ROOT, bound
from umem.consistency.accounting import JOURNAL, load_authority, need
from umem.consistency.execution_freeze import paths, sealed_inputs, verify_freeze
from umem.consistency.preparation import deny_network, file_hash, original_worker_exclusion, read_json
from umem.consistency.recovery84_replay import replay
from umem.consistency.runner import ScientificInputs, schedule
from umem.evaluator import evaluate_response


def summarize(rows):
    output = {"queries": len(rows), "full_rank": sum(r["rank"] == 6 for r in rows),
              "median_condition": float(np.median([r["condition"] for r in rows])) if rows else None,
              "corrupted_slots": sum(r["corrupted"] for r in rows), "selected_slots": 6 * len(rows)}
    for reader in ("gemini", "least_squares"):
        results = [r[reader] for r in rows]
        errors = [Decimal(r["absolute_error"]) for r in results if r["absolute_error"] is not None]
        with localcontext() as context:
            context.prec = 80
            mae = str(sum(errors) / len(errors)) if errors else None
        output[reader] = {"successes": sum(r["true_success"] for r in results),
                          "valid": len(errors), "mae": mae}
    return output


def main():
    sys.addaudithook(deny_network)
    config, _, execution = verify_freeze(ROOT)
    authority, amendment = bound(load_authority(ROOT, execution["namespace"]))
    public, truth = sealed_inputs(ROOT)
    journal = ROOT / JOURNAL
    groups = defaultdict(list)
    with original_worker_exclusion(ROOT):
        before = file_hash(journal)
        audit = replay(authority, ScientificInputs(config, public), truth, amendment)
        need(audit["development_committed"] == 200 and audit["confirmation_committed"] == 0,
             "Expected the complete development-only prefix")
        with closing(sqlite3.connect(journal.as_uri() + "?mode=ro", uri=True)) as db:
            db.row_factory = sqlite3.Row
            rows = {(r["run_id"], r["step"]): r for r in db.execute("SELECT * FROM episodes")}
        corrupted = {stream: {m["memory_id"] for m in read_json(paths(ROOT, stream)[1])["memories"]
                              if m["corrupted"]} for stream in config["stages"]["development"]["streams"]}
        pairs = defaultdict(list)
        for slot in schedule(config, "development"):
            pairs[slot.stream, slot.step].append(slot)
        for (stream, step), slots in pairs.items():
            need(len(slots) == 2, "Expected both retrieval arms")
            same = rows[slots[0].run_id, step]["request_key"] == rows[slots[1].run_id, step]["request_key"]
            bank = public(stream)
            by_id = {m.memory_id: m for m in bank.bank.entries}
            for slot in slots:
                row = rows[slot.run_id, step]
                ids = json.loads(row["context_json"])["selected_ids"]
                need(len(ids) == len(set(ids)) == 6, "Expected six distinct saved examples")
                memories = [by_id[key] for key in ids]
                x = np.array([m.features for m in memories])
                y = np.array([m.stored_output for m in memories])
                weights, _, rank, singular = np.linalg.lstsq(x, y, rcond=None)
                prediction = float(np.array(bank.queries[step].features) @ weights)
                result = asdict(evaluate_response(format(prediction, ".17g"), truth(stream, step), 1))
                record = {"rank": int(rank), "condition": float(singular[0] / singular[-1]),
                          "corrupted": sum(key in corrupted[stream] for key in ids),
                          "gemini": json.loads(row["result_json"]), "least_squares": result}
                for key in ("all", stream, "identical_prompt" if same else "changed_prompt"):
                    groups[key, slot.arm].append(record)
        need(file_hash(journal) == before, "Journal changed during replay")
    summary = {}
    for (group, arm), values in sorted(groups.items()):
        summary.setdefault(group, {})[arm] = summarize(values)
    print(json.dumps({"phase": "A", "scope": "Retrospective Phase 8.4 reader ablation",
                      "journal_sha256": before, "replayed_predictions": 200,
                      "aggregate_charged_attempts": audit["aggregate_charged_attempts"],
                      "model_requests_added": 0, "groups": summary}, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
