from dataclasses import asdict, replace
from decimal import Decimal
import importlib.util
import json
from pathlib import Path

import pytest

from umem.budget import AttemptStatus, BudgetExceeded, BudgetLedger, ErrorCategory
from umem.config import BudgetConfig, Stage
from umem.feasibility import (CANDIDATES, CONDITIONS, ProbeSession, analyze, design, probes, write_report)
from umem.provider import GeminiProvider, MockProvider, ProviderFailure, ProviderResponse, _quota_evidence, key_matches_masked_suffix
from umem.runtime import Quotas, RuntimeConfig

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("feasibility_cli", ROOT / "scripts/check_feasibility.py")
cli = importlib.util.module_from_spec(spec)
spec.loader.exec_module(cli)


@pytest.fixture
def setup(tmp_path):
    ledger = BudgetLedger(tmp_path / "ledger.sqlite3", BudgetConfig(3000, 40, 500))
    provider = MockProvider((ProviderResponse("7", 8, 1, 0, 9),))
    clock = [1000.]
    session = ProbeSession(ledger, provider, design(ROOT), now=lambda: clock[0])
    yield session, clock, tmp_path
    ledger.close()


def test_development_design_has_fixed_pairs_and_no_truth_in_prompts():
    plan = design(ROOT)
    assert plan == design(ROOT)
    assert len(plan["comparisons"]) == 18
    for step in range(6):
        groups = {p.condition: p for p in probes(plan, "comparisons") if p.query_step == step}
        assert set(groups) == set(CONDITIONS)
        assert groups["clean"].selected_ids == groups["corrupted"].selected_ids
        assert len(groups["clean"].selected_ids) == 6 and not groups["no_memory"].selected_ids
        assert len({p.target for p in groups.values()}) == 1
        assert "weights" not in groups["clean"].prompt and "target" not in groups["clean"].prompt
    assert any(p["changed_examples"] for p in plan["comparisons"] if p["condition"] == "corrupted")
    assert all(v is None for v in plan["actual_project_quotas"].values())


def test_call_persists_once_reuses_response_and_paces_across_models(setup):
    session, clock, _ = setup
    basic = probes(session.plan, "basics")
    result = session.call(CANDIDATES[0], basic[0])
    assert result["status"] == "succeeded"
    assert session.call(CANDIDATES[0], basic[0])["reused"]
    assert session.call(CANDIDATES[1], basic[0])["status"] == "paused"
    assert session.ledger.summary().reserved_units == session.provider.calls == 1
    clock[0] += 60
    assert session.call(CANDIDATES[0], basic[1])["status"] == "succeeded"
    assert session.ledger.summary().reserved_units == session.provider.calls == 2


def test_changed_probe_and_unlisted_model_rejected_before_reserving(setup):
    session, _, _ = setup
    probe = probes(session.plan, "basics")[0]
    with pytest.raises(ValueError):
        session.call("gemini-not-listed", probe)
    with pytest.raises(ValueError):
        session.call(CANDIDATES[0], replace(probe, prompt="modified"))
    assert session.ledger.summary().reserved_units == 0


def test_verified_quota_overlay_logs_schedule_change_without_resetting_plan_or_budget(setup):
    session, clock, _ = setup
    basic = probes(session.plan, "basics")
    session.call(CANDIDATES[0], basic[0])
    verified = Quotas(CANDIDATES[0], "2026-10-28T08:00:00+00:00", 15, 250000, 500, True, "ai_studio")
    resumed = ProbeSession(session.ledger, session.provider, session.plan, now=lambda: clock[0], verified_quotas=verified)
    assert resumed.identity == session.identity and resumed.controls.requests_per_minute == 5
    assert resumed.controls.requests_per_day == 40
    assert resumed.call(CANDIDATES[0], basic[0])["reused"]
    clock[0] += 11
    assert resumed.call(CANDIDATES[0], basic[1])["status"] == "paused"
    clock[0] += 1
    assert resumed.call(CANDIDATES[0], basic[1])["status"] == "succeeded"
    assert resumed.ledger.summary().reserved_units == 2
    history = resumed.ledger.db.execute("SELECT * FROM feasibility_controls ORDER BY rowid").fetchall()
    assert len(history) == 2 and history[1]["after_reserved_units"] == 1
    with pytest.raises(ValueError):
        resumed.call(CANDIDATES[1], basic[0])
    with pytest.raises(ValueError):
        ProbeSession(session.ledger, session.provider, session.plan, verified_quotas=replace(verified, source="unverified"))


