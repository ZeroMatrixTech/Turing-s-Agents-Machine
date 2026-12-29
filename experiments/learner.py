# SPDX-License-Identifier: AGPL-3.0-only
"""Small symbolic learner. Inputs are numbers and bounded memory pages, never task labels."""
from itertools import combinations, permutations, product
from functools import lru_cache
import json

WIDTH = 5
# A formula is a sum of signed terms. Each term names one or two distinct columns.
COLUMNS = range(WIDTH)
TERMS = tuple(combinations(COLUMNS, 1)) + tuple(combinations(COLUMNS, 2))


def grammar():
    for n in range(1, 4):
        for terms in combinations(TERMS, n):
            for signs in product((-1, 1), repeat=n):
                yield tuple(zip(signs, terms))


def evaluate(rule, x):
    return sum(sign * (x[c[0]] if len(c) == 1 else x[c[0]] * x[c[1]])
               for sign, c in rule)


def fits(rule, evidence):
    return all(evaluate(rule, x) == y for x, y in evidence)


def induce(examples):
    """Reject ties among the simplest hypotheses. Caller holds out validation."""
    matches = [r for r in grammar() if fits(r, examples)]
    if not matches:
        return None
    # Prefer fewer arithmetic operations. A simple explanation remains provisional.
    cost = lambda r: sum(len(cols) for _,cols in r)
    minimum = min(map(cost, matches))
    best = [r for r in matches if cost(r)==minimum]
    return best[0] if len(best)==1 else None


@lru_cache(maxsize=32)
def align(rule):
    # No field names or preferred ordering. Collapse symmetric permutations.
    return frozenset(tuple(sorted((sign, tuple(sorted(order[i] for i in cols)))
                                  for sign, cols in rule))
                     for order in permutations(COLUMNS))


ALL = tuple(grammar())


def decode(raw):
    record = json.loads(raw)
    rule = tuple((sign, tuple(columns)) for sign, columns in record)
    if rule not in ALL:
        raise ValueError("outside the arithmetic grammar")
    return rule


class Attempt:
    """One anonymous problem. Eliminate hypotheses using calibration receipts only."""
    def __init__(self, rules, query):
        self.pool = set().union(*(align(r) for r in rules)) if rules else ALL
        self.query = query

    def observe(self, example):
        x, y = example
        self.pool = [r for r in self.pool if evaluate(r, x) == y]
        answers = {evaluate(r, self.query) for r in self.pool}
        if not answers:
            return None, "conflict"
        if len(answers) > 1:
            return None, "ambiguous"
        return answers.pop(), "answer"
