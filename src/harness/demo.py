"""A simulated run. It touches no hardware, and every value in it is invented."""

import math
from pathlib import PureWindowsPath

from .configuration import Settings
from .insights.evidence import closures, remaining
from .insights.usage import credit
from .runner import Run, StepFailed
from .telemetry import Samples

LOOPS, LOOKS = 8, 5  # Test loops, and samples of the trace in each of them.
BEFORE, NEW, TOTAL = 1240, 86, 2100  # Lines of the simulated inventory.
# Function, lines, category, confidence and reason of the simulated gaps.
CLOSED = (
    ("PowerLossReplay", range(118, 131), "FAULT_INJECTION", "high", "Only a cut supply starts the replay."),
    (
        "PurgeQueueDrain",
        range(402, 409),
        "BACKGROUND_IDLE",
        "medium",
        "Runs when the queue is idle for long.",
    ),
)
LEFT = (
    ("WriteBoosterFlush", range(77, 96), "GENUINE_TEST_GAP", "high", "No test fills the write booster."),
    ("RefreshBlock", range(210, 219), "LOAD_PERFORMANCE", "medium", "Needs blocks with many read cycles."),
    ("LegacyMapEntry", range(33, 38), "DEAD_CODE", "low", "No caller was found."),
)


def _gap(n: int, function: str, lines: range, category: str, confidence: str, summary: str) -> dict:
    finding = {
        "category": category,
        "confidence": confidence,
        "summary": summary,
        "author": "agent",
        "to_review": confidence == "low",
    }
    return {
        "id": f"simulated-{n}",
        "module": "simulated",
        "function": function,
        "entry": 0,
        "file": "simulated.cpp",
        "lines": tuple(lines),
        "finding": finding,
        "reached": list(lines),
    }


def _narrative(lines: int) -> dict:
    return {
        "headline": f"Simulated text: {lines} lines ran for the first time, including power loss replay.",
        "findings": [
            {
                "evidence": "R1",
                "text": "This path rebuilds the mapping after a power cut. It ran for the first time, "
                "so its result can now be checked on purpose.",
            },
            {
                "evidence": "R2",
                "text": "The purge queue was drained while the device was idle. "
                "Earlier recordings never waited long enough for it.",
            },
            {
                "evidence": "G1",
                "text": "The write booster is never flushed in this test. "
                "A problem there could show up as slow writes on a full device.",
            },
        ],
        "risk": "The write booster flush and block refresh have still not run in any recording.",
        "next": "Fill the write booster before the read test, and record it again.",
        "model": "simulated",
        "skill": "",
    }


