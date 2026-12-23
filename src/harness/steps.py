"""The steps of one run, in order. The UI shows each step by its id."""

from dataclasses import dataclass


@dataclass(frozen=True)
class Step:
    id: str
    phase: str
    title: str


STEPS = (
    Step("board", "Board", "Find board"),
    Step("push", "Board", "Push driver and tester"),
    Step("driver", "Board", "Reload driver"),
    Step("chmod", "Board", "Make tester executable"),
    Step("tl_init", "Board", "Run tl_init"),
    Step("trace32", "Trace check", "Start TRACE32"),
    Step("cmm", "Trace check", "Run CMM script"),
    Step("arm", "Trace check", "Arm trace"),
    Step("burst", "Trace check", "Check 1 s burst"),
    Step("record", "Recording", "Record test"),
    Step("export", "Coverage", "Export coverage"),
    Step("coverage", "Coverage", "Check and merge coverage"),
    Step("triage", "Triage", "Classify gaps"),
    Step("review", "Report", "Hand over for review"),
)
