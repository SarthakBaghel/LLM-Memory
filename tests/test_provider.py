from dataclasses import replace
import json
from pathlib import Path

import httpx
import pytest

from umem.budget import AttemptStatus, ErrorCategory, LedgerError
from umem.provider import (DispatchTicket, GeminiProvider, InferenceRequest, ProviderFailure,
                           ProviderResponse, _classify)
from umem.runtime import Quotas, RuntimeConfig
from tests.test_runner import BASE, build


def sdk_runner(tmp_path, handler):
    fake_key = "AIza"+"x"*35
    key_file = tmp_path/"synthetic-key"
    key_file.write_text(fake_key)
    key_file.chmod(0o600)
    client = httpx.Client(transport=httpx.MockTransport(handler), trust_env=False)
    runtime = RuntimeConfig()
    provider = GeminiProvider(key_file, runtime, httpx_client=client)
    quotas = Quotas("gemini-mock", "2026-10-28T00:00:00+00:00", 1000, 1000000, 1000, True, "ai_studio")
    runner, ledger = build(tmp_path, provider=provider, runtime=runtime, quotas=quotas)
    return runner, ledger, provider, fake_key


def test_real_sdk_is_exercised_with_mock_http_and_records_visible_output_and_usage(tmp_path):
    seen = []
    def handler(request):
        seen.append(json.loads(request.content))
        assert request.url.host == "generativelanguage.googleapis.com"
        assert request.headers["x-goog-api-key"] == "AIza"+"x"*35
        return httpx.Response(200, json={"candidates":[{"content":{"role":"model","parts":[
            {"text":"not a visible answer", "thought":True}, {"text":"0"}]},"finishReason":"STOP"}],
            "usageMetadata":{"promptTokenCount":10,"candidatesTokenCount":3,"thoughtsTokenCount":2,"totalTokenCount":15,
                             "cachedContentTokenCount":5,"toolUsePromptTokenCount":0}})
    runner, ledger, provider, secret = sdk_runner(tmp_path, handler)
    result = runner.run(max_steps=1)
    assert result["committed_steps"] == 1 and len(seen) == 1
    episode = runner.store.episode("r", 0)
    response = runner.store.response(episode["response_attempt"])
    assert response.text == "0" and response.input_tokens == 10
    assert response.output_tokens == 3 and response.thinking_tokens == 2 and response.total_tokens == 15
    assert response.cached_input_tokens == 5 and response.tool_input_tokens == 0
    assert seen[0]["generationConfig"]["maxOutputTokens"] == 128
    assert secret not in "\n".join(ledger.db.iterdump())
    provider.close(); ledger.close()


def test_sdk_automatic_retry_is_disabled_and_runner_counts_each_http_attempt(tmp_path):
    count = []
    def handler(request):
        count.append(1)
        return httpx.Response(503, json={"error":{"code":503,"status":"UNAVAILABLE","message":"synthetic transient"}})
    runner, ledger, provider, _ = sdk_runner(tmp_path, handler)
    result = runner.run(max_steps=1)
    assert result["reason"] == "attempt_limit"
    assert len(count) == ledger.summary().reserved_units == 3
    assert result["committed_steps"] == 0
    provider.close(); ledger.close()


def test_sdk_permission_error_does_not_persist_key_or_raw_error_body(tmp_path):
    secret = "AIza"+"x"*35
    def handler(request):
        return httpx.Response(403, json={"error":{"code":403,"status":"PERMISSION_DENIED","message":"secret echo "+secret}})
    runner, ledger, provider, _ = sdk_runner(tmp_path, handler)
    result = runner.run(max_steps=1)
    assert result["reason"] == "permission" and result["committed_steps"] == 0
    assert secret not in "\n".join(ledger.db.iterdump())
    provider.close(); ledger.close()


@pytest.mark.parametrize("code,quota_id,expected", [
    (429, "GenerateRequestsPerDayPerProjectPerModel-FreeTier", ErrorCategory.DAILY_QUOTA),
    (429, "GenerateRequestsPerMinutePerProjectPerModel-FreeTier", ErrorCategory.THROTTLED),
    (429, "unknown", ErrorCategory.QUOTA_UNKNOWN), (403, "", ErrorCategory.PERMISSION),
    (400, "", ErrorCategory.INVALID_REQUEST), (504, "", ErrorCategory.TIMEOUT)])
def test_error_classification_uses_structured_evidence(code, quota_id, expected):
    payload={"error":{"details":[{"violations":[{"quotaId":quota_id}]}]}}
    assert _classify(code,payload) is expected


def test_zero_quota_and_malformed_quota_details_suspend_safely():
    assert _classify(429,{"error":{"details":[{"violations":[{"quotaId":"requestsPerMinute","quotaValue":"0"}]}]}}) is ErrorCategory.QUOTA_UNKNOWN
    assert _classify(429,{"error":{"details":None}}) is ErrorCategory.QUOTA_UNKNOWN


def test_dispatch_ticket_cannot_be_consumed_twice(tmp_path):
    runner, ledger = build(tmp_path)
    with ledger.transaction():
        runner.store.initialize("r",runner.config,runner.manifest,runner.policy.initialize(runner.stream.public.bank,runner.stream.public.stream_id))
    state=runner.store.state("r")
    query=runner.stream.public.queries[0]
    from umem.prompts import render_prompt
    from umem.policies.state_io import selection_to_json
    selection=runner.policy.select(query,runner.stream.public.bank,state)
    rendered=render_prompt(query,runner.stream.public.bank,selection,input_decimals=3)
    request=InferenceRequest(rendered.text,runner.config.decoding)
    key=request.fingerprint(runner.provider.namespace)
    runner.store.prepare("r",0,selection_to_json(rendered.selection),rendered.text,key,state)
    attempt=runner.store.reserve("r",0,key)
    ticket=runner.store.dispatch(attempt,runner.provider.namespace,key,runner.clock(),1000)
    runner.provider.generate(request,ticket)
    with pytest.raises(LedgerError):
        runner.provider.generate(request,ticket)
    assert runner.provider.calls == 1
    ledger.close()


def test_default_live_cli_refuses_before_reading_credentials(monkeypatch, capsys):
    from umem import experiment_cli
    def never_construct(*args,**kwargs):
        raise AssertionError("Default live config must fail before key/client access")
    monkeypatch.setattr(GeminiProvider,"__init__",never_construct)
    monkeypatch.setattr("sys.argv",["run_experiment.py","--live"])
    assert experiment_cli.main() == 1
    assert "Credential values" in capsys.readouterr().err


def test_default_sdk_transport_disables_redirects_without_sending_a_request(tmp_path):
    path=tmp_path/"synthetic-key"
    path.write_text("AIza"+"x"*35)
    path.chmod(0o600)
    provider=GeminiProvider(path,RuntimeConfig())
    assert provider._client._api_client._httpx_client.follow_redirects is False
    provider.close()
