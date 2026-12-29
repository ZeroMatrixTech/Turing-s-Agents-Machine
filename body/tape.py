# SPDX-License-Identifier: AGPL-3.0-only
"""One private lab tape. Its caller is the trusted fixture, never a model."""
import json
import sqlite3
from contextlib import contextmanager


def fragments(text, limit=96):
    part, size = [], 0
    for ch in text:
        cost = len(ch.encode())
        if size+cost > limit:
            yield "".join(part)
            part, size = [], 0
        part.append(ch)
        size += cost
    if part:
        yield "".join(part)


class Tape:
    def __init__(self, path):
        self.db = sqlite3.connect(path, isolation_level=None)
        self.db.row_factory = sqlite3.Row
        self.db.executescript("""
        PRAGMA foreign_keys=ON;
        CREATE TABLE IF NOT EXISTS object(
          id TEXT PRIMARY KEY, title TEXT NOT NULL, scope TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS entry(
          obj TEXT REFERENCES object, rev INTEGER, parts INTEGER, source TEXT,
          domain TEXT, replaces INTEGER, PRIMARY KEY(obj,rev));
        CREATE TABLE IF NOT EXISTS fragment(
          obj TEXT, rev INTEGER, part INTEGER, body TEXT,
          PRIMARY KEY(obj,rev,part), FOREIGN KEY(obj,rev) REFERENCES entry(obj,rev));
        CREATE TABLE IF NOT EXISTS edge(
          seq INTEGER PRIMARY KEY, src TEXT REFERENCES object, at_rev INTEGER, dst TEXT REFERENCES object,
          dest_rev INTEGER, relation TEXT, scope TEXT, source TEXT,
          UNIQUE(src,at_rev,dst,dest_rev,relation,scope));
        CREATE TABLE IF NOT EXISTS head(
          activity TEXT PRIMARY KEY, generation INTEGER, payload TEXT);
        """)

    @contextmanager
    def transaction(self):
        self.db.execute("BEGIN IMMEDIATE")
        try:
            yield
            self.db.commit()
        except BaseException:
            self.db.rollback()
            raise

    def latest(self, obj):
        return self.db.execute("SELECT max(rev) FROM entry WHERE obj=?", (obj,)).fetchone()[0]

    def create(self, obj, title, scope, text, source, domain):
        with self.transaction():
            if not (obj and title and scope):
                raise ValueError("missing identity or scope")
            self.db.execute("INSERT INTO object VALUES(?,?,?)", (obj, title, scope))
            self._append(obj, 1, text, source, domain, None)

    def _append(self, obj, rev, text, source, domain, replaces):
        if not all((text, source, domain)):
            raise ValueError("missing evidence")
        chunks = list(fragments(text))
        self.db.execute("INSERT INTO entry VALUES(?,?,?,?,?,?)",
                        (obj, rev, len(chunks), source, domain, replaces))
        self.db.executemany("INSERT INTO fragment VALUES(?,?,?,?)",
                            ((obj, rev, i, part) for i,part in enumerate(chunks)))

    def revise(self, obj, base, text, source, domain, replaces=None):
        with self.transaction():
            if not base or base != self.latest(obj):
                raise ValueError("stale base")
            if replaces is not None and not any(
                    e["rev"] == replaces and e["domain"] == domain
                    for e in self.view(obj, base)):
                raise ValueError("wrong correction target")
            self._append(obj, base+1, text, source, domain, replaces)

    def view(self, obj, rev):
        return self.db.execute("""
          SELECT * FROM entry e WHERE obj=? AND rev<=? AND NOT EXISTS
          (SELECT 1 FROM entry c WHERE c.obj=e.obj AND c.replaces=e.rev AND c.rev<=?)
          ORDER BY rev""", (obj, rev, rev)).fetchall()

    def read_page(self, obj, rev, index):
        # Only statement metadata is scanned. Seek the one requested fragment.
        entries = self.view(obj, rev)
        total = sum(e["parts"] for e in entries)
        if not 0 <= index < total:
            raise IndexError("page unavailable")
        part = index
        for e in entries:
            if part < e["parts"]:
                text = self.db.execute(
                    "SELECT body FROM fragment WHERE obj=? AND rev=? AND part=?",
                    (obj, e["rev"], part)).fetchone()[0]
                return dict(obj=obj, version=rev, statement=e["rev"], part=part,
                            page=index, pages=total, source=e["source"], domain=e["domain"],
                            changed=int(rev != self.latest(obj)), text=text)
            part -= e["parts"]

    def link(self, src, dst, relation, scope, source):
        with self.transaction():
            a, b = self.latest(src), self.latest(dst)
            if not (a and b and relation and scope and source):
                raise ValueError("missing link evidence")
            self.db.execute("INSERT INTO edge VALUES(NULL,?,?,?,?,?,?,?)",
                            (src, a, dst, b, relation, scope, source))

    def start(self, activity, intention, grant):
        epoch, scopes = grant
        state = dict(intent=intention, progress="", versions={}, pages=[],
                     epoch=epoch, scopes=sorted(scopes), edges={})
        self.db.execute("INSERT INTO head VALUES(?,0,?)", (activity, json.dumps(state)))

    def load(self, activity):
        row = self.db.execute("SELECT * FROM head WHERE activity=?", (activity,)).fetchone()
        if row is None:
            raise KeyError(activity)
        return row["generation"], json.loads(row["payload"])

    def save(self, activity, generation, state):
        result = self.db.execute("""UPDATE head SET generation=generation+1,payload=?
                                 WHERE activity=? AND generation=?""",
                                 (json.dumps(state), activity, generation))
        if not result.rowcount:
            raise ValueError("stale HEAD")
