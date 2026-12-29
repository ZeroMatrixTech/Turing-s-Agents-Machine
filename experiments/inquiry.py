# SPDX-License-Identifier: AGPL-3.0-only
"""Questions as competing observable predictions. No simulator imports."""
from collections import Counter
from itertools import combinations

from learner import evaluate


def key(x, axes):
    return tuple(x[i] for i in axes)


def explain(history):
    """Infer minimal repeated lookup relations from (input, forecast, reading)."""
    if not history or not any(y != p for x, p, y in history):
        return "quiet", {}
    for size in (1, 2):
        hypotheses = {}
        for axes in combinations(range(len(history[0][0])), size):
            table, support = {}, Counter()
            for x, p, y in history:
                k = key(x, axes)
                if table.setdefault(k, y-p) != y-p:
                    break
                support[k] += 1
            else:
                if min(support.values()) >= 2:
                    hypotheses[axes] = table
        if hypotheses:
            return ("single" if len(hypotheses)==1 else "open"), hypotheses
    return "unexplained", {}


def moves(history):
    """Derive safe one-control interventions from past settings, not given probes."""
    levels = [sorted(set(col)) for col in zip(*(x for x, _, _ in history))]
    seen = {x for x, _, _ in history}
    options = {}
    for x, forecast, observed in history:
        for i, values in enumerate(levels):
            for value in values:
                candidate = x[:i] + (value,) + x[i+1:]
                if candidate in seen:
                    continue
                # One physical setting may have several historical starting points.
                weight = abs(observed-forecast)
                if candidate not in options or weight > options[candidate][0]:
                    options[candidate] = weight, x
    return options


def propose(method, hypotheses, options, mode, rng):
    """Select a design before any new observation. Equal prior per explanation."""
    def predict(x):
        base = evaluate(method, x)
        return {axes:base + table[key(x, axes)] for axes, table in hypotheses.items()}

    # No counterfactual prediction outside the support of any rival.
    options = {x:v for x,v in options.items()
               if all(key(x,a) in table for a,table in hypotheses.items())}
    if not options:
        return None
    if mode == "split":
        # Strong control: any discriminating point, chosen uniformly.
        shuffled = list(options)
        rng.shuffle(shuffled)
        for x in shuffled:
            predictions = predict(x)
            if len(set(predictions.values()))>1:
                return x, predictions
        return None
    if mode == "active":
        best, selected = 0, None
        for x in options:
            outcomes = predict(x)
            sizes = Counter(outcomes.values())
            # Number of ordered pairs separated by this measurement.
            gain = len(outcomes)**2 - sum(n*n for n in sizes.values())
            if gain > best:
                best, selected = gain, (x, outcomes)
        return selected
    if mode == "random":
        x = rng.choice(list(options))
    elif mode == "residual":
        peak = max(weight for weight, _ in options.values())
        x = rng.choice([x for x, (weight, _) in options.items() if weight == peak])
    else:
        raise ValueError(mode)
    return x, predict(x)


def update(hypotheses, plan, receipt):
    point, predicted = plan
    if receipt is None or receipt[0] != point or receipt[1] is None:
        return "unknown", hypotheses
    remaining = {a:t for a,t in hypotheses.items() if predicted[a] == receipt[1]}
    if not remaining:
        return "refuted", {}
    return ("single" if len(remaining)==1 else "open"), remaining


def challenge(method, hypotheses, history, used):
    """Exploratory: try to refute the survivor where pair coverage is weakest."""
    if len(hypotheses) != 1:
        return None
    from itertools import product
    rows = [x for x, _, _ in history]
    levels = [sorted(set(col)) for col in zip(*rows)]
    pairs = list(combinations(range(len(levels)), 2))
    known = {ij: {key(x, ij) for x in rows} for ij in pairs}
    axes, table = next(iter(hypotheses.items()))
    best, plan = 0, None
    for x in product(*levels):
        if x in used or key(x, axes) not in table:
            continue
        novelty = sum(key(x, ij) not in known[ij] for ij in pairs)
        if novelty > best:
            best = novelty
            plan = x, {axes: evaluate(method, x) + table[key(x, axes)]}
    return plan
