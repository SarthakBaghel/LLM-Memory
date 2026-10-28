"""Beta(1+s,1+f) probabilities for integer outcome counts; no SciPy needed."""

import math

from ..config import probability
from ..contracts import integer


def posterior_mean(successes: int, failures: int) -> float:
    integer(successes)
    integer(failures)
    return (1 + successes) / (2 + successes + failures)


def probability_below(successes: int, failures: int, threshold: float) -> float:
    integer(successes)
    integer(failures)
    probability(threshold)
    if threshold == 0:
        return 0.0
    if threshold == 1:
        return 1.0
    a, n = successes + 1, successes + failures + 1
    if threshold == 0.5:
        # Exact rational binomial tail at the default threshold, then float.
        return sum(math.comb(n, j) for j in range(a, n+1)) / 2**n
    log_p, log_q = math.log(threshold), math.log1p(-threshold)
    result = math.fsum(math.exp(math.lgamma(n+1)-math.lgamma(j+1)-math.lgamma(n-j+1)
                                + j*log_p + (n-j)*log_q) for j in range(a, n+1))
    return min(1.0, max(0.0, result))
