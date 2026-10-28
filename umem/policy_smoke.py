"""Deterministic offline policy fixtures, not an inference runner or experiment."""

import argparse
from collections import Counter
from dataclasses import asdict, dataclass, replace
import json
from pathlib import Path
import sys

from .benchmark import Family
from .budget import open_project_ledger
from .config import Stage, load_config
from .contracts import Eligibility, EventKind, Memory, MemoryBank, Query, Role
from .evaluation_contracts import QueryTruth
from .evaluator import evaluate_response
from .phase0 import ROOT, atomic_json, deny_network
from .policies import POLICIES, PolicyKind, make_policy
from .policies.core import exposures
from .policies.state_io import state_from_json, state_to_json, selection_from_json, selection_to_json
from .prompts import render_prompt
from .stream_io import load_evaluator_bundle


@dataclass
class DeterministicMockProvider:
    """Scripted text responses prepared by a fixture; makes no network calls."""
    responses: tuple[str, ...]
    calls: int = 0

    def predict(self, prompt: str, step_id: int) -> str:
        if type(prompt) is not str or step_id != self.calls or self.calls >= len(self.responses):
            raise ValueError("Mock response requested out of order")
        response = self.responses[self.calls]
        self.calls += 1
        return response


def replay(policy, bank, queries, truth, responses, input_decimals=3, *, checkpoint=False):
    if len(queries) != len(truth) or len(queries) != len(responses) or not queries:
        raise ValueError("Inconsistent mock fixture")
    state = policy.initialize(bank, queries[0].stream_id)
    provider = DeterministicMockProvider(tuple(responses))
    trace, all_events = [], []
    for query, target in zip(queries, truth):
        selection = policy.select(query, bank, state)
        rendered = render_prompt(query, bank, selection, input_decimals=input_decimals,
                                 retrieval_count=policy.retrieval_count, allow_no_memory=policy.kind is PolicyKind.NO_MEMORY)
        if checkpoint:
            selection = selection_from_json(selection_to_json(rendered.selection))
            state = state_from_json(state_to_json(state))
        else:
            selection = rendered.selection
        response = provider.predict(rendered.text, query.step_id)
        result = evaluate_response(response, target, 1.0)
        update = policy.observe(selection, result.observed_feedback, state)
        if len(selection.entries) != (0 if policy.kind is PolicyKind.NO_MEMORY else policy.retrieval_count):
            raise AssertionError("Demonstration count drift")
        if sum(e.role is Role.PROBATION for e in selection.entries) > 1:
            raise AssertionError("Multiple probation slots")
        trace.append({"step_id": query.step_id, "prompt_sha256": rendered.sha256,
                      "selected_ids": [e.memory_id for e in selection.entries],
                      "probation_ids": [e.memory_id for e in selection.entries if e.role is Role.PROBATION],
                      "observed_success": result.observed_feedback.success,
                      "active_count": sum(e.eligibility is Eligibility.ACTIVE for e in update.state.evidence),
                      "events": [asdict(e) for e in update.events]})
        all_events.extend(update.events)
        state = update.state
    return state, tuple(all_events), {"policy": policy.kind.value, "mock_responses": provider.calls,
        "event_counts": dict(Counter(e.kind.value for e in all_events)), "trace": trace,
        "final_state": json.loads(state_to_json(state)),
        "scientific_interpretation": "Scripted state-machine verification only; no LLM performance inference"}


def fixture_bank():
    return MemoryBank(tuple(Memory(f"m-{i:02d}", (1.0, float(i)/100), 0.0) for i in range(7)))


def fixture(name, outcomes, *, opposite_after=None):
    queries = tuple(Query(name, i, (-1.0, 0.0) if opposite_after is not None and i >= opposite_after else (1.0, 0.0))
                    for i in range(len(outcomes)))
    truth = tuple(QueryTruth(name, i, 0.0, False) for i in range(len(outcomes)))
    responses = tuple("0" if success else "3" for success in outcomes)
    return queries, truth, responses


