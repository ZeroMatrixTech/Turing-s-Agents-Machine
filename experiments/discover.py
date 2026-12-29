# SPDX-License-Identifier: AGPL-3.0-only
"""Isolated synthetic bench. Only the scorer knows the hidden hookups."""
from collections import Counter
from itertools import product
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from random import Random
import json
import subprocess
import tempfile

from inquiry import challenge, explain, key, moves, propose, update
from learner import decode, evaluate
from learning import session, read, train
from body.tape import Tape
from body.window import encode

MODES = ("active", "random", "residual", "split")
STYLES = ("step", "coupled", "table")


def bench(seed):
    rng = Random(seed)
    wiring = rng.sample(range(5), 5)
    levels = [rng.sample(range(1, 50), 4) for _ in wiring]
    table = [[rng.randrange(4) for _ in range(4)] for _ in range(4)]

    def physical(dials):
        return tuple(v[dials[i]] for i,v in zip(wiring,levels))

    old = [physical((i,i,j,j,k)) for i,j,k in product(range(4),repeat=3)]
    rng.shuffle(old)
    holdout = [physical(d) for d in product(range(4),repeat=5)
               if d[0]!=d[1] and d[2]!=d[3]]

    def world(style, first=0, second=2):
        def observe(x):
            d = [0]*5
            for i, values, n in zip(wiring,levels,x):
                d[i] = values.index(n)
            a,b = d[first],d[second]
            baseline = x[2] + (x[0]-x[1])*x[3]
            if style in ("step", "masked"):
                shift = 17 * (a+b >= 4)
                if style=="masked" and d[0]!=d[1] and d[2]!=d[3]:
                    shift += 3
            elif style == "coupled":
                shift = (a*b + b*b) % 5
            elif style == "table":
                shift = table[a][b]
            elif style == "one":
                shift = 17 * (a>=2)
            elif style == "quiet":
                shift = 0
            elif style == "noise":
                shift = rng.randint(-1-d[4],1+d[4])
            elif style == "three":
                shift = (a+b+d[4]) % 4
            elif style == "dormant":
                shift = 17 * (d[0]!=d[1])
            else:
                raise ValueError(style)
            return baseline + shift
        return observe
    return old, holdout, world


def history(method, old, observe):
    return [(x,evaluate(method,x),observe(x)) for x in old]


def run(method, records, observe, mode, seed):
    status, hypotheses = explain(records)
    options = moves(records)
    rng = Random(seed)
    trace = []
    while status == "open" and len(trace)<4:
        plan = propose(method,hypotheses,options,mode,rng)
        if plan is None:
            return "indistinguishable",hypotheses,trace
        x, predicted = plan
        _, origin = options.pop(x)
        assert sum(u!=v for u,v in zip(x,origin)) == 1
        if mode=="active":
            assert len(set(predicted.values()))>1
        y = observe(x)
        status,hypotheses = update(hypotheses,plan,(x,y))
        trace.append((origin,x,predicted,y,len(hypotheses)))
    return status,hypotheses,trace


def score(method, holdout, observe, result, totals):
    status,hypotheses,trace = result
    totals["runs"] += 1
    totals["questions"] += bool(trace and len(set(trace[0][2].values()))>1)
    totals["cut"] += bool(trace and trace[0][-1]<len(trace[0][2]))
    totals["trials"] += len(trace)
    if status != "single":
        totals["unresolved"] += 1
        return
    axes, model = next(iter(hypotheses.items()))
    if not all(evaluate(method,x)+model[key(x,axes)] == observe(x) for x in holdout):
        totals["false"] += 1
        return
    for limit in (1,2,4):
        totals[limit] += len(trace)<=limit


def remember(tape):
    window = session(tape,"question")
    method = decode(read(window,"rule")["text"])
    old, _, world = bench(7301)
    records = []
    for i, record in enumerate(history(method,old,world("step"))):
        obj = f"receipt-{i}"
        tape.create(obj,"一次测量","practice",encode(record).decode(),"合成台","读数")
        records.append(load_record(window,i))
    status,h = explain(records)
    assert status == "open"
    options = moves(records)
    point, predicted = propose(method,h,options,"active",None)
    base = options[point][1]
    proposal = [base,point,[[*a,v] for a,v in predicted.items()]]
    tape.create("plan","哪组输入决定偏差","practice",encode(proposal).decode(),"receipt-0..63","试验前")
    print("SAVED question with",len(h),"rivals before measurement",flush=True)


def load_record(window,i):
    x,p,y = json.loads(read(window,f"receipt-{i}")["text"])
    return tuple(x),p,y


