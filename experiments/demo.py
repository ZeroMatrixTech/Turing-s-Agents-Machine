# SPDX-License-Identifier: AGPL-3.0-only
"""Two independent processes. All objects, permissions and model inputs are synthetic."""
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from random import Random
import json
import subprocess
import tempfile

from body.tape import Tape
from body.window import Window, Full

rights = {"study":(1,{"common","lab"}), "chat":(1,{"common"})}


def start(t, name):
    t.start(name, "比较两种编号", rights[name])


def open_window(t, name, budget=900):
    return Window(t, name, rights.__getitem__, budget)


def reject(error, action):
    try:
        action()
    except error:
        return
    raise AssertionError(f"expected {error.__name__}")


def model(data, limit=720):
    # This is the entire simulated input. The consumer has no database handle.
    assert len(data) <= limit
    return json.loads(data)


def prepare(t):
    t.create("atlas","图册","common","第七页","图版甲","印刷")
    t.revise("atlas",1,"第七页","读者笔记","电子")
    t.create("other","图册","common","另一册","图版乙","印刷")
    t.create("long","时间轴","common","位置🌱"*80+"尾","合成样本","录像")
    t.create("hidden","私有图册","lab","秘密","合成样本","个人")
    t.link("atlas","hidden","关联私有图册","lab","私有猜想")
    t.link("atlas","other","对照","lab","受限关系")
    t.link("atlas","long","类比","common","猜想")
    for name in rights:
        start(t,name)
    a, b = open_window(t,"study"), open_window(t,"chat")
    assert len(b.search("图册")) == 2 and len(a.search("图册")) == 3
    reject(KeyError, lambda: b.map("hidden"))
    a.map("atlas",1)
    assert model(a.input(related="atlas"))["leads"][0]["obj"] == "hidden"
    b.map("atlas",1)
    lead = model(b.input(related="atlas"))["leads"][0]
    assert lead["obj"] == "long" and lead["source"] == "猜想"
    before = t.load("chat")
    for seed in range(25):
        prompt = model(b.input(surprise=True,rng=Random(seed)))
        assert prompt["leads"][0]["id"] in {"long","other"}
        assert prompt["evidence"] == model(b.input())["evidence"]
    assert t.load("chat") == before
    print("PASS exact address vs ambiguous title, scoped links and chance cues")
    a.map("hidden")
    a.checkpoint("已比较，保留私有图册线索")
    for i in range(5):
        a.map("long",i)
    assert all(p["obj"]=="long" for p in model(a.input())["evidence"])
    t.revise("atlas",2,"第九页","勘误","电子",replaces=2)
    reject(ValueError, lambda: t.revise("atlas",2,"旧结论","旧依据","电子"))
    reject(ValueError, lambda: t.revise("atlas",3,"误更正","勘误","电子",replaces=1))
    b.map("atlas",0,refresh=True)
    data,_ = b.map("atlas",1)
    assert [p["text"] for p in model(data)["evidence"]] == ["第七页","第九页"]
    assert not model(b.input(related="atlas"))["leads"]
    print("PASS scoped correction, competing old write rejected, older activity evicted")


def resume(t):
    a = open_window(t,"study")
    assert "私有图册" in model(a.input())["progress"]
    data, _ = a.map("atlas",1)
    old = model(data)["evidence"][-1]
    assert (old["text"],old["version"],old["changed"]) == ("第七页",2,1)
    assert not model(a.input(related="atlas"))["leads"]
    fresh = model(a.map("atlas",1,refresh=True)[0])["evidence"][-1]
    assert (fresh["text"],fresh["version"],fresh["changed"]) == ("第九页",3,0)
    print("PASS process restart, old page reloaded at v2, explicit refresh to v3")
    rights["study"] = (2,{"common"})
    for fn in (a.input, lambda:a.map("atlas"),lambda:a.input(surprise=True)):
        reject(PermissionError,fn)
    rights["study"] = (3,{"common","lab"})
    reject(PermissionError,lambda:open_window(t,"study").input())
    b = open_window(t,"chat")
    assert "私有" not in b.input().decode()
    stale = open_window(t,"chat")
    b.map("atlas",0,pin=True)
    reject(ValueError,lambda:stale.checkpoint("覆盖"))
    t.link("atlas","other","新关系","common","新猜想")
    assert not model(b.input(related="atlas"))["leads"]
    b.map("atlas",0,refresh=True,pin=True)
    assert model(b.input(related="atlas"))["leads"][0]["obj"] == "other"
    print("PASS stale HEAD, late edge, revoked progress and access isolated")
    b.map("other",pin=True)
    b.map("atlas",1,pin=True)
    small = open_window(t,"chat",480)
    reject(Full,small.input)
    small.unmap("other",0)
    reject(Full,small.input)
    small.unmap("atlas",1)
    assert model(small.input(),300)["evidence"][0]["obj"]=="atlas"
    print("PASS smaller window recovers with incremental unmap")
    b = open_window(t,"chat")
    parts, evicted = [], []
    for i in range(100):
        if i==2:
            t.revise("long",1,"新版只有一页","新样本","录像",replaces=1)
        data, gone = b.map("long",i)
        evicted += gone
        pages = model(data)["evidence"]
        assert pages[0]["obj"]=="atlas" and pages[-1]["part"]==i
        assert pages[-1]["version"]==1 and pages[-1]["changed"]==int(i>=2)
        parts.append(pages[-1]["text"])
        if i+1 == pages[-1]["pages"]:
            break
    reject(IndexError,lambda:b.map("long",-1))
    reject(IndexError,lambda:b.map("long",2,refresh=True))
    assert evicted and "".join(parts)=="位置🌱"*80+"尾"
    narrow = open_window(t,"chat",len(b.input())+180)
    assert narrow.input(related="atlas")==b.input()
    before = t.load("chat")
    reject(Full,lambda:b.checkpoint("过大"*500))
    assert t.load("chat")==before
    print(f"PASS bounded input, {len(parts)} Unicode pages, {len(evicted)} evictions, pin and atomic overflow")


    latest = model(b.map("long",refresh=True)[0])["evidence"][-1]
    assert latest["text"]=="新版只有一页" and latest["version"]==2
    print("PASS mid-read correction, no mixed pages or silent cursor remap")

    # Same sequence, same capacity. Pin helps a recurring anchor, hurts after a pivot.
    for key in "ABCD":
        t.create(key,key,"common","样本","合成","对照")
    for trace in ("ABCABDA", "ABCBCBC"):
        results = []
        for pinned in (False, True):
            name = trace+str(pinned)
            rights[name] = rights["chat"]
            start(t,name)
            window = open_window(t,name,580)
            faults = 0
            hot = set()
            for key in trace:
                faults += key not in hot
                prompt,_ = window.map(key,pin=pinned and key=="A")
                hot = {p["obj"] for p in model(prompt,400)["evidence"]}
                assert len(hot)<=2
            results.append(faults)
        print(f"OBSERVE trace={trace} LRU_faults={results[0]} pinned_A_faults={results[1]}")
        assert results == ([7,5] if trace=="ABCABDA" else [3,7])


if __name__=="__main__":
    if not __debug__:
        raise RuntimeError("checks require assertions")
    if len(sys.argv)==1:
        with tempfile.TemporaryDirectory() as d:
            for stage in ("prepare","resume"):
                subprocess.run([sys.executable,"-B",__file__,stage,str(Path(d)/"lab.db")],check=True)
    else:
        {"prepare":prepare,"resume":resume}[sys.argv[1]](Tape(sys.argv[2]))
