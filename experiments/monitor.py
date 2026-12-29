# SPDX-License-Identifier: AGPL-3.0-only
"""Fit error risk from resolved forecasts. Never sees the simulator or its answers."""
from itertools import combinations
from statistics import mean

from learner import Attempt, evaluate


def features(rule, row):
    # Canonicalize columns by their role in the fitted expression, not their names.
    def signature(i):
        return tuple(sorted((sign, len(cols)) for sign, cols in rule if i in cols))
    roles = sorted((signature(i), value) for i, value in enumerate(row))
    values = [value for role, value in roles]
    return values + [a-b for a, b in combinations(values, 2)]


def calibrate(method, examples, query):
    attempt = Attempt([method], query)
    for example in examples:
        attempt.observe(example)
    return attempt.pool[0] if len(attempt.pool) == 1 else None


# A compact model of where the earlier method broke, independent of the method itself.
# [feature, gradient, intercept]. The constant zero is the untrained policy.
COLD = [0, 0, 0]


def risk(policy, x):
    i, slope, bias = policy
    return min(1, max(0, slope*x[i]+bias))


def loss(policy, rows):
    return mean((risk(policy, x)-bad)**2 for x, bad in rows)


def fit(rows, previous=COLD):
    train, check = rows[:160], rows[160:]
    rate = mean(y for x, y in train)
    flat = [0, 0, rate]
    candidates = [flat]
    for i in range(len(train[0][0])):
        center = mean(x[i] for x, y in train)
        variance = sum((x[i]-center)**2 for x, y in train)
        if variance:
            slope = sum((x[i]-center)*(y-rate) for x,y in train)/variance
            candidates.append([i, round(slope, 8), round(rate-slope*center, 8)])
    best = min(candidates, key=lambda p: loss(p, train))
    if loss(best, check) >= loss(flat, check):
        best = flat
    return best if loss(best, check) < loss(previous, check) else previous


def decide(policy, rule, target, candidates, cost, *, nearby=False):
    """Only unlabeled rows are available here. The budget permits at most one."""
    expected = risk(policy, features(rule, target))
    if expected <= cost:
        return None
    scores = [risk(policy, features(rule, x)) for x in candidates]
    if max(scores) <= cost:
        return None
    if nearby:
        # Exploratory: same gate and same cost, but test locally before generalizing.
        return min(range(len(scores)), key=lambda i: abs(scores[i]-expected))
    return scores.index(max(scores))


def verify(rule, target, requested, receipt):
    # A missing receipt is not a successful check.
    if receipt is None or requested != receipt[0] or receipt[1] is None:
        return "unknown", None
    x, observed = receipt
    if evaluate(rule, x) != observed:
        return "conflict", None
    return "consistent", evaluate(rule, target)
