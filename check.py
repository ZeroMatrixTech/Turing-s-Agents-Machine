# SPDX-License-Identifier: AGPL-3.0-only
"""Run the repository's offline checks. Never updates the archived outputs."""
from difflib import unified_diff
from pathlib import Path
import re
import subprocess
import sys
from urllib.parse import unquote

ROOT = Path(__file__).resolve().parent


def run(*args):
    print("·", *args, flush=True)
    job = subprocess.run(
        [sys.executable, "-B", *args],
        cwd=ROOT, stdout=subprocess.PIPE, text=True, timeout=180,
    )
    if job.returncode:
        print(job.stdout, file=sys.stderr)
        raise SystemExit(job.returncode)
    return job.stdout.splitlines()


def history(name, scripts):
    """Only the live process shutdown counter depends on local scheduling."""
    expected = (ROOT / "docs" / "experiments" / (name + "-results.txt")).read_text(
        encoding="utf-8"
    ).splitlines()
    actual = []
    for script in scripts:
        actual.extend(run("experiments/" + script + ".py"))
    if name == "stream" and actual and expected:
        expr = r"LIVE stopped after [1-9]\d* events"
        if re.fullmatch(expr, expected[-1]) and re.fullmatch(expr, actual[-1]):
            print("  shutdown count:", actual[-1], "(informational)")
            expected.pop()
            actual.pop()
    if expected != actual:
        print("\n".join(unified_diff(expected, actual, "archive", "current")))
        raise SystemExit("output mismatch: " + name)
    print(f"  {len(actual)} lines match {name}-results.txt")


def links():
    count = 0
    for doc in ROOT.rglob("*.md"):
        text = doc.read_text(encoding="utf-8")
        for raw in re.findall(r"\]\(([^)]+)\)", text):
            if raw.startswith(("https://", "http://", "#")):
                continue
            path = (doc.parent / unquote(raw.split("#", 1)[0])).resolve()
            if ROOT not in path.parents or not path.is_file():
                raise SystemExit(f"broken link: {doc.relative_to(ROOT)} -> {raw}")
            count += 1
    print(f"  {count} local Markdown links and images checked")


if __name__ == "__main__":
    links()
    run("-m", "unittest", "discover", "-s", "tests")
    run("-m", "body")
    for test in ("demo", "awake", "nop"):
        run("experiments/" + test + ".py")
    history("transfer", ["learning"])
    history("meta", ["meta"])
    history("inquiry", ["discover"])
    history("stream", ["explore", "stream"])
    print("PASS offline checks")
