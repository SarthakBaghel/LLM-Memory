"""Offline end-to-end verification using disposable simulation ledgers."""

import argparse
from dataclasses import asdict, replace
import json
from pathlib import Path
import sys
import tempfile

from .benchmark import Family, generate_stream, load_generator_config
from .budget import open_project_ledger
from .config import Stage, load_config
from .phase0 import ROOT, atomic_json, deny_network
from .policies import make_policy
from .provider import MockProvider
from .runner import ExperimentRunner
from .runtime import RuntimeConfig, mock_quotas


class InjectedCrash(BaseException):
    pass


def verify_runner(root: Path):
    config=load_config(root/"configs/phase0.json")
    simulated=replace(config,stage=Stage.PILOT,decoding=replace(config.decoding,model_id="gemini-mock"))
    stream=generate_stream(config.benchmark,load_generator_config(root/"configs/benchmark.json"),config.seeds,Family.DEVELOPMENT,998,4)
    results={}
    with open_project_ledger(root,config.budget) as production:
        before=production.summary()
        with tempfile.TemporaryDirectory(prefix="phase3-verify-",dir=root/"runs") as name:
            base=Path(name)
            def create(directory,provider,fault=lambda point:None,run_id="r"):
                ledger=open_project_ledger(directory,config.budget)
                runner=ExperimentRunner(ledger,run_id,simulated,RuntimeConfig(),mock_quotas(),
                    make_policy("reversible",config.policy,6,config.seeds.policy),stream,provider,
                    {"verification_fixture":"phase3-v1"},fault=fault)
                return runner,ledger
            for point,expected in (("before_dispatch",1),("after_reservation",1),("after_provider_return",2),
                                   ("after_response_persist",1),("during_state_commit",1),("after_state_commit",1)):
                def fail(where):
                    if where==point:
                        raise InjectedCrash()
                provider=MockProvider()
                directory=base/point
                runner,ledger=create(directory,provider,fail)
                try:
                    runner.run(max_steps=1)
                except InjectedCrash:
                    pass
                else:
                    raise AssertionError("Failure point was not exercised")
                ledger.close()
                runner,ledger=create(directory,provider)
                summary=runner.run(max_steps=1)
                assert summary["committed_steps"]==1 and provider.calls==expected
                assert ledger.summary().reserved_units==expected
                results[point]={"committed_steps":1,"mock_dispatches":provider.calls,
                    "simulated_reservations":ledger.summary().reserved_units,"passed":True}
                ledger.close()
            provider=MockProvider()
            runner,ledger=create(base/"end-to-end",provider)
            completed=runner.run()
            assert completed["status"]=="completed" and completed["committed_steps"]==4
            ledger.close()
            runner,ledger=create(base/"end-to-end",provider,run_id="cached-replay")
            replayed=runner.run()
            assert replayed["cached_episodes"]==4 and provider.calls==4
            results["complete_and_cached_replay"]={"completed_steps_each":4,"mock_dispatches":4,
                "cached_replay_steps":4,"simulated_reservations":ledger.summary().reserved_units,"passed":True}
            ledger.close()
        after=production.summary()
    assert before==after
    return {"phase":3,"mode":"offline-mock-verification","checks":results,"production_budget_before":asdict(before),
        "production_budget_after":asdict(after),"gemini_attempts_added":after.reserved_units-before.reserved_units,
        "gemini_dispatches_added":after.dispatched_attempts-before.dispatched_attempts,
        "real_credential_contents_read":False,"inference_executed":False,"scientific_performance_claims":False}


def main():
    argparse.ArgumentParser(description=__doc__).parse_args()
    sys.addaudithook(deny_network)
    try:
        if Path(sys.prefix).resolve()!=(ROOT/".venv").resolve():
            raise ValueError("Use the project environment")
        report=verify_runner(ROOT)
        atomic_json(ROOT/"reports/phase3_offline.json",report)
    except (ValueError,RuntimeError,OSError,AssertionError):
        print("Offline runner verification failed; inspect Phase 3 tests and configuration.",file=sys.stderr)
        return 1
    print(json.dumps({"phase3":"passed","checks_passed":len(report["checks"]),
        "production_budget":report["production_budget_after"],"gemini_dispatches_added":0},sort_keys=True))
    return 0
