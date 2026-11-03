"""Deterministic, family-disjoint function-repair fixtures."""
from dataclasses import dataclass
import json


@dataclass(frozen=True)
class Task:
    family: str
    task_id: str
    split: str
    description: str
    buggy: str
    reference: str
    cases: tuple


# The reference code and expected outputs use separate implementations.
FAMILIES = (
    ("memory", "sum_threshold", "Sum values greater than or equal to {k}.",
     "sum(x for x in xs if x > {k})", "sum(x for x in xs if x >= {k})",
     lambda xs, k: sum(x if x >= k else 0 for x in xs)),
    ("memory", "count_nonmultiples", "Count values not divisible by {k}.",
     "sum(1 for x in xs if x % {k} == 0)", "sum(1 for x in xs if x % {k} != 0)",
     lambda xs, k: len(xs) - sum(x % k == 0 for x in xs)),
    ("memory", "upper_clip", "Return the list with each value capped above at {k}.",
     "[max(x, {k}) for x in xs]", "[min(x, {k}) for x in xs]",
     lambda xs, k: [k if x > k else x for x in xs]),
    ("memory", "last_match", "Return the last index of {k}, or -1 if absent.",
     "next((i for i, x in enumerate(xs) if x == {k}), -1)",
     "max((i for i, x in enumerate(xs) if x == {k}), default=-1)",
     lambda xs, k: len(xs) - 1 - xs[::-1].index(k) if k in xs else -1),
    ("calibration", "count_interval", "Count values in the inclusive interval [-{k}, {k}].",
     "sum(1 for x in xs if -{k} < x < {k})", "sum(1 for x in xs if -{k} <= x <= {k})",
     lambda xs, k: sum(abs(x) <= k for x in xs)),
    ("calibration", "first_multiple", "Return the first index divisible by {k}, or -1 if absent.",
     "next((i for i, x in enumerate(xs) if x % {k} != 0), -1)",
     "next((i for i, x in enumerate(xs) if x % {k} == 0), -1)",
     lambda xs, k: next((i for i in range(len(xs)) if xs[i] % k == 0), -1)),
    ("evaluation", "signed_distance", "Return the sum of absolute distances from {k}.",
     "sum(x - {k} for x in xs)", "sum(abs(x - {k}) for x in xs)",
     lambda xs, k: sum(max(x, k) - min(x, k) for x in xs)),
    ("evaluation", "remove_prefix", "Remove the longest leading prefix whose values are below {k}. Return the rest.",
     "[x for x in xs if x >= {k}]",
     "xs[next((i for i, x in enumerate(xs) if x >= {k}), len(xs)):]",
     lambda xs, k: list(next((xs[i:] for i in range(len(xs)) if xs[i] >= k), []))),
    ("evaluation", "adjacent_changes", "Count adjacent pairs whose absolute difference is at least {k}.",
     "sum(1 for a, b in zip(xs, xs[1:]) if abs(a - b) > {k})",
     "sum(1 for a, b in zip(xs, xs[1:]) if abs(a - b) >= {k})",
     lambda xs, k: sum(abs(xs[i] - xs[i-1]) >= k for i in range(1, len(xs)))),
)


def fixtures():
    tasks = []
    for split, family, description, buggy, reference, oracle in FAMILIES:
        for k in range(2, 5 if split == "memory" else 12):
            inputs = ([], [k], [-k], [k, k-1, 0, k+1, -k], [0, k, 0, k],
                      [-k-1, -k, k-1], [k+1, 0, -1, k], [0, 0, 0])
            tasks.append(Task(family, f"{family}-{k:02d}", split, description.format(k=k),
                              "def repair(xs):\n    return " + buggy.format(k=k),
                              "def repair(xs):\n    return " + reference.format(k=k),
                              tuple((tuple(xs), oracle(list(xs), k)) for xs in inputs)))
    return tuple(tasks)


def prompt(task, demonstrations, config):
    if len(demonstrations) != config["demonstrations"] or any(d.split != "memory" for d in demonstrations):
        raise ValueError("Expected worked repairs from the memory bank")
    if len({d.task_id for d in demonstrations}) != len(demonstrations):
        raise ValueError("Duplicate demonstration")
    examples = json.dumps([{"task": d.description, "buggy": d.buggy, "repair": d.reference}
                           for d in demonstrations], ensure_ascii=True)
    if len(examples.encode()) > config["max_demonstration_bytes"]:
        raise ValueError("Demonstrations exceed the byte ceiling")
    return ("Return Python source for a single function repair(xs). Use integer and list operations, "
            "comparisons, comprehensions, slices, and the builtins abs, sum, len, min, max, range, "
            "enumerate, zip, next, sorted, list, int, bool, all, any. "
            "Use no imports, attribute access, or code fences.\n"
            f"Worked repairs: {examples}\nTask: {task.description}\nBuggy function:\n{task.buggy}\n")
