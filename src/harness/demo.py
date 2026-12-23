"""A simulated run. It touches no hardware, and every value in it is invented."""

from pathlib import PureWindowsPath

from .runner import Run, StepFailed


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
        step("push", ("tester", f"{adb} push {driver} /data/"), ("host", f"/data/{driver} written"),
             ("tester", f"{adb} push {tester} /data/"), ("host", f"/data/{tester} written"))
        step("driver", ("host", "rmmod ufsstor.ko"), ("host", f"insmod /data/{driver}"))
        step("chmod", ("host", f"chmod +x /data/{tester}"))
        step("tl_init", ("tester", f"./{tester} -i tl_init"), ("device", "link up"), ("host", "tl_init PASSED"))
        step("trace32", ("trace32", "old TRACE32 processes closed"), ("trace32", "PowerView answers on its port"))
        step("cmm", ("trace32", f"ChDir.DO {cmm}"), ("powertrace", f"attached to {core}"))
        step("arm", ("powertrace", "Trace.Arm"))

        run.start("burst")
        run.wait(1.2 / speed)
        if "fail" in command.lower():
            run.log("powertrace", "12 records")
            raise StepFailed("Burst check: 12 records, at least 100 needed")
        for node, text in (("powertrace", "48,210 records"), ("trace32", "0 flow errors, no FIFO overflow"),
                           ("trace32", "source visible in Trace.List")):
            run.log(node, text)
            run.wait(0.5 / speed)
        run.done()

        run.start("record")
        run.log("host", command)
        for loop in range(1, 9):
            run.wait(0.9 / speed)
            run.log("host", f"loop {loop} of 8 PASSED")
            run.log("powertrace", f"{loop * 212:,} MB streamed from {core}")
        run.done()

        step("export", ("trace32", "COVerage.ADD"), ("trace32", "result saved (.acd)"),
             ("trace32", "COVerage.EXPORT.ListLine results.xml"),
             *([("trace32", "ISTATistic.ADD"), ("trace32", "COVerage.EXPORT.JSON results.json")] if as_json else []),
             ("store", "export complete"))
        step("coverage", ("orchestrator", "export complete, calling the coverage agent"),
             ("elf", "addresses mapped to source lines"), ("store", "hits merged with earlier runs"),
             ("coverage", "verdict: accept"), ("coverage", "3 gaps queued for triage"), pause=1.0)
        step("triage", ("orchestrator", "calling the triage agent for 3 gaps"), ("store", "3 gaps waiting"),
             ("triage", "gap 1 of 3: reading callers"), ("code", "4 source spans returned"),
             ("triage", "gap 1 of 3: HOST_TEST_GAP, high"), ("triage", "gap 2 of 3: STATE_DEPENDENT, medium"),
             ("triage", "gap 3 of 3: UNKNOWN, low"), pause=1.0)
        step("review", ("reviewer", "2 gaps need a review"), ("results", "gap report saved"))
        return "Simulated run finished"

    return pipeline
