from dataclasses import replace
from decimal import Decimal
import json
from pathlib import Path
import shutil

import pytest

from tests.test_recovery import plan,response
from umem.budget import BudgetLedger
from umem.config import load_config
from umem.pilot_start import POLICIES,STREAMS,pilot_run,prepare_pilot,selected_settings
from umem.provider import MockProvider
from umem.recovery import MODELS,analyze_recovery
from umem.runtime import mock_quotas

ROOT=Path(__file__).resolve().parents[1]


def passing():
    from dataclasses import asdict
    p=plan()
    records=[{"model":x["model"],"probe_id":x["probe_id"],"response":asdict(response(str(Decimal(repr(x["target"]))+(0 if x["condition"]=="clean" else 3))))} for x in p["probes"]]
    return p,analyze_recovery(p,records)


def test_pilot_requires_recomputed_passing_gates_and_keeps_selected_settings():
    base=load_config(ROOT / "configs/phase0.json")
    protocol,result=passing()
    config,runtime,quotas=selected_settings(base,protocol,result)
    assert config.stage.value=="pilot" and config.decoding.model_id==MODELS[0]
    assert config.benchmark==base.benchmark and config.policy==base.policy and config.seeds==base.seeds
    assert runtime.thinking_level=="medium" and config.decoding.max_output_tokens==8192
    assert quotas.requests_per_day==450
    result["candidates"][MODELS[0]]["gates"]["clean_signal"]=False
    with pytest.raises(ValueError):
        selected_settings(base,protocol,result)


def test_eight_independent_pilot_prefixes_reuse_exact_prompts_and_resume_without_extra_calls(tmp_path):
    base=load_config(ROOT / "configs/phase0.json")
    protocol,result=passing()
    (tmp_path / "configs").mkdir()
    shutil.copyfile(ROOT / "configs/benchmark.json",tmp_path / "configs/benchmark.json")
    with BudgetLedger(tmp_path / "runs/experiment-ledger.sqlite3",base.budget) as ledger:
        selected,config,runtime,quotas=prepare_pilot(tmp_path,ledger,base,protocol,result,{"test":"pilot-initiation"})
        assert selected["planned_predictions"]==400 and ledger.summary().reserved_units==0
        provider=MockProvider()
        results=[]
        for index in STREAMS:
            for kind in POLICIES:
                results.append(pilot_run(ledger,tmp_path,config,runtime,mock_quotas(config.decoding.model_id),provider,
                                         {"test":"pilot-initiation"},index,kind))
        assert len(results)==8 and all(r["committed_steps"]==1 for r in results)
        assert provider.calls==ledger.summary().reserved_units==2
        assert sum(r["cached_episodes"] for r in results)==6
        for index in STREAMS:
            for kind in POLICIES:
                pilot_run(ledger,tmp_path,config,runtime,mock_quotas(config.decoding.model_id),provider,
                          {"test":"pilot-initiation"},index,kind)
        assert provider.calls==2
        rows=ledger.db.execute("SELECT manifest_json FROM runner_runs").fetchall()
        assert len(rows)==8 and all(json.loads(r[0])["runtime"]["thinking_level"]=="medium" for r in rows)
        assert not (tmp_path / "manifests/evaluation").exists()


def test_failed_recovery_does_not_create_pilot_streams_or_spend_requests(tmp_path):
    base=load_config(ROOT / "configs/phase0.json")
    protocol,result=passing();result["decision"]="stop_live_experiments";result["selected_model"]=None
    with BudgetLedger(tmp_path / "runs/experiment-ledger.sqlite3",base.budget) as ledger:
        with pytest.raises(ValueError):
            prepare_pilot(tmp_path,ledger,base,protocol,result,{})
        assert ledger.summary().reserved_units==0 and not (tmp_path / "manifests").exists()
