"""Strict numeric parsing and evaluator-only scoring. Never execute response text."""

from dataclasses import dataclass
from decimal import Decimal, InvalidOperation, localcontext
from enum import StrEnum
import math
import re

from .contracts import ObservedFeedback, finite
from .evaluation_contracts import QueryTruth

NUMBER = re.compile(r"[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][+-]?[0-9]+)?\Z")


class ParseError(StrEnum):
    MISSING = "missing_output"
    TOO_LONG = "output_too_long"
    FORMAT = "invalid_numeric_format"
    NONFINITE = "nonfinite_output"
    RANGE = "outside_float64_range"


@dataclass(frozen=True, slots=True)
class ParsedPrediction:
    value: Decimal | None
    error: ParseError | None


@dataclass(frozen=True, slots=True)
class EvaluationResult:
    # This entire record is evaluator-only. Pass only observed_feedback to a policy.
    prediction: str | None
    absolute_error: str | None
    true_success: bool
    observed_feedback: ObservedFeedback
    parse_error: ParseError | None


def parse_prediction(response: str | None) -> ParsedPrediction:
    if response is None:
        return ParsedPrediction(None, ParseError.MISSING)
    if type(response) is not str:
        return ParsedPrediction(None, ParseError.FORMAT)
    if len(response) > 256:
        return ParsedPrediction(None, ParseError.TOO_LONG)
    text = response.strip()
    if not text:
        return ParsedPrediction(None, ParseError.MISSING)
    if text.lower().lstrip("+-") in {"nan", "inf", "infinity"}:
        return ParsedPrediction(None, ParseError.NONFINITE)
    if NUMBER.fullmatch(text) is None:
        return ParsedPrediction(None, ParseError.FORMAT)
    try:
        value = Decimal(text)
        float_value = float(value)
    except (InvalidOperation, ValueError, OverflowError):
        return ParsedPrediction(None, ParseError.RANGE)
    if not value.is_finite() or not math.isfinite(float_value) or (value != 0 and float_value == 0):
        return ParsedPrediction(None, ParseError.RANGE)
    return ParsedPrediction(value, None)


def evaluate_response(response: str | None, truth: QueryTruth, tolerance: float) -> EvaluationResult:
    if type(truth) is not QueryTruth:
        raise ValueError("Evaluation requires an evaluator-only query record")
    finite(tolerance)
    if tolerance <= 0:
        raise ValueError("Success tolerance must be positive")
    parsed = parse_prediction(response)
    error = None
    success = False
    if parsed.value is not None:
        # Preserve decimal boundary distinctions instead of binary subtraction
        # artifacts (for example, 2.1 - 1.1 > 1.0 in ordinary float arithmetic).
        with localcontext() as context:
            context.prec = 1000
            delta = abs(parsed.value - Decimal(repr(truth.target)))
            success = delta <= Decimal(repr(tolerance))
            error = str(delta)
    observed = ObservedFeedback(success != truth.flip_feedback)
    return EvaluationResult(str(parsed.value) if parsed.value is not None else None,
                            error, success, observed, parsed.error)
