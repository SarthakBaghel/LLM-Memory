from dataclasses import asdict, replace
from decimal import Decimal
import importlib.util
import json
from pathlib import Path
import time

import httpx
import pytest

from umem.budget import AttemptStatus, BudgetExceeded, BudgetLedger, ErrorCategory, LedgerError
from umem.config import BudgetConfig, DecodingConfig, Stage, canonical_json, validate_model
from umem.provider import GeminiProvider, InferenceRequest, MockProvider, ProviderFailure, ProviderResponse
from umem.recovery import MODELS, RecoverySession, analyze_recovery, recovery_design, request_for
from umem.runtime import Quotas, RuntimeConfig

ROOT = Path(__file__).resolve().parents[1]


def plan():
    quotas = {m: Quotas(m, "2026-10-28T00:00:00+00:00", 30, 250000, 14400, True, "ai_studio") for m in MODELS}
    return recovery_design(ROOT, quotas)


def response(text="0", **kwargs):
    return ProviderResponse(text, input_tokens=50, output_tokens=5, thinking_tokens=100,
                            total_tokens=155, latency_ms=500, finish_reason="STOP", **kwargs)


@pytest.fixture
def factory(tmp_path):
    opened = []
    def build(outcomes=None, *, provider=None, fault=lambda point: None):
        p = plan()
        if provider is None:
            if outcomes is None:
                outcomes = tuple(response(str(Decimal(repr(probe["target"])) + (0 if probe["condition"] == "clean" else 3))) for probe in p["probes"])
            provider = MockProvider(outcomes)
        ledger = BudgetLedger(tmp_path / f"ledger-{len(opened)}.sqlite3", BudgetConfig(3000,40,500))
        ledger.register_run("original", Stage.FEASIBILITY, "a"*64, MODELS[0])
        for i in range(21):
            attempt = ledger.reserve("original", f"{i:064x}")
            ledger.transition(attempt.attempt_id, AttemptStatus.DISPATCHED)
            ledger.transition(attempt.attempt_id, AttemptStatus.SUCCEEDED)
        clock = [time.time()+1000]
        session = RecoverySession(ledger, provider, p, now=lambda: clock[0], fault=fault)
        opened.append(ledger)
        return session, clock
    yield build
    for ledger in opened:
        ledger.close()


def finish(session, clock):
    for _ in range(80):
        probe = session.next_probe()
        if probe is None:
            return
        session.call(probe)
        clock[0] += 61
    raise AssertionError("Recovery did not terminate within bounded attempts")


def test_fixed_fresh_queries_conditions_and_only_supported_model_controls():
    p = plan()
    assert p == plan() and p["stream"] == "development-001"
    assert len(p["probes"]) == 18 and p["benchmark"]["dimension"] == 6
    assert {c["thinking_level"] for c in p["candidates"]} == {"medium", "high"}
    for i, nbad in enumerate((1,2,2)):
        group = [r for r in p["probes"] if r["query_step"] == i]
        assert len(group) == 6
        for condition in ("no_memory", "clean", "corrupted"):
            pair = [r for r in group if r["condition"] == condition]
            assert pair[0]["prompt"] == pair[1]["prompt"] and pair[0]["target"] == pair[1]["target"]
            assert all(r["changed_examples"] == (0 if condition == "no_memory" else nbad) for r in pair)
        examples = [r for r in group if r["condition"] != "no_memory"]
        assert len({tuple(r["selected_ids"]) for r in examples}) == 1
        assert all("weights" not in r["prompt"] and "target" not in r["prompt"] for r in group)


@pytest.mark.parametrize("name", ["gemma-4-31b-it", "models/gemma-4-26b-a4b-it", "gemini-3.5-flash-lite"])
def test_supported_model_ids(name):
    validate_model(name)


@pytest.mark.parametrize("name", ["gemma-arbitrary", "gemma-4-unknown-it", "https://example.com/key", "AIza"+"x"*35])
def test_other_model_ids_rejected(name):
    with pytest.raises(ValueError):
        validate_model(name)


def test_thinking_controls_validate_and_change_cache_identity_without_invalidating_legacy():
    import hashlib
    old = InferenceRequest("prompt", DecodingConfig(MODELS[0],0.,1024))
    old_payload = {"provider_namespace":"test", "prompt":"prompt", "decoding":asdict(old.decoding), "thinking_budget":None}
    assert old.fingerprint("test") == hashlib.sha256(canonical_json(old_payload).encode()).hexdigest()
    new = replace(old, thinking_level="medium")
    assert new.fingerprint("test") != old.fingerprint("test")
    with pytest.raises(ValueError):
        replace(new, thinking_budget=128)
    with pytest.raises(ValueError):
        RuntimeConfig(thinking_budget=128,thinking_level="high")
    with pytest.raises(ValueError):
        replace(new, decoding=replace(new.decoding,model_id=MODELS[1]))
    with pytest.raises(ValueError):
        RuntimeConfig(thinking_level=[])


def test_complete_comparison_passes_and_restart_does_not_send_requests(factory):
    session, clock = factory()
    finish(session,clock)
    assert session.ledger.summary().reserved_units == 39 and session.provider.calls == 18
    result = analyze_recovery(session.plan, session.records())
    assert result["selected_model"] == MODELS[0] and all(c["passed"] for c in result["candidates"].values())
    assert all(c["valid_numeric_rate"] == 1. for c in result["candidates"].values())
    resumed = RecoverySession(session.ledger,session.provider,session.plan,now=lambda:clock[0])
    assert resumed.next_probe() is None
    assert resumed.call(session.plan["probes"][0])["reused"]
    assert resumed.provider.calls == 18


