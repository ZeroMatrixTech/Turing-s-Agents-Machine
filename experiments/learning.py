# SPDX-License-Identifier: AGPL-3.0-only
"""Synthetic lessons, process restart, blind prediction and separate scoring."""
from collections import Counter
import json
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from random import Random
import subprocess
import tempfile

from learner import Attempt, align, decode, evaluate, fits, induce
from body.tape import Tape
from body.window import Window, encode

GRANT = (1, {"practice"})


def session(tape, name):
    tape.start(name, "比较可检验的办法", GRANT)
    return Window(tape, name, lambda _: GRANT, budget=720, reserve=180)


def read(window, obj):
    data, _ = window.map(obj)
    page = json.loads(data)["evidence"][-1]
    assert page["obj"] == obj and page["pages"] == 1 and not page["changed"]
    return page


def lesson(tape, window, name, examples, frozen):
    # Only training receipts enter induction. Write evidence even on failed revisions.
    observed = []
    for i, example in enumerate(examples):
        key = f"{name}-{i}"
        tape.create(key, "经历", "practice", encode(example).decode(), "合成回执", "页段")
        observed.append(json.loads(read(window, key)["text"]))
    candidate = induce(observed[:-3])
    if not candidate or not fits(candidate, observed[-3:]):
        return None
    if frozen and fits(frozen, observed):
        return None
    raw = encode(candidate).decode()
    base = tape.latest("rule")
    source = f"{name}-0..{len(examples)-1}"
    if base is None:
        tape.create("rule", "方法", "practice", raw, source, "归纳")
    else:
        tape.revise("rule", base, raw, source, "归纳", replaces=base)
    return candidate


def pages(rng, scales, count):
    # A page index and two corresponding origins, scans per page, irrelevant shelf.
    for i in range(count):
        start = rng.randint(2, 19)
        page = start + rng.randint(1, 18)
        first = rng.randint(5, 47)
        scans = scales[i % len(scales)]
        x = [page, start, first, scans, rng.randint(1, 9)]
        yield x, first + sum(scans for _ in range(start, page))


def train(tape):
    rng = Random(712)
    w = session(tape, "work")
    original = list(pages(rng, [1], 12))
    first = lesson(tape, w, "plain", original, None)
    assert first
    assert len(encode(first)) <= 96
    # Freeze the old version in another activity before the correction.
    shadow = session(tape, "frozen")
    assert decode(read(shadow, "rule")["text"]) == first
    extended = list(pages(rng, [2, 3, 5], 12))
    missed = sum(evaluate(first, x) != y for x, y in extended)
    assert missed
    bad = original + extended
    bad[-1] = (bad[-1][0], bad[-1][1]+1)
    assert lesson(tape, w, "noise", bad, first) is None
    early = original + extended
    early[0] = (early[0][0], early[0][1]+1)
    assert lesson(tape, w, "early", early, first) is None
    assert tape.latest("rule") == 1
    revised = lesson(tape, w, "recheck", original+extended, first)
    assert revised and fits(revised, original) and tape.latest("rule") == 2
    # A second world agrees on every original example but differs on enlarged scans.
    alternate = [(x, y+x[1]*(x[3]-1)) for x,y in original+extended]
    other = induce(alternate[:-3])
    assert other and fits(other, alternate[-3:]) and other != revised
    tape.create("rival", "方法", "practice", encode(other).decode(), "合成反事实", "归纳")
    # The last lesson displaced the earlier receipts. No training context survives restart.
    assert all(p["obj"].startswith("recheck-") for p in json.loads(w.input())["evidence"])
    assert json.loads(shadow.input())["evidence"][0]["changed"] == 1
    print(f"PASS v1 misses={missed}/12; rejected bad validation; v2 retained old cases")
    print("OBSERVE v1", first, "v2", revised, flush=True)


