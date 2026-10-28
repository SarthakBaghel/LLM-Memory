"""Strict, versioned JSON codecs for immutable policy state and selections."""

from dataclasses import asdict, fields
import json

from ..config import canonical_json
from ..contracts import (Eligibility, Evidence, PolicyState, Role, SelectedMemory,
                         Selection, SelectionContext)


def _keys(data, cls):
    if type(data) is not dict or set(data) != {f.name for f in fields(cls)}:
        raise ValueError("State/selection record has missing or unknown fields")


def _load(text):
    def unique(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise ValueError("Duplicate checkpoint JSON field")
            result[key] = value
        return result
    data = json.loads(text, object_pairs_hook=unique)
    if type(data) is not dict or set(data) != {"schema_version", "record"} or type(data["schema_version"]) is not int or data["schema_version"] != 1:
        raise ValueError("Unsupported policy checkpoint schema")
    return data["record"]


def state_to_json(state: PolicyState) -> str:
    if type(state) is not PolicyState:
        raise ValueError("Expected immutable policy state")
    return canonical_json({"schema_version": 1, "record": asdict(state)})


def state_from_json(text: str) -> PolicyState:
    data = _load(text)
    _keys(data, PolicyState)
    def evidence(row):
        _keys(row, Evidence)
        return Evidence(**{**row, "eligibility": Eligibility(row["eligibility"])})
    for key in ("evidence", "archived_epochs"):
        if type(data[key]) is not list:
            raise ValueError("Evidence checkpoint must contain arrays")
        data[key] = tuple(evidence(row) for row in data[key])
    return PolicyState(**data)


def selection_to_json(selection: Selection) -> str:
    if type(selection) is not Selection:
        raise ValueError("Expected immutable selection")
    return canonical_json({"schema_version": 1, "record": asdict(selection)})


def selection_from_json(text: str) -> Selection:
    data = _load(text)
    _keys(data, Selection)
    if type(data["entries"]) is not list:
        raise ValueError("Selection checkpoint must contain an array")
    entries = []
    for row in data["entries"]:
        _keys(row, SelectedMemory)
        entries.append(SelectedMemory(**{**row, "role": Role(row["role"])}))
    context = data["context"]
    if context is not None:
        _keys(context, SelectionContext)
        if type(context["relevant_suppressed_ids"]) is not list:
            raise ValueError("Reconsideration IDs must be an array")
        context = SelectionContext(**{**context, "relevant_suppressed_ids": tuple(context["relevant_suppressed_ids"])})
    return Selection(tuple(entries), context)
