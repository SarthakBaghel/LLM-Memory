"""Pure selection/observation state machine shared by the six policies."""

from dataclasses import asdict, dataclass, replace
from enum import StrEnum
import hashlib
import math

from ..config import PolicyConfig, canonical_json
from ..contracts import (Eligibility, EventKind, Evidence, MemoryBank, ObservedFeedback,
                         PolicyEvent, PolicyState, Query, Role, SelectedMemory, Selection,
                         SelectionContext, StateUpdate, identifier, integer)
from ..retrieval import canonical_selection, ranked_candidates
from .posterior import posterior_mean, probability_below


class PolicyKind(StrEnum):
    NO_MEMORY = "no_memory"
    SIMILARITY = "similarity"
    HISTORY_DELETE = "history_delete"
    UTILITY = "utility"
    UTILITY_UCB = "utility_ucb"
    REVERSIBLE = "reversible"


def sha256(data) -> str:
    return hashlib.sha256(canonical_json(data).encode()).hexdigest()


def bank_sha256(bank: MemoryBank) -> str:
    # Bank container order is irrelevant; numerical content and IDs are bound.
    return sha256([asdict(m) for m in sorted(bank.entries, key=lambda e: e.memory_id)])


def state_sha256(state: PolicyState) -> str:
    return sha256(asdict(state))


def entries_sha256(selection: Selection) -> str:
    return sha256([asdict(item) for item in selection.entries])


def exposures(item: Evidence) -> int:
    return item.successes + item.failures


