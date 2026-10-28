from dataclasses import replace
from pathlib import Path
import json
import os
import subprocess
import sys

import pytest

from umem.benchmark import Family, generate_stream, load_generator_config
from umem.budget import AttemptStatus, BudgetConfig, BudgetLedger, ErrorCategory, LedgerError
from umem.config import Stage, load_config
from umem.policies import make_policy
from umem.provider import MockProvider, ProviderFailure, ProviderResponse
from umem.runner import ExperimentRunner
from umem.runtime import RuntimeConfig, mock_quotas
from umem.storage import WriterBusy, writer_lock, next_pacific_midnight

ROOT = Path(__file__).resolve().parents[1]
BASE = load_config(ROOT/"configs/phase0.json")


class Clock:
    def __init__(self):
        self.value = 1793116800.0
    def __call__(self):
        return self.value
    def sleep(self, seconds):
        self.value += seconds


def build(directory, *, provider=None, run_id="r", budget=None, runtime=None, quotas=None, fault=None, provenance=None, decoding=None):
    config = replace(BASE, stage=Stage.PILOT, decoding=decoding or replace(BASE.decoding, model_id="gemini-mock"),
                     budget=budget or BASE.budget)
    ledger = BudgetLedger(Path(directory)/"ledger.sqlite3", config.budget)
    stream = generate_stream(config.benchmark, load_generator_config(ROOT/"configs/benchmark.json"), config.seeds, Family.DEVELOPMENT, 987, 4)
    clock = Clock()
    kwargs = {"fault": fault} if fault else {}
    runner = ExperimentRunner(ledger, run_id, config, runtime or RuntimeConfig(), quotas or mock_quotas(),
                             make_policy("reversible", config.policy, 6, config.seeds.policy), stream,
                             provider or MockProvider(), provenance or {"test": "phase3-v1"}, clock=clock, sleeper=clock.sleep, **kwargs)
    return runner, ledger


def test_completed_response_commits_once_and_exact_cache_reuses_original_attempt(tmp_path):
    provider = MockProvider()
    runner, ledger = build(tmp_path, provider=provider)
    assert runner.run(max_steps=2)["committed_steps"] == 2
    assert provider.calls == 2
    assert runner.run(max_steps=2)["committed_steps"] == 2
    assert provider.calls == 2
    other, second = build(tmp_path, provider=provider, run_id="cached")
    result = other.run(max_steps=2)
    assert result["cached_episodes"] == 2 and provider.calls == 2
    assert ledger.summary().reserved_units == 2
    for step in range(2):
        assert runner.store.episode("r", step)["response_attempt"] == other.store.episode("cached", step)["response_attempt"]
    ledger.close(); second.close()


@pytest.mark.parametrize("point,expected_calls,expected_units", [
    ("before_dispatch", 1, 1), ("after_reservation", 1, 1), ("after_provider_return", 2, 2),
    ("after_response_persist", 1, 1), ("during_state_commit", 1, 1), ("after_state_commit", 1, 1)])
def test_injected_crashes_preserve_counts_and_do_not_double_update(tmp_path, point, expected_calls, expected_units):
    class Crash(BaseException):
        pass
    def fault(where):
        if where == point:
            raise Crash()
    provider = MockProvider()
    runner, ledger = build(tmp_path, provider=provider, fault=fault)
    with pytest.raises(Crash):
        runner.run(max_steps=1)
    ledger.close()
    resumed, ledger = build(tmp_path, provider=provider)
    assert resumed.run(max_steps=1)["committed_steps"] == 1
    assert provider.calls == expected_calls
    assert ledger.summary().reserved_units == expected_units
    assert ledger.db.execute("SELECT COUNT(*) FROM runner_episodes WHERE committed=1").fetchone()[0] == 1
    assert sum(e.successes+e.failures for e in resumed.store.state("r").evidence) == 6
    if point == "after_provider_return":
        assert ledger.db.execute("SELECT COUNT(*) FROM attempts WHERE status='ambiguous'").fetchone()[0] == 1
    ledger.close()


@pytest.mark.parametrize("point", ["after_response_persist", "during_state_commit"])
def test_real_process_death_recovers_without_repeating_saved_response(tmp_path, point):
    code = '''
import os,sys
from pathlib import Path
from tests.test_runner import build
from umem.phase0 import deny_network
sys.addaudithook(deny_network)
def fault(point):
    if point==sys.argv[2]: os._exit(73)
runner,ledger=build(Path(sys.argv[1]),fault=fault)
runner.run(max_steps=1)
'''
    result = subprocess.run([sys.executable, "-c", code, str(tmp_path), point], capture_output=True, text=True)
    assert result.returncode == 73, result.stderr
    provider = MockProvider()
    resumed, ledger = build(tmp_path, provider=provider)
    assert resumed.run(max_steps=1)["committed_steps"] == 1
    assert provider.calls == 0 and ledger.summary().reserved_units == 1
    ledger.close()