def resume(tape,method):
    w = session(tape,"resume")
    records = [load_record(w,i) for i in range(64)]
    _,h = explain(records)
    base,point,pairs = json.loads(read(w,"plan")["text"])
    x = tuple(point)
    plan = x,{(a,b):n for a,b,n in pairs}
    assert plan == propose(method,h,moves(records),"active",None)
    assert update(h,plan,None) == ("unknown",h)
    assert update(h,plan,(tuple(base),0)) == ("unknown",h)
    _,_,world = bench(7301)
    y = world("step")(x)
    status,h = update(h,plan,(x,y))
    print("QUESTION",base,"->",point,"predictions (1-based)",
          [(a+1,b+1,n) for a,b,n in pairs],"observed",y)
    assert status=="open"
    options = moves(records)
    del options[x]
    second = propose(method,h,options,"active",None)
    z = world("step")(second[0])
    status,h = update(h,second,(second[0],z))
    print("FOLLOWUP",options[second[0]][1],"->",second[0],
          "predictions",list(second[1].values()),"observed",z,"remaining",len(h))
    assert status=="single"
    tape.create("result","暂留解释","practice",encode([y,second[0],z,list(h)]).decode(),
                "plan","试验后")


def benchmark(tape):
    method = decode(read(session(tape,"research"),"rule")["text"])
    resume(tape,method)
    totals = {(style,mode):Counter() for style in STYLES for mode in MODES}
    controls = Counter()
    for seed in range(7301,7341):
        old, holdout, world = bench(seed)
        assert len(holdout)==576
        for style in STYLES:
            records = history(method,old,world(style))
            initial = None
            for a,b in product((0,1),(2,3)):
                observe = world(style,a,b)
                assert history(method,old,observe)==records
                for mode in MODES:
                    result = run(method,records,observe,mode,seed)
                    trace = result[2]
                    if mode=="active" and trace:
                        # Identical experiences must yield the same first prediction.
                        if initial is None:
                            initial = trace[0][:3]
                        assert initial == trace[0][:3]
                    score(method,holdout,observe,result,totals[style,mode])
        # Identical input rows, different failure histories. Do the questions change?
        questions = []
        for driver in (0,2):
            rows = history(method,old,world("one",driver))
            _, rivals = explain(rows)
            x, predicted = propose(method,rivals,moves(rows),"active",None)
            assert len(set(predicted.values()))>1
            base = moves(rows)[x][1]
            questions.append(next(i for i in range(5) if base[i]!=x[i]))
        controls["history-switch", "new-axis" if questions[0]!=questions[1] else "same"] += 1
        # Exploratory, separate from the predeclared one-control runs.
        records = history(method,old,world("step"))
        status,h,trace = run(method,records,world("step"),"active",seed)
        assert status=="single" and len(trace)<4
        plan = challenge(method,h,records,{t[1] for t in trace})
        assert plan and plan[0] in holdout
        for name in ("step","masked"):
            observer = world(name)
            assert all(observer(x)==y for x,p,y in records)
            assert all(observer(x)==y for _,x,_,y,_ in trace)
            axes, table = next(iter(h.items()))
            wrong = sum(evaluate(method,q)+table[key(q,axes)]!=observer(q) for q in holdout)
            controls["pre-challenge-wrong",name] += wrong
            x = plan[0]
            status,_ = update(h,plan,(x,observer(x)))
            controls["extra-"+name,status] += 1
        for style in ("quiet","noise","three","dormant"):
            obs = world(style)
            records = history(method,old,obs)
            status,_,trace = run(method,records,obs,"active",seed)
            controls[style,status] += 1
            if style=="quiet":
                assert not trace and status=="quiet"
            if style=="dormant":
                assert records == history(method,old,world("quiet"))
                assert not trace and any(evaluate(method,x)!=obs(x) for x in holdout)
    print("family mode runs split_first cut_first correct_by_1 by_2 by_4 unresolved false total_probes")
    for labels,c in totals.items():
        assert c[4]+c["unresolved"]+c["false"]==c["runs"]==160
        print(*labels,*(c[k] for k in ("runs","questions","cut",1,2,4,"unresolved","false","trials")))
    for pair,n in controls.items():
        print("CONTROL",*pair,n)


if __name__=="__main__":
    if not __debug__:
        raise RuntimeError("checks require assertions")
    if len(sys.argv)==1:
        with tempfile.TemporaryDirectory() as d:
            for stage in ("train","remember","benchmark"):
                subprocess.run([sys.executable,"-B",__file__,stage,str(Path(d)/"lab.db")],check=True)
    else:
        {"train":train,"remember":remember,"benchmark":benchmark}[sys.argv[1]](Tape(sys.argv[2]))
