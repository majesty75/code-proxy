from types import SimpleNamespace

import pytest

from harness import trace32

LISTING = '"t32marm.exe","4711","Console","1","90,000 K"\n"t32mcp.exe","99","Console","1","9,000 K"\n"t32mppc.exe","12","Console","1","1 K"\n'


@pytest.fixture
def windows(monkeypatch):
    """Windows tools that answer from a list. close: what taskkill does to it."""
    pc = SimpleNamespace(listing=LISTING, killed=[], stubborn=False)

    def run(args, **_):
        if args[0] == "taskkill":
            pc.killed.append(args[-1])
            if not pc.stubborn:
                pc.listing = "".join(
                    line for line in pc.listing.splitlines(True) if f'"{args[-1]}"' not in line
                )
        return SimpleNamespace(
            stdout=pc.listing or "INFO: No tasks are running which match the specified criteria.\n"
        )

    monkeypatch.setattr(trace32, "sys", SimpleNamespace(platform="win32"))
    monkeypatch.setattr(trace32.subprocess, "run", run)
    monkeypatch.setattr(trace32.time, "sleep", lambda _: None)
    return pc


def test_closes_every_powerview_but_not_the_mcp_server(windows):
    assert trace32.close_all(None) == 2
    assert windows.killed == ["4711", "12"]
    windows.listing = ""
    assert trace32.close_all(None) == 0


def test_says_which_powerview_cannot_be_closed(windows, monkeypatch):
    windows.stubborn = True
    clock = iter(range(0, 1000, 10))
    monkeypatch.setattr(trace32.time, "monotonic", lambda: next(clock))
    with pytest.raises(trace32.Trace32Error, match="t32marm.exe .process 4711. could not be closed"):
        trace32.close_all(None)
