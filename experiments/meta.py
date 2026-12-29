# SPDX-License-Identifier: AGPL-3.0-only
"""Blinded one-probe lab. Only synthetic outcomes. No test feedback in training."""
from collections import Counter
import json
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from random import Random
from statistics import mean, pstdev
import subprocess
import tempfile

from learner import decode, evaluate
from learning import session, read, train
from monitor import COLD, calibrate, decide, features, fit, verify
from body.tape import Tape
from body.window import encode

WORLDS = ("position", "rate", "stable", "invisible", "independent", "band")


def problem(rng):
    order = rng.sample(range(5), 5)

    def row(step, factor):
        start = rng.randint(40, 100)
        offset = rng.randint(80, 200)
        fields = [start+step, start, offset, factor, rng.randint(1, 150)]
        return tuple(fields[i] for i in order), offset + step*factor, step, factor

    def draw():
        return row(rng.randint(8, 40), rng.randint(8, 40))

    examples = [row(i, rng.randint(1, 6))[:2] for i in (2, 4, 6)]
    target = draw()
    probes = []
    while len(probes) < 8:
        item = draw()
        if item[0] != target[0] and item not in probes:
            probes.append(item)
    return examples, target, probes, rng.randint(14, 30), rng.randrange(3) != 0


def answer(world, row, gate, changed, is_target):
    _, normal, step, factor = row
    if world == "invisible":
        return normal + (17 if is_target else 0)
    broken = ((world == "band" and gate <= step < gate + 7) or
              (world == "position" and step >= gate) or
              (world == "rate" and factor >= gate))
    return normal + (17 if changed and broken else 0)


def study(tape):
    train(tape)
    w = session(tape, "reflect")
    method = decode(read(w, "rule")["text"])
    rng = Random(31109)
    histories = {name: [] for name in WORLDS[:3]}
    while len(histories["position"]) < 240:
        examples, target, _, gate, changed = problem(rng)
        rule = calibrate(method, examples, target[0])
        if rule is None:
            continue
        x = features(rule, target[0])
        forecast = evaluate(rule, target[0])
        for world, rows in histories.items():
            bad = int(forecast != answer(world, target, gate, changed, True))
            rows.append((x, bad))
    # Paired error-label ablation, identical inputs and marginal error count.
    for name in ("position", "rate"):
        labels = [y for _, y in histories[name]]
        rng.shuffle(labels)
        histories["shuffle-"+name] = list(zip((x for x,_ in histories[name]), labels))

    previous = COLD
    for name, rows in histories.items():
        branch = name in ("position","rate")
        base = previous if branch else COLD
        policy = fit(rows, base)
        key = "monitor" if branch else name
        raw = encode(policy).decode()
        if name == "rate":
            if policy != previous:
                tape.revise(key, 1, raw, "batch-2", "risk", replaces=1)
        else:
            tape.create(key,"经验的范围","practice",raw,"batch-"+name,"risk")
        if branch:
            previous = policy
        # Freeze the active strategy in a separate activity before the next batch.
        view = session(tape, "policy-"+name)
        read(view, key)
        print("LEARN", name, "errors",sum(y for _,y in rows), "of",len(rows),policy)
    # Zero-error feedback after both stages must also retire needless checking.
    assert fit(histories["stable"], previous) == COLD
    assert tape.latest("rule") == 2


def restore(tape, name):
    from body.window import Window
    from learning import GRANT
    old = Window(tape, "policy-"+name, lambda _: GRANT, budget=720, reserve=180)
    page = json.loads(old.input())["evidence"][0]
    return json.loads(page["text"])


def standardized_far(rule, inputs, examples):
    rows = [features(rule,x) for x in inputs]
    calibration = [features(rule,x) for x,_ in examples]
    center = [mean(c) for c in zip(*calibration)]
    scales = [pstdev(c) or 1 for c in zip(*(rows+calibration))]
    return max(range(len(rows)), key=lambda j: sum(
        ((v-m)/s)**2 for v,m,s in zip(rows[j],center,scales)))


def measure(rule, target, probes, index, world, gate, changed, counts, noise):
    # Only the chosen probe may return a receipt. Truth used solely by the scorer.
    forecast = evaluate(rule, target[0])
    result = forecast
    if index is not None:
        selected = probes[index]
        observed = (selected[1] + 17*noise[index] if world == "independent"
                    else answer(world, selected, gate, changed, False))
        receipt = selected[0], observed
        status, result = verify(rule, target[0], selected[0], receipt)
        assert status in ("consistent","conflict")
        counts["checked"] += 1
    truth = (target[1] + 17*noise[-1] if world == "independent"
             else answer(world, target, gate, changed, True))
    wrong = forecast != truth
    counts["original"] += wrong
    if result is None:
        counts["caught" if wrong else "blocked"] += 1
    else:
        counts["wrong" if result != truth else "correct"] += 1


