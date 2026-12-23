"""Runs the tests of the harness and saves the results that the Software checks page shows.

    uv run python tools/record_checks.py

It writes src/harness/checks.json, which is part of the package but not of the repository.
Failure output is left out, because it can hold paths of this PC.
"""

import json
import platform
import subprocess
import sys
import tempfile
import time
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "src" / "harness" / "checks.json"


def read(report: Path, area: str) -> list[dict]:
    """The suites of a JUnit report, one per test file."""
    suites: dict[str, dict] = {}
    for case in ET.parse(report).iter("testcase"):
        name = (
            case.get("classname", "").rsplit(".", 1)[-1] if area == "backend" else case.get("classname", "")
        )
        found = {child.tag for child in case}
        state = "failed" if found & {"failure", "error"} else "skipped" if "skipped" in found else "passed"
        suite = suites.setdefault(name, {"name": name, "area": area, "seconds": 0.0, "tests": []})
        suite["seconds"] += float(case.get("time") or 0)
        suite["tests"].append({"name": case.get("name", ""), "state": state})
    for suite in suites.values():
        suite["seconds"] = round(suite["seconds"], 2)
    return sorted(suites.values(), key=lambda s: s["name"])


def git(*args: str) -> str:
    done = subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True)
    return done.stdout.strip() if done.returncode == 0 else ""


def main() -> int:
    with tempfile.TemporaryDirectory() as folder:
        backend, frontend = Path(folder, "backend.xml"), Path(folder, "frontend.xml")
        vitest = ROOT / "ui" / "node_modules" / "vitest" / "vitest.mjs"
        commands = [
            ([sys.executable, "-m", "pytest", "-q", "-n", "auto", f"--junitxml={backend}"], ROOT),
            (
                ["node", str(vitest), "run", "src", "--reporter=junit", f"--outputFile={frontend}"],
                ROOT / "ui",
            ),
        ]
        with ThreadPoolExecutor() as pool:
            done = list(pool.map(lambda c: subprocess.run(c[0], cwd=c[1]).returncode, commands))
        if missing := [report.name for report in (backend, frontend) if not report.exists()]:
            print(f"No results were written: {', '.join(missing)}", file=sys.stderr)
            return 1
        suites = read(backend, "backend") + read(frontend, "frontend")
    record = {
        "recorded": time.time(),
        "python": platform.python_version(),
        "system": platform.system(),
        "commit": git("rev-parse", "--short", "HEAD"),
        "modified": bool(git("status", "--porcelain")),
        "suites": suites,
    }
    OUT.write_text(json.dumps(record, indent=1), encoding="utf-8")
    tests = [test for suite in suites for test in suite["tests"]]
    failed = sum(test["state"] == "failed" for test in tests)
    print(f"{len(tests)} checks recorded, {failed} failed: {OUT.relative_to(ROOT)}")
    return 1 if failed or any(done) else 0


if __name__ == "__main__":
    sys.exit(main())
