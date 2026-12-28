import re

import pytest
from test_app import FIXTURES, add_project, client, prepared

from harness.coverage import (
    FULL,
    NEVER,
    NO_STATE,
    PARTIAL,
    CoverageError,
    Result,
    find_source,
    join,
    moved,
    only_data,
    pack,
    read_export,
    unpack,
)
from harness.store import Store

SAMPLE = FIXTURES / "sample_FCore.axf"
SOURCE = r"D:\build\RELEASE\src\main.cpp"
# Function, start, end, tree, state, bytes_ok, and branches: ok, taken, not taken, never.
# The addresses are those of sample_FCore.axf.
ROWS = [
    ("Reset_Handler()", 0x1000, 0x1003, r"\1--16", "ok", 4, (0, 0, 0, 0)),
    ("Reset_Handler()", 0x1004, 0x1013, r"\17", "partial", 6, (0, 0, 0, 0)),
    ("Reset_Handler()", 0x1014, 0x101F, r"\18", "never", 0, (0, 0, 0, 2)),
    ("Reset_Handler()", 0x1020, 0x1021, r"\19--19", "only exec", 0, (0, 1, 0, 0)),
    ("overlay_read(int)", 0x23000, 0x23003, r"\4", "ok", 4, (0, 0, 0, 0)),
    ("overlay_erase(int)", 0x23000, 0x23003, r"\10", "never", 0, (0, 0, 0, 0)),
]


def export(
    rows=ROWS, program="sample_FCore", metric="object", srcpath=SOURCE, shift=0, extra="", module="main"
):
    """An export with the structure that PowerView R.2023.09 writes."""

    def entry(tag, start, end, tree, state, numbers="", inner="", src=""):
        return (
            f"<{tag}><addrFrom>{start}</addrFrom><addrTo>{end}</addrTo><tree>{tree}</tree>{src}<cov>{state}</cov>"
            f'<exec metric="object">0.000%</exec><branches>-</branches>{numbers}{inner}</{tag}>'
        )

    def numbers(start, end, done, branches):
        names = ("ok", "taken", "nottaken", "never")
        return (
            "".join(f"<{k}>{v}</{k}>" for k, v in zip(names, branches, strict=True))
            + f"<bytes>{end - start + 1}</bytes><bytesok>{done}</bytesok>"
        )

    functions = ""
    for name in dict.fromkeys(r[0] for r in rows):
        own = [r for r in rows if r[0] == name]
        lines = "".join(
            entry(
                "line",
                f"P:0:{a + shift:X}",
                f"P:0:{b + shift:X}",
                f"main.cpp {tree}",
                state,
                numbers(a, b, done, branches),
                src=f"<srcpath>{srcpath}</srcpath>",
            )
            for _, a, b, tree, state, done, branches in own
        )
        functions += entry(
            "function",
            f"P:0:{own[0][1] + shift:X}",
            f"P:0:{own[-1][2] + shift:X}",
            rf"\\{program}\{module}\{name}",
            "partial",
            inner=lines,
        )
    body = f"<module><addrFrom>multiple</addrFrom><tree>\\\\{program}\\{module}</tree><cov>partial</cov>{functions}</module>"
    return (
        '<?xml version="1.0" encoding="utf-8" standalone="no" ?>\r\n<?xml-stylesheet type="text/xsl" href="t32transform.xsl"?>\r\n'
        f'<TRACE32 file="C:\\x\\results.xml"><coverage><COVerage.EXPORT.ListLine ts="1797966799" t32ver="R.2023.09" metric="{metric}">'
        f"{body}{extra}</COVerage.EXPORT.ListLine></coverage></TRACE32>"
    ).encode()


def with_states(*states):
    return [(*row[:4], state, *row[5:]) for row, state in zip(ROWS, states, strict=False)]


@pytest.fixture
def c(tmp_path):
    c = client(tmp_path)
    add_project(c, ["F"])
    prepared(c)
    return c


def add(c, data, core="F", **params):
    return c.post(
        f"/api/projects/{c.project}/coverage", params={"core": core, "name": "x"} | params, content=data
    )


def summary(c, view="F"):
    return c.get(f"/api/projects/{c.project}/coverage").json()[view]


