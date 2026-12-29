# SPDX-License-Identifier: AGPL-3.0-only
"""Run the notebook's questions as a small scripted experiment."""
import json
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory

from .awake import Store, alarm, cold, prepare, segment
from .simulation import call, reply


def show(path):
    store = Store(path)
    with closing(store.db):
        _, head = store.load("core")
        frame = cold(store, head)
        if frame is None:
            raise RuntimeError("The latest step did not fit in the window")
        return json.loads(frame[1]["content"])["body"]


def step(path, action):
    segment(path, lambda data: reply(*action), n=1)
    return show(path)["confirmed"][-1]


def main():
    with TemporaryDirectory() as tmp:
        path = Path(tmp) / "story.db"
        prepare(path, i=3, nop=True, timed=True)
        with closing(Store(path).db) as db:
            count = db.execute("SELECT COUNT(*) FROM object WHERE id LIKE 'R%'").fetchone()[0]
        print(f"纸带已有 {count} 条经历，当前窗口装入 {len(show(path)['loaded_entries'])} 条。")

        search = step(path, [call("s", "memory", "search", query="变化 自己")])
        hit = search["receipts"][0]
        cue = next(c for c in search["incidental"] if c["cue"] == "变化")
        address = cue["address"]
        print(f"整串检索「{hit['query']}」命中 {len(hit['addresses'])} 条。")
        print(f"独立线索「{cue['cue']}」指向 {address}，尚未读取原文。")

        page = step(path, [call("r", "memory", "read", address=address)])
        print(f"读 {address}　{page['receipts'][0]['original']}")

        note = step(path, [call("w", "memory", "append", text="明天早点看窗台。")])
        with closing(Store(path).db) as db:
            snapshot = db.execute("SELECT payload FROM head WHERE activity='core'").fetchone()
        if json.loads(snapshot[0]).get("wake_at") is not None:
            raise RuntimeError("A note must not arm a timer")
        print(f"记下「{note['receipts'][0]['text']}」没有设闹钟。")

        rest = step(path, [
            call("a", "rest", "rest", after_seconds=300),
            call("m", "mail", "send", text="这条不应发送"),
        ])
        seconds = rest["receipts"][0]["after_seconds"]
        if rest["receipts"][1]["status"] != "skipped":
            raise RuntimeError("An action after rest was not skipped")
        print(f"单独登记休息 {seconds} 秒，同批后续发送已跳过。")
        outcomes = [alarm(path, t) for t in (seconds - 1, seconds, seconds)]
        if outcomes != [False, True, False]:
            raise RuntimeError("Unexpected wake sequence")
        print(f"模拟钟走到第 {seconds - 1} 秒仍在休息。第 {seconds} 秒醒来，重复通知无效。")
        with closing(Store(path).db) as db:
            print(f"模拟信箱共有 {db.execute('SELECT COUNT(*) FROM mailbox').fetchone()[0]} 条消息。")


if __name__ == "__main__":
    main()
