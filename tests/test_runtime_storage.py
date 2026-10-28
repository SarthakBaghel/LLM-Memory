from dataclasses import replace
import json
from pathlib import Path

import pytest

from tests.test_runner import build
from umem.budget import ErrorCategory
from umem.provider import MockProvider, ProviderFailure, ProviderResponse
from umem.runtime import Quotas, RuntimeConfig, load_record, mock_quotas
from umem.storage import next_pacific_midnight, pacific_day


def test_reservation_and_episode_link_rollback_together(tmp_path):
    runner, ledger = build(tmp_path, quotas=replace(mock_quotas(), input_tokens_per_minute=1))
    # Prepare a pending episode without dispatch by suspending at the token gate.
    runner.run(max_steps=1)
    episode = runner.store.episode("r",0)
    ledger.db.execute("CREATE TRIGGER synthetic_failure BEFORE INSERT ON episode_attempts BEGIN SELECT RAISE(ABORT,'fixture'); END")
    with pytest.raises(Exception):
        runner.store.reserve("r",0,episode["request_key"])
    assert ledger.summary().reserved_units == 0
    assert runner.store.episode("r",0)["pending_attempt"] is None
    ledger.close()


def test_large_server_retry_delay_suspends_instead_of_blocking_worker(tmp_path):
    provider = MockProvider((ProviderFailure(ErrorCategory.THROTTLED,retry_after=300),ProviderResponse("0")))
    runner, ledger = build(tmp_path,provider=provider)
    before=runner.clock()
    result=runner.run(max_steps=1)
    assert runner.clock() == before and result["wake_at_unix"] == before+300
    assert provider.calls == 1 and result["committed_steps"] == 0
    runner.clock.value += 301
    assert runner.run(max_steps=1)["committed_steps"] == 1
    ledger.close()


def test_usage_above_conservative_bound_stops_further_dispatch(tmp_path):
    provider=MockProvider((ProviderResponse("0",99999,1,0,100000),))
    runner,ledger=build(tmp_path,provider=provider)
    result=runner.run(max_steps=2)
    assert result["committed_steps"] == 1 and result["reason"] == "input_token_bound_exceeded"
    assert provider.calls == 1
    assert ledger.db.execute("SELECT input_bound FROM request_dispatches").fetchone()[0] == 99999
    ledger.close()


def test_unknown_quota_metadata_cannot_authorize_live_model():
    root=Path(__file__).resolve().parents[1]
    quotas=load_record(root/"configs/quotas.local.example.json",Quotas)
    with pytest.raises(ValueError):
        quotas.require_live("gemini-unverified")
    with pytest.raises(ValueError):
        replace(mock_quotas(),free_tier_confirmed=True).require_live("gemini-mock")


def test_daily_windows_use_pacific_dates_across_dst():
    from datetime import datetime,timezone
    now=datetime(2026,11,1,7,30,tzinfo=timezone.utc).timestamp()
    assert pacific_day(now) == "2026-11-01"
    next_reset=next_pacific_midnight(now)
    assert datetime.fromtimestamp(next_reset,timezone.utc).isoformat() == "2026-11-02T08:00:00+00:00"


def test_frozen_stream_config_is_checked_before_dispatch(tmp_path):
    runner,ledger=build(tmp_path)
    from umem.runner import ExperimentRunner
    changed=replace(runner.config,benchmark=replace(runner.config.benchmark,success_tolerance=99))
    with pytest.raises(ValueError,match="sealed stream"):
        ExperimentRunner(ledger,"bad",changed,runner.runtime,runner.quotas,runner.policy,runner.stream,runner.provider,{})
    assert runner.provider.calls == ledger.summary().reserved_units == 0
    ledger.close()


def test_changing_runner_controls_cannot_bypass_frozen_identity(tmp_path):
    from umem.budget import LedgerError
    runner,ledger=build(tmp_path)
    runner.runtime=replace(runner.runtime,max_attempts_per_episode=5)
    with pytest.raises(LedgerError,match="changed after construction"):
        runner.run(max_steps=1)
    assert ledger.summary().reserved_units == 0
    ledger.close()
