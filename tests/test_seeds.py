from dataclasses import replace
from pathlib import Path
import numpy as np

from umem.config import SEED_NAMES, load_config
from umem.seeds import make_rngs

SEEDS = load_config(Path(__file__).resolve().parents[1] / "configs/phase0.json").seeds


def test_policy_changes_cannot_change_exogenous_streams():
    a = make_rngs(SEEDS, "stream-1", "similarity")
    b = make_rngs(replace(SEEDS, policy=999), "stream-1", "controller")
    for name in SEED_NAMES:
        same = np.array_equal(a[name].integers(0, 2**32, 20), b[name].integers(0, 2**32, 20))
        assert same == (name != "policy")


def test_advancing_one_rng_does_not_advance_others_and_restarts_reproduce():
    a = make_rngs(SEEDS, "stream-1", "controller")
    b = make_rngs(SEEDS, "stream-1", "controller")
    a["policy"].random(1000)
    a["feedback"].random(1000)
    for name in ("queries", "bank", "mapping", "perturbations"):
        assert np.array_equal(a[name].random(20), b[name].random(20))


def test_separate_stream_ids_produce_independent_draws():
    a = make_rngs(SEEDS, "stream-1", "p")
    b = make_rngs(SEEDS, "stream-2", "p")
    assert all(not np.array_equal(a[k].random(20), b[k].random(20)) for k in SEED_NAMES)
