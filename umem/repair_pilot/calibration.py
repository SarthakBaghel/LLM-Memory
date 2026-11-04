"""Deterministic matched swaps and ridge calibration."""
from collections import Counter
from dataclasses import dataclass
import hashlib
import math
import re

import numpy as np


def terms(text):
    return Counter(re.findall(r"[a-z]+|[<>!=%]+", text.lower()))


def cosine(a, b):
    return sum(v * b[k] for k, v in a.items()) / (
        math.sqrt(sum(v*v for v in a.values()) * sum(v*v for v in b.values())) or 1)


def relevance(task, memory):
    return cosine(terms(task.description + task.buggy), terms(memory.description + memory.buggy))


def baseline(task, memory):
    return tuple(sorted(memory, key=lambda m: (-relevance(task, m), m.task_id))[:3])


@dataclass(frozen=True)
class Swap:
    position: int
    incoming: object
    features: tuple


FEATURES = ("relevance_delta", "description_similarity_delta", "buggy_code_similarity_delta",
            "incoming_relevance", "position")


def alternatives(task, memory, selected):
    for index, outgoing in enumerate(selected):
        for incoming in sorted(memory, key=lambda item: item.task_id):
            if incoming in selected:
                continue
            size = lambda m: len((m.description + m.buggy + m.reference).encode())
            delta = relevance(task, incoming) - relevance(task, outgoing)
            if abs(delta) > .25 or abs(size(incoming) - size(outgoing)) > 80:
                continue
            yield Swap(index, incoming, (
                delta,
                cosine(terms(task.description), terms(incoming.description)) -
                cosine(terms(task.description), terms(outgoing.description)),
                cosine(terms(task.buggy), terms(incoming.buggy)) -
                cosine(terms(task.buggy), terms(outgoing.buggy)),
                relevance(task, incoming), index / 2,
            ))


def replace_one(selected, swap):
    return selected[:swap.position] + (swap.incoming,) + selected[swap.position+1:]


def matched(task, memory, selected):
    options = list(alternatives(task, memory, selected))
    if not options:
        raise ValueError(f"No eligible matched replacement for {task.task_id}")
    return min(options, key=lambda swap: hashlib.sha256(
        f"calibration-v1:{task.task_id}:{swap.position}:{swap.incoming.task_id}".encode()).digest())


def fit(features, deltas):
    x = np.asarray(features, dtype=float)
    y = np.asarray(deltas, dtype=float)
    mean, scale = x.mean(axis=0), x.std(axis=0)
    scale = np.where(scale > 1e-12, scale, 1.0)
    z = (x - mean) / scale
    weights = np.linalg.solve(z.T @ z + np.eye(x.shape[1]), z.T @ (y - y.mean()))
    return {"features": list(FEATURES), "mean": mean.tolist(), "scale": scale.tolist(),
            "weights": weights.tolist(), "intercept": float(y.mean()), "ridge_penalty": 1,
            "decision": "Take the eligible swap with largest strictly positive predicted delta"}


def choose(model, options):
    def predict(swap):
        z = (np.asarray(swap.features) - model["mean"]) / model["scale"]
        return float(z @ model["weights"] + model["intercept"])

    best = max(options, key=predict, default=None)
    return best if best is not None and predict(best) > 0 else None
