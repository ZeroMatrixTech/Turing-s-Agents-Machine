# SPDX-License-Identifier: AGPL-3.0-only
"""Optional curiosity policy. Never called by the passive session."""
from collections import Counter
from itertools import product, combinations
from pathlib import Path
from random import Random
import tempfile

from discover import bench, history
from inquiry import explain
from learner import decode, evaluate
from learning import session, read, train
from body.tape import Tape


def explore(rows, mode, rng):
    if mode=="error":
        assert explain(rows)[0]=="quiet"
        return None
    levels = [sorted(set(col)) for col in zip(*rows)]
    combinations_seen = set(rows)
    if mode=="random":
        return tuple(rng.choice(values) for values in levels)
    novel = [x for x in product(*levels) if x not in combinations_seen]
    if not novel:
        return None
    if mode=="unseen":
        return rng.choice(novel)
    assert mode=="pairs"
    seen = {(i,j,x[i],x[j]) for x in rows for i,j in combinations(range(len(x)),2)}
    def gaps(x):
        return sum((i,j,x[i],x[j]) not in seen for i,j in combinations(range(len(x)),2))
    scores = [gaps(x) for x in novel]
    peak = max(scores)
    if peak == 0:
        return None
    return rng.choice([x for x,n in zip(novel,scores) if n==peak])


def run(tape):
    train(tape)
    method = decode(read(session(tape,"curiosity"),"rule")["text"])
    counts = {}
    for seed in range(8101,8141):
        rows, _, world = bench(seed)
        normal = world("quiet")
        single = world("dormant")
        base, masked = world("step"),world("masked")
        # Strip the ordinary step effect so only the interaction can surprise us.
        def double(x):
            return normal(x) + masked(x) - base(x)
        records = history(method,rows,normal)
        assert records == history(method,rows,single) == history(method,rows,double)
        assert all(p==y for _,p,y in records)
        for mode in ("error","random","unseen","pairs"):
            c = counts.setdefault(mode,Counter())
            point = explore(records if mode=="error" else rows,mode,Random(seed+1000))
            if point is None:
                continue
            c["probes"] += 1
            forecast = evaluate(method,point)
            for name, observe in (("normal",normal),("single",single),("double",double)):
                c[name] += forecast != observe(point)
    for mode,c in counts.items():
        print("EXPLORE",mode,"probes",c["probes"],"false",c["normal"],
              "single",c["single"],"double",c["double"])
        assert not c["normal"]
    assert explore(list(product(range(2),repeat=5)),"pairs",Random(0)) is None
    # Some configurations are missing despite complete pair coverage.
    parity = [x for x in product(range(2),repeat=5) if sum(x)%2==0]
    assert explore(parity,"pairs",Random(0)) is None
    print("BLIND even parity: 16/32 settings unseen, no missing pairs, no probe")


if __name__=="__main__":
    if not __debug__:
        raise RuntimeError("checks require assertions")
    with tempfile.TemporaryDirectory() as d:
        run(Tape(Path(d)/"lab.db"))
