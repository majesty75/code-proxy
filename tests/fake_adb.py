"""A stand-in for adb and a board. Started as a program: board folder, then the arguments of adb.

The board is a folder. /data and the tools of the board are in it, and shell scripts really run in sh.
"""

import os
import signal
import subprocess
import sys
from pathlib import Path

TOOLS = {
    "id": 'cat "$BOARD/user"',
    "lsmod": 'echo "Module Size Used by"; [ -f "$BOARD/loaded" ] && echo "ufsstor 81920 0"; exit 0',
    "insmod": 'echo "insmod $1" >> "$BOARD/log"; [ -f "$1" ] || { echo "insmod: $1: No such file"; exit 1; }; [ -f "$BOARD/bad_driver" ] || touch "$BOARD/loaded"',
    "rmmod": 'echo "rmmod $1" >> "$BOARD/log"; rm "$BOARD/loaded"',
    # The stand-in tester writes down its process ID.
    "pidof": 'f=1; for p in $(cat "$BOARD/pids" 2>/dev/null); do kill -0 $p 2>/dev/null && { echo $p; f=0; }; done; exit $f',
}


def make_board(folder: Path) -> None:
    for name in ("data", "bin"):
        (folder / name).mkdir(parents=True)
    (folder / "user").write_text("2000\n")
    for name, script in TOOLS.items():
        tool = folder / "bin" / name
        tool.write_text(f"#!/bin/sh\n{script}\n")
        tool.chmod(0o755)


def main() -> int:
    board, args = Path(sys.argv[1]), sys.argv[2:]
    if args[:2] == ["devices", "-l"]:
        print("List of devices attached\nBOARD1 device product:x model:Stand_in device:x transport_id:1")
        return 0
    if args[:2] != ["-s", "BOARD1"]:
        print("error: device not found")
        return 1
    with (board / "log").open("a") as log:
        log.write(f"adb {' '.join(args[2:4] if args[2] != 'shell' else ['shell'])}\n")
    action, rest = args[2], args[3:]
    if (board / f"no_{action}").exists():
        print(f"error: {action} is broken")
        return 1
    if action == "get-state":
        print("device")
    elif action == "root":
        (board / "user").write_text("0\n")
        print("restarting adbd as root")
    elif action == "push":
        target = Path(rest[1].replace("/data", str(board / "data"), 1))
        target.write_bytes(Path(rest[0]).read_bytes())
    elif action == "shell":
        script = rest[0].replace("/data", str(board / "data"))
        environment = os.environ | {"BOARD": str(board), "PATH": f"{board / 'bin'}:{os.environ['PATH']}"}
        # In a session of its own, so it goes on when adb is killed. That is the hard case for the harness.
        code = subprocess.Popen(["/bin/sh", "-c", script], env=environment, start_new_session=True).wait()
        return code if code >= 0 else 255
    return 0


if __name__ == "__main__":
    signal.signal(signal.SIGPIPE, signal.SIG_DFL)
    sys.exit(main())