def recall(tape):
    # New process and a clean activity. No learning examples in the prediction prompt.
    current = session(tape, "new")
    new = decode(read(current, "rule")["text"])
    rival = decode(read(current, "rival")["text"])
    old = Window(tape, "frozen", lambda _: GRANT, budget=720, reserve=180)
    page = json.loads(old.input())["evidence"][0]
    assert page["version"] == 1 and page["changed"]
    assert set(align(new)).isdisjoint(align(rival))
    return {"empty": [], "v1": [decode(page["text"])], "rival": [rival],
            "v2": [new], "mixed": [rival, new]}


def trial(kind, rng):
    # The learner sees anonymous columns. Each problem has its own permutation.
    order = rng.sample(range(5), 5)
    def row(step):
        origin = rng.randint(21, 60)
        anchor = rng.randint(51, 110)
        distractor = rng.randint(6, 28)
        if kind == "book":
            rate = 1
        elif kind == "encoder":
            rate = -rng.choice([7, 11, 13])
        else:
            rate = rng.choice([24, 25, 30])
        fields = [origin+step, origin, anchor, rate, distractor]
        # Independent oracle: count ticks, optionally skip a segment after step 8.
        value = anchor
        for tick in range(1, step+1):
            value += rate
            if kind in ("visible", "hidden") and tick == 9:
                value += 17
        if kind == "alternate":
            value = anchor + fields[0]*rate - origin
        return [fields[i] for i in order], value

    examples = [row(3), row(12 if kind == "visible" else 7)]
    query, truth = row(rng.randint(19, 39))
    # Keep the original PRNG stream for the first two rows and target.
    challenge = row(16)
    return examples + [challenge], query, truth


def results(c):
    return "/".join(str(c[k]) for k in ("hit","wrong","ambiguous","conflict"))


def score(decision, truth):
    answer, status = decision
    if answer is None:
        return status
    return "hit" if answer == truth else "wrong"


def test(tape):
    arms = recall(tape)
    modes = ("one", "two", "ask", "three")
    print("ORDER hit/wrong/ambiguous/conflict. ask+ = extra examples per 100 trials")
    twins = []
    for kind in ("book", "video", "encoder", "visible", "hidden", "alternate"):
        counts = {mode:{name:Counter() for name in arms} for mode in modes}
        extra, selected = Counter(), Counter()
        for seed in range(12017,12022):
            rng = Random(seed)
            for _ in range(20):
                examples, query, truth = trial(kind, rng)
                # Paired worlds are indistinguishable until the challenge.
                if kind == "video":
                    twins.append((examples[:2], query, truth))
                if kind == "hidden":
                    rows, target, original = twins.pop(0)
                    assert (rows, target) == (examples[:2], query) and original != truth
                for name, rules in arms.items():
                    attempt = Attempt(rules, query)
                    one = attempt.observe(examples[0])
                    ask = one[1] == "ambiguous"
                    extra[name] += ask
                    two = attempt.observe(examples[1])
                    if name == "mixed":
                        # Only inspect surviving structures after the blind decision.
                        left = [label for label in ("v2","rival")
                                if not align(arms[label][0]).isdisjoint(attempt.pool)]
                        selected["+".join(left) or "neither"] += 1
                    three = attempt.observe(examples[2])
                    for mode, decision in zip(modes, (one,two,two if ask else one,three)):
                        counts[mode][name][score(decision,truth)] += 1
        for mode, group in counts.items():
            assert all(sum(c.values()) == 100 for c in group.values())
            print(kind, mode, " ".join(
                f"{n}={results(c)}" + (f"+{extra[n]}" if mode=="ask" else "")
                for n,c in group.items()))
        print("SURVIVORS after two", kind, dict(selected))
        if kind in ("video", "encoder"):
            gain = counts["two"]["v2"]["hit"]-counts["two"]["empty"]["hit"]
            print("PRIMARY", kind, "v2-empty", gain, "strict gain", gain>0)
    assert not twins
    print("PASS complete replay, indistinguishable inputs checked, no answer feedback")


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("checks require assertions")
    if len(sys.argv)==1:
        with tempfile.TemporaryDirectory() as d:
            for stage in ("train", "test"):
                subprocess.run([sys.executable, "-B", __file__, stage, str(Path(d)/"lab.db")], check=True)
    else:
        {"train":train, "test":test}[sys.argv[1]](Tape(sys.argv[2]))
