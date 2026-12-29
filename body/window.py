# SPDX-License-Identifier: AGPL-3.0-only
"""Bytes of actual serialized model input, not a provider token estimate."""
import json
from random import SystemRandom


class Full(Exception):
    pass


def encode(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":")).encode()


class Window:
    def __init__(self, tape, activity, allowed, budget=900, reserve=180):
        self.t, self.activity = tape, activity
        self.generation, _ = tape.load(activity)
        self.policy = allowed  # live host policy, never restored from the HEAD
        self.limit = budget-reserve

    def allowed(self, activity, scope):
        return scope in self.policy(activity)[1]

    def _visible(self, obj):
        row = self.t.db.execute("SELECT scope FROM object WHERE id=?", (obj,)).fetchone()
        return bool(row and self.allowed(self.activity, row[0]))

    def _state(self):
        gen, s = self.t.load(self.activity)
        if gen != self.generation:
            raise ValueError("stale HEAD")
        # Free-form progress may paraphrase an evicted item or a previous lead.
        epoch, scopes = self.policy(self.activity)
        if s["epoch"] != epoch or set(s["scopes"]) != set(scopes):
            raise PermissionError("scope change: reopen a clean activity")
        return s

    def _render(self, s, hints=()):
        return encode(dict(intent=s["intent"], progress=s["progress"],
                           evidence=[self.t.read_page(p[0], s["versions"][p[0]], p[1]) for p in s["pages"]],
                           leads=hints))

    def _commit(self, s, protect=None):
        evicted = []
        while len(data := self._render(s)) > self.limit:
            victim = next((p for p in s["pages"] if not p[2] and p != protect), None)
            if victim is None:
                raise Full("no room without losing protected input")
            s["pages"].remove(victim)
            evicted.append(victim[:2])
        self.t.save(self.activity, self.generation, s)
        return data, evicted

    def map(self, obj, index=0, *, pin=None, refresh=False):
        with self.t.transaction():
            s = self._state()
            if not self._visible(obj):
                raise KeyError("unavailable")
            if refresh:
                s["pages"] = [p for p in s["pages"] if p[0] != obj]
                s["versions"].pop(obj, None)
            if obj not in s["versions"]:
                s["versions"][obj] = self.t.latest(obj)
                s["edges"][obj] = self.t.db.execute(
                    "SELECT coalesce(max(seq),0) FROM edge WHERE src=?", (obj,)).fetchone()[0]
            old = next((p for p in s["pages"] if p[:2] == [obj,index]), None)
            if old:
                s["pages"].remove(old)
            page = [obj, index, bool(old and old[2]) if pin is None else pin]
            s["pages"].append(page)
            result = self._commit(s, page)
        self.generation += 1
        return result

    def unmap(self, obj, index):
        # Even a smaller window can release individual pins without materializing text.
        with self.t.transaction():
            s = self._state()
            s["pages"] = [p for p in s["pages"] if p[:2] != [obj,index]]
            self.t.save(self.activity, self.generation, s)
        self.generation += 1

    def checkpoint(self, progress):
        with self.t.transaction():
            s = self._state()
            s["progress"] = progress
            result = self._commit(s)
        self.generation += 1
        return result

    def input(self, *, related=None, surprise=False, rng=None):
        # Cues use only spare space. No insertion, page promotion or interest write.
        with self.t.transaction():
            s = self._state()
            data = self._render(s)
            if len(data) > self.limit:
                raise Full("resume requires a larger window or explicit unmap")
            if related is not None:
                rev = s["versions"].get(related)
                if rev is None or rev != self.t.latest(related):
                    return data
                for e in self.t.db.execute("SELECT * FROM edge WHERE src=? AND at_rev=? AND seq<=? ORDER BY seq",
                                           (related, rev, s["edges"][related])):
                    dst = e["dst"]
                    if not self.allowed(self.activity,e["scope"]) or not self._visible(dst):
                        continue
                    if e["dest_rev"] != self.t.latest(dst) or e["dest_rev"] != s["versions"].get(dst,e["dest_rev"]):
                        continue
                    hint = dict(kind="related", obj=dst, version=e["dest_rev"],
                                via=e["relation"], source=e["source"])
                    proposed = self._render(s, [hint])
                    if len(proposed) <= self.limit:
                        return proposed
            elif surprise:
                resident = {p[0] for p in s["pages"]}
                choices = [o for o in self.search("") if o["id"] not in resident]
                if choices:
                    proposed = self._render(s, [dict(kind="chance", **(rng or SystemRandom()).choice(choices))])
                    if len(proposed) <= self.limit:
                        return proposed
            return data

    def search(self, term):
        self._state()
        return [dict(id=r["id"],title=r["title"]) for r in self.t.db.execute(
            "SELECT * FROM object ORDER BY id") if self.allowed(self.activity,r["scope"])
            and term.casefold() in r["title"].casefold()]
