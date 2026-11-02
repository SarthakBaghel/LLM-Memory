"""Explicit synthetic accounting fixtures and a mock-only one-step executor."""
from dataclasses import asdict
from collections import Counter
import json
from pathlib import Path
import sqlite3

from ..budget import ErrorCategory
from ..config import DecodingConfig
from ..evaluator import evaluate_response
from ..provider import InferenceRequest, ProviderFailure
from ..provider import ProviderResponse
from .accounting import ExtensionJournal, MOCK_LINK, QuotaPause, load_authority, need, original_fingerprints
from .preparation import file_hash, write_new
from .preparation import canonical


class MockClock:
    def __init__(self, now=1793692800.0):
        self.value = now

    def __call__(self):
        return self.value

    def advance(self, seconds):
        self.value += seconds


def create_mock_workspace(root, config, namespace, *, original_count=1944, historical_dispatches=()):
    """Create a new EMPTY fixture workspace, never adopt real project state."""
    root = Path(root).resolve()
    root.mkdir(parents=True, exist_ok=True)
    need(not any(root.iterdir()), "Mock fixture workspace must be empty")
    need(namespace.startswith("mock:"), "Synthetic workspace requires a mock provider namespace")
    (root / "runs").mkdir(mode=0o700)
    for name in ("phase6-worker.lock", "runner.lock"):
        (root / "runs" / name).touch(mode=0o600)
    original = root / "runs/experiment-ledger.sqlite3"
    c = sqlite3.connect(original)
    c.executescript('''
      CREATE TABLE attempts(attempt_id TEXT PRIMARY KEY,status TEXT NOT NULL);
      CREATE TABLE budget_metadata(singleton INTEGER PRIMARY KEY,global_limit INTEGER);
      INSERT INTO budget_metadata VALUES(1,3000);
      CREATE TABLE request_dispatches(attempt_id TEXT PRIMARY KEY,model_key TEXT,namespace TEXT,
        request_key TEXT,dispatched_unix REAL,day_key TEXT,input_bound INTEGER,claimed INTEGER);
    ''')
    c.executemany("INSERT INTO attempts VALUES(?,'succeeded')", [(f"synthetic-{i}",) for i in range(original_count)])
    c.executemany("INSERT INTO request_dispatches VALUES(?,?,?,?,?,?,?,?)", historical_dispatches)
    c.commit()
    c.close()
    original.chmod(0o600)
    write_new(root, "configs/consistency/extension.json", config)
    write_new(root, MOCK_LINK, {"version": "consistency-accounting-authority-v1", "mode": "mock",
        "phase": "8.2", "activated": False, "namespace": namespace,
        "workspace": [root.stat().st_dev, root.stat().st_ino], "original_count": original_count,
        "original_files": original_fingerprints(root), "source_sha256": {},
        "config_sha256": file_hash(root / "configs/consistency/extension.json")}, True)
    with ExtensionJournal(load_authority(root,namespace,mock=True),now=MockClock(),initialize=True):
        pass
    return root


def mock_request(config, prompt):
    return InferenceRequest(prompt, DecodingConfig(**config["decoding"]),
                            thinking_level=config["runtime"]["thinking_level"],
                            thinking_budget=config["runtime"]["thinking_budget"])


def execute_mock_step(journal, provider, run_id, step, request, truth, *, fallback=False):
    need(provider.is_mock and provider.namespace == journal.namespace and journal.authority.mode == "mock",
         "The Phase 8.2 executor accepts mock providers only")
    ep = journal.episode(run_id, step)
    if ep is not None and ep["result_json"] is not None:
        need(ep["request_key"] == request.fingerprint(journal.namespace)
             and ep["context_json"] == canonical({"fallback": fallback}), "Committed episode inputs changed")
        return {"status": "committed", "replayed_commit": True}
    journal.prepare_episode(run_id, step, request, context={"fallback": fallback})
    saved = journal.saved_response(run_id, step)
    if saved is None:
        attempt = journal.reserve(run_id, step)
        ticket = journal.dispatch(attempt)
        try:
            response = provider.generate(request, ticket)
        except ProviderFailure as exc:
            journal.fail(attempt, exc.category, exc.retry_after)
            return {"status": "failed", "category": exc.category.value}
        journal.fault("after_provider_return")
        journal.save_response(attempt, response)
        saved = journal.saved_response(run_id, step)
    result = evaluate_response(saved.response.text, truth, 1)
    journal.commit(run_id, step, result)
    return {"status": "committed", "cache_hit": saved.cache_hit, "result": asdict(result)}


def finish_mock_step(journal, provider, run_id, step, request, truth, *, fallback=False):
    """Advance only the synthetic clock, never sleep or enlarge a limit."""
    while True:
        try:
            result = execute_mock_step(journal, provider, run_id, step, request, truth, fallback=fallback)
            if result["status"] == "committed":
                return result
        except QuotaPause as pause:
            journal.now.value = pause.wake


class AccountingMockProvider:
    """Preset synthetic outcomes exercise gates; never scientific model evidence."""
    is_mock = True
    namespace = "mock:consistency-accounting-synthetic-v1"

    def __init__(self):
        self.calls = 0
        self.per_request = Counter()

    def generate(self, request, ticket):
        ticket.consume(request,self.namespace)
        self.calls += 1
        self.per_request[request.prompt] += 1
        data = json.loads(request.prompt)
        if self.per_request[request.prompt] <= data["retry_failures"]:
            raise ProviderFailure(ErrorCategory.TRANSIENT)
        return ProviderResponse("2" if data["arm_index"] == 0 else "0",4,1,0,5)


def synthetic_task(config, stage, stream_index, arm_index, step, *, retry_failures=0):
    from ..evaluation_contracts import QueryTruth
    stream = config["stages"][stage]["streams"][stream_index]
    run = config["run_id_format"].format(experiment_id=config["experiment_id"],stage=stage,
            stream_id=stream,arm=config["arms"][arm_index])
    prompt = canonical({"synthetic_accounting_fixture":True,"stage":stage,"stream_index":stream_index,
                        "arm_index":arm_index,"step":step,"retry_failures":retry_failures})
    return run,mock_request(config,prompt),QueryTruth("accounting-fixture",step,0.0,False)


def fill_mock_stage(journal,provider,stage,*,extra_episodes=0,retry_failures=2):
    spec = journal.config["stages"][stage]
    ordinal = 0
    for step in range(spec["evaluated_queries"]):
        for stream_index in range(len(spec["streams"])):
            for arm_index in range(2):
                run,request,truth=synthetic_task(journal.config,stage,stream_index,arm_index,step,
                    retry_failures=retry_failures if ordinal < extra_episodes else 0)
                finish_mock_step(journal,provider,run,step,request,truth)
                ordinal += 1
