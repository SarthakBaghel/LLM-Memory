from dataclasses import replace
from decimal import Decimal
from pathlib import Path
import json
import re

import pytest

from umem.benchmark import Family, generate_stream, load_generator_config
from umem.config import load_config
from umem.contracts import Memory, MemoryBank, Query, Role, SelectedMemory, Selection
from umem.prompts import render_prompt
from umem.retrieval import ranked_candidates, nearest_selection

ROOT = Path(__file__).resolve().parents[1]


def test_cosine_scale_ties_zero_vectors_and_order_invariance():
    bank = MemoryBank((Memory("z", (0.0, 0.0), 0), Memory("b", (1.0, 0.0), 0),
                       Memory("a", (2.0, 0.0), 0), Memory("negative", (-1.0, 0.0), 0)))
    q = Query("s", 0, (1.0, 0.0))
    ranked = ranked_candidates(q, bank)
    assert [(e.memory_id, e.similarity) for e in ranked] == [("a", 1), ("b", 1), ("z", 0.5), ("negative", 0)]
    assert ranked_candidates(q, MemoryBank(tuple(reversed(bank.entries)))) == ranked
    zero = ranked_candidates(Query("s", 0, (0.0, 0.0)), bank)
    assert all(e.similarity == 0.5 for e in zero)
    assert [e.memory_id for e in zero] == sorted(m.memory_id for m in bank.entries)


def test_large_finite_vectors_do_not_overflow_and_dimensions_are_checked():
    bank = MemoryBank((Memory("m", (1e308, 1e308), 1.0),))
    assert ranked_candidates(Query("s", 0, (1e308, 1e308)), bank)[0].similarity == pytest.approx(1)
    with pytest.raises(ValueError, match="dimension"):
        ranked_candidates(Query("s", 0, (1.0,)), bank)
    with pytest.raises(ValueError):
        nearest_selection(Query("s", 0, (1.0, 1.0)), bank, 2)


def test_prompt_is_independent_of_policy_order_scores_and_roles():
    config = load_config(ROOT / "configs/phase0.json")
    stream = generate_stream(config.benchmark, load_generator_config(ROOT / "configs/benchmark.json"), config.seeds, Family.DEVELOPMENT, 905, 5)
    q = stream.public.queries[0]
    selected = nearest_selection(q, stream.public.bank, 6)
    first = render_prompt(q, stream.public.bank, selected, input_decimals=3)
    changed = Selection(tuple(replace(item, ranking_score=999, similarity=0, role=Role.PROBATION) for item in reversed(selected.entries)))
    second = render_prompt(q, stream.public.bank, changed, input_decimals=3)
    assert first.text == second.text
    assert first.sha256 == second.sha256
    assert [e.memory_id for e in first.selection.entries] == [e.memory_id for e in second.selection.entries]
    for forbidden in ("corrupted", "flip_feedback", "weights", "target", "ranking_score", "probation", "m-000"):
        assert forbidden not in first.text
    outputs = re.findall(r"output=([^\n]+)", first.text)
    memories = {m.memory_id: m for m in stream.public.bank.entries}
    for entry, output in zip(first.selection.entries, outputs):
        assert float(output) == memories[entry.memory_id].stored_output
    assert len(outputs) == 6
    query_text = re.search(r"Query input=(\[[^\n]+\])", first.text).group(1)
    assert tuple(json.loads(query_text)) == q.features


def test_prompt_refuses_unknown_memories_changed_precision_and_silent_short_context():
    bank = MemoryBank((Memory("m", (0.123,), 1),))
    query = Query("s", 0, (0.456,))
    with pytest.raises(ValueError):
        render_prompt(query, bank, Selection((SelectedMemory("absent", 1, 1),)), input_decimals=3, retrieval_count=1)
    with pytest.raises(ValueError, match="precision"):
        render_prompt(query, bank, nearest_selection(query, bank, 1), input_decimals=1, retrieval_count=1)
    with pytest.raises(ValueError, match="count"):
        render_prompt(query, bank, Selection(()), input_decimals=3)
    assert "(none)" in render_prompt(query, bank, Selection(()), input_decimals=3, allow_no_memory=True).text