def run_offline_checks(root: Path, config_path: Path) -> dict:
    config = load_config(config_path)
    if config.stage is not Stage.OFFLINE:
        raise ValueError("Policy verification requires offline configuration")
    checks, scenarios = {}, {}
    bank = fixture_bank()
    # Zero utility isolates state transitions in seven-entry fixtures. These are
    # test settings; actual development integration below uses configured defaults.
    isolated = replace(config.policy, candidate_pool_size=7, reconsider_nearest=7, utility_weight=0)
    with open_project_ledger(root, config.budget) as ledger:
        before = ledger.summary()
        query, truth, responses = fixture("fixture-recovery", [False]*4+[True]*6)
        recovered = {}
        for kind in POLICIES:
            policy = make_policy(kind, isolated, 6, config.seeds.policy)
            state, events, report = replay(policy, bank, query, truth, responses, checkpoint=True)
            scenarios[f"recovery:{kind.value}"] = report
            recovered[kind] = (state, events)
        state, events = recovered[PolicyKind.REVERSIBLE]
        checks["suppression_then_restoration"] = any(e.kind is EventKind.SUPPRESSED for e in events) and any(e.kind is EventKind.RESTORED for e in events)
        checks["fresh_epoch_and_archived_old_evidence"] = len(state.archived_epochs) == 1 and next(e for e in state.evidence if e.memory_id == "m-00").epoch == 1
        checks["deletion_never_restores"] = any(e.eligibility is Eligibility.DELETED for e in recovered[PolicyKind.HISTORY_DELETE][0].evidence) and not any(e.kind is EventKind.RESTORED for e in recovered[PolicyKind.HISTORY_DELETE][1])
        ablated = make_policy(PolicyKind.REVERSIBLE, isolated, 6, config.seeds.policy, reconsideration_enabled=False)
        state, events, report = replay(ablated, bank, query, truth, responses, checkpoint=True)
        scenarios["recovery:no_reconsideration"] = report
        checks["no_reconsideration_ablation_preserves_suppression"] = any(e.eligibility is Eligibility.SUPPRESSED for e in state.evidence) and not any(e.kind is EventKind.RESTORED for e in events)
        for name, outcomes, opposite in (("single-failure", [False], None),
                                        ("persistent-failure", [False]*20, None),
                                        ("irrelevant-suppressed", [False]*4+[True]*6, 4),
                                        ("repeated-suppression", [False]*4+[True]*6+[False]*4, None)):
            settings = replace(isolated, reconsider_nearest=1) if opposite is not None else isolated
            policy = make_policy(PolicyKind.REVERSIBLE, settings, 6, config.seeds.policy)
            state, events, report = replay(policy, bank, *fixture("fixture-"+name, outcomes, opposite_after=opposite), checkpoint=True)
            scenarios[name] = report
            if name == "single-failure":
                checks["single_failure_does_not_suppress"] = not any(e.kind is EventKind.SUPPRESSED for e in events)
            elif name == "persistent-failure":
                checks["persistent_bad_feedback_does_not_restore"] = not any(e.kind is EventKind.RESTORED for e in events)
            elif name == "irrelevant-suppressed":
                item = next(e for e in state.evidence if e.memory_id == "m-00")
                checks["no_relevant_opportunities_not_counted_as_failed_probation"] = item.eligibility is Eligibility.SUPPRESSED and item.relevant_opportunities == 0 and item.probation_successes+item.probation_failures == 0
            else:
                checks["restored_memory_can_be_suppressed_again"] = any(e.kind is EventKind.SUPPRESSED and e.before.epoch == 1 for e in events)
        checks["six_active_memory_floor"] = all(row["active_count"] >= 6 for report in scenarios.values() for row in report["trace"])
        # Exercise every implementation on the public Phase 1 development data.
        # The fixture produces its answers from hidden targets deliberately;
        # it tests routing, not any predictive ability of a model.
        stream = load_evaluator_bundle(root, Family.DEVELOPMENT, 0)
        scripted = tuple(repr(t.target if t.step_id % 5 >= 2 else t.target+3) for t in stream.evaluator.queries)
        integration = {}
        for kind in POLICIES:
            policy = make_policy(kind, config.policy, config.benchmark.retrieval_count, config.seeds.policy)
            state, events, report = replay(policy, stream.public.bank, stream.public.queries, stream.evaluator.queries,
                                           scripted, stream.public.input_decimals, checkpoint=True)
            integration[kind.value] = report
        checks["all_six_policies_complete_development_fixture"] = all(report["mock_responses"] == 50 for report in integration.values())
        after = ledger.summary()
    checks["no_request_budget_change"] = before == after
    if not all(checks.values()):
        raise AssertionError("An offline policy behavior check failed")
    return {"phase": 2, "mode": "offline-mock", "checks": checks,
            "scenarios": scenarios, "development_integration": integration,
            "gemini_attempts_added": after.reserved_units-before.reserved_units,
            "gemini_dispatches_added": after.dispatched_attempts-before.dispatched_attempts,
            "budget": asdict(after), "inference_executed": False, "scientific_performance_claims": False}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=ROOT / "configs/phase0.json")
    args = parser.parse_args()
    sys.addaudithook(deny_network)
    try:
        if Path(sys.prefix).resolve() != (ROOT / ".venv").resolve():
            raise ValueError("Use the isolated project environment")
        report = run_offline_checks(ROOT, args.config)
        atomic_json(ROOT / "reports/phase2_offline.json", report)
    except (ValueError, RuntimeError, OSError, AssertionError):
        print("Offline policy verification failed; inspect policy tests/configuration and retained development artifacts.", file=sys.stderr)
        return 1
    print(json.dumps({"phase2": "passed", "checks": report["checks"], "budget": report["budget"],
                      "inference_executed": False, "report": "reports/phase2_offline.json"}, sort_keys=True))
    return 0
