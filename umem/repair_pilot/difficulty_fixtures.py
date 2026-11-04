"""Harder development fixtures with independent expected-output generators."""

from .benchmark import Task


CREDIT_DESCRIPTION = (
    "Start with balance 0, deferred credit 0, and capacity {k}. Process xs in order. "
    "A positive value deposits as much as fits and adds the rest to deferred credit. "
    "A negative value withdraws its absolute value if the balance covers it exactly or with room to spare. "
    "An unaffordable withdrawal leaves the balance alone and clears all deferred credit. "
    "A zero transfers as much deferred credit as fits into the balance and retains any remainder. "
    "Return the balance after each operation."
)

CREDIT_BODY = """def repair(xs):
    balance = 0
    deferred = 0
    history = []
    for value in xs:
        if value > 0:
            deposit = min({k} - balance, value)
            balance = balance + deposit
            deferred = deferred + value - deposit
        elif value < 0:
            if balance {withdraw} -value:
                balance = balance + value
            else:
                deferred = 0
        else:
            transfer = min(deferred, {k} - balance)
            balance = balance + transfer
            deferred = {remainder}
        history = history + [balance]
    return history
"""


def _credit_expected(xs, capacity):
    # Model individual credit units instead of the candidate's counter arithmetic.
    active = []
    waiting = []
    history = []
    for operation in xs:
        if operation > 0:
            combined = active + [1] * operation
            active, overflow = combined[:capacity], combined[capacity:]
            waiting.extend(overflow)
        elif operation == 0:
            combined = active + waiting
            active, waiting = combined[:capacity], combined[capacity:]
        elif len(active) + operation >= 0:
            del active[len(active) + operation:]
        else:
            waiting.clear()
        history.append(len(active))
    return history


def _credit_inputs(k):
    return (
        (), (0,), (1, -1, 0), (k, -k, 0),
        (k + 2, -1, 0, -1, 0), (k + 2, 0, -2, 0),
        (k + 3, -k - 1, -1, 0), (k + 3, -k, 0, -1, 0),
        (k - 1, 2, 2, -2, 0, -1, 0), (0, -2, 2, 0),
        (k + 5, -2, 0, 0, -k, 0), (k + 2, -1, 1, -1, 0, -1, 0),
    )


PAIR_DESCRIPTION = (
    "Find two indices i and j with i < j, j-i at most {k}, and different values at those indices. "
    "Choose the pair whose value sum is closest to {target}. Break ties by larger sum, then "
    "smaller index distance, then smaller i. Return [i, j], or [] if no pair is eligible."
)

PAIR_BODY = """def repair(xs):
    best = []
    best_key = []
    for i in range(len(xs)):
        for j in range(i + 1, min(len(xs), i + {k} {end})):
            if xs[i] != xs[j]:
                total = xs[i] + xs[j]
                key = [abs(total - ({target})), {tie}, j - i, i]
                if not best or key < best_key:
                    best = [i, j]
                    best_key = key
    return best
"""


def _pair_expected(xs, span, target):
    eligible = [(i, j, x + y) for i, x in enumerate(xs)
                for j, y in enumerate(xs) if 0 < j - i <= span and x != y]
    if not eligible:
        return []
    distance = min(abs(total - target) for _, _, total in eligible)
    closest = [row for row in eligible if abs(row[2] - target) == distance]
    largest_sum = max(total for _, _, total in closest)
    return list(min(((i, j) for i, j, total in closest if total == largest_sum),
                    key=lambda pair: (pair[1] - pair[0], pair[0])))


def _pair_inputs(k, target):
    # At the distance limit, the first and last values form the only exact pair.
    return (
        (), (target,), (1, 1, 1, 1), (target + 3, -3),
        (100,) + (0,) * (k - 1) + (target - 100,),
        (100, target - 101, target - 99),
        (target - 99, 100, target - 101),
        (-8, 1, 3, 1, -8), (5, -2, 5, -2, 5),
        (0, target + 2, -2, target, target + 2),
        (target - 6, 3, 4, -3, 2, 6),
        (6, 6, 2, -1, -5, 3, 3, 4),
    )