def total(c, view="F"):
    return tuple(summary(c, view)[state] for state in ("hit", "partial", "missed", "unknown"))


def get(c, path, **params):
    return c.get(f"/api/projects/{c.project}/coverage/{path}", params=params).json()


def lines(c, function="Reset_Handler()", entry=0x1000):
    (part,) = get(c, "F/lines", module="main", function=function, entry=entry)
    return part, {row["line"]: row for row in part["lines"] if "state" in row}


def test_every_line_gets_one_state(c):
    assert summary(c) is None
    assert add(c, export(), complete=True).status_code == 201
    # Lines 1 to 15 have no code. "only exec" means that every instruction ran.
    # Both overlays use 0x23000, so neither the hit nor the miss there is believed.
    assert total(c) == (2, 1, 1, 2)
    assert summary(c)["why"] == {"overlay": 2, "recording": 0, "no_state": 0}


def test_modules_open_into_functions_and_lines(c):
    add(c, export(), complete=True)
    (module,) = get(c, "F")
    assert (module["name"], module["functions"], module["hit"], module["ways_seen"], module["ways"]) == (
        "main",
        3,
        2,
        1,
        6,
    )
    functions = get(c, "F/functions", module="main")
    assert [f["name"] for f in functions] == ["Reset_Handler()", "overlay_erase(int)", "overlay_read(int)"]
    for state in ("hit", "partial", "missed", "unknown", "ways", "ways_seen"):
        assert sum(f[state] for f in functions) == module[state] == summary(c)[state]
    part, by_line = lines(c)
    assert {n: (row["state"], row["gap"]) for n, row in by_line.items()} == {
        16: ("hit", ""),
        17: ("partial", "Ran partly: 6 of 16 bytes"),
        18: ("missed", "Never ran"),
        19: ("hit", "Branch was always taken"),
    }
    assert (
        part["lines"][0]["text"].startswith('extern "C" void Reset_Handler')
        and part["own"]
        and not part["changed"]
    )
    assert "overlay" in lines(c, "overlay_read(int)", 0x23000)[1][4]["gap"]
    assert [f["name"] for f in get(c, "F/functions", module="main", q="ERASE")] == ["overlay_erase(int)"]
    assert (len(get(c, "F", q="erase")), len(get(c, "F", q="mai")), get(c, "F", q="nothing")) == (1, 1, [])
    assert (
        c.get(
            f"/api/projects/{c.project}/coverage/F/lines",
            params={"module": "main", "function": "x", "entry": 1},
        ).status_code
        == 404
    )


def test_a_function_that_starts_with_inlined_code_keeps_its_own_file(c):
    header = SOURCE.replace("main.cpp", "Power.h")
    add(c, export().replace(SOURCE.encode(), header.encode(), 1))
    parts = get(c, "F/lines", module="main", function="Reset_Handler()", entry=0x1000)
    assert [(part["file"].rsplit("/")[-1], part["own"]) for part in parts] == [
        ("main.cpp", True),
        ("Power.h", False),
    ]


def test_a_miss_needs_a_complete_recording(c):
    add(c, export())
    answer = c.post(f"/api/projects/{c.project}/coverage/F/explain", json={})
    assert answer.status_code == 422 and "only after a complete recording" in answer.json()["detail"]
    assert (total(c), summary(c)["why"]["recording"], summary(c)["cores"]) == (
        (2, 1, 0, 3),
        1,
        {"F": "partial"},
    )
    assert "no complete recording" in lines(c)[1][18]["gap"]


def test_runs_are_merged(c):
    first = add(
        c, export(with_states("ok", "never", "never", "never", "never", "never")), complete=True
    ).json()["id"]
    second = add(c, export(with_states("ok", "partial", "ok", "never", "never", "never"))).json()["id"]
    assert total(c) == (2, 1, 1, 2)
    assert [(r["id"], r["hits"], r["new"]) for r in summary(c)["runs"]] == [(second, 3, 2), (first, 1, 1)]
    by_line = lines(c)[1]
    assert (by_line[16]["runs"], by_line[18]["runs"], by_line[19]["runs"]) == ([first, second], [second], [])
    c.delete(f"/api/coverage/{second}")
    assert total(c)[0] == 1
    c.delete(f"/api/coverage/{first}")
    assert summary(c) is None