def test_access_failure_is_charged_once_and_no_task_score_is_invented(setup):
    session, _, root = setup
    session.provider = MockProvider((ProviderFailure(ErrorCategory.PERMISSION, status_code=403),))
    probe = probes(session.plan, "basics")[0]
    assert session.call(CANDIDATES[0], probe)["status"] == "failed"
    assert session.call(CANDIDATES[0], probe)["status"] == "failed"
    result = write_report(root, session)
    assert result["successful_inferences"] == 0 and result["valid_output_rate"] is None
    assert result["decision"] == "stop_live_experiments"
    assert result["token_usage"]["input_tokens"] == {"known_sum": 0, "unknown_attempts": 1}
    assert not result["scores"] and cli.next_probe(session) is None
    assert session.ledger.summary().dispatched_attempts == session.provider.calls == 1


def test_only_missing_model_or_explicit_zero_quota_allows_next_candidate(setup):
    session, _, _ = setup
    session.provider = MockProvider((ProviderFailure(ErrorCategory.QUOTA_UNKNOWN, status_code=429,
                                                    quota_evidence=(("RequestsPerDay", 0),)),))
    session.call(CANDIDATES[0], probes(session.plan, "basics")[0])
    assert cli.next_probe(session)[0] == CANDIDATES[1]


@pytest.mark.parametrize("category,code", [(ErrorCategory.DAILY_QUOTA,429), (ErrorCategory.THROTTLED,429),
                                         (ErrorCategory.TRANSIENT,503), (ErrorCategory.NETWORK,None)])
def test_other_access_failures_stop_without_model_hopping(setup, category, code):
    session, _, _ = setup
    session.provider = MockProvider((ProviderFailure(category, status_code=code),))
    session.call(CANDIDATES[0], probes(session.plan, "basics")[0])
    assert cli.next_probe(session) is None


def test_crash_after_return_is_ambiguous_and_never_automatically_replayed(setup, monkeypatch):
    session, _, _ = setup
    probe = probes(session.plan, "basics")[0]
    original = session.store.save_response
    def crash(*_):
        raise RuntimeError("synthetic crash")
    monkeypatch.setattr(session.store, "save_response", crash)
    with pytest.raises(RuntimeError):
        session.call(CANDIDATES[0], probe)
    assert cli.next_probe(session) == (CANDIDATES[0], probe)
    monkeypatch.setattr(session.store, "save_response", original)
    assert session.call(CANDIDATES[0], probe)["status"] == "ambiguous"
    assert session.ledger.summary().reserved_units == session.provider.calls == 1


def test_reserved_attempt_is_reused_after_restart(setup, monkeypatch):
    session, _, _ = setup
    probe = probes(session.plan, "basics")[0]
    original = session.store.dispatch
    def crash(*_):
        raise RuntimeError("synthetic pre-dispatch crash")
    monkeypatch.setattr(session.store, "dispatch", crash)
    with pytest.raises(RuntimeError):
        session.call(CANDIDATES[0], probe)
    assert session.ledger.summary().reserved_units == 1 and session.provider.calls == 0
    monkeypatch.setattr(session.store, "dispatch", original)
    assert session.call(CANDIDATES[0], probe)["status"] == "succeeded"
    assert session.ledger.summary().reserved_units == session.provider.calls == 1


def test_report_only_does_not_construct_provider_or_read_key(tmp_path, monkeypatch):
    import shutil
    (tmp_path / "configs").mkdir()
    shutil.copyfile(ROOT / "configs/phase0.json", tmp_path / "configs/phase0.json")
    monkeypatch.setattr(cli, "ROOT", tmp_path)
    original_design = cli.design
    monkeypatch.setattr(cli, "design", lambda _: original_design(ROOT))
    def forbidden(*_, **__):
        raise AssertionError("Report-only must not read a key or construct a provider")
    monkeypatch.setattr(cli, "GeminiProvider", forbidden)
    monkeypatch.setattr(cli.sys, "argv", ["check_feasibility.py", "--report-only", "--live"])
    assert cli.main() == 0
    result = json.loads((tmp_path / "reports/phase4_verification.json").read_text())
    assert result["budget"]["dispatched_attempts"] == 0 and result["attempts"] == []


def test_cumulative_budget_cannot_reset_with_new_plan_or_model(setup):
    session, clock, _ = setup
    # Even feasibility calls after prior work must obey cumulative 40 ceiling.
    session.ledger.register_run("previous", Stage.FEASIBILITY, "a"*64, CANDIDATES[0])
    for i in range(40):
        session.ledger.reserve("previous", f"{i:064x}")
    with pytest.raises(BudgetExceeded):
        session.call(CANDIDATES[1], probes(session.plan, "basics")[0])
    assert session.provider.calls == 0 and session.ledger.summary().reserved_units == 40


def synthetic_records(plan, predictor):
    return [{"model": CANDIDATES[0], "label": p.label, "response": asdict(ProviderResponse(str(predictor(p)), 10, 2, 0, 12))}
            for section in ("basics", "comparisons") for p in probes(plan, section)]