def test_one_shared_retry_across_both_models_and_no_more_than_40_total(factory):
    session,clock = factory((ProviderFailure(ErrorCategory.TRANSIENT,status_code=503),response(),
                              ProviderFailure(ErrorCategory.TRANSIENT,status_code=503),response()))
    finish(session,clock)
    assert session.retry_used() == 1
    assert len(session.attempts()) <= 19 and session.ledger.summary().reserved_units <= 40
    stops = session.db.execute("SELECT * FROM recovery_stops").fetchall()
    assert stops and stops[0]["model"] == MODELS[1]


def test_global_shared_ledger_cannot_be_reset_for_a_different_recovery_plan(factory):
    session,clock=factory()
    session.call(session.next_probe())
    changed=json.loads(json.dumps(session.plan));changed["runtime"]["timeout_seconds"]=45
    with pytest.raises(LedgerError):
        RecoverySession(session.ledger,session.provider,changed)
    session.plan["runtime"]["timeout_seconds"]=45
    with pytest.raises(LedgerError):
        session.call(session.next_probe())


def test_shared_cap_includes_other_attempts_before_recovery_dispatch(factory):
    session,clock=factory()
    for i in range(19):
        session.ledger.reserve("original",f"{100+i:064x}")
    with pytest.raises(BudgetExceeded):
        session.call(session.next_probe())
    assert session.provider.calls == 0 and session.ledger.summary().reserved_units == 40


def test_permission_failure_stops_both_candidates_and_never_scores_transport_as_task_error(factory):
    session,clock=factory((ProviderFailure(ErrorCategory.PERMISSION,status_code=403),))
    finish(session,clock)
    assert session.provider.calls == 1 and session.next_probe() is None
    result=analyze_recovery(session.plan,session.records())
    assert result["selected_model"] is None
    assert result["candidates"][MODELS[0]]["token_usage"]["total_tokens"]["unknown_attempts"]==1
    assert not result["candidates"][MODELS[0]]["scores"]


@pytest.mark.parametrize("point",["after_reservation","after_provider_return","after_response_persist"])
def test_crash_recovery_charges_reservations_ambiguity_and_saved_replay(factory,point):
    raised=[]
    def fault(actual):
        if actual==point and not raised:
            raised.append(True);raise RuntimeError("synthetic crash")
    session,clock=factory(fault=fault)
    with pytest.raises(RuntimeError):
        session.call(session.next_probe())
    clock[0]+=61
    finish(session,clock)
    expected=19 if point=="after_provider_return" else 18
    assert session.provider.calls==expected and session.ledger.summary().reserved_units==21+expected
    assert session.next_probe() is None


def test_pacing_is_persistent_across_models_and_restarts(factory):
    session,clock=factory()
    session.call(session.next_probe())
    resumed=RecoverySession(session.ledger,session.provider,session.plan,now=lambda:clock[0])
    paused=resumed.call(resumed.next_probe())
    assert paused["status"]=="paused" and paused["wake_at"]==clock[0]+20
    assert resumed.provider.calls==1


def test_gates_reject_floor_ceiling_invalid_answers_and_unknown_usage(factory):
    session,clock=factory((response("not a number"),))
    finish(session,clock)
    result=analyze_recovery(session.plan,session.records())
    assert result["selected_model"] is None and all(not c["gates"]["parse"] for c in result["candidates"].values())
    records=session.records()
    for r in records:
        p=next(p for p in session.plan["probes"] if p["probe_id"]==r["probe_id"])
        r["response"]["text"]=str(p["target"])
        r["response"]["total_tokens"]=None
    result=analyze_recovery(session.plan,records)
    assert result["selected_model"] is None
    assert all(not c["gates"]["not_floor_or_ceiling"] and not c["gates"]["manageable_usage_latency"] for c in result["candidates"].values())


def test_installed_sdk_serializes_gemma_and_gemini_thinking_and_counts_actual_http(factory,tmp_path):
    seen=[]
    def handler(request):
        seen.append((str(request.url),json.loads(request.content)))
        return httpx.Response(200,json={"candidates":[{"content":{"parts":[{"text":"hidden summary","thought":True},{"text":"0"}]},"finishReason":"STOP"}],
                                       "usageMetadata":{"promptTokenCount":100,"candidatesTokenCount":1,"thoughtsTokenCount":40,"totalTokenCount":141}})
    path=tmp_path/"synthetic-key";path.write_text("AIza"+"x"*35);path.chmod(0o600)
    provider=GeminiProvider(path,RuntimeConfig(timeout_seconds=60),httpx_client=httpx.Client(transport=httpx.MockTransport(handler)))
    try:
        session,clock=factory(provider=provider)
        for _ in range(2):
            session.call(session.next_probe());clock[0]+=21
        assert len(seen)==2 and session.ledger.summary().reserved_units==23
        assert MODELS[0] in seen[0][0] and MODELS[1] in seen[1][0]
        assert [r[1]["generationConfig"]["thinkingConfig"]["thinking_level"] for r in seen]==["MEDIUM","HIGH"]
        assert all(r[1]["generationConfig"]["maxOutputTokens"]==8192 for r in seen)
        assert all(r["response"]["text"]=="0" for r in session.records())
    finally:
        provider.close()
