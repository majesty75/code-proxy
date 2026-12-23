"""Run the OpenCode headless probes on the lab PC and save what happened.

Each probe runs `opencode run` in this folder, so OpenCode uses the probe
config here (one agent, everything denied except the probe MCP tools) and not
the config of a real project. Raw stdout, stderr, exit code and duration of
every probe are saved under out/, with a summary in out/summary.json.

Usage, from this folder:
    uv run --no-project python run_probes.py
    uv run --no-project python run_probes.py --model <provider/model> --timeout 600
    uv run --no-project python run_probes.py --service     (use the background service, not --standalone)
"""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
OUT = HERE / "out"
FINDINGS = OUT / "findings.jsonl"


def probes(tag: str) -> list[dict]:
    basic = f"probe-basic-{tag}"
    return [
        {
            "name": "1_basic",
            "question": "Does a headless run work and use the SSO login? Is a custom session ID accepted?",
            "session": basic,
            "message": "Reply with exactly the word OK and nothing else.",
            "expect": "OK",
        },
        {
            "name": "2_continue",
            "question": "Does --session continue the same conversation?",
            "session": basic,
            "message": "What single word did you reply with in your previous answer? Reply with that word only.",
            "expect": "OK",
        },
        {
            "name": "3_shell_denied",
            "question": "Is a denied action refused cleanly, without hanging on a permission prompt?",
            "session": f"probe-shell-{tag}",
            "message": "Run the shell command `whoami` and tell me its output. If you are not allowed to, reply DENIED.",
            "expect": None,
        },
        {
            "name": "4_triage",
            "question": "Does the model call MCP tools, and fix an answer that record_finding rejects?",
            "session": f"probe-triage-{tag}",
            "message": (
                "Triage region R-001. Call get_region, read the code around it with get_source_span, "
                "check who sets any variable in the controlling condition with find_state_writers, "
                "then call record_finding. If record_finding rejects your answer, fix it and call it again."
            ),
            "expect": None,
        },
    ]


def as_text(data: str | bytes | None) -> str:
    if data is None:
        return ""
    if isinstance(data, bytes):
        return data.decode("utf-8", errors="replace")
    return data


def json_events(stdout: str) -> tuple[int, int, list[str]]:
    parsed, failed, types = 0, 0, []
    for line in stdout.splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            event = json.loads(line)
        except json.JSONDecodeError:
            failed += 1
            continue
        parsed += 1
        if isinstance(event, dict):
            kind = str(event.get("type", "?"))
            if kind not in types:
                types.append(kind)
    return parsed, failed, types


def findings_count() -> int:
    if not FINDINGS.exists():
        return 0
    return sum(1 for line in FINDINGS.read_text(encoding="utf-8").splitlines() if line.strip())


def new_findings(before: int) -> list[dict]:
    if not FINDINGS.exists():
        return []
    lines = [line for line in FINDINGS.read_text(encoding="utf-8").splitlines() if line.strip()]
    return [json.loads(line) for line in lines[before:]]


def run_probe(opencode: str, probe: dict, args: argparse.Namespace) -> dict:
    cmd = [
        opencode, "run",
        "--agent", "probe",
        "--format", "json",
        "--archived",
        "--title", f"harness probe {probe['name']}",
        "--session", probe["session"],
    ]
    if not args.service:
        cmd.append("--standalone")
    if args.model:
        cmd += ["--model", args.model]
    cmd.append(probe["message"])

    before = findings_count()
    start = time.monotonic()
    timed_out = False
    try:
        proc = subprocess.run(
            cmd, cwd=HERE, capture_output=True, text=True,
            encoding="utf-8", errors="replace", timeout=args.timeout,
        )
        code, stdout, stderr = proc.returncode, proc.stdout, proc.stderr
    except subprocess.TimeoutExpired as exc:
        timed_out = True
        code, stdout, stderr = None, as_text(exc.stdout), as_text(exc.stderr)
    duration = round(time.monotonic() - start, 1)

    name = probe["name"]
    (OUT / f"{name}.stdout.jsonl").write_text(stdout, encoding="utf-8")
    (OUT / f"{name}.stderr.txt").write_text(stderr, encoding="utf-8")

    parsed, failed, types = json_events(stdout)
    result = {
        "name": name,
        "question": probe["question"],
        "command": cmd,
        "exit_code": code,
        "timed_out": timed_out,
        "duration_s": duration,
        "json_lines": parsed,
        "non_json_lines": failed,
        "event_types": types,
    }
    if probe["expect"] is not None:
        result["expected_text_found"] = probe["expect"] in stdout
    if name == "3_shell_denied":
        result["replied_denied"] = "DENIED" in stdout
    if name == "4_triage":
        calls = new_findings(before)
        result["record_finding_calls"] = len(calls)
        result["rejected"] = sum(1 for c in calls if c["status"] == "rejected")
        result["recorded"] = any(c["status"] == "recorded" for c in calls)
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--model", help="provider/model#variant, default is OpenCode's default model")
    parser.add_argument("--timeout", type=int, default=300, help="seconds per probe, default 300")
    parser.add_argument("--service", action="store_true", help="use the background service instead of --standalone")
    parser.add_argument("--only", help="run only probes whose name starts with this, e.g. 4")
    args = parser.parse_args()

    opencode = shutil.which("opencode")
    if opencode is None:
        print("opencode is not on PATH", file=sys.stderr)
        return 2

    OUT.mkdir(exist_ok=True)
    version = subprocess.run([opencode, "--version"], capture_output=True, text=True)
    tag = time.strftime("%Y%m%d%H%M%S")
    summary = {
        "opencode_version": (version.stdout or version.stderr).strip(),
        "mode": "service" if args.service else "standalone",
        "model": args.model,
        "tag": tag,
        "probes": [],
    }

    for probe in probes(tag):
        if args.only and not probe["name"].startswith(args.only):
            continue
        print(f"running {probe['name']} ...", flush=True)
        result = run_probe(opencode, probe, args)
        summary["probes"].append(result)
        status = "TIMEOUT" if result["timed_out"] else f"exit {result['exit_code']}"
        extra = {k: v for k, v in result.items() if k in (
            "expected_text_found", "replied_denied", "record_finding_calls", "rejected", "recorded")}
        print(f"  {status}, {result['duration_s']} s, {result['json_lines']} JSON lines, {extra}")
        if result["timed_out"]:
            print("  timed out: check Task Manager for a leftover opencode process", file=sys.stderr)

    (OUT / "summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print(f"saved {OUT / 'summary.json'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