WINDOW_DESCRIPTION = (
    "Find a longest nonempty contiguous window of xs that contains no zero, has maximum minus "
    "minimum at most {k}, and contains at most one adjacent decrease. An adjacent decrease means "
    "the next value is strictly smaller than the previous value. Break ties by greater sum, "
    "then later starting index. Return [start, end] with an exclusive end, or [] if no window qualifies."
)

WINDOW_BODY = """def repair(xs):
    best = []
    best_key = []
    for start in range(len(xs)):
        for end in range(start + 1, len(xs) + 1):
            part = xs[start:end]
            decreases = sum(1 for a, b in zip(part, part[1:]) if b < a)
            if 0 not in part and max(part) - min(part) <= {k} and decreases <= {decreases}:
                key = [end - start, sum(part), {tie}]
                if not best or key > best_key:
                    best = [start, end]
                    best_key = key
    return best
"""


def _window_expected(xs, spread):
    best = []
    best_sum = 0
    for start, first in enumerate(xs):
        low = high = previous = first
        total = decreases = 0
        for end in range(start, len(xs)):
            value = xs[end]
            low = min(low, value)
            high = max(high, value)
            decreases += value < previous
            if value == 0 or high - low > spread or decreases > 1:
                break
            previous = value
            total += value
            length = end + 1 - start
            best_length = best[1] - best[0] if best else 0
            if length > best_length or (length == best_length and total >= best_sum):
                best, best_sum = [start, end + 1], total
    return best


def _window_inputs(k):
    return (
        (), (0, 0, 0), (-3,), (1, 2, 2, 3), (3, 1, 2, 3),
        (1, 1, 0, 1, 1), (1, 1, 0, 2, 2), (-3, -2, 0, -3, -2),
        (1, k + 1, 1, k + 1, k + 2), (4, 3, 2, 1),
        (-1, -2, -3, 0, -3, -2, -3), (1, k + 2, 2, 0, 2, k + 1, 2),
    )


def fixtures():
    """Return (task, plausible incomplete patch) pairs for the difficulty screen."""
    tasks = []
    for k in range(3, 7):
        cases = tuple((xs, _credit_expected(xs, k)) for xs in _credit_inputs(k))
        description = CREDIT_DESCRIPTION.format(k=k)
        buggy = CREDIT_BODY.format(k=k, withdraw=">", remainder="0")
        plausible = CREDIT_BODY.format(k=k, withdraw=">=", remainder="0")
        reference = CREDIT_BODY.format(k=k, withdraw=">=", remainder="deferred - transfer")
        tasks.append((Task("deferred_credit", f"deferred_credit-{k:02d}", "development",
                           description, buggy, reference, cases), plausible))
    for k, target in ((2, 1), (3, 4), (4, -2), (5, 7)):
        cases = tuple((xs, _pair_expected(xs, k, target)) for xs in _pair_inputs(k, target))
        description = PAIR_DESCRIPTION.format(k=k, target=target)
        buggy = PAIR_BODY.format(k=k, target=target, end="", tie="total")
        plausible = PAIR_BODY.format(k=k, target=target, end="+ 1", tie="total")
        reference = PAIR_BODY.format(k=k, target=target, end="+ 1", tie="-total")
        tasks.append((Task("bounded_pair", f"bounded_pair-{k:02d}", "development",
                           description, buggy, reference, cases), plausible))
    for k in range(2, 6):
        cases = tuple((xs, _window_expected(xs, k)) for xs in _window_inputs(k))
        description = WINDOW_DESCRIPTION.format(k=k)
        buggy = WINDOW_BODY.format(k=k, decreases=0, tie="-start")
        plausible = WINDOW_BODY.format(k=k, decreases=1, tie="-start")
        reference = WINDOW_BODY.format(k=k, decreases=1, tie="start")
        tasks.append((Task("window_with_descent", f"window_with_descent-{k:02d}", "development",
                           description, buggy, reference, cases), plausible))
    return tuple(tasks)
