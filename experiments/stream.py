# SPDX-License-Identifier: AGPL-3.0-only
"""One bounded passive session. All diagnostics are outside its input path."""
from collections import Counter, deque
from math import log2
from random import Random
from statistics import mean
import signal
import subprocess
import sys
import time

WIDTH = 64
SIZE = 4096
SYMBOLS = range(8)


class Session:
    def __init__(self):
        self.window = deque(maxlen=WIDTH)

    def receive(self, signal):
        self.window.append(signal)


def signals(seed):
    # Abstract home traffic. A synthetic curtain signal precedes a light change.
    rng = Random(seed)
    previous = None
    while True:
        event = 1 if previous == 0 else rng.randrange(8)
        yield event
        previous = event


def live():
    # Keep one process and one session until interrupted. No actual provider slot.
    session = Session()
    print("synthetic session only; Ctrl-C to stop", flush=True)
    count = 0
    try:
        for event in signals(8501):
            session.receive(event)
            count += 1
            if count == 1 or count % 16 == 0:
                print(f"received={count} retained={len(session.window)}", flush=True)
            time.sleep(0.5)
    except KeyboardInterrupt:
        print(f"stopped after {count} events")


def inspect(stream, pair=(0,1), reset=False, originals=None):
    """External observer reads the previous window before arrival, never writes back."""
    s = Session()
    saved = []
    recalled = eligible = 0
    matched = Counter()
    for i, current in enumerate(stream):
        if reset and i%8 == 0:
            s = Session()
        if i >= WIDTH:
            past = tuple(s.window)
            freq = (past.count(current)+1)/(len(past)+len(SYMBOLS))
            follows = Counter(b for a,b in zip(past,past[1:]) if a == past[-1])
            conditional = (follows[current]+1)/(follows.total()+len(SYMBOLS))
            saved.append(log2(conditional/freq))
            # Include pairs straddling a reset. No history and ties earn no credit.
            if (stream[i-1],current) == pair:
                eligible += 1
                recalled += follows[current] > max(follows[k] for k in SYMBOLS if k!=current)
            if originals is not None and i in originals:
                if not past or past[-1]!=pair[0]:
                    matched["interrupted"] += 1
                elif follows[current] > max(follows[k] for k in SYMBOLS if k!=current):
                    matched["hit"] += 1
                else:
                    matched["miss"] += 1
        s.receive(current)
    return sum(saved)/len(saved), recalled, eligible, matched


def run():
    data = {}
    for seed in range(8501,8511):
        g = signals(seed)
        events = [next(g) for _ in range(SIZE)]
        rng = Random(seed+10000)
        mapping = rng.sample(list(SYMBOLS),8)
        recoded = [mapping[v] for v in events]
        shuffled = events.copy()
        rng.shuffle(shuffled)
        assert Counter(events)==Counter(shuffled)
        uniform = [rng.randrange(8) for _ in events]
        targets = {i for i in range(WIDTH,SIZE) if events[i-1:i+1]==[0,1]}
        noisy_targets = set()
        noisy = []
        for i,event in enumerate(events,1):
            if i-1 in targets:
                noisy_targets.add(len(noisy))
            noisy.append(event)
            if i%4==0:
                noisy.extend([7]*8)
        for label, sequence in (("ordered",events),("renamed",recoded),("reset",events),
                                ("shuffled",shuffled),("uniform",uniform),("heartbeat",noisy)):
            pair = tuple(mapping[:2]) if label=="renamed" else (0,1)
            indices = {"ordered":targets,"renamed":targets,"heartbeat":noisy_targets}.get(label)
            result = inspect(sequence,pair,reset=label=="reset",originals=indices)
            if indices is not None:
                assert result[-1].total()==len(targets)
            data.setdefault(label,[]).append(result)
    assert data["ordered"] == data["renamed"]
    for label, rows in data.items():
        gain, hits, total, matched = zip(*rows)
        print(f"STREAM {label} bits/event={mean(gain):+.4f} pair={sum(hits)}/{sum(total)}")
        if label in ("ordered","heartbeat"):
            print("MATCHED",label,dict(sum(matched,Counter())))
    s = Session()
    for i in range(100):
        s.receive(i%8)
    assert list(s.window)==[i%8 for i in range(100-WIDTH,100)]


if __name__=="__main__":
    if sys.argv[1:]==["--live"]:
        live()
    elif not sys.argv[1:] and __debug__:
        run()
        with subprocess.Popen([sys.executable,"-B",__file__,"--live"],
                              stdout=subprocess.PIPE,text=True) as proc:
            try:
                assert proc.stdout.readline().startswith("synthetic")
                assert proc.stdout.readline().startswith("received=1 ")
                time.sleep(1.2)
                proc.send_signal(signal.SIGINT)
                out,_ = proc.communicate(timeout=5)
                assert proc.returncode==0 and "stopped after" in out
                print("LIVE",out.strip())
            finally:
                if proc.poll() is None:
                    proc.kill()
    else:
        raise SystemExit(2)
