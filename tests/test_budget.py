from dataclasses import asdict
from pathlib import Path
import os
import subprocess
import sys

import pytest

from umem.budget import (AttemptStatus, BudgetExceeded, BudgetLedger, ErrorCategory,
                         LedgerError, open_project_ledger)
from umem.config import BudgetConfig, Stage

LIMITS = BudgetConfig(global_limit=10, feasibility_limit=2, pilot_limit=5)
DIGEST = "a" * 64


def register(ledger, name="r", stage=Stage.PILOT):
    ledger.register_run(name, stage, DIGEST, None if stage is Stage.OFFLINE else "gemini-test")


def test_cumulative_limits_cannot_reset_between_runs_or_stages(tmp_path):
    path = tmp_path / "ledger.sqlite3"
    with BudgetLedger(path, LIMITS) as ledger:
        register(ledger, "access", Stage.FEASIBILITY)
        for _ in range(2):
            ledger.reserve("access", DIGEST)
        with pytest.raises(BudgetExceeded):
            ledger.reserve("access", DIGEST)
        register(ledger, "pilot-a")
        register(ledger, "pilot-b")
        for name in ("pilot-a", "pilot-b", "pilot-a"):
            ledger.reserve(name, DIGEST)
        with pytest.raises(BudgetExceeded):
            ledger.reserve("pilot-b", DIGEST)
    with BudgetLedger(path, LIMITS) as restarted:
        assert restarted.summary().reserved_units == 5
        register(restarted, "main", Stage.MAIN)
        for _ in range(5):
            restarted.reserve("main", DIGEST)
        assert restarted.summary().remaining_units == 0
        with pytest.raises(BudgetExceeded):
            restarted.reserve("main", DIGEST)
    assert path.stat().st_mode & 0o777 == 0o600


def test_offline_run_cannot_reserve_and_run_identity_is_immutable(tmp_path):
    with BudgetLedger(tmp_path / "ledger.db", LIMITS) as ledger:
        register(ledger, "offline", Stage.OFFLINE)
        with pytest.raises(BudgetExceeded):
            ledger.reserve("offline", DIGEST)
        assert ledger.summary().reserved_units == 0
        register(ledger, "offline", Stage.OFFLINE)  # idempotent resume
        with pytest.raises(LedgerError):
            register(ledger, "offline", Stage.MAIN)


def test_changing_persisted_limits_is_refused(tmp_path):
    path = tmp_path / "ledger.db"
    with BudgetLedger(path, LIMITS):
        pass
    with pytest.raises(LedgerError, match="Persisted"):
        BudgetLedger(path, BudgetConfig(11, 2, 5))


def test_failed_ambiguous_cancelled_attempts_remain_charged_and_retries_are_new(tmp_path):
    with BudgetLedger(tmp_path / "ledger.db", LIMITS) as ledger:
        register(ledger)
        first = ledger.reserve("r", DIGEST)
        ledger.transition(first.attempt_id, AttemptStatus.DISPATCHED)
        ledger.transition(first.attempt_id, AttemptStatus.AMBIGUOUS, error=ErrorCategory.INTERRUPTED)
        retry = ledger.reserve("r", DIGEST)
        assert retry.attempt_id != first.attempt_id
        ledger.transition(retry.attempt_id, AttemptStatus.DISPATCHED)
        ledger.transition(retry.attempt_id, AttemptStatus.FAILED, error=ErrorCategory.INVALID_OUTPUT,
                          input_tokens=8, output_tokens=2, thinking_tokens=4)
        cancelled = ledger.reserve("r", DIGEST)
        ledger.transition(cancelled.attempt_id, AttemptStatus.CANCELLED, error=ErrorCategory.CANCELLED)
        assert asdict(ledger.summary()) == {"global_limit": 10, "reserved_units": 3,
                                            "dispatched_attempts": 2, "remaining_units": 7}
        assert ledger.get_attempt(retry.attempt_id).thinking_tokens == 4
        with pytest.raises(LedgerError):
            ledger.transition(first.attempt_id, AttemptStatus.DISPATCHED)


