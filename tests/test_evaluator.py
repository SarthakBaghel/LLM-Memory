from decimal import Decimal
import pytest

from umem.evaluation_contracts import QueryTruth
from umem.evaluator import ParseError, evaluate_response, parse_prediction


@pytest.mark.parametrize("text,expected", [("1", "1"), (" -2.5\n", "-2.5"), ("+.5", "0.5"), ("2.", "2"), ("1.25e-3", "0.00125"), ("-0", "0")])
def test_valid_numeric_forms(text, expected):
    parsed = parse_prediction(text)
    assert parsed.error is None
    assert parsed.value == Decimal(expected)


@pytest.mark.parametrize("text,error", [
    (None, ParseError.MISSING), ("", ParseError.MISSING), (" \n", ParseError.MISSING),
    ("NaN", ParseError.NONFINITE), ("-Infinity", ParseError.NONFINITE),
    ("1e309", ParseError.RANGE), ("1e-99999", ParseError.RANGE),
    ("answer: 1", ParseError.FORMAT), ("1 2", ParseError.FORMAT), ("1\n2", ParseError.FORMAT),
    ('"1"', ParseError.FORMAT), ("```1```", ParseError.FORMAT),
    ("__import__('os').system('echo unsafe')", ParseError.FORMAT),
    ("1"*257, ParseError.TOO_LONG), (True, ParseError.FORMAT), ([], ParseError.FORMAT),
])
def test_invalid_outputs_fail_without_execution(text, error):
    assert parse_prediction(text).error is error


def test_boundary_scoring_uses_exact_decimal_difference():
    truth = QueryTruth("s", 0, 1.1, False)
    assert evaluate_response("2.1", truth, 1.0).true_success
    assert evaluate_response("0.1", truth, 1.0).true_success
    assert not evaluate_response("2.10000000000000001", truth, 1.0).true_success
    assert not evaluate_response("0.09999999999999999", truth, 1.0).true_success


def test_noisy_feedback_changes_only_observed_label():
    exact = evaluate_response("6", QueryTruth("s", 0, 5.0, False), 1.0)
    flipped = evaluate_response("6", QueryTruth("s", 0, 5.0, True), 1.0)
    assert exact.prediction == flipped.prediction and exact.absolute_error == flipped.absolute_error
    assert exact.true_success and flipped.true_success
    assert exact.observed_feedback.success and not flipped.observed_feedback.success
    invalid = evaluate_response("bad", QueryTruth("s", 0, 5.0, True), 1.0)
    assert not invalid.true_success and invalid.observed_feedback.success
    assert invalid.absolute_error is None and invalid.parse_error is ParseError.FORMAT


def test_tolerance_and_truth_boundary():
    with pytest.raises(ValueError):
        evaluate_response("1", QueryTruth("s", 0, 1.0, False), 0)
    with pytest.raises(ValueError):
        evaluate_response("1", object(), 1.0)
