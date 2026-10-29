"""One sequential worker with durable response-before-update recovery."""

from dataclasses import asdict, replace
import json
import time

from .benchmark import content_sha256, validate_truth
from .budget import AttemptStatus, BudgetExceeded, ErrorCategory, LedgerError
from .config import Stage
from .evaluator import evaluate_response
from .policies import PolicyKind
from .policies.state_io import selection_to_json
from .provider import InferenceRequest, ProviderFailure
from .prompts import PROMPT_VERSION, render_prompt
from .storage import RunStore, writer_lock, next_pacific_midnight
from .stream_io import public_payload, evaluator_payload


def no_fault(_point):
    pass


class ExperimentRunner:
    def __init__(self, ledger, run_id, config, runtime, quotas, policy, stream, provider, provenance,
                 *, clock=time.time, sleeper=time.sleep, fault=no_fault):
        config.require_live()  # mocks use an isolated simulated live-stage config
        validate_truth(stream.public, stream.evaluator)
        if json.loads(stream.recipe_json)["benchmark"] != asdict(config.benchmark):
            raise ValueError("Run benchmark configuration differs from sealed stream recipe")
        if policy.config != config.policy or policy.seed != config.seeds.policy:
            raise ValueError("Policy parameters/seed differ from run configuration")
        if stream.public.retrieval_count != config.benchmark.retrieval_count or stream.public.retrieval_count != policy.retrieval_count:
            raise ValueError("Stream/configuration retrieval counts differ")
        if provider.is_mock:
            if quotas.source != "mock":
                raise ValueError("Mock runs require isolated mock quota metadata")
        else:
            quotas.require_live(config.decoding.model_id)
        if stream.public.family.value == "evaluation" and config.stage is not Stage.MAIN:
            raise ValueError("Held-out evaluation is restricted to main-stage runs")
        self.ledger, self.store = ledger, RunStore(ledger)
        self.run_id, self.config, self.runtime, self.quotas = run_id, config, runtime, quotas
        self.policy, self.stream, self.provider = policy, stream, provider
        self.clock, self.sleeper, self.fault = clock, sleeper, fault
        self.manifest = {"runner_version": 1, "config": config.to_dict(), "runtime": asdict(runtime), "quotas": asdict(quotas),
            "policy_sha256": policy.signature, "policy": asdict(policy), "provider_namespace": provider.namespace, "mock": provider.is_mock,
            "public_sha256": content_sha256(public_payload(stream.public)), "evaluator_sha256": content_sha256(evaluator_payload(stream)),
            "prompt_version": PROMPT_VERSION, "provenance": provenance}

    def _complete(self, state, selection, response, attempt_id, cache_hit, input_bound):
        truth = self.stream.evaluator.queries[state.step]
        if self.runtime.feedback_mode == "exact":
            truth = replace(truth, flip_feedback=False)
        result = evaluate_response(response.text, truth, self.config.benchmark.success_tolerance)
        update = self.policy.observe(selection, result.observed_feedback, state)
        self.store.commit_episode(self.run_id, state.step, state, update, result, attempt_id, cache_hit, self.fault)
        self.fault("after_state_commit")
        if not cache_hit and response.input_tokens is not None and response.input_tokens > input_bound:
            self.store.pause(self.run_id, "input_token_bound_exceeded", stopped=True)

    def run(self, *, max_steps=None, retry_stopped=False):
        if (self.manifest["config"] != self.config.to_dict() or self.manifest["runtime"] != asdict(self.runtime)
                or self.manifest["quotas"] != asdict(self.quotas) or self.manifest["policy"] != asdict(self.policy)
                or self.manifest["provider_namespace"] != self.provider.namespace
                or self.manifest["mock"] != self.provider.is_mock
                or self.manifest["public_sha256"] != content_sha256(public_payload(self.stream.public))
                or self.manifest["evaluator_sha256"] != content_sha256(evaluator_payload(self.stream))):
            raise LedgerError("Runner inputs changed after construction; create a separately identified run")
        target = len(self.stream.public.queries) if max_steps is None else min(max_steps, len(self.stream.public.queries))
        if type(target) is not int or target < 1:
            raise ValueError("Step limit must be positive")
        with writer_lock(self.ledger.path.parent):
            self.store.initialize(self.run_id, self.config, self.manifest,
                                  self.policy.initialize(self.stream.public.bank, self.stream.public.stream_id))
            while True:
                row = self.store.run(self.run_id)
                state = self.store.state(self.run_id)
                if row["status"] == "stopped" and not retry_stopped:
                    break
                if row["status"] == "stopped":
                    retry_stopped = False  # explicit resume applies only to the prior stop
                if row["wake_at"] is not None and row["wake_at"] > self.clock():
                    delay = row["wake_at"]-self.clock()
                    if row["reason"] == "backoff" and delay <= self.runtime.max_backoff_seconds:
                        self.sleeper(delay)
                        continue
                    break
                if state.step >= target:
                    if state.step == len(self.stream.public.queries):
                        self.store.finish(self.run_id)
                    else:
                        self.store.pause(self.run_id, "step_limit")
                    break
                self.store.clear_pause(self.run_id)
                query = self.stream.public.queries[state.step]
                rendered = render_prompt(query, self.stream.public.bank, self.policy.select(query, self.stream.public.bank, state),
                    input_decimals=self.stream.public.input_decimals, retrieval_count=self.policy.retrieval_count,
                    allow_no_memory=self.policy.kind is PolicyKind.NO_MEMORY)
                request = InferenceRequest(rendered.text, self.config.decoding, self.runtime.thinking_budget, self.runtime.thinking_level)
                key = request.fingerprint(self.provider.namespace)
                prompt_bytes = len(rendered.text.encode())
                if prompt_bytes > self.runtime.max_prompt_bytes:
                    self.store.pause(self.run_id, "prompt_too_large", stopped=True)
                    break
                bound = prompt_bytes+self.runtime.input_token_overhead
                episode = self.store.prepare(self.run_id, state.step, selection_to_json(rendered.selection), rendered.text, key, state)
                # A persisted exact response can complete an episode even when
                # the current request budget/quota is exhausted.
                cached = self.store.cached(key)
                if cached:
                    attempt_id, response = cached
                    own_response = episode["pending_attempt"] == attempt_id
                    self._complete(state, rendered.selection, response, attempt_id, not own_response, bound)
                    continue
                attempt = self.ledger.get_attempt(episode["pending_attempt"]) if episode["pending_attempt"] else None
                if attempt and attempt.status is AttemptStatus.DISPATCHED:
                    self.ledger.transition(attempt.attempt_id, AttemptStatus.AMBIGUOUS, error=ErrorCategory.INTERRUPTED)
                    attempt = None
                if attempt and attempt.status is not AttemptStatus.RESERVED:
                    attempt = None
                if attempt is None and self.store.attempt_count(self.run_id, state.step) >= self.runtime.max_attempts_per_episode:
                    self.store.pause(self.run_id, "attempt_limit", stopped=True)
                    break
                reason, wake = self.store.rate_gate(request.decoding.model_id, self.quotas, self.clock(), bound)
                if reason:
                    self.store.pause(self.run_id, reason, wake, stopped=wake is None)
                    break
                self.fault("before_dispatch")
                if attempt is None:
                    try:
                        attempt = self.store.reserve(self.run_id, state.step, key)
                    except BudgetExceeded:
                        self.store.pause(self.run_id, "request_budget", stopped=True)
                        break
                self.fault("after_reservation")
                ticket = self.store.dispatch(attempt, self.provider.namespace, key, self.clock(), bound)
                try:
                    response = self.provider.generate(request, ticket)
                except ProviderFailure as error:
                    ambiguous = error.category in {ErrorCategory.TIMEOUT, ErrorCategory.NETWORK}
                    retryable = error.category in {ErrorCategory.THROTTLED, ErrorCategory.TRANSIENT, ErrorCategory.TIMEOUT, ErrorCategory.NETWORK}
                    count = self.store.attempt_count(self.run_id, state.step)
                    delay = min(self.runtime.max_backoff_seconds, self.runtime.backoff_base_seconds*2**(count-1))
                    if error.retry_after is not None:
                        delay = max(delay, error.retry_after)
                    with self.ledger.transaction():
                        self.ledger.transition(attempt.attempt_id, AttemptStatus.AMBIGUOUS if ambiguous else AttemptStatus.FAILED,
                                               error=error.category)
                        if error.category is ErrorCategory.DAILY_QUOTA:
                            self.store.pause(self.run_id, error.category.value, next_pacific_midnight(self.clock()))
                        elif not retryable:
                            self.store.pause(self.run_id, error.category.value, stopped=True)
                        else:
                            self.store.pause(self.run_id, "backoff", self.clock()+delay)
                    if error.category is ErrorCategory.DAILY_QUOTA or not retryable:
                        break
                    continue
                self.fault("after_provider_return")
                self.store.save_response(attempt.attempt_id, key, response)
                self.fault("after_response_persist")
                self._complete(state, rendered.selection, response, attempt.attempt_id, False, bound)
            return self.store.summary(self.run_id)
