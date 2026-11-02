#!/usr/bin/env python3
"""Offline Phase 8.2 audit with a temporary synthetic journal. No live mode."""
import argparse
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT))

from umem.budget import ErrorCategory
from umem.provider import MockProvider,ProviderFailure,ProviderResponse
from umem.evaluation_contracts import QueryTruth
from umem.consistency.preparation import (deny_network,file_hash,load_config,original_worker_exclusion,
                                          read_json,require,verify,write_new)
from umem.consistency.accounting import ExtensionJournal,JOURNAL,load_authority
from umem.consistency.accounting_audit import audit_journal
from umem.consistency.accounting_mock import MockClock,create_mock_workspace,execute_mock_step,finish_mock_step,mock_request

SMOKE="reports/consistency/phase82_smoke.json"
MANIFEST="reports/consistency/phase82_manifest.json"
REPORT="reports/consistency/phase82_verification.json"
SOURCES=("umem/consistency/accounting.py","umem/consistency/accounting_audit.py",
         "umem/consistency/accounting_mock.py","scripts/consistency/phase82.py",
         "tests/consistency/test_accounting.py","tests/consistency/test_accounting_allocations.py",
         "docs/consistency_accounting.md")


def smoke(config):
    with TemporaryDirectory(prefix="consistency-phase82-") as directory:
        root=Path(directory)
        provider=MockProvider((ProviderFailure(ErrorCategory.TRANSIENT),ProviderResponse("0",4,1,0,5)),label="phase82-smoke")
        create_mock_workspace(root,config,provider.namespace)
        authority=load_authority(root,provider.namespace,mock=True)
        clock=MockClock()
        stream=config["stages"]["development"]["streams"][0]
        runs=[config["run_id_format"].format(experiment_id=config["experiment_id"],stage="development",stream_id=stream,arm=arm)
              for arm in config["arms"]]
        truth=QueryTruth("synthetic",0,0.0,False)
        request=mock_request(config,"synthetic-accounting-smoke-A")
        with ExtensionJournal(authority,now=clock) as journal:
            finish_mock_step(journal,provider,runs[0],0,request,truth)
        calls=provider.calls
        with ExtensionJournal(authority,now=clock) as journal:
            execute_mock_step(journal,provider,runs[0],0,request,truth)
            new_after_restart=provider.calls-calls
            finish_mock_step(journal,provider,runs[1],0,request,truth)
            finish_mock_step(journal,provider,runs[0],1,mock_request(config,"synthetic-accounting-smoke-B"),
                             QueryTruth("synthetic",1,0.0,False))
        result=audit_journal(authority)
        require(result["integrity_passed"] and result["extension_charged_attempts"]==3
                and result["committed_predictions"]==3 and result["cache_reuses"]==1
                and provider.calls==3 and new_after_restart==0,"Synthetic accounting smoke failed")
        return {"phase":"8.2","scope":"Temporary mock fixture only; these are not project model requests",
                "integrity_passed":True,"mock_calls":provider.calls,"mock_charged_attempts":3,
                "mock_committed_predictions":3,"mock_cache_reuses":1,"new_mock_calls_after_restart":0,
                "mock_shared_extras_used":result["stages"]["development"]["extras"],
                "mock_failed_attempts_retained":result["status_counts"].get("failed",0),
                "model_requests_added":0,"production_journal_created":False}


def checked(relative,payload,write):
    if (ROOT/relative).exists():
        require(read_json(ROOT/relative)==payload,"Saved Phase 8.2 artifact differs from offline replay")
    elif write:
        write_new(ROOT,relative,payload)
    else:
        raise RuntimeError("Missing Phase 8.2 artifact; use --write-report for initial capture")


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--write-report",action="store_true",help="Capture new Phase 8.2 artifacts; do not replace existing records")
    args=parser.parse_args()
    sys.addaudithook(deny_network)
    before=verify(ROOT)
    prior=read_json(ROOT/"reports/consistency/phase81_manifest.json")
    require(all(file_hash(ROOT/p)==h for p,h in prior["sha256"].items()),"Phase 8.1 identity changed")
    require(file_hash(ROOT/"reports/consistency/phase81_diagnostic.json")==prior["diagnostic_sha256"],"Phase 8.1 diagnostic changed")
    with original_worker_exclusion(ROOT):
        result=smoke(load_config(ROOT))
    after=verify(ROOT)
    require(before==after and not (ROOT/JOURNAL).exists(),"Production state changed during the mock verification")
    checked(SMOKE,result,args.write_report)
    manifest={"phase":"8.2","version":"consistency-phase82-milestone-v1",
              "scope":"Accounting implementation only; no production allocation activation",
              "phase80_freeze_sha256":file_hash(ROOT/"reports/consistency/phase80_freeze.json"),
              "phase81_manifest_sha256":file_hash(ROOT/"reports/consistency/phase81_manifest.json"),
              "sha256":{p:file_hash(ROOT/p) for p in SOURCES},"smoke_sha256":file_hash(ROOT/SMOKE)}
    checked(MANIFEST,manifest,args.write_report)
    report={"phase":"8.2","status":"passed","phase80_gate_passed_before_and_after":True,
            "phase81_sources_and_diagnostic_preserved":True,"mock_smoke_passed":True,
            "manifest_sha256":file_hash(ROOT/MANIFEST),"smoke_sha256":file_hash(ROOT/SMOKE),
            "original_frozen_sources_checked":before["original_frozen_sources_checked"],
            "original_records_preserved":before["original_preserved_records_checked"],
            "canonical_charged_attempts":before["canonical_charged_attempts"],
            "original_committed_predictions":before["original_committed_predictions"],
            "fresh_reserved_streams_generated":0,"production_journal_created":False,
            "model_requests_added":0,"network_disabled":True,"allocation_activated":False,"next_phase":"8.3"}
    checked(REPORT,report,args.write_report)
    print(json.dumps(report,indent=2))
    return 0


if __name__=="__main__":
    raise SystemExit(main())
