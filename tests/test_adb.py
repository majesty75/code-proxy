import subprocess

from harness import adb

OUTPUT = """\
* daemon not running; starting now at tcp:5037
* daemon started successfully
List of devices attached
R5CX1234567            device usb:1-1 product:demo model:Test_Board device:demo transport_id:1
192.168.0.7:5555       offline transport_id:2
AAAA                   unauthorized usb:1-2 transport_id:3
BBBB                   no permissions (missing udev rules?); see [http://example.com]
0123456789ABCDEF       device usb:1-3 model:One transport_id:4
0123456789ABCDEF       device usb:1-4 model:Two transport_id:5

"""


def test_reads_devices_and_says_why_some_cannot_be_used():
    found = {d["serial"]: d for d in adb.read(OUTPUT.replace("\n", "\r\n"))}
    assert found.pop("R5CX1234567") == {"serial": "R5CX1234567", "model": "Test Board", "problem": ""}
    assert list(found) == ["192.168.0.7:5555", "AAAA", "BBBB", "0123456789ABCDEF"]
    assert all(d["problem"] for d in found.values())
    assert adb.read("List of devices attached\n\n") == []


def test_says_why_adb_does_not_answer(monkeypatch):
    monkeypatch.setattr(adb.shutil, "which", lambda _: None)
    assert "not found" in adb.devices()["problem"]
    monkeypatch.setattr(adb.shutil, "which", lambda name: name)

    def slow(*_args, **_kwargs):
        raise subprocess.TimeoutExpired("adb", 10)

    monkeypatch.setattr(adb.subprocess, "run", slow)
    assert "did not answer" in adb.devices()["problem"]
