from dataclasses import FrozenInstanceError, asdict, fields

import pytest

from umem.contracts import (Memory, MemoryBank, Query, Selection, SelectedMemory,
                            ObservedFeedback, PolicyState, Evidence, Role)
from umem.evaluation_contracts import MemoryTruth


def test_public_records_are_immutable_and_exclude_truth():
    memory = Memory("m1", (1.0, 2.0), 3.0)
    with pytest.raises(FrozenInstanceError):
        memory.stored_output = 9
    assert set(asdict(memory)) == {"memory_id", "features", "stored_output"}
    assert {f.name for f in fields(Query)} == {"stream_id", "step_id", "features"}
    assert asdict(ObservedFeedback(False)) == {"success": False}
    with pytest.raises(ValueError):
        Memory("mutable", [1.0], 2.0)
    with pytest.raises(ValueError):
        MemoryBank((MemoryTruth("private", 2.0, True),))


def test_duplicates_and_dimension_mismatches_rejected():
    m = Memory("m1", (1.0,), 2.0)
    with pytest.raises(ValueError, match="Duplicate"):
        MemoryBank((m, m))
    with pytest.raises(ValueError, match="dimensions"):
        MemoryBank((m, Memory("m2", (1.0, 2.0), 3.0)))
    selected = SelectedMemory("m1", 0.7, 0.8, Role.PROBATION)
    with pytest.raises(ValueError, match="Duplicate"):
        Selection((selected, selected))
    with pytest.raises(ValueError, match="Duplicate"):
        PolicyState(evidence=(Evidence("m1"), Evidence("m1")))


@pytest.mark.parametrize("value", [float("nan"), float("inf"), True, "1"])
def test_non_numeric_or_nonfinite_public_values_rejected(value):
    with pytest.raises(ValueError):
        Memory("m", (value,), 1.0)


def test_feedback_boolean_and_counts_checked():
    with pytest.raises(ValueError):
        ObservedFeedback(1)
    with pytest.raises(ValueError):
        Evidence("m", failures=-1)
