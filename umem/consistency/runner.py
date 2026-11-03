"""Balanced scheduling, scientific execution, and independent replay."""
from contextlib import closing
from dataclasses import asdict, dataclass
import json
import sqlite3

from ..config import DecodingConfig
from ..evaluator import evaluate_response
from ..prompts import render_prompt
from ..provider import InferenceRequest, ProviderFailure
from ..retrieval import nearest_selection
from .accounting import JOURNAL, PermanentStop, QuotaPause, need
from .accounting_audit import audit_journal
from .preparation import canonical, digest
from .selector import ConsistencySelector


@dataclass(frozen=True)
class Slot:
    run_id: str
    stream: str
    arm: str
    step: int


def schedule(config, stage):
    spec = config["stages"][stage]
    streams = spec["streams"]
    slots = []
    for step in range(spec["evaluated_queries"]):
        offset = step % len(streams)
        ordered = streams[offset:] + streams[:offset]
        arms = config["arms"][::-1] if step % 2 else config["arms"]
        for stream in ordered:
            for arm in arms:
                run = config["run_id_format"].format(
                    experiment_id=config["experiment_id"], stage=stage, stream_id=stream, arm=arm)
                slots.append(Slot(run, stream, arm, step))
    return tuple(slots)


class ScientificInputs:
    def __init__(self, config, public):
        self.config = config
        self.public = public
        self.selectors = {}

    def request(self, slot):
        stream = self.public(slot.stream)
        query = stream.queries[slot.step]
        audit = None
        if slot.arm == "similarity":
            selection = nearest_selection(query, stream.bank, 6)
        else:
            if slot.stream not in self.selectors:
                self.selectors[slot.stream] = ConsistencySelector(stream.bank)
            selector = self.selectors[slot.stream]
            audit = selector.audit
            selection = selector.select(query)
        rendered = render_prompt(query, stream.bank, selection, input_decimals=stream.input_decimals)
        runtime = self.config["runtime"]
        request = InferenceRequest(rendered.text, DecodingConfig(**self.config["decoding"]),
                                   runtime["thinking_budget"], runtime["thinking_level"])
        context = {"fallback": audit.fallback if audit else False,
                   "selected_ids": [entry.memory_id for entry in rendered.selection.entries],
                   "mask_sha256": digest(asdict(audit)) if audit else None}
        return request, context


def run_stage(journal, stage, inputs, truth, provider_factory):
    """Run the earliest outstanding slot until completion, pause, or stop."""
    provider = None
    try:
        if stage == "confirmation":
            need(journal.db.execute("SELECT confirmation_json FROM control").fetchone()[0] is not None,
                 "Confirmation requires the audited development decision")
        for slot in schedule(journal.config, stage):
            row = journal.episode(slot.run_id, slot.step)
            if row is not None and row["result_json"] is not None:
                continue
            request, context = inputs.request(slot)
            journal.prepare_episode(slot.run_id, slot.step, request, context=context)
            saved = journal.saved_response(slot.run_id, slot.step)
            if saved is None:
                attempt = journal.reserve(slot.run_id, slot.step)
                if provider is None:
                    try:
                        provider = provider_factory()
                    except (OSError, ValueError):
                        journal.stop("access_unavailable")
                        raise PermanentStop("access_unavailable") from None
                    need(provider.namespace == journal.namespace
                         and provider.is_mock == (journal.authority.mode == "mock"), "Provider identity differs")
                ticket = journal.dispatch(attempt)
                try:
                    response = provider.generate(request, ticket)
                except ProviderFailure as failure:
                    journal.fail(attempt, failure.category, failure.retry_after)
                    # The next invocation revisits this slot and applies its durable backoff.
                    return {"status": "retry_pending", "reason": failure.category.value,
                            "wake": journal.db.execute("SELECT retry_at FROM attempts WHERE attempt_id=?",
                                                       (attempt,)).fetchone()[0]}
                journal.fault("after_provider_return")
                journal.save_response(attempt, response)
                saved = journal.saved_response(slot.run_id, slot.step)
            result = evaluate_response(saved.response.text, truth(slot.stream, slot.step), 1)
            journal.commit(slot.run_id, slot.step, result)
        return {"status": "completed"}
    except QuotaPause as pause:
        return {"status": "paused", "reason": pause.reason, "wake": pause.wake}
    except PermanentStop as stop:
        return {"status": "stopped", "reason": str(stop)}
    finally:
        if provider is not None and hasattr(provider, "close"):
            provider.close()


def replay(authority, inputs, truth):
    """Rebuild the committed prefix from public selections and evaluator scores."""
    report = audit_journal(authority)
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