@pytest.mark.parametrize("category", [ErrorCategory.TIMEOUT, ErrorCategory.NETWORK, ErrorCategory.TRANSIENT, ErrorCategory.THROTTLED])
def test_transient_errors_retry_as_new_attempts_without_failure_feedback(tmp_path, category):
    provider = MockProvider((ProviderFailure(category), ProviderResponse("0", 4, 1, 2, 7)))
    runner, ledger = build(tmp_path, provider=provider)
    assert runner.run(max_steps=1)["committed_steps"] == 1
    assert provider.calls == 2 and ledger.summary().reserved_units == 2
    assert sum(e.successes+e.failures for e in runner.store.state("r").evidence) == 6
    assert ledger.db.execute("SELECT SUM(thinking_tokens) FROM attempts").fetchone()[0] == 2
    ledger.close()


@pytest.mark.parametrize("category", [ErrorCategory.PERMISSION, ErrorCategory.QUOTA_UNKNOWN, ErrorCategory.INVALID_REQUEST])
def test_nonretryable_errors_stop_without_feedback_or_unprompted_resume(tmp_path, category):
    provider = MockProvider((ProviderFailure(category), ProviderResponse("0")))
    runner, ledger = build(tmp_path, provider=provider)
    result = runner.run(max_steps=1)
    assert result["reason"] == category.value and result["committed_steps"] == 0 and provider.calls == 1
    assert runner.run(max_steps=1)["committed_steps"] == 0 and provider.calls == 1
    assert runner.run(max_steps=1, retry_stopped=True)["committed_steps"] == 1 and provider.calls == 2
    ledger.close()


def test_daily_exhaustion_waits_for_pacific_reset(tmp_path):
    provider = MockProvider((ProviderFailure(ErrorCategory.DAILY_QUOTA), ProviderResponse("0")))
    runner, ledger = build(tmp_path, provider=provider)
    result = runner.run(max_steps=1)
    assert result["wake_at_unix"] == next_pacific_midnight(runner.clock())
    assert runner.run(max_steps=1)["committed_steps"] == 0 and provider.calls == 1
    runner.clock.value = result["wake_at_unix"]+1
    assert runner.run(max_steps=1)["committed_steps"] == 1 and provider.calls == 2
    ledger.close()


def test_retry_limit_and_global_budget_do_not_reset_on_restart(tmp_path):
    provider = MockProvider((ProviderFailure(ErrorCategory.TRANSIENT),))
    runner, ledger = build(tmp_path, provider=provider)
    assert runner.run(max_steps=1)["reason"] == "attempt_limit"
    assert provider.calls == 3 and ledger.summary().reserved_units == 3
    assert runner.run(max_steps=1, retry_stopped=True)["committed_steps"] == 0 and provider.calls == 3
    ledger.close()
    other = tmp_path/"small"
    runner, ledger = build(other, budget=BudgetConfig(1,1,1))
    result = runner.run(max_steps=2)
    assert result["reason"] == "request_budget" and result["committed_steps"] == 1
    assert ledger.summary().reserved_units == 1
    ledger.close()


def test_rate_and_token_gates_persist_without_consuming_extra_reservations(tmp_path):
    quotas = replace(mock_quotas(), requests_per_minute=1)
    runner, ledger = build(tmp_path, quotas=quotas)
    result = runner.run(max_steps=2)
    assert result["reason"] == "rate_window" and result["committed_steps"] == 1
    assert ledger.summary().reserved_units == 1
    runner.clock.value += 61
    assert runner.run(max_steps=2)["committed_steps"] == 2
    ledger.close()
    blocked, other = build(tmp_path/"tokens", quotas=replace(mock_quotas(), input_tokens_per_minute=1))
    assert blocked.run(max_steps=1)["reason"] == "request_exceeds_token_window"
    assert blocked.provider.calls == 0 and other.summary().reserved_units == 0
    other.close()


def test_invalid_model_output_is_committed_as_failure_without_repair_call(tmp_path):
    provider = MockProvider((ProviderResponse("not a number", 3, 5, 0, 8),))
    runner, ledger = build(tmp_path, provider=provider)
    runner.run(max_steps=1)
    episode = runner.store.episode("r", 0)
    result = json.loads(episode["result_json"])
    assert not result["true_success"] and result["parse_error"] == "invalid_numeric_format"
    assert provider.calls == 1 and ledger.summary().reserved_units == 1
    assert ledger.get_attempt(episode["response_attempt"]).status is AttemptStatus.SUCCEEDED
    ledger.close()


def test_frozen_identity_and_writer_ownership_prevent_mixed_runs(tmp_path):
    runner, ledger = build(tmp_path)
    with writer_lock(ledger.path.parent):
        with pytest.raises(WriterBusy):
            runner.run(max_steps=1)
    assert runner.provider.calls == 0
    runner.run(max_steps=1)
    changed, second = build(tmp_path, provenance={"test":"changed-code"})
    with pytest.raises(LedgerError):
        changed.run(max_steps=1)
    ledger.close(); second.close()


def test_exact_cache_key_includes_model_and_decoding_settings(tmp_path):
    provider = MockProvider()
    runner, ledger = build(tmp_path, provider=provider)
    runner.run(max_steps=1)
    changed, second = build(tmp_path, provider=provider, run_id="new-temperature", decoding=replace(runner.config.decoding, temperature=0.5))
    assert changed.run(max_steps=1)["cached_episodes"] == 0
    assert provider.calls == 2
    ledger.close(); second.close()