@dataclass(frozen=True, slots=True)
class PolicyEngine:
    kind: PolicyKind
    config: PolicyConfig
    retrieval_count: int = 6
    seed: int = 606
    reconsideration_enabled: bool = True

    def __post_init__(self):
        if type(self.kind) is not PolicyKind or type(self.config) is not PolicyConfig:
            raise ValueError("Invalid policy configuration")
        integer(self.retrieval_count, 1)
        integer(self.seed)
        if type(self.reconsideration_enabled) is not bool or (self.kind is not PolicyKind.REVERSIBLE and not self.reconsideration_enabled):
            raise ValueError("Only the reversible controller supports the reconsideration ablation")
        if self.seed >= 2**64 or self.config.candidate_pool_size < self.retrieval_count:
            raise ValueError("Policy bounds are inconsistent")

    @property
    def signature(self):
        return sha256({"algorithm_version": "policies-v1", "kind": self.kind.value,
                       "config": asdict(self.config), "retrieval_count": self.retrieval_count, "seed": self.seed,
                       "reconsideration_enabled": self.reconsideration_enabled})

    def initialize(self, public_memory_bank: MemoryBank, stream_id: str) -> PolicyState:
        identifier(stream_id)
        if type(public_memory_bank) is not MemoryBank or len(public_memory_bank.entries) < self.config.candidate_pool_size:
            raise ValueError("Initial public bank is smaller than candidate pool")
        return PolicyState(evidence=tuple(Evidence(m.memory_id) for m in sorted(public_memory_bank.entries, key=lambda m: m.memory_id)),
                           policy_id=self.kind.value, policy_sha256=self.signature,
                           bank_sha256=bank_sha256(public_memory_bank), stream_id=stream_id)

    def _validate_state(self, state: PolicyState):
        if type(state) is not PolicyState or state.policy_id != self.kind.value or state.policy_sha256 != self.signature:
            raise ValueError("State does not belong to this policy/configuration")
        if len(state.evidence) < self.config.candidate_pool_size:
            raise ValueError("State evidence is incomplete")
        if tuple(e.memory_id for e in state.evidence) != tuple(sorted(e.memory_id for e in state.evidence)):
            raise ValueError("State evidence must be canonically ordered")
        current = {e.memory_id: e for e in state.evidence}
        allowed = {Eligibility.ACTIVE}
        if self.kind is PolicyKind.HISTORY_DELETE:
            allowed.add(Eligibility.DELETED)
        if self.kind is PolicyKind.REVERSIBLE:
            allowed.add(Eligibility.SUPPRESSED)
        if any(e.eligibility not in allowed for e in state.evidence):
            raise ValueError("Eligibility state is incompatible with policy")
        if sum(e.eligibility is Eligibility.ACTIVE for e in state.evidence) < self.retrieval_count:
            raise ValueError("Active-memory floor violated")
        if self.kind is not PolicyKind.REVERSIBLE and state.archived_epochs:
            raise ValueError("Only reversible policies may archive restored epochs")
        for item in state.archived_epochs:
            if item.memory_id not in current or item.epoch >= current[item.memory_id].epoch or item.eligibility is not Eligibility.SUPPRESSED:
                raise ValueError("Invalid archived evidence epoch")
        for item in (*state.evidence, *state.archived_epochs):
            probation_count = item.probation_successes+item.probation_failures
            if (item.probation_successes > item.successes or item.probation_failures > item.failures
                    or probation_count > item.relevant_opportunities or item.relevant_opportunities > state.step):
                raise ValueError("Opportunity/reconsideration counters are inconsistent")
            if item.eligibility is not Eligibility.SUPPRESSED and (probation_count or item.relevant_opportunities):
                raise ValueError("Non-suppressed evidence cannot retain a probation window")
        for item in state.evidence:
            archived = [old for old in state.archived_epochs if old.memory_id == item.memory_id]
            if {old.epoch for old in archived} != set(range(item.epoch)):
                raise ValueError("Missing archived evidence epoch")
            if exposures(item) + sum(exposures(old) for old in archived) > state.step:
                raise ValueError("Memory has more exposures than completed tasks")
        expected = 0 if self.kind is PolicyKind.NO_MEMORY else self.retrieval_count*state.step
        if sum(exposures(e) for e in (*state.evidence, *state.archived_epochs)) != expected:
            raise ValueError("Evidence totals disagree with completed tasks")

    def _score(self, similarity: float, evidence: Evidence, total: int) -> float:
        if self.kind in {PolicyKind.SIMILARITY, PolicyKind.HISTORY_DELETE, PolicyKind.NO_MEMORY}:
            return similarity
        score = similarity + self.config.utility_weight * (2*posterior_mean(evidence.successes, evidence.failures)-1)
        if self.kind is PolicyKind.UTILITY_UCB:
            score += self.config.utility_weight*self.config.ucb_weight*math.sqrt(math.log1p(total)/max(exposures(evidence), 1))
        return score

    def _probation_priority(self, item: Evidence, state: PolicyState):
        salt = sha256(["probation-v1", self.seed, state.stream_id, item.memory_id, item.epoch])
        return (item.probation_successes+item.probation_failures, salt, item.memory_id)

    def select(self, query: Query, public_memory_bank: MemoryBank, state: PolicyState) -> Selection:
        self._validate_state(state)
        if type(query) is not Query or type(public_memory_bank) is not MemoryBank:
            raise ValueError("Policy selection requires public records")
        if query.stream_id != state.stream_id or query.step_id != state.step:
            raise ValueError("Query is stale, out of order, or from another stream")
        if bank_sha256(public_memory_bank) != state.bank_sha256 or {m.memory_id for m in public_memory_bank.entries} != {e.memory_id for e in state.evidence}:
            raise ValueError("Public bank changed after policy initialization")
        ranked = ranked_candidates(query, public_memory_bank)
        records = {item.memory_id: item for item in state.evidence}
        total = sum(exposures(e) for e in (*state.evidence, *state.archived_epochs))
        active = [item for item in ranked if records[item.memory_id].eligibility is Eligibility.ACTIVE][:self.config.candidate_pool_size]
        scored = [replace(item, ranking_score=self._score(item.similarity, records[item.memory_id], total)) for item in active]
        scored.sort(key=lambda item: (-item.ranking_score, -item.similarity, item.memory_id))
        entries = [] if self.kind is PolicyKind.NO_MEMORY else scored[:self.retrieval_count]
        relevant = ()
        due = False
        if self.kind is PolicyKind.REVERSIBLE:
            relevant = tuple(item.memory_id for item in ranked[:self.config.reconsider_nearest]
                             if records[item.memory_id].eligibility is Eligibility.SUPPRESSED)
            due = self.reconsideration_enabled and (state.step+1) % self.config.reconsider_every == 0
            if due and relevant:
                memory_id = min(relevant, key=lambda key: self._probation_priority(records[key], state))
                item = next(item for item in ranked if item.memory_id == memory_id)
                probation = replace(item, ranking_score=self._score(item.similarity, records[memory_id], total), role=Role.PROBATION)
                entries = entries[:self.retrieval_count-1] + [probation]
        selection = canonical_selection(query, public_memory_bank, Selection(tuple(entries)))
        context = SelectionContext(self.kind.value, self.signature, state.bank_sha256, state.stream_id,
                                   state.step, state_sha256(state), entries_sha256(selection), relevant, due)
        return replace(selection, context=context)

    def observe(self, selection: Selection, feedback: ObservedFeedback, state: PolicyState) -> StateUpdate:
        self._validate_state(state)
        if type(selection) is not Selection or type(feedback) is not ObservedFeedback or selection.context is None:
            raise ValueError("Observation requires a policy-issued selection and observed feedback")
        context = selection.context
        if (context.policy_id, context.policy_sha256, context.bank_sha256, context.stream_id, context.step_id, context.state_sha256) != (
                self.kind.value, self.signature, state.bank_sha256, state.stream_id, state.step, state_sha256(state)):
            raise ValueError("Selection is stale or belongs to another policy/bank/stream")
        if entries_sha256(selection) != context.entries_sha256:
            raise ValueError("Selection entries changed after issuance")
        count = 0 if self.kind is PolicyKind.NO_MEMORY else self.retrieval_count
        if len(selection.entries) != count:
            raise ValueError("Observation demonstration count mismatch")
        records = {item.memory_id: item for item in state.evidence}
        relevant = set(context.relevant_suppressed_ids)
        if not relevant <= set(records) or any(records[key].eligibility is not Eligibility.SUPPRESSED for key in relevant):
            raise ValueError("Invalid suppressed-memory opportunity context")
        probation = [item for item in selection.entries if item.role is Role.PROBATION]
        reversible = self.kind is PolicyKind.REVERSIBLE
        expected_due = reversible and self.reconsideration_enabled and (state.step+1) % self.config.reconsider_every == 0
        if context.probation_due != expected_due or (not reversible and relevant):
            raise ValueError("Invalid reconsideration schedule context")
        if len(probation) != int(expected_due and bool(relevant)):
            raise ValueError("Unexpected number of reconsideration selections")
        for item in selection.entries:
            if item.memory_id not in records:
                raise ValueError("Selected memory absent from state")
            eligibility = records[item.memory_id].eligibility
            if item.role is Role.PROBATION:
                if item.memory_id not in relevant or eligibility is not Eligibility.SUPPRESSED:
                    raise ValueError("Ineligible probation exposure")
            elif eligibility is not Eligibility.ACTIVE:
                raise ValueError("Non-active memory used as an ordinary demonstration")

        events, archives = [], list(state.archived_epochs)
        for memory_id in relevant:
            records[memory_id] = replace(records[memory_id], relevant_opportunities=records[memory_id].relevant_opportunities+1)
        if expected_due and not relevant:
            events.append(PolicyEvent(None, EventKind.NO_ELIGIBLE_RECONSIDERATION, state.step))
        for item in selection.entries:
            old = records[item.memory_id]
            updated = replace(old, successes=old.successes+int(feedback.success), failures=old.failures+int(not feedback.success))
            if item.role is Role.PROBATION:
                updated = replace(updated, probation_successes=old.probation_successes+int(feedback.success),
                                  probation_failures=old.probation_failures+int(not feedback.success))
                events.append(PolicyEvent(item.memory_id, EventKind.RECONSIDERED, state.step, old, updated))
                fresh = updated.probation_successes+updated.probation_failures
                good_probability = 1-probability_below(updated.probation_successes, updated.probation_failures,
                                                       self.config.success_probability_threshold)
                if fresh >= self.config.restoration_min_exposures and good_probability >= self.config.restoration_probability:
                    archives.append(updated)
                    restored = Evidence(item.memory_id, epoch=updated.epoch+1)
                    events.append(PolicyEvent(item.memory_id, EventKind.RESTORED, state.step, updated, restored))
                    updated = restored
            records[item.memory_id] = updated

        active_count = sum(item.eligibility is Eligibility.ACTIVE for item in records.values())
        candidates = [records[item.memory_id] for item in selection.entries if item.role is Role.NORMAL]
        # Deterministic worst-first transitions avoid a dependence on prompt order.
        candidates.sort(key=lambda item: (item.successes/max(exposures(item), 1), -exposures(item), item.memory_id))
        for item in candidates:
            target, kind = None, None
            if self.kind is PolicyKind.HISTORY_DELETE and exposures(item) >= self.config.history_min_exposures:
                if item.successes/exposures(item) < self.config.history_threshold:
                    target, kind = Eligibility.DELETED, EventKind.DELETED
            elif reversible and exposures(item) >= self.config.suppression_min_exposures:
                if probability_below(item.successes, item.failures, self.config.success_probability_threshold) >= self.config.suppression_probability:
                    target, kind = Eligibility.SUPPRESSED, EventKind.SUPPRESSED
            if target is not None:
                if active_count <= self.retrieval_count:
                    events.append(PolicyEvent(item.memory_id, EventKind.FLOOR_GUARD, state.step, item, item))
                else:
                    changed = replace(item, eligibility=target)
                    records[item.memory_id] = changed
                    active_count -= 1
                    events.append(PolicyEvent(item.memory_id, kind, state.step, item, changed))
        next_state = replace(state, step=state.step+1, evidence=tuple(records[key] for key in sorted(records)),
                             archived_epochs=tuple(sorted(archives, key=lambda item: (item.memory_id, item.epoch))))
        self._validate_state(next_state)
        return StateUpdate(next_state, tuple(events))