def test_two_projects_with_the_same_axf_have_their_own_coverage(c, tmp_path):
    first = c.project
    add(c, export(), complete=True)
    add_project(c, ["F"], name="Copy")
    prepared(c)
    assert summary(c) is None
    assert add(c, export()).status_code == 201
    assert total(c) == (2, 1, 0, 3)
    c.delete(f"/api/projects/{c.project}")
    c.project = first
    assert total(c) == (2, 1, 1, 2) and len(list((tmp_path / "coverage").iterdir())) == 1
    c.delete(f"/api/projects/{first}")
    assert not list((tmp_path / "coverage").iterdir())


def test_joining_two_results():
    taken, not_taken = Result(FULL, 2, 0, 1, 0), Result(FULL, 2, 0, 0, 1)
    assert join(taken, not_taken, 1) == Result(FULL, 2, 1, 0, 0)
    assert join(taken, Result(), 1) == join(Result(), taken, 1) == join(taken, taken, 1) == taken
    # With two branches it is unknown which one went which way, so nothing is added up.
    assert join(Result(PARTIAL, 2, 0, 1, 0), Result(PARTIAL, 4, 0, 0, 1), 2).ways == 1
    assert unpack(pack([taken, Result(NEVER), not_taken])) == [taken, Result(NEVER), not_taken]


def test_the_same_export_counts_once_and_is_kept(c, tmp_path):
    first = add(c, export()).json()["id"]
    again = add(c, export())
    assert again.status_code == 422 and "already imported" in again.json()["detail"]
    assert len(list((tmp_path / "coverage").iterdir())) == 1
    assert not list(tmp_path.glob("import-*"))
    c.delete(f"/api/coverage/{first}")
    assert not list((tmp_path / "coverage").iterdir())


def test_each_core_has_its_own_coverage(c):
    add_project(c, ["H", "F"])
    prepared(c)
    add(c, export(with_states("ok", "never", "never", "never", "never", "never")), core="H0", complete=True)
    assert (summary(c, "H1"), summary(c, "F"), summary(c, "M")) == (None, None, None)
    assert (total(c, "H0"), total(c, "H")) == (
        (1, 0, 3, 2),
        (1, 0, 0, 5),
    )  # H1 may still run the other lines.
    assert summary(c, "H")["cores"] == {"H0": "complete", "H1": "none"}
    add(c, export(with_states("never", "ok", "never", "never", "never", "never")), core="H1", complete=True)
    assert (total(c, "H0"), total(c, "H1"), total(c, "H")) == ((1, 0, 3, 2), (1, 0, 3, 2), (2, 0, 2, 2))


@pytest.mark.parametrize(
    "data, says",
    [
        (export(shift=0x40), "does not belong to"),
        (export()[:-60], "incomplete"),
        (export(metric="statement"), "ObjectCode"),
        (export(with_states("ok", "surprise")), "surprise"),
        (b"<a></a>", "not a TRACE32"),
        (export().replace(b"ListLine", b"ListFunc"), "Use COVerage.EXPORT.ListLine"),
    ],
)
def test_unusable_exports_are_refused(c, data, says):
    answer = add(c, data)
    assert answer.status_code == 422 and says in answer.json()["detail"]
    assert summary(c) is None


def without_state(data, state):
    """TRACE32 leaves out the state and the percentages together."""
    gone = f'<cov>{state}</cov><exec metric="object">0.000%</exec><branches>-</branches><ok>'
    assert gone.encode() in data
    return data.replace(gone.encode(), b"<ok>")


def test_a_line_that_trace32_does_not_judge_stays_unknown(c):
    # Line 18 never ran as far as the first recording knows. The overlay line has no state either.
    assert add(c, without_state(export(), "never"), complete=True).json()["skipped"] == 0
    assert total(c) == (2, 1, 0, 3)
    assert summary(c)["why"] == {"overlay": 2, "recording": 0, "no_state": 1}
    assert lines(c)[1][18]["state"] == "unknown"
    # Another recording that saw it run settles it. One that did not see it does not.
    add(c, export(), complete=True)
    assert lines(c)[1][18]["state"] == "unknown"
    add(c, export(with_states("never", "never", "ok", "never", "never", "never")))
    assert lines(c)[1][18]["state"] == "hit"


