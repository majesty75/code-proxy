"""Lists the devices that ADB sees."""

import re
import shutil
import subprocess
import tempfile
from collections import Counter

STATES = {
    "device": "",
    "unauthorized": "allow USB debugging on the device",
    "authorizing": "still connecting",
    "connecting": "still connecting",
    "offline": "offline",
    "no permissions": "this PC may not open it",
    "recovery": "in recovery mode",
    "sideload": "in sideload mode",
    "rescue": "in rescue mode",
    "bootloader": "in the bootloader",
}
LINE = re.compile(rf"^(\S.*?)\s+({'|'.join(STATES)})\b(.*)$")


def read(output: str) -> list[dict]:
    """The devices in the output of `adb devices -l`. An empty problem means the device can be used."""
    rows = [m.groups() for m in map(LINE.match, output.splitlines()) if m and m[1] != "List of"]
    same = Counter(serial for serial, _, _ in rows)
    found = {}
    for serial, state, rest in rows:
        model = re.search(r"\bmodel:(\S+)", rest)
        found[serial] = {
            "serial": serial,
            "model": model[1].replace("_", " ") if model else "",
            # ADB selects by serial, so it could reach the wrong one of the two.
            "problem": "another device has the same serial" if same[serial] > 1 else STATES[state],
        }
    return list(found.values())


def devices(timeout: float = 10) -> dict:
    adb = shutil.which("adb")
    if not adb:
        return {
            "devices": [],
            "problem": "adb was not found on this PC. Install it or add its folder to PATH, then restart the harness",
        }
    # A file and not a pipe: the ADB server that this may start can keep a pipe open and block us.
    with tempfile.TemporaryFile() as out:
        try:
            code = subprocess.run(
                [adb, "devices", "-l"],
                stdin=subprocess.DEVNULL,
                stdout=out,
                stderr=subprocess.STDOUT,
                timeout=timeout,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            ).returncode
        except subprocess.TimeoutExpired:
            return {"devices": [], "problem": f"adb did not answer within {timeout:g} s"}
        except OSError as error:
            return {"devices": [], "problem": f"adb could not be started: {error}"}
        out.seek(0)
        text = out.read().decode("utf-8", "replace")
    if code:
        last = (text.strip().splitlines() or ["no output"])[-1]
        return {"devices": [], "problem": f"adb failed: {last}"}
    return {"devices": read(text), "problem": ""}