def test(tape, first_seed, extra):
    method = decode(read(session(tape,f"probe-{first_seed}"),"rule")["text"])
    first, later, clean, shuffled, shuffled2 = [
        restore(tape,k) for k in ("position","rate","stable","shuffle-position","shuffle-rate")]
    policies = {"cold":COLD, "clean":clean, "shuffled1":shuffled, "shuffled2":shuffled2,
                "before":first, "after":later}
    stats = {world:{} for world in WORLDS}
    rejected = switches = both = 0
    cases = []
    for seed in range(first_seed,first_seed+5):
        rng = Random(seed)
        # Preserve the first fixed stream. Replicate with separately randomized controls.
        control_rng = Random(seed+98123) if extra else rng
        for _ in range(40):
            examples, target, probes, gate, changed = problem(rng)
            rule = calibrate(method, examples, target[0])
            if rule is None:
                rejected += 1
                continue
            inputs = [p[0] for p in probes]
            for bad in (None, (inputs[0],None), (inputs[1],evaluate(rule,inputs[1]))):
                assert verify(rule,target[0],inputs[0],bad) == ("unknown",None)
            far = standardized_far(rule, inputs, examples)
            choices = {k:decide(p,rule,target[0],inputs,0.2) for k,p in policies.items()}
            if choices["before"] is not None and choices["after"] is not None:
                if switches == 0 and choices["before"] != choices["after"]:
                    print("TRACE first switch (step,rate) target", target[2:],
                          "before", probes[choices["before"]][2:],
                          "after", probes[choices["after"]][2:])
                both += 1
                switches += choices["before"] != choices["after"]
            for name in ("before","after"):
                selected = choices[name]
                choices[name+"-standard"] = None if selected is None else far
                choices[name+"-near"] = decide(policies[name],rule,target[0],inputs,
                                               0.2,nearby=True)
                choices[name+"-costly"] = decide(policies[name],rule,target[0],inputs,0.65)
                choices[name+"-random"] = None if selected is None else control_rng.randrange(len(probes))
                # Fixed extreme, raw column distance from the calibration centroid.
                choices[name+"-far"] = None if selected is None else max(range(len(inputs)),
                    key=lambda j: sum((3*x-sum(r[i] for r,_ in examples))**2
                                      for i,x in enumerate(inputs[j])))
            cases.append((rule,target,probes,gate,changed,choices))

    print("CASES",len(cases),"excluded",rejected,"switches",switches,"both checked",both)
    assert cases
    for name in ("before","after"):
        n = sum(c[-1][name] is not None for c in cases)
        rng = Random(771)
        blind = set(rng.sample(range(len(cases)), n))
        for i, case in enumerate(cases):
            case[-1][name+"-blind"] = rng.randrange(8) if i in blind else None
        # Exploratory: paired decision gate, no extra labels, same number of probes.
        unrelated = shuffled if name == "before" else shuffled2
        for rule,target,probes,_,_,choices in cases:
            choices[name+"-shuffled"] = None if choices[name] is None else decide(
                unrelated,rule,target[0],[p[0] for p in probes],-1)
    rng = Random(first_seed+809)
    for rule,target,probes,gate,changed,choices in cases:
        noise = [rng.random()<0.4 for _ in range(len(probes)+1)]
        for world, arms in stats.items():
            for arm, index in choices.items():
                measure(rule,target,probes,index,world,gate,changed,arms.setdefault(arm, Counter()),noise)
    print("world arm original checked caught blocked wrong correct")
    for world, arms in stats.items():
        for arm,c in arms.items():
            assert c["original"] == c["caught"]+c["wrong"]
            assert c["original"]+c["blocked"]+c["correct"] == len(cases)
            if extra and (world not in ("position","rate") or arm not in ("before","after","before-near","after-near")):
                continue
            print(world,arm,*(c[k] for k in "original checked caught blocked wrong correct".split()))
        for name in ("before","after"):
            assert all(arms[name+suffix]["checked"]==arms[name]["checked"]
                       for suffix in ("-random","-far","-blind","-near","-standard","-shuffled"))
    assert stats["stable"]["clean"]["checked"] == 0
    assert stats["invisible"]["after"]["caught"]==0
    assert stats["stable"]["after"]["checked"]==stats["invisible"]["after"]["checked"]
    print("PASS one-probe accounting, identical decisions on unseen outcome changes")


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("checks require assertions")
    if len(sys.argv)==1:
        with tempfile.TemporaryDirectory() as d:
            for stage in ("study","test"):
                subprocess.run([sys.executable,"-B",__file__,stage,str(Path(d)/"lab.db")],check=True)
    else:
        tape = Tape(sys.argv[2])
        if sys.argv[1]=="study":
            study(tape)
        else:
            print("MAIN seeds 43101-43105")
            test(tape,43101,False)
            print("EXPLORATORY replication seeds 54101-54105")
            test(tape,54101,True)
