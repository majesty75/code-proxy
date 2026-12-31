"""Gaps: neighbouring missed lines of a function, and why they did not run.

A gap gets its id from its lines. When a later recording reaches one of them, the rest is a
new gap without an explanation, because the old reason no longer holds for it.
"""

import hashlib
from typing import NamedTuple

# The triage agent gives a gap one of these, and a person can overrule it. No rule in code does. Name and next step. The same as in ui/src/lib/categories.json.
CATEGORIES = {
    "BACKGROUND_IDLE": ("Background / idle code", "Record the device while no test runs"),
    "INIT_BOOT": ("Init / boot code", "Record a power cycle with a separate method"),
    "CONFIG_DISABLED": ("Config-disabled in build", "Nothing to test in this configuration"),
    "EMULATOR_ONLY": ("Emulator / model-only", "Nothing to test on the board"),
    "DEAD_CODE": ("Dead code", "Ask the code owner whether it can go"),
    "FAULT_INJECTION": ("Fault-injection-required", "Inject the error with a test that can do it"),
    "LOAD_PERFORMANCE": ("Load / performance-only", "Add queue depth, stress or time"),
    "TEST_HARNESS_ONLY": ("Test-harness-only (FW)", "Leave it out of the product figures"),
    "DEBUG": ("Debug / instrumentation", "Leave it out of the product figures"),
    "UNATTRIBUTABLE": ("Unattributable (no FW flow mapped)", "Find out which command leads to this code"),
    "UNIT_TEST_COVERED": ("Unit-test-covered elsewhere", "Check that the unit test still runs"),
    "TRACE_QUALITY": ("Trace-quality suspect", "Check the trace and record again"),
    "GENUINE_TEST_GAP": ("Genuine test gap", "Write or extend a test"),
}
FALLBACK = "GENUINE_TEST_GAP"  # Always allowed, so that the agent has an answer when no other one fits.
# The harness records nothing that would prove these, so a person has a look even at a sure answer.
ALWAYS_REVIEW = {
    "BACKGROUND_IDLE",
    "INIT_BOOT",
    "DEAD_CODE",
    "UNATTRIBUTABLE",
    "UNIT_TEST_COVERED",
    "TRACE_QUALITY",
}
# No condition in the source has to control entry to these.
NO_CONDITION = {"DEAD_CODE", "UNATTRIBUTABLE", "TRACE_QUALITY"}
CONFIDENCE = ("high", "medium", "low")
# What a line is before the agent has looked at it. These are no categories.
OPEN, NOT_MEASURED = "OPEN", "NOT_MEASURED"
TITLES = {
    OPEN: ("Not triaged yet", "Run triage"),
    **CATEGORIES,
    NOT_MEASURED: ("Not measured", "Needs a complete recording, or the overlay test"),
}


class Gap(NamedTuple):
    id: str
    module: str
    function: str
    entry: int
    file: str  # As in the export, which is the path on the build PC.
    lines: tuple[int, ...]  # Only lines with code.
    whole: bool  # Nothing of the function ran.


def find(keys: list[tuple], state: dict[tuple, str]) -> list[Gap]:
    """The gaps of one function. keys: its lines as (module, function, entry, file, line)."""
    ran = any(state[key] in ("hit", "partial") for key in keys)
    groups: list[list[tuple]] = []
    before = None
    for key in sorted(keys, key=lambda k: k[3:]):
        if state[key] == "missed":
            if before and before[3] == key[3] and state[before] == "missed":
                groups[-1].append(key)
            else:
                groups.append([key])
        before = key
    found = []
    for group in groups:
        lines = tuple(key[4] for key in group)
        digest = hashlib.sha1(repr((group[0][:4], lines)).encode()).hexdigest()[:16]
        found.append(Gap(digest, *group[0][:4], lines, not ran))
    return found


def order(gap: Gap) -> tuple:
    """Which gap to explain first. In a function that ran partly, the last line that ran is close by."""
    return gap.whole, -len(gap.lines), gap.module, gap.function, gap.lines


def current(findings: list[dict]) -> dict[str, dict]:
    """The finding that counts for each gap: the newest one that was not rejected. A person overrules the agent."""
    kept = [f for f in findings if f["review"] != "rejected"]
    return {f["gap"]: f for f in sorted(kept, key=lambda f: (f["author"] == "person", f["id"]))}


def to_review(finding: dict | None) -> bool:
    return bool(finding and finding["needs_review"] and not finding["review"])
