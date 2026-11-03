"""Independent read-only reconciliation of extension transport and accounting."""
from collections import Counter, defaultdict
from decimal import Decimal
import json
import sqlite3

from ..config import DecodingConfig
from ..evaluator import parse_prediction
from ..provider import InferenceRequest, ProviderResponse
from .accounting import BIRTH, JOURNAL, development_decision, pacific_day
from .preparation import canonical, digest, read_json


def audit_journal(authority, amendment):
    authority.check()
    db = sqlite3.connect((authority.root / JOURNAL).as_uri() + "?mode=ro", uri=True)
    db.row_factory = sqlite3.Row
    errors = []
    def check(ok, name):
        if not ok:
            errors.append(name)
    try:
        db.execute("BEGIN")
        check(db.execute("PRAGMA integrity_check").fetchone()[0] == "ok", "sqlite_integrity")
        check(not db.execute("PRAGMA foreign_key_check").fetchall(), "foreign_keys")
        config = json.loads(authority.config_json)
        meta = db.execute("SELECT * FROM metadata").fetchone()
        marker = read_json(authority.root / BIRTH)
        check(meta["identity"] == authority.identity == marker["authority"] and meta["journal_id"] == marker["journal_id"]
              and meta["config_json"] == authority.config_json, "authority_identity")
        control = db.execute("SELECT * FROM control").fetchone()
        descriptors = {config["run_id_format"].format(experiment_id=config["experiment_id"],stage=stage,
                       stream_id=stream,arm=arm):(stage,spec["evaluated_queries"],stream,arm)
                       for stage,spec in config["stages"].items() for stream in spec["streams"] for arm in config["arms"]}
        episodes = {(r["run_id"],r["step"]):dict(r) for r in db.execute("SELECT * FROM episodes")}
        attempts = {r["attempt_id"]:dict(r) for r in db.execute("SELECT * FROM attempts")}
        dispatches = {r["attempt_id"]:dict(r) for r in db.execute("SELECT * FROM dispatches")}
        responses = {r["attempt_id"]:dict(r) for r in db.execute("SELECT * FROM responses")}
        events = [dict(r) for r in db.execute("SELECT * FROM events ORDER BY seq")]
        grouped = defaultdict(list)
        kinds = defaultdict(list)
        previous = "0" * 64
        for index,e in enumerate(events,1):
            payload = json.loads(e["payload_json"])
            check(e["seq"] == index and e["previous"] == previous and e["sha256"] == digest(
                {"seq":index,"kind":e["kind"],"payload":payload,"previous":previous}), "event_chain")
            kinds[e["kind"]].append(payload)
            previous = e["sha256"]
        for kind, identities in (("reserve", attempts), ("dispatch", dispatches),
                                  ("claim", {a:r for a,r in dispatches.items() if r["claimed"]}), ("response", responses)):
            ids = [p["attempt_id"] for p in kinds[kind]]
            check(len(ids) == len(set(ids)) and set(ids) == set(identities), kind + "_event_coverage")
        claim_events = {p["attempt_id"]:p for p in kinds["claim"]}
        cutoff = amendment["stop_seq"]
        check(len(events) > cutoff and events[cutoff-1]["sha256"] == amendment["stop_sha256"]
              and events[cutoff-1]["kind"] == "stop"
              and events[cutoff]["kind"] == "timestamp_recovery"
              and json.loads(events[cutoff]["payload_json"]) == amendment
              and len(kinds["timestamp_recovery"]) == 1, "amendment_identity")
        old = dispatches.get(amendment["attempt_id"])
        check(old is not None and old["dispatched_unix"] == amendment["dispatch_time"]
              and claim_events.get(amendment["attempt_id"], {}).get("at") == amendment["claim_time"]
              and attempts[amendment["attempt_id"]]["status"] == "ambiguous"
              and attempts[amendment["attempt_id"]]["error"] == "network", "retained_attempt")
        kinds["stop"] = [json.loads(e["payload_json"]) for e in events[cutoff+1:] if e["kind"] == "stop"]
        reserved_events = {p["attempt_id"]:p for p in kinds["reserve"]}
        response_events = {p["attempt_id"]:p for p in kinds["response"]}
        dispatch_events = {p["attempt_id"]:p for p in kinds["dispatch"]}
        for aid,a in attempts.items():
            key = (a["run_id"],a["step"])
            check(key in episodes, "attempt_episode")
            grouped[key].append(a)
            check(a["status"] in {"reserved","dispatched","succeeded","failed","ambiguous","cancelled"}, "attempt_status")
            check(aid in reserved_events and all(reserved_events[aid][k] == a[k] for k in ("run_id","step","ordinal")), "reservation_identity")
            check(a["request_key"] == episodes[key]["request_key"], "attempt_request")
            check((aid in dispatches) == (a["status"] not in {"reserved","cancelled"}), "dispatch_state")
            check((aid in responses) == (a["status"] == "succeeded"), "response_state")
            if a["status"] == "ambiguous":
                check(a["error"] in {"timeout","network","interrupted"}, "ambiguous_category")
        totals = {stage:{"charged":0,"firsts":0,"extras":0} for stage in config["stages"]}
        for key, group in grouped.items():
            check(sorted(a["ordinal"] for a in group) == list(range(1,len(group)+1)) and len(group) <= 3, "episode_attempt_cap")
            stage = episodes[key]["stage"]
            totals[stage]["charged"] += len(group)
            totals[stage]["firsts"] += 1
            totals[stage]["extras"] += len(group)-1
        check(len(attempts) <= 850 and authority.original_count + len(attempts) <= 3000, "aggregate_cap")
        for stage,c in totals.items():
            spec = config["stages"][stage]
            check(c["charged"] <= spec["attempt_cap"] and c["extras"] <= spec["extra_attempts"]
                  and c["firsts"] <= spec["logical_predictions"], "stage_caps")
        history = authority.history()
        for aid,d in sorted(dispatches.items(),key=lambda item:item[1]["dispatched_unix"]):
            a = attempts[aid]
            ep = episodes[(a["run_id"],a["step"])]
            now = d["dispatched_unix"]
            check(dispatch_events[aid]["at"] <= now and
                  ((claim_events[aid]["at"] == now or aid == amendment["attempt_id"]) if d["claimed"] else dispatch_events[aid]["at"] == now),
                  "actual_claim_time")
            check(d["day_key"] == pacific_day(now) and now >= a["reserved_at"] and d["claimed"] in (0,1), "dispatch_time")
            check(d["input_bound"] >= ep["input_bound"], "input_bound")
            check(sum(r["day_key"] == d["day_key"] for r in history) < 450, "daily_cap")
            recent = [r for r in history if r["dispatched_unix"] > now-60]
            check(len(recent) < 3 and sum(r["input_bound"] for r in recent)+ep["input_bound"] <= 12000, "rpm_tpm_cap")
            check(not history or now >= max(r["dispatched_unix"] for r in history)+20, "pacing")
            history.append(d)
        cache = {r["request_key"]:r["attempt_id"] for r in db.execute("SELECT * FROM cache")}
        check(set(cache) == {r["request_key"] for r in responses.values()}, "cache_coverage")
        for key,aid in cache.items():
            check(aid in responses and responses[aid]["request_key"] == key, "cache_provenance")
        for aid,r in responses.items():
            payload = json.loads(r["response_json"])
            ProviderResponse(**payload)
            check(digest(payload) == r["sha256"] == response_events.get(aid,{}).get("sha256")
                  and r["request_key"] == attempts[aid]["request_key"] and dispatches[aid]["claimed"] == 1,
                  "response_identity")
        commits = {(p["run_id"],p["step"]):p for p in kinds["commit"]}
        check(len(commits) == len(kinds["commit"]), "duplicate_commit")
        check(set(commits) == {key for key,r in episodes.items() if r["result_json"] is not None}, "commit_coverage")
        for key,ep in episodes.items():
            check(ep["run_id"] in descriptors, "run_identity")
            stage,count,_,_ = descriptors[ep["run_id"]]
            check(stage == ep["stage"] and 0 <= ep["step"] < count, "query_prefix")
            payload = json.loads(ep["request_json"])
            payload["decoding"] = DecodingConfig(**payload["decoding"])
            request = InferenceRequest(**payload)
            check(request.fingerprint(authority.namespace) == ep["request_key"]
                  and json.loads(ep["request_json"])["decoding"] == config["decoding"]
                  and request.thinking_level == config["runtime"]["thinking_level"]
                  and request.thinking_budget == config["runtime"]["thinking_budget"], "frozen_request")
            check(ep["input_bound"] == len(request.prompt.encode())+128, "prompt_bound")
            if ep["result_json"] is not None:
                result = json.loads(ep["result_json"])
                aid = ep["response_attempt"]
                check(aid in responses and responses[aid]["request_key"] == ep["request_key"], "commit_response")
                parsed = parse_prediction(json.loads(responses[aid]["response_json"])["text"])
                check(result["prediction"] == (str(parsed.value) if parsed.value is not None else None)
                      and result["parse_error"] == parsed.error, "parsed_result")
                if parsed.value is None:
                    check(result["absolute_error"] is None and result["true_success"] is False, "invalid_failure")
                else:
                    error = Decimal(result["absolute_error"])
                    check(error.is_finite() and error >= 0 and result["true_success"] == (error <= 1), "result_consistency")
                check(commits[key]["result_sha256"] == digest(result) and commits[key]["response_attempt"] == aid
                      and commits[key]["cache_hit"] == bool(ep["cache_hit"]), "commit_identity")
                owner = attempts[aid]
                check(bool(ep["cache_hit"]) == ((owner["run_id"],owner["step"]) != key), "reuse_owner")
        for run in descriptors:
            steps = sorted(r["step"] for r in episodes.values() if r["run_id"] == run and r["result_json"] is not None)
            check(steps == list(range(len(steps))), "sequential_commits")
        if control["confirmation_json"] is not None:
            decision = development_decision(db,config,descriptors)
            check(decision["passed"] and canonical(decision) == control["confirmation_json"], "confirmation_decision")
        else:
            check(not any(e["stage"] == "confirmation" for e in episodes.values()), "premature_confirmation")
        if control["status"] == "stopped":
            check(bool(kinds["stop"]) and kinds["stop"][0]["reason"] == control["reason"], "permanent_stop")
        if kinds["stop"]:
            check(control["status"] == "stopped" and control["reason"] == kinds["stop"][0]["reason"], "stop_was_overridden")
        transitions = [e for e in events[cutoff+1:] if e["kind"] in {"pause","resume","stop"}]
        if not kinds["stop"]:
            last = transitions[-1] if transitions else None
            if last is not None and last["kind"] == "pause":
                payload = json.loads(last["payload_json"])
                check(control["status"] == "paused" and control["reason"] == payload["reason"]
                      and control["wake"] == payload["wake"], "pause_checkpoint")
            else:
                check(control["status"] == "ready" and control["reason"] is None and control["wake"] is None,
                      "ready_checkpoint")
        return {"integrity_passed": not errors,"errors":sorted(set(errors)),"extension_charged_attempts":len(attempts),
                "original_charged_attempts":authority.original_count,"aggregate_charged_attempts":authority.original_count+len(attempts),
                "stages":totals,"committed_predictions":len(commits),"saved_responses":len(responses),
                "status":control["status"],"status_counts":dict(Counter(a["status"] for a in attempts.values())),
                "cache_reuses":sum(bool(r["cache_hit"]) for r in episodes.values() if r["result_json"] is not None),
                "events_checked":len(events),"unresolved_attempts":sum(a["status"] in ("reserved","dispatched") for a in attempts.values()),
                "coverage_complete":len(commits)==800,"scientific_truth_rescore_included":False}
    finally:
        db.close()