def test_illegal_transitions_and_duplicate_reservations_do_not_consume_extra(tmp_path):
    with BudgetLedger(tmp_path / "ledger.db", LIMITS) as ledger:
        register(ledger)
        item = ledger.reserve("r", DIGEST, attempt_id="fixed-attempt")
        with pytest.raises(LedgerError):
            ledger.reserve("r", DIGEST, attempt_id="fixed-attempt")
        with pytest.raises(LedgerError):
            ledger.transition(item.attempt_id, AttemptStatus.SUCCEEDED)
        with pytest.raises(ValueError):
            ledger.transition(item.attempt_id, AttemptStatus.DISPATCHED, input_tokens=2)
        ledger.transition(item.attempt_id, AttemptStatus.DISPATCHED)
        with pytest.raises(ValueError):
            ledger.transition(item.attempt_id, AttemptStatus.FAILED)
        with pytest.raises(ValueError):
            ledger.transition(item.attempt_id, AttemptStatus.SUCCEEDED, output_tokens=-1)
        ledger.transition(item.attempt_id, AttemptStatus.SUCCEEDED, input_tokens=3, output_tokens=1)
        with pytest.raises(LedgerError):
            ledger.transition(item.attempt_id, AttemptStatus.SUCCEEDED)
        assert ledger.summary().reserved_units == 1


def test_canonical_project_path_and_symlinks(tmp_path):
    with open_project_ledger(tmp_path, LIMITS) as ledger:
        assert ledger.path == tmp_path / "runs/experiment-ledger.sqlite3"
        assert ledger.path.parent.stat().st_mode & 0o777 == 0o700
    other = tmp_path / "other"
    other.mkdir()
    (other / "runs").symlink_to(tmp_path / "runs", target_is_directory=True)
    with pytest.raises(LedgerError):
        open_project_ledger(other, LIMITS)


def test_process_exit_after_reservation_cannot_refund_budget(tmp_path):
    path = tmp_path / "ledger.db"
    code = '''
import os, sys
from pathlib import Path
from umem.budget import BudgetLedger
from umem.config import BudgetConfig, Stage
ledger = BudgetLedger(Path(sys.argv[1]), BudgetConfig(10,2,5))
ledger.register_run("crashed", Stage.PILOT, "a"*64, "gemini-test")
ledger.reserve("crashed", "a"*64)
os._exit(17)
'''
    result = subprocess.run([sys.executable, "-c", code, str(path)], capture_output=True, text=True)
    assert result.returncode == 17, result.stderr
    with BudgetLedger(path, LIMITS) as restarted:
        assert restarted.summary().reserved_units == 1
        assert restarted.summary().dispatched_attempts == 0


def test_concurrent_processes_cannot_overbook_global_or_stage_limit(tmp_path):
    path = tmp_path / "ledger.db"
    with BudgetLedger(path, LIMITS):
        pass
    code = '''
import sys
from pathlib import Path
from umem.budget import BudgetLedger, BudgetExceeded
from umem.config import BudgetConfig, Stage
with BudgetLedger(Path(sys.argv[1]), BudgetConfig(10,2,5)) as ledger:
    ledger.register_run(sys.argv[2], Stage.PILOT, "a"*64, "gemini-test")
    try:
        ledger.reserve(sys.argv[2], "a"*64)
        print("reserved")
    except BudgetExceeded:
        print("blocked")
'''
    processes = [subprocess.Popen([sys.executable, "-c", code, str(path), f"worker-{i}"],
                                 stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
                 for i in range(9)]
    outputs = []
    for process in processes:
        stdout, stderr = process.communicate(timeout=30)
        assert process.returncode == 0, stderr
        outputs.append(stdout.strip())
    assert outputs.count("reserved") == 5
    assert outputs.count("blocked") == 4
    with BudgetLedger(path, LIMITS) as ledger:
        assert ledger.summary().reserved_units == 5
