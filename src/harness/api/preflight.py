"""Resolve run inputs before starting any hardware work."""

from pathlib import Path

from fastapi import HTTPException

from ..board import runs
from ..configuration import Settings
from ..runner import Busy
from ..store import Store
from .contracts import Inputs
from .services import Services


def require_core(settings: Settings, core: str) -> str:
    if core not in settings.images:
        raise HTTPException(422, "Choose a core from this project")
    return settings.images[core]


def require_approved(proposal: dict | None, inputs: Inputs, settings: Settings) -> None:
    """A run only counts for a proposal when it is what a person, or the loop that a person started, approved."""
    if not proposal or proposal["state"] != "approved":
        raise HTTPException(422, "This test proposal is not approved")
    if inputs.command.strip() != proposal["command"]:
        raise HTTPException(422, "The command is not the one that was approved. Approve the new one first")
    if inputs.core not in settings.views().get(proposal["view"], ()):
        raise HTTPException(422, f"Choose a core of {proposal['view']}, where the gap is")


def cmm_problem(path: str) -> str:
    if not path:
        return "Add the CMM script"
    if not path.lower().endswith(".cmm"):
        return "This is not a .cmm file"
    return "" if Path(path).is_file() else "CMM script not found"


def cmm_problems(settings: Settings) -> dict[str, str]:
    return {core: cmm_problem(chosen.cmm) for core, chosen in settings.cores.items()}


def device_problem(serial: str, listing: dict | None) -> str:
    """listing: what adb.devices() returned, or None when nobody has asked yet."""
    if listing and listing["problem"]:
        return listing["problem"]
    if not serial:
        return "Choose an ADB device"
    if listing is None:
        return ""
    found = next((d for d in listing["devices"] if d["serial"] == serial), None)
    if not found:
        return f"ADB device {serial} is not connected"
    return found["problem"] and f"ADB device {serial}: {found['problem']}"


def problems(
    project: dict, inputs: Inputs, settings: Settings, store: Store, listing: dict | None
) -> list[dict]:
    """What is missing before a real run can start."""
    image = require_core(settings, inputs.core)
    core = settings.cores[inputs.core]
    axf = store.file(project["axfs"].get(image))
    driver, tester = (
        store.file(i) if i in project["files"] else None for i in (inputs.driver, inputs.tester)
    )
    driver = driver if driver and driver["kind"] == "driver" else None
    tester = tester if tester and tester["kind"] == "tester" else None
    unread = axf and not store.axf(axf["sha256"]) and project["prepared"].get("problem")
    checks = [
        (axf, "axf", f"Add the {image} AXF file, which core {inputs.core} needs"),
        (not unread, "axf", f"The {image} AXF file could not be read: {unread}"),
        (driver, "driver", "Choose a driver"),
        (tester, "tester", "Choose a tester"),
        (
            not tester or not inputs.command.strip() or runs(inputs.command, tester["name"]),
            "command",
            f"The command does not start {tester and tester['name']}, the tester you chose. Write ./{tester and tester['name']}",
        ),
        (not device_problem(inputs.device, listing), "device", device_problem(inputs.device, listing)),
        (not cmm_problem(core.cmm), "trace32", f"{cmm_problem(core.cmm)} for core {inputs.core}"),
        (core.launch, "trace32", f"Add the TRACE32 launch command for core {inputs.core}"),
    ]
    return [{"field": field, "text": text} for ok, field, text in checks if not ok]


def snapshot(project: dict, inputs: Inputs, settings: Settings, store: Store) -> dict:
    """What this run uses, by name and hash. Later changes in the project do not alter it."""
    used = {
        "driver": store.file(inputs.driver),
        "tester": store.file(inputs.tester),
        "axf": store.file(project["axfs"].get(require_core(settings, inputs.core))),
    }
    return {
        "command": inputs.command.strip(),
        "core": inputs.core,
        "image": settings.images[inputs.core],
        "picked": {"driver": inputs.driver, "tester": inputs.tester, "device": inputs.device},
        "device": inputs.device,
        "project": project["name"],
        "source_root": project["source_root"],
        "cmm": settings.cores[inputs.core].cmm if inputs.core in settings.cores else "",
        **{kind: file["name"] if file else "" for kind, file in used.items()},
        "hashes": {kind: file["sha256"] for kind, file in used.items() if file},
        "export_format": settings.export_format,
        "timeout_minutes": settings.timeout_minutes,
    } | ({"proposal": inputs.proposal} if inputs.proposal else {})


def start_run(services: Services, project_id: int, new: Inputs, callback_url: str, loop: bool = False) -> int:
    """loop: the loop of the test writer starts it. Then it stays out of what the page fills in next, and
    no triage follows, because the loop goes on with the gap that it works on."""
    project, settings, store = services.project(project_id), services.settings(project_id), services.store
    image = require_core(settings, new.core)
    if new.proposal is not None:
        proposal = store.proposal(project_id, new.proposal)
        require_approved(proposal, new, settings)
        axf = store.file(project["axfs"].get(image))
        if not axf or axf["sha256"] != proposal["axf"]:
            raise HTTPException(422, f"The {image} AXF file is not the one of this proposal")
    if not loop:
        store.change_project(project_id, inputs=new.model_dump(exclude={"proposal"}))
    if not new.command.strip():
        raise HTTPException(422, "Enter a test command")
    require_ready(services, project, new, settings)
    config = settings.model_dump() | {"callback_url": callback_url}
    if loop:
        config["triage"]["automatic"] = False
    try:
        return services.runner.start(project_id, snapshot(project, new, settings, store), config)
    except Busy:
        raise HTTPException(409, "Another run is still active") from None


def require_ready(services: Services, project: dict, inputs: Inputs, settings: Settings) -> None:
    """A simulated run opens no files, so it only needs a command."""
    if services.demo:
        return
    if missing := problems(project, inputs, settings, services.store, services.list_devices()):
        raise HTTPException(422, missing[0]["text"])
