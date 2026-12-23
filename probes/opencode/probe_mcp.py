"""MCP server for the OpenCode probes.

Serves one fake coverage gap through the same kind of tools the triage agent
will get, over stdio. record_finding checks its input in code and returns the
errors to the model, so the probe shows whether the model fixes a rejected
answer inside the same session. Every call is appended to out/findings.jsonl.
"""

from __future__ import annotations

import json
import time
from pathlib import Path

from mcp.server.fastmcp import FastMCP
from pydantic import BaseModel

OUT = Path(__file__).resolve().parent / "out"
FINDINGS = OUT / "findings.jsonl"

SOURCE = {
    "src/ufs_power.cpp": [
        '#include "ufs_power.h"',
        "",
        "static bool g_bFastWakeEnabled = false;",
        "",
        "void PWR_SetFastWake(bool bEnable)",
        "{",
        "    g_bFastWakeEnabled = bEnable;",
        "}",
        "",
        "int PWR_HandleWake(int nReason)",
        "{",
        "    if (nReason == WAKE_REASON_HOST) {",
        "        return PWR_WakeFromHost();",
        "    }",
        "    if (g_bFastWakeEnabled && nReason == WAKE_REASON_TIMER) {",
        "        PWR_RestoreFastContext();",
        "        return PWR_OK;",
        "    }",
        "    return PWR_WakeDefault(nReason);",
        "}",
    ],
}

REGIONS = {
    "R-001": {
        "region_id": "R-001",
        "image": "IT_ASIC_FCore.axf",
        "core": "F",
        "function": "PWR_HandleWake",
        "file": "src/ufs_power.cpp",
        "missed_lines": [16, 17],
        "hit_lines": {"12": ["run-0007"], "13": ["run-0007"], "15": ["run-0007"], "19": ["run-0007"]},
        "overlay": None,
        "recordings": "F recorded in run-0007, trusted",
    },
}

STATE_WRITERS = {
    "g_bFastWakeEnabled": [{"file": "src/ufs_power.cpp", "line": 7, "function": "PWR_SetFastWake"}],
}

BUILD = {"BUILT", "PRODUCT_EXCLUDED", "EMULATOR_ONLY", "OPTIMIZED_OUT", "LINK_REMOVED", "BUILD_UNKNOWN"}
OBSERVABILITY = {"MEASURABLE", "CORE_UNMEASURED", "OVERLAY_UNRESOLVED", "POWER_UNOBSERVABLE", "TRACE_INVALID", "MAPPING_UNCERTAIN"}
CAUSE = {
    "HOST_TEST_GAP", "EXPECTED_NOT_OBSERVED", "STATE_DEPENDENT", "BACKGROUND",
    "ERROR_RECOVERY", "DEVICE_VARIANT", "DEAD_CODE_CANDIDATE", "UNKNOWN",
}
CONFIDENCE = {"high", "medium", "low"}

mcp = FastMCP("probe")


class Evidence(BaseModel):
    file: str
    line: int
    claim: str


def _log(entry: dict) -> None:
    OUT.mkdir(exist_ok=True)
    entry["time"] = time.strftime("%Y-%m-%dT%H:%M:%S")
    with FINDINGS.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(entry) + "\n")


@mcp.tool()
def get_region(region_id: str) -> dict:
    """Return one uncovered region: image, core, function, file, missed lines and the hit lines around it with run IDs."""
    region = REGIONS.get(region_id)
    if region is None:
        return {"error": f"unknown region_id {region_id!r}", "known": sorted(REGIONS)}
    return region


@mcp.tool()
def get_source_span(file: str, start: int, end: int) -> dict:
    """Return source lines start..end (1-based, inclusive) of a file in the release, each prefixed with its line number."""
    lines = SOURCE.get(file)
    if lines is None:
        return {"error": f"unknown file {file!r}", "known": sorted(SOURCE)}
    start, end = max(1, start), min(len(lines), end)
    return {"file": file, "lines": [f"{n}: {lines[n - 1]}" for n in range(start, end + 1)]}


@mcp.tool()
def find_state_writers(symbol: str) -> dict:
    """Return the places that assign a variable used in a condition."""
    return {"symbol": symbol, "writers": STATE_WRITERS.get(symbol, [])}


@mcp.tool()
def record_finding(
    region_id: str,
    build: str,
    observability: str | None,
    cause: str | None,
    confidence: str,
    summary: str,
    evidence: list[Evidence],
) -> dict:
    """Save the triage answer for one region.

    build: one of BUILT, PRODUCT_EXCLUDED, EMULATOR_ONLY, OPTIMIZED_OUT, LINK_REMOVED, BUILD_UNKNOWN.
    observability: one of MEASURABLE, CORE_UNMEASURED, OVERLAY_UNRESOLVED, POWER_UNOBSERVABLE, TRACE_INVALID, MAPPING_UNCERTAIN; null unless build is BUILT.
    cause: one of HOST_TEST_GAP, EXPECTED_NOT_OBSERVED, STATE_DEPENDENT, BACKGROUND, ERROR_RECOVERY, DEVICE_VARIANT, DEAD_CODE_CANDIDATE, UNKNOWN; null unless observability is MEASURABLE.
    confidence: high, medium or low.
    evidence: at least one item, each with a file and line returned by a tool and the claim it supports.
    Returns status recorded, or status rejected with the errors to fix.
    """
    errors: list[str] = []
    if region_id not in REGIONS:
        errors.append(f"region_id {region_id!r} does not exist")
    if build not in BUILD:
        errors.append(f"build {build!r} is not one of {sorted(BUILD)}")
    if build == "BUILT":
        if observability not in OBSERVABILITY:
            errors.append(f"observability {observability!r} is not one of {sorted(OBSERVABILITY)}")
    elif observability is not None:
        errors.append("observability must be null when build is not BUILT")
    if observability == "MEASURABLE":
        if cause not in CAUSE:
            errors.append(f"cause {cause!r} is not one of {sorted(CAUSE)}")
    elif cause is not None:
        errors.append("cause must be null when observability is not MEASURABLE")
    if confidence not in CONFIDENCE:
        errors.append(f"confidence {confidence!r} is not one of {sorted(CONFIDENCE)}")
    if not evidence:
        errors.append("evidence must contain at least one item")
    for i, item in enumerate(evidence):
        lines = SOURCE.get(item.file)
        if lines is None:
            errors.append(f"evidence[{i}].file {item.file!r} does not exist")
        elif not 1 <= item.line <= len(lines):
            errors.append(f"evidence[{i}].line {item.line} is outside {item.file} (1..{len(lines)})")
        elif not lines[item.line - 1].strip():
            errors.append(f"evidence[{i}].line {item.line} is blank")

    answer = {
        "region_id": region_id,
        "build": build,
        "observability": observability,
        "cause": cause,
        "confidence": confidence,
        "summary": summary,
        "evidence": [item.model_dump() for item in evidence],
    }
    status = "rejected" if errors else "recorded"
    _log({"status": status, "errors": errors, "answer": answer})
    return {"status": status, "errors": errors}


if __name__ == "__main__":
    mcp.run()
