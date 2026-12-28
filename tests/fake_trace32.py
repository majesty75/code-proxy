"""A stand-in for TRACE32 PowerView that speaks its Remote API. Started as a program: port, scenario file.

The scenario is a JSON file. It is read again for every connection. See DEFAULT for what it can change.
A CMM script can contain PRINT "text", STOP seconds and any other line, which stops it with an error.
"""

import json
import re
import socket
import struct
import sys
import time
from pathlib import Path

DEFAULT = {
    "records": [48210, 900000],  # In the burst, and in the test.
    "flow_errors": [0, 0],
    "fifo_overflows": [0, 0],
    "ends_after": None,  # Seconds until the recording of the test ends by itself.
    "mode": 5,  # 5 is STREAM.
    "size": 1 << 20,
    "target": "running",
    "target_after": "",  # The same once the test runs, if it differs.
    "source": "",  # Path that sYmbol.SOURCEFILE gives.
    "xml": "",  # The export to hand out.
    "refuse": {},  # Start of a command: error text.
    "fail_silently": {},  # The same, but only ERROR.OCCURRED() tells.
    "hang": [],  # Starts of commands that never answer. Functions only do so in a script and after the burst.
    "hang_seconds": 1000,
    "dialog_open": False,  # A script that waits reports an open dialog, as DIALOG.OK does.
    "start_delay": 0,
    "log": "",
}
BOOL, DECIMAL, STRING, ADDRESS = 1, 8, 0x40, 0x100


class Refused(Exception):
    pass