def test_gate_requires_useful_clean_signal_and_corruption_sensitivity():
    plan = design(ROOT)
    records = synthetic_records(plan, lambda p: p.target if p.condition in ("basic", "clean") else p.target+3)
    result = analyze(plan, records)
    assert result["decision"] == "proceed_to_pilot" and result["comparison_complete"]
    assert result["paired_mean_error_delta_vs_clean"] == {"no_memory": 3., "corrupted": 3.}
    # Pure threshold changes cannot establish a memory effect.
    same = analyze(plan, synthetic_records(plan, lambda p: p.target))
    assert same["decision"] == "stop_live_experiments" and same["development_adjustment"] is not None
    assert same["still_at_floor_or_ceiling"] and not same["memory_effect_pass"]


def test_floor_adjustment_is_single_prespecified_rescore_and_keeps_original_scores():
    plan = design(ROOT)
    records = synthetic_records(plan, lambda p: p.target if p.condition == "basic" else p.target + (1.5 if p.condition == "clean" else 4))
    result = analyze(plan, records)
    assert result["effective_tolerance"] == 2
    assert result["conditions"]["clean"]["successes_at_baseline"] == 0
    assert result["conditions"]["clean"]["successes_at_effective_tolerance"] == 6
    assert result["decision"] == "proceed_to_pilot"
    assert len(records) == 21


def test_invalid_numeric_output_fails_gate_and_usage_unknown_is_not_zero():
    plan = design(ROOT)
    records = synthetic_records(plan, lambda p: "not a number" if p.condition == "clean" else p.target)
    records[0]["response"]["thinking_tokens"] = None
    result = analyze(plan, records)
    assert result["valid_output_rate"] < .95 and result["decision"] == "stop_live_experiments"
    assert result["conditions"]["clean"]["mean_absolute_error"] is None
    assert result["token_usage"]["thinking_tokens"]["unknown_attempts"] == 1


def test_effective_success_counts_preserve_exact_decimal_tolerance_boundary():
    plan = design(ROOT)
    def prediction(p):
        if p.condition == "basic" or p.label == "query-0-clean":
            return p.target
        return Decimal(repr(p.target)) + Decimal("1.0000000000000001")
    result = analyze(plan, synthetic_records(plan, prediction))
    assert result["development_adjustment"] is None
    assert result["conditions"]["no_memory"]["successes_at_baseline"] == 0
    assert result["conditions"]["no_memory"]["successes_at_effective_tolerance"] == 0


def test_sanitized_quota_evidence_rejects_server_message_and_key_material():
    raw = {"error": {"message": "private server content", "details": [{"violations": [
        {"quotaId": "GenerateRequestsPerDay-FreeTier", "quotaValue": "0", "quotaDimensions": {"private": "secret"}},
        {"quotaId": "AIza"+"x"*35, "quotaValue": "9"},
        {"quotaId": "unexpected whitespace", "quotaValue": "4"}]}]}}
    assert _quota_evidence(raw) == (("GenerateRequestsPerDay-FreeTier", 0),)
    with pytest.raises(ValueError):
        ProviderFailure(ErrorCategory.QUOTA_UNKNOWN, quota_evidence=(("AIza"+"x"*35, 0),))


def test_real_sdk_probe_records_only_sanitized_error_and_one_metered_http_call(setup):
    import httpx
    session, _, root = setup
    secret = "AIza"+"x"*31+"test"
    path = root / "synthetic-key"
    path.write_text(secret); path.chmod(0o600)
    assert key_matches_masked_suffix(path, "test") and not key_matches_masked_suffix(path, "nope")
    calls = []
    def handler(request):
        calls.append(request)
        return httpx.Response(429, json={"error":{"code":429,"status":"RESOURCE_EXHAUSTED",
            "message": "synthetic secret: "+secret, "details":[{"@type":"type.googleapis.com/google.rpc.QuotaFailure",
            "violations":[{"quotaId":"GenerateRequestsPerDay-FreeTier", "quotaValue":"0"}]}]}})
    provider = GeminiProvider(path, RuntimeConfig(), httpx_client=httpx.Client(transport=httpx.MockTransport(handler)))
    try:
        real = ProbeSession(session.ledger, provider, session.plan, now=session.now)
        result = real.call(CANDIDATES[0], probes(real.plan, "basics")[0])
        assert result["failure"]["quota_evidence"] == (("GenerateRequestsPerDay-FreeTier",0),)
        assert result["failure"]["status_code"] == 429
        assert len(calls) == real.ledger.summary().dispatched_attempts == 1
        report = write_report(root, real)
        assert secret not in json.dumps(report) and secret not in "\n".join(real.ledger.db.iterdump())
    finally:
        provider.close()