def test_entries_without_code_are_left_out(tmp_path):
    path = tmp_path / "x.xml"
    path.write_bytes(without_state(export(ROWS[:3]), "never"))
    blocks = read_export(path)["programs"]["sample_FCore"]["blocks"]
    assert [b.line for b, r in blocks.items() if r.state == NO_STATE] == [18]
    axf = SAMPLE.read_bytes()
    assert only_data(blocks, SAMPLE) == set()
    data = tmp_path / "data.axf"
    data.write_bytes(axf.replace(b"\0$t\0", b"\0$d\0"))  # The marker that says code or data starts.
    assert only_data(blocks, data) == set(blocks)
    path.write_bytes(path.read_bytes().replace(b"<bytes>12<", b"<bytes>0<"))
    assert read_export(path)["skipped"] == 1


def test_an_export_of_another_build_is_not_merged(c):
    add(c, export())
    answer = add(c, export(ROWS[:-1]))
    assert answer.status_code == 422 and "1 entries differ" in answer.json()["detail"]


def test_other_programs_in_the_export_are_ignored(c):
    other = export([("Else()", 0x5000, 0x5003, r"\7", "ok", 4, (0, 0, 0, 0))], program="sample_MCore")
    other_module = re.search(rb"<module>.*</module>", other, re.S)[0].decode()
    assert add(c, export(extra=other_module)).json()["ignored"] == ["sample_MCore"]
    assert sum(total(c)) == 6


def test_reads_an_overlay_id(tmp_path):
    path = tmp_path / "x.xml"
    path.write_bytes(export(ROWS[4:5]).replace(b"P:0:", b"P:0x2:"))
    ((block, result),) = read_export(path)["programs"]["sample_FCore"]["blocks"].items()
    assert block == (
        0x23000,
        0x23003,
        "2",
        "D:/build/RELEASE/src/main.cpp",
        4,
        "main",
        "overlay_read(int)",
        0x23000,
        4,
        0,
    )
    assert result == Result(FULL, 4)
    path.write_bytes(export(ROWS[4:5]).replace(b"P:0:", b"what"))
    with pytest.raises(CoverageError):
        read_export(path)


def test_finds_source_by_the_end_of_its_build_path(tmp_path):
    for name in ("ATL/Map/a.cpp", "ATL/Read/a.cpp", "ATL/Read/b.cpp", "outside.cpp"):
        (tmp_path / "root" / name).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / "root" / name).touch()
    root = tmp_path / "root"
    assert find_source(root, "D:/x/build/ATL/Map/a.cpp") == root / "ATL/Map/a.cpp"
    assert find_source(root / "ATL", "D:/x/ATL/Read/a.cpp") == root / "ATL/Read/a.cpp"
    assert find_source(root, "D:/x/Read/b.cpp").samefile(root / "ATL/Read/b.cpp")
    assert find_source(root, "D:/x/Other/a.cpp") is None  # Two candidates.
    assert moved(root, r"D:\x\ATL\Map\a.cpp") == (r"D:\x", str(root))
    assert moved(root / "ATL", r"D:\x\ATL\Map\a.cpp") == (r"D:\x", str(root))
    assert moved(root, r"D:\x\Other\b.cpp") is None  # Only the name is the same.
    assert find_source(root / "ATL", "D:/x/../outside.cpp") is None


def test_coverage_of_the_first_version_is_read_again(c, tmp_path):
    add(c, export(), complete=True)
    store = Store(tmp_path / "harness.db")
    store._db.executescript("""
        CREATE TABLE measurements AS SELECT id, axf, core, name, complete, sha256, run_id FROM coverage_runs;
        CREATE TABLE blocks (axf);
        DELETE FROM coverage_runs; DELETE FROM coverage_blocks;""")
    again = client(tmp_path)
    assert again.project == c.project
    assert total(again) == (2, 1, 1, 2)
    assert Store(tmp_path / "harness.db").old_measurements() == []