def make_demo(speed: float = 1.0):
    """A pipeline that plays back a run. A command containing 'fail' fails the burst check."""

    def pipeline(run: Run) -> str:
        i = run.inputs
        core, command = i["core"], i["command"]
        driver = i.get("driver") or "driver.ko"
        tester = i.get("tester") or "UfsTester"
        adb = f"adb -s {i['device']}" if i.get("device") else "adb"
        cmm = PureWindowsPath(i.get("cmm") or f"attach_{core}.cmm").name
        as_json = i.get("export_format") == "json"

        def step(step_id: str, *lines: tuple[str, str], pause: float = 0.7) -> None:
            run.start(step_id)
            for node, text in lines:
                run.wait(pause / speed)
                run.log(node, text)
            run.wait(pause / speed)
            run.done()

        step("board", ("tester", f"{adb} get-state"), ("host", "device"), ("tester", f"{adb} root"))
        step(
            "push",
            ("tester", f"{adb} push {driver} /data/"),
            ("host", f"/data/{driver} written"),
            ("tester", f"{adb} push {tester} /data/"),
            ("host", f"/data/{tester} written"),
        )
        step("driver", ("host", "rmmod ufsstor.ko"), ("host", f"insmod /data/{driver}"))
        step("chmod", ("host", f"chmod +x /data/{tester}"))
        step(
            "tl_init", ("tester", f"./{tester} -i tl_init"), ("device", "link up"), ("host", "tl_init PASSED")
        )
        step(
            "trace32",
            ("trace32", "old TRACE32 processes closed"),
            ("trace32", "PowerView answers on its port"),
        )
        step("cmm", ("trace32", f"ChDir.DO {cmm}"), ("powertrace", f"attached to {core}"))
        step("arm", ("powertrace", "Trace.Arm"))

        run.start("burst")
        run.wait(1.2 / speed)
        if "fail" in command.lower():
            run.report(burst={"records": 12})
            run.log("powertrace", "12 records")
            raise StepFailed("Burst check: 12 records, at least 100 needed")
        for node, text in (
            ("powertrace", "48,210 records"),
            ("trace32", "0 flow errors, no FIFO overflow"),
            ("trace32", "source visible in Trace.List"),
        ):
            run.log(node, text)
            run.wait(0.5 / speed)
        run.report(burst={"records": 48_210, "flow_errors": 0, "fifo_overflows": 0})
        run.done()

        run.start("record")
        run.log("host", command)
        samples, records = Samples(), 0
        for loop in range(1, LOOPS + 1):
            for look in range(LOOKS):
                n = (loop - 1) * LOOKS + look
                records += int(310_000 + 90_000 * math.sin(n / 3) + 25_000 * math.sin(n * 1.7))
                run.report(samples=samples.add(2.0 * n, records, {"passed": loop - 1, "failed": 0}))
                run.wait(0.18 / speed)
            run.log("host", f"loop {loop} of {LOOPS} PASSED")
            run.log("powertrace", f"{records:,} records from {core}")
        records += 288_400
        counts = {"passed": LOOPS, "failed": 0}
        run.report(
            samples=samples.add(2.0 * LOOPS * LOOKS, records, counts),
            records=records,
            test=counts | {"ended": "finished", "exit_code": 0},
            board_seconds=2.0 * LOOPS * LOOKS + 60,
        )
        run.done()

        step(
            "export",
            ("trace32", "COVerage.ADD"),
            ("trace32", "result saved (.acd)"),
            ("trace32", "COVerage.EXPORT.ListLine results.xml"),
            *(
                [("trace32", "ISTATistic.ADD"), ("trace32", "COVerage.EXPORT.JSON results.json")]
                if as_json
                else []
            ),
            ("store", "export complete"),
        )
        step(
            "coverage",
            ("orchestrator", "export complete, calling the coverage agent"),
            ("elf", "addresses mapped to source lines"),
            ("store", "hits merged with earlier runs"),
            ("coverage", "verdict: accept"),
            ("coverage", "3 gaps queued for triage"),
            pause=1.0,
        )
        policy = Settings.model_validate(run.settings).triage
        left = [_gap(n, *row) for n, row in enumerate(LEFT)]
        run.report(
            trace={"flow_errors": 0, "fifo_overflows": 0},
            verdict="accept",
            limits=[],
            coverage={
                "id": None,
                "hits": 932,
                "new": NEW,
                "before": BEFORE,
                "after": BEFORE + NEW,
                "total": TOTAL,
            },
            closures=closures([_gap(n, *row) for n, row in enumerate(CLOSED, len(LEFT))], policy),
            gaps=remaining([gap | {"finding": None} for gap in left], policy),
        )

        run.start("triage")
        run.log("orchestrator", f"calling the triage agent for {len(left)} gaps")
        for n, gap in enumerate(left, 1):
            run.log("triage", f"Reading gap {n} of {len(left)}")
            run.wait(2.0 / speed)
            run.log("triage", f"Gap {n} of {len(left)} · {gap['finding']['category']}")
            run.report(
                **credit(run.result, "triage", _usage(1070 * n, 460 * n // 3, 400 * n, n)),
                triage={
                    "state": "done" if n == len(left) else "running",
                    "message": "",
                    "done": n,
                    "total": len(left),
                },
            )
        run.report(gaps=remaining(left, policy))
        run.done()

        run.start("review")
        run.log("orchestrator", "calling the summary agent with the calculated result")
        run.wait(1.4 / speed)
        run.report(narrative=_narrative(NEW), **credit(run.result, "summary", _usage(2380, 410, 900, 1)))
        run.log("summary", "Summary saved")
        run.log("reviewer", "1 gap needs a review")
        run.log("results", "gap report saved")
        run.done()
        return "Simulated run finished"

    return pipeline


def _usage(read: int, written: int, cached: int, attempts: int) -> dict:
    return {
        "input": read,
        "output": written,
        "cached": cached,
        "attempts": attempts,
        "reported": attempts,
        "partial": False,
    }
