"""Scientific runner verification with previously seen streams and synthetic responses."""
from dataclasses import replace
from tempfile import TemporaryDirectory
from pathlib import Path

from ..benchmark import Family
from ..budget import ErrorCategory
from ..provider import ProviderFailure, ProviderResponse
from .accounting import ExtensionJournal, load_authority
from .accounting_mock import MockClock, create_mock_workspace
from .execution_freeze import generate, stream_ids
from .preparation import require
from .runner import ScientificInputs, replay, run_stage, schedule


class InjectedCrash(RuntimeError):
    pass


def full_mock(config):
    streams = {}
    truths = {}
    for offset, name in enumerate(stream_ids(config)):
        data = generate(config, Family.DEVELOPMENT, 100 + offset)
        streams[name] = replace(data.public, stream_id=name, family=Family(name.split("-")[0]),
                                queries=tuple(replace(q, stream_id=name) for q in data.public.queries))
        truths[name] = tuple(replace(q, stream_id=name) for q in data.evaluator.queries)

    def truth(stream, step):
        return truths[stream][step]

    inputs = ScientificInputs(config, streams.__getitem__)
    outputs = {}
    for stage in ("development", "confirmation"):
        slots = schedule(config, stage)
        require(len(slots) == (200 if stage == "development" else 600), "Mock schedule size differs")
        for slot in slots:
            request, _ = inputs.request(slot)
            target = truth(slot.stream, slot.step).target
            if slot.arm == "similarity":
                outputs.setdefault(request.prompt, repr(target + 3))
            else:
                outputs[request.prompt] = repr(target)
    first = inputs.request(schedule(config, "development")[0])[0].prompt
    outputs[first] = "invalid fixture output"

    class FixtureProvider:
        namespace = "mock:phase83-scientific"
        is_mock = True

        def __init__(self):
            self.calls = 0

        def generate(self, request, ticket):
            ticket.consume(request, self.namespace)
            self.calls += 1
            if self.calls == 1:
                raise ProviderFailure(ErrorCategory.DAILY_QUOTA)
            if self.calls == 3:
                raise ProviderFailure(ErrorCategory.TIMEOUT)
            return ProviderResponse(outputs[request.prompt], input_tokens=4, output_tokens=1)

    provider = FixtureProvider()
    clock = MockClock()
    crashes = []
    pauses = []

    def fault(point):
        if point == "after_response_persist" and not crashes:
            crashes.append(point)
            raise InjectedCrash(point)

    with TemporaryDirectory(prefix="phase83-mock-") as directory:
        root = create_mock_workspace(Path(directory), config, provider.namespace)
        authority = load_authority(root, provider.namespace, mock=True)
        for stage in ("development", "confirmation"):
            for _ in range(3000):
                outcome = {}
                with ExtensionJournal(authority, now=clock, fault=fault) as journal:
                    while True:
                        try:
                            outcome = run_stage(journal, stage, inputs, truth, lambda: provider)
                        except InjectedCrash:
                            break
                        if outcome["status"] == "completed":
                            break
                        require(outcome["status"] in {"paused", "retry_pending"}, "Synthetic stage stopped")
                        if outcome["reason"] not in pauses:
                            pauses.append(outcome["reason"])
                        clock.value = outcome["wake"]
                        if outcome["reason"] == "provider_daily_quota":
                            break
                    if outcome.get("status") == "completed":
                        audited = replay(authority, ScientificInputs(config, streams.__getitem__), truth)
                        if stage == "development":
                            journal.authorize_confirmation()
                        break
            else:
                raise RuntimeError("Mock restart limit reached")
        require(audited["coverage_complete"] and audited["committed_predictions"] == 800
                and audited["extension_charged_attempts"] == provider.calls
                and audited["cache_reuses"] > 0 and audited["unresolved_attempts"] == 0
                and crashes and "provider_daily_quota" in pauses and "timeout" in pauses,
                "Full scientific mock audit failed")
        with ExtensionJournal(authority, now=clock) as journal:
            invalid = journal.db.execute(
                "SELECT COUNT(*) FROM episodes WHERE json_extract(result_json,'$.parse_error') IS NOT NULL").fetchone()[0]
        require(invalid > 0, "Invalid fixture responses were not retained")
        return {**audited, "mock_calls": provider.calls, "invalid_predictions": invalid,
                "crash_points": crashes, "pause_reasons": pauses, "model_requests_added": 0,
                "fixture": "Seen development 100–104, relabeled in memory with synthetic responses"}
