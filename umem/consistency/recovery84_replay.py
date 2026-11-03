"""Scientific replay using the timestamp recovery audit."""
from contextlib import closing
from dataclasses import asdict
import json
import sqlite3
from ..evaluator import evaluate_response
from .accounting import JOURNAL, need
from .preparation import canonical
from .recovery84_audit import audit_journal
from .runner import schedule

def replay(authority, inputs, truth, amendment):
    """Rebuild the committed prefix from public selections and evaluator scores."""
    report = audit_journal(authority, amendment)
    need(report["integrity_passed"], "Accounting audit failed")
    with closing(sqlite3.connect((authority.root / JOURNAL).as_uri() + "?mode=ro", uri=True)) as db:
        db.row_factory = sqlite3.Row
        db.execute("BEGIN")
        slots = schedule(inputs.config, "development") + schedule(inputs.config, "confirmation")
        rows = {(row["run_id"], row["step"]): row for row in db.execute("SELECT * FROM episodes")}
        committed = report["committed_predictions"]
        need(committed <= len(rows) <= committed + 1, "More than one unfinished slot")
        need(set(rows) == {(s.run_id, s.step) for s in slots[:len(rows)]}, "Prepared slots differ from the schedule prefix")
        for kind, count in (("episode", len(rows)), ("commit", committed)):
            ordered = [json.loads(row[0]) for row in db.execute(
                "SELECT payload_json FROM events WHERE kind=? ORDER BY seq", (kind,))]
            need([(row["run_id"], row["step"]) for row in ordered] ==
                 [(s.run_id, s.step) for s in slots[:count]], "Event order differs from the schedule")
        for ordinal, slot in enumerate(slots[:len(rows)]):
            row = rows[slot.run_id, slot.step]
            request, context = inputs.request(slot)
            need(row["request_json"] == canonical(asdict(request)) and row["context_json"] == canonical(context),
                 "Replay selection or prompt differs")
            need((row["result_json"] is not None) == (ordinal < committed), "Committed slots differ from the prefix")
            if ordinal < committed:
                response = db.execute("SELECT response_json FROM responses WHERE attempt_id=?",
                                      (row["response_attempt"],)).fetchone()
                result = evaluate_response(json.loads(response[0])["text"], truth(slot.stream, slot.step), 1)
                need(row["result_json"] == canonical(asdict(result)), "Replay evaluator score differs")
    return {**report, "scientific_truth_rescore_included": True,
            "development_committed": min(committed, 200),
            "confirmation_committed": max(0, committed - 200)}
