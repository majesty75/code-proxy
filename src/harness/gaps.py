"""Gaps: neighbouring missed lines of a function, and why they did not run.

A gap gets its id from its lines. When a later recording reaches one of them, the rest is a
new gap without an explanation, because the old reason no longer holds for it.
"""

import hashlib
from typing import NamedTuple

# Every line that did not run has one category. A person or the triage agent chooses these for a missed line.
CHOSEN = (
    "HOST_TEST_GAP",
    "STATE_DEPENDENT",
    "BACKGROUND",
    "EXPECTED_NOT_OBSERVED",
    "ERROR_RECOVERY",
    "POWER_OR_BOOT",
    "DEVICE_VARIANT",
    "DEAD_CODE_CANDIDATE",
    "UNKNOWN",
)
# The harness sets these for an unknown line.
NOT_RECORDED, OVERLAY, UNRELIABLE = "CORE_UNMEASURED", "OVERLAY_UNRESOLVED", "TRACE_UNRELIABLE"
OPEN = "OPEN"  # Missed and not explained yet.
ALWAYS_REVIEW = {"UNKNOWN", "EXPECTED_NOT_OBSERVED", "DEAD_CODE_CANDIDATE"}
CONFIDENCE = ("high", "medium", "low")
# Name and next step, for reports. The same as in ui/src/lib/categories.json.
TITLES = {
    OPEN: ("Not explained yet", "Find out why it did not run"),
    "HOST_TEST_GAP": ("Missing host test", "Write a test"),
    "STATE_DEPENDENT": ("Needs a device state", "Add setup steps, such as filling the device"),
    "BACKGROUND": ("Background work", "Add idle time or load"),
    "EXPECTED_NOT_OBSERVED": ("Test should have reached it", "Check the test and the trace"),
    "ERROR_RECOVERY": ("Error handling", "Inject the error"),
    "POWER_OR_BOOT": ("Power loss or boot", "Use a separate method. Attaching after boot cannot record it"),
    "DEVICE_VARIANT": ("Hardware or NAND variant", "Run on that hardware"),
    "DEAD_CODE_CANDIDATE": ("Possibly dead code", "Ask the code owner"),
    NOT_RECORDED: ("Core not recorded", "Record that core"),
    OVERLAY: ("Overlay unclear", "Finish the overlay test first"),
    UNRELIABLE: ("No complete recording", "Record again without errors"),
    "UNKNOWN": ("Reason unknown", "An engineer looks at it"),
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