class PowerView:
    def __init__(self, scenario: dict):
        self.s = DEFAULT | scenario
        self.arms, self.armed_at, self.state, self.running = 0, 0.0, 0, True
        self.found, self.error, self.area = 0, None, None
        self.script: dict | None = None
        self.moved: list[str] = []  # Source folder of the build PC, and the one that replaces it.

    def log(self, text: str) -> None:
        with open(self.s["log"], "a") as f:
            f.write(text + "\n")

    def now(self, name: str) -> int:
        return self.s[name][min(max(self.arms, 1), 2) - 1]

    def trace_state(self) -> int:
        if (
            self.state == 1
            and self.arms > 1
            and self.s["ends_after"] is not None
            and time.time() - self.armed_at > self.s["ends_after"]
        ):
            self.state = 2
        return self.state

    def hang(self, text: str) -> None:
        if any(text.startswith(x) for x in self.s["hang"]):
            self.s["hang"] = []
            time.sleep(self.s["hang_seconds"])

    def command(self, text: str) -> None:
        self.log(text)
        self.hang(text)
        for start, message in self.s["refuse"].items():
            if text.startswith(start):
                raise Refused(message)
        for start, message in self.s["fail_silently"].items():
            if text.startswith(start):
                self.error = (message, text)
                return
        name, _, rest = text.partition(" ")
        file = (re.findall(r'"(.*?)"', rest) or [""])[0]
        if name == "ERROR.RESet":
            self.error = None
        elif name == "AREA.OPEN":
            self.area = Path(file)
            self.area.touch()
        elif name == "ChDir.DO":
            if not Path(file).is_file():
                raise Refused("file not found")
            self.script = {
                "file": file,
                "lines": Path(file).read_text().splitlines(),
                "at": 0,
                "until": 0.0,
                "halted": False,
            }
        elif name == "Trace.Init":
            self.state = 0
        elif name == "Trace.Arm":
            self.state, self.armed_at = 1, time.time()
            self.arms += 1
        elif name == "Trace.OFF":
            self.state = 0
        elif name == "Trace.Find":
            self.found = self.now("flow_errors" if "FLOWERROR" in rest else "fifo_overflows")
        elif name == "sYmbol.SourcePATH.Translate":
            self.moved = re.findall(r'"(.*?)"', rest)
        elif name in ("Break", "Go"):
            self.running = name == "Go"
        elif name == "COVerage.EXPORT.ListLine":
            # Every export has its own time, so no two are the same.
            data = Path(self.s["xml"]).read_bytes()
            Path(file).write_bytes(re.sub(rb'ts="\d+"', b'ts="%d"' % time.time_ns(), data))
        elif name == "COVerage.EXPORT.JSON":
            Path(file).write_text('{"files": []}\n')
        elif name in ("COVerage.SAVE", "Trace.STREAMSAVE", "Trace.SAVE"):
            Path(file).write_bytes(b"x" * 1000)
        elif name not in (
            "AREA.CLOSE",
            "COVerage.RESet",
            "COVerage.METHOD",
            "COVerage.Option.SourceMetric",
            "COVerage.ADD",
            "ISTATistic.RESet",
            "ISTATistic.ADD",
            "Trace.AutoArm",
            "Trace.AutoInit",
            "sYmbol.SourceRELOAD",
        ):
            raise Refused("unknown command")

    def depth(self) -> int:
        """Moves the script on, and says if it is still there."""
        s = self.script
        while s and not s["halted"] and time.time() >= s["until"]:
            if s["at"] == len(s["lines"]):
                self.script = None
                return 0
            line = s["lines"][s["at"]].strip()
            s["at"] += 1
            word, _, rest = line.partition(" ")
            if word == "PRINT":
                with self.area.open("a") as f:
                    f.write(rest.strip('"') + "\n")
            elif word == "STOP":
                s["until"] = time.time() + float(rest)
            elif line and word != "ENDDO":
                self.error, s["halted"] = ("syntax error", "B::" + line), True
        return 1 if self.script else 0

    def function(self, text: str):
        if self.script or self.arms > 1:
            self.hang(text)
        name, _, argument = text.partition("(")
        argument = argument.rstrip(")")
        simple = {
            "SOFTWARE.BUILD": (DECIMAL, 163000),
            "SOFTWARE.BUILD.BASE": (DECIMAL, 163000),
            "VERSION.PYRCL": (STRING, "OK"),
            "VERSION.SOFTWARE": (STRING, "stand-in"),
            "STATE.TARGET": (STRING, (self.arms > 1 and self.s["target_after"]) or self.s["target"]),
            "STATE.RUN": (BOOL, self.running),
            "Trace.METHOD": (STRING, "Analyzer"),
            "Trace.STATE": (DECIMAL, self.trace_state()),
            "Trace.RECORDS": (DECIMAL, self.now("records")),
            "Trace.SIZE": (DECIMAL, self.s["size"]),
            "Trace.FIRST": (DECIMAL, 0),
            "Trace.FLOW.ERRORS": (DECIMAL, self.now("flow_errors")),
            "Analyzer.MODE": (DECIMAL, self.s["mode"]),
            "FOUND.COUNT": (DECIMAL, self.found),
            "ERROR.OCCURRED": (BOOL, self.error is not None),
            "ERROR.MESSAGE": (STRING, self.error[0] if self.error else ""),
            "ERROR.CMDLINE": (STRING, self.error[1] if self.error else ""),
        }
        if name == "PRACTICE.StackDepth":
            return DECIMAL, self.depth()
        if name == "PRACTICE.CALLER.FILE":
            return STRING, self.script["file"] if self.script else ""
        if name == "PRACTICE.CALLER.TEXT":
            return STRING, self.script["lines"][self.script["at"] - 1] if self.script else ""
        if name == "PRACTICE.CALLER.LINE":
            return DECIMAL, self.script["at"] if self.script else 0
        if name == "Trace.RECORD.ADDRESS":
            return ADDRESS, "C:0x0" if int(argument.rstrip(".")) % 3 else "P:0x1000"
        if name == "sYmbol.SOURCEFILE":
            path = self.s["source"] if argument == "P:0x1000" else ""
            if self.moved and path.startswith(self.moved[0]):
                path = (self.moved[1] + path.removeprefix(self.moved[0])).replace("\\", "/")
            return STRING, path
        for known, value in simple.items():
            if known.lower() == name.lower():
                return value
        raise Refused(f"unknown function {name}")

    def answer(self, kind: int, option: int, data: bytes) -> bytes:
        """Status byte, and what follows the message number."""
        if kind != 0x72:
            return b"\0", b"\0" * 8
        try:
            if option == 3:
                self.depth()
                s = self.script
                waits = bool(s) and not s["halted"] and time.time() < s["until"]
                runs = bool(s) and not s["halted"] and not waits
                return b"\0", struct.pack("<I", 2 if waits and self.s["dialog_open"] else int(runs))
            text = data[4:].split(b"\0")[0].decode()
            if option == 4:
                self.command(text)
                return b"\0", b"\0" * 8
            kind, value = self.function(text)
            value = (
                ("TRUE()" if value else "FALSE()")
                if kind == BOOL
                else f"{value}."
                if kind == DECIMAL
                else str(value)
            )
            return b"\0", struct.pack("<II", kind, len(value.encode())) + value.encode()
        except Refused as error:
            text = str(error).encode()
            return bytes([90]), struct.pack("<II", 0, len(text)) + text


def exactly(connection: socket.socket, size: int) -> bytes:
    data = b""
    while len(data) < size:
        part = connection.recv(size - len(data))
        if not part:
            raise EOFError
        data += part
    return data


def main() -> None:
    port, scenario = int(sys.argv[1]), Path(sys.argv[2])
    view = PowerView(json.loads(scenario.read_text()))
    time.sleep(view.s["start_delay"])
    server = socket.create_server(("127.0.0.1", port))
    while True:
        connection, _ = server.accept()
        try:
            while True:
                size, _ = struct.unpack("<II", exactly(connection, 8))
                message = exactly(connection, size + (-size % 8))[:size]
                length, kind, option, number = message[:4]
                status, result = view.answer(kind, option, message[4:] if length else message[6:])
                reply = status + bytes([number]) + result
                connection.sendall(struct.pack("<II", len(reply), 0x11) + reply + b"\0" * (-len(reply) % 8))
        except (EOFError, OSError):
            connection.close()


if __name__ == "__main__":
    main()
