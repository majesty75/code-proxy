"""What happens after a capture: optional triage, then the list of what is left.

The recording is durable before this begins, so nothing that fails here can cost it. The gaps of a
run can also be explained later. Then the run shows it as if it had happened at its end.
"""

import logging
from collections.abc import Callable
from queue import Empty, SimpleQueue

from .agents import AgentFailed
from .configuration import Settings, TriageSettings
from .coverage import Coverage
from .explain import Explainer
from .hub import Hub
from .insights.evidence import remaining
from .insights.summary import eligible
from .insights.usage import combine, credit
from .runner import Busy, Run, Stopped
from .scope import Scope
from .store import Store

log = logging.getLogger(__name__)


def _classify(
    run: Run, project: dict, work: list[dict], explainer: Explainer, policy: TriageSettings
) -> None:
    """Receive only this job's snapshots even if another job starts immediately after it."""
    changes: SimpleQueue[dict] = SimpleQueue()
    run.start("triage")
    run.log("orchestrator", f"Dispatched {len(work)} gaps for triage")
    explainer.start(
        project,
        run.inputs["core"],
        run.inputs["hashes"]["axf"],
        work,
        run.settings["callback_url"],
        policy,
        run.id,
        changes.put,
    )
    doing: dict[str, str] = {}
    while True:
        if run.stop.is_set():
            explainer.stop(run.id)
        try:
            job = changes.get(timeout=0.2)
        except Empty:
            if not explainer.active and changes.empty():
                raise AgentFailed("Triage stopped without a final update") from None
            continue
        done = sum(g["state"] == "done" for g in job["gaps"])
        run.report(
            **credit(run.result, "triage", job["usage"]),
            triage={"state": job["state"], "message": job["message"], "done": done, "total": len(work)},
        )
        for gap in job["gaps"]:
            if gap["doing"] and doing.get(gap["id"]) != gap["doing"]:
                run.log("triage", f"{gap['function']}: {gap['doing']}")
            doing[gap["id"]] = gap["doing"]
        if job["state"] != "running":
            run.check_stop()
            if job["state"] == "done":
                run.done()
            else:
                run.failed(job["message"] or "Triage incomplete")
            return


def follow(run_id: int, store: Store, hub: Hub, coverage: Coverage) -> Callable[[dict], None]:
    """Records a triage job in a run that has ended already. Returns what the job has to call."""
    before = store.run(run_id)["result"]
    earlier, spent = before.get("triage") or {}, before.get("agents", {}).get("triage")
    last: tuple | None = None

    def publish(kind: str, node: str, text: str) -> None:
        hub.send({"type": "event", "event": store.add_event(run_id, "triage", kind, node, text)})

    def changed(job: dict) -> None:
        nonlocal last
        found = store.run(run_id)
        if not found:
            return
        ended = job["state"] != "running"
        usage = combine([spent, job["usage"]]) if spent else job["usage"]
        triage = {
            "state": job["state"],
            "message": job["message"],
            "done": earlier.get("done", 0) + sum(g["state"] == "done" for g in job["gaps"]),
            "total": earlier.get("total", 0) + len(job["gaps"]),
        }
        if not last:
            publish("start", "", "")
            publish("log", "orchestrator", f"Dispatched {len(job['gaps'])} gaps for triage")
        elif last == (triage, usage):
            return
        last = triage, usage
        result = found["result"] | {"triage": triage} | credit(found["result"], "triage", usage)
        if ended:
            policy = Settings(**store.project(found["project_id"])["settings"]).triage
            inputs = found["inputs"]
            left = coverage.gap_list(found["project_id"], inputs["core"], inputs["hashes"]["axf"])
            result["gaps"] = remaining(left, policy)
            done = job["state"] == "done"
            publish("done" if done else "failed", "", "" if done else job["message"] or "Triage incomplete")
        store.set_result(run_id, result)
        hub.send({"type": "run", "run": store.run(run_id)})

    return changed


def analyze(run: Run, store: Store, coverage: Coverage, explainer: Explainer, scope: Scope) -> None:
    if not eligible(run.status, run.result):
        return
    policy = Settings.model_validate(run.settings).triage
    axf, core = run.inputs["hashes"]["axf"], run.inputs["core"]
    try:
        # A partial capture proves no miss, so it cannot give the agent new gaps.
        if policy.automatic and run.result["verdict"] == "accept":
            _triage(run, store, explainer, scope, policy)
    except Stopped:
        raise
    except Exception as error:
        if not isinstance(error, (AgentFailed, Busy)):
            log.exception("Post-capture analysis unavailable for run %s", run.id)
        reason = "Triage is busy" if isinstance(error, Busy) else str(error)
        run.report(triage={"state": "failed", "message": reason, "done": 0, "total": 0})
        if run.steps.get("triage") == "started":
            run.failed(reason)
    run.report(gaps=remaining(coverage.gap_list(run.project_id, core, axf), policy))


def _triage(run: Run, store: Store, explainer: Explainer, scope: Scope, policy: TriageSettings) -> None:
    project = store.project(run.project_id)
    work = scope.work(project, run.inputs["core"], run.inputs["hashes"]["axf"], run.id)[: policy.limit]
    if work:
        _classify(run, project, work, explainer, policy)
    else:
        message = "No viable gap next to what this run executed"
        run.report(triage={"state": "done", "message": message, "done": 0, "total": 0})
