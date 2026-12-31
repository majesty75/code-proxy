"""The code map of a real AXF, and the answers that agents get from it.

calls.axf was linked for a Cortex-M7 from tests/firmware/src. It holds a table of handlers, a
callback, a call that became a jump, inlined code, two overlays at one address, and macros.
"""

import sqlite3
from pathlib import Path

import pytest
from test_app import add_project, client, prepared, upload, view
from test_coverage import export

from harness import codemap, sources

FIRMWARE = Path(__file__).parent / "firmware"
HANDLERS = "C:/build/fw/dispatch.cpp"
NONE = (0, 0, 0, 0)
# Line of each function in dispatch.cpp with its address, and whether it ran.
RAN = {
    "HandleRead(int)": (0x1058, 5, "ok"),
    "HandleErase(int)": (0x1070, 9, "never"),
    "OnTimer(int)": (0x1110, 12, "ok"),
    "Forgotten": (0x1040, 14, "ok"),
    "Dispatch(int)": (0x1090, 29, "ok"),
    "Forward(int)": (0x10B0, 33, "ok"),
    "Reset_Handler": (0x10D0, 39, "ok"),
}


@pytest.fixture(scope="module")
def db(tmp_path_factory):
    target = tmp_path_factory.mktemp("map") / "map.db"
    codemap.build(FIRMWARE / "calls.axf", target)
    return sqlite3.connect(target)


@pytest.fixture
def c(tmp_path):
    c = client(tmp_path)
    add_project(c, source_root=FIRMWARE / "src")
    upload(c, "axf", "FCore.axf", (FIRMWARE / "calls.axf").read_bytes(), image="F")
    prepared(c)
    return c


def record(c):
    rows = [
        (name, at, at + 3, rf"\{line}", state, 4 * (state == "ok"), NONE)
        for name, (at, line, state) in RAN.items()
    ]
    data = export(rows, program="FCore", module="dispatch", srcpath=HANDLERS)
    params = {"core": "F", "name": "tc", "complete": True}
    answer = c.post(f"/api/projects/{c.project}/runs/import", params=params, content=data)
    assert answer.status_code == 201, answer.text


def ask(c, tool, q="", status=200, **params):
    answer = c.get(f"/api/projects/{c.project}/code/{tool}", params={"q": q, "image": "F"} | params)
    assert answer.status_code == status, answer.text
    return answer.json()


def callers(answer):
    return {(r["function"], r["proof"], r.get("state")) for r in answer["callers"]}


# The map


def test_links_of_the_binary(db):
    names = dict(db.execute("SELECT id, name FROM function"))
    links = {
        (kind, names.get(source, place), names.get(target), sure)
        for kind, source, target, place, sure in db.execute(
            "SELECT kind, source, target, place, sure FROM link"
        )
    }
    assert links == {
        ("call", "GcManager::Evaluate", "GcManager::Recover", 1),
        ("call", "HandleErase", "GcManager::Evaluate", 1),
        ("jump", "Forward", "Dispatch", 1),  # Its last call.
        ("call", "Reset_Handler", "Forward", 1),
        ("call", "Reset_Handler", "LoadMap", 0),  # Two overlays at one address.
        ("call", "Reset_Handler", "EraseMap", 0),
        ("address", "Reset_Handler", "OnTimer", 1),
        ("table", "g_handlers", "HandleRead", 1),
        ("table", "g_handlers", "HandleErase", 1),
        ("table", "ER_VECTORS", "Reset_Handler", 1),
        ("indirect", "Dispatch", None, 1),
        ("indirect", "Reset_Handler", None, 1),
    }


def test_the_map_says_what_it_does_not_know(db, tmp_path):
    info = codemap.info(Path(db.execute("PRAGMA database_list").fetchone()[2]))
    assert info["functions"] == 11 and info["macros"] > 3
    assert info["missing"] == ["Source lines of 2 functions, because overlays share their addresses"]
    old = codemap.build(FIRMWARE.parent / "fixtures/sample_FCore.axf", tmp_path / "old.db")
    assert "Active macros: the AXF does not list them" in old["missing"]


@pytest.mark.parametrize(
    "code, found",
    [
        ("fff7 feff", ("call", 0x1000, 0x1000)),
        ("fff7 e3bf", ("jump", 0x1000, 0xFCA)),
        ("40f0 0480", ("jump", 0x1000, 0x100C)),
        ("fee7", ("jump", 0x1000, 0x1000)),
        ("04dc", ("jump", 0x1000, 0x100C)),
        ("8847", ("indirect", 0x1000, 0)),
        ("f047", ("indirect", 0x1000, 0)),  # BLX LR calls, BX LR returns.
        ("7047", None),
        ("0149", ("load", 0x1000, 0x1008)),
        ("5ff8 0400", ("load", 0x1000, 0x1000)),
        ("41f2 1110 c0f2 0000", ("address", 0x1004, 0x1111)),
        ("40f2", None),  # Cut off.
    ],
)
def test_instructions(code, found):
    assert list(codemap.decode(bytes.fromhex(code.replace(" ", "")), 0x1000)) == ([found] if found else [])


def test_jumps_between_far_functions_lead_to_the_real_one():
    reader = codemap._Reader.__new__(codemap._Reader)
    real = codemap.Function(1, 1, 0x8000, 0x8010)
    reader.veneers, reader.symbols, reader.at = {0x1000: "_Z3Runv"}, {"_Z3Runv": [real]}, {}
    assert reader._targets(0x1000, 1) == [real]


@pytest.mark.parametrize(
    "symbol, name, base",
    [
        ("_ZN9GcManager7RecoverEi", "GcManager::Recover", "Recover"),
        ("_ZN3FooC1Ev", "Foo::{ctor}", "Foo"),
        ("_ZN3FooD1Ev", "Foo::{dtor}", "~Foo"),
        ("_ZN3Foo3barIiEEvT_", "Foo::bar<int>", "bar"),
        ("$Sub$$Run", "$Sub$$Run", "Run"),
        ("_Znonsense", "_Znonsense", "_Znonsense"),
        ("main", "main", "main"),
    ],
)
def test_names(symbol, name, base):
    assert (codemap.readable(symbol), codemap.base(name)) == (name, base)


# The answers


def test_a_handler_in_a_table_has_a_way_in(c):
    """The reason for all this: the search for names found no caller here, or only the simulator."""
    record(c)
    read = ask(c, "function", "HandleRead")
    assert callers(read) == {("SimulatorOnly", "source only", "not built"), ("Dispatch", "possible", "ran")}
    (table,) = read["referenced_by"]
    assert (table["where"], table["proof"], table["file"], table["line"]) == (
        "table g_handlers",
        "binary",
        "dispatch.cpp",
        22,
    )
    assert (read["state"], read["recordings"][0]["name"], read["built_in"]) == (
        "ran",
        "tc",
        {"F": "own code"},
    )
    assert ask(c, "function", "SimulatorOnly")["built_in"] == {"F": "not built"}
    timer = ask(c, "function", "OnTimer")["referenced_by"]
    assert [(r["where"], r["proof"], r["line"]) for r in timer] == [
        ("Reset_Handler takes its address", "binary", 38)
    ]
    (pointer,) = ask(c, "function", "Dispatch")["calls_through_pointers"]
    assert (pointer["line"], pointer["may_reach"]) == (29, ["HandleErase", "HandleRead"])


def test_callers_say_whether_they_ran(c):
    assert callers(ask(c, "function", "Evaluate")) == {("HandleErase", "binary", "no coverage")}
    record(c)
    assert callers(ask(c, "function", "Evaluate")) == {("HandleErase", "binary", "missed")}
    assert callers(ask(c, "function", "Dispatch")) == {("Forward", "binary", "ran")}
    inlined = ask(c, "function", "RaisePressure")
    assert inlined["built_in"] == {"F": "only inlined"}
    assert {(r["function"], r["how"]) for r in inlined["callers"]} == {
        ("HandleErase", "contains an inlined copy"),
        ("GcManager::Evaluate", "contains an inlined copy"),
    }
    calls = {(r["function"], r["how"]) for r in ask(c, "function", "HandleErase")["calls"]}
    assert calls == {("GcManager::Evaluate", "call"), ("RaisePressure", "inlined here")}


def test_the_source_line_tells_overlays_apart(c):
    for name, line in (("LoadMap", 39), ("EraseMap", 40)):
        found = ask(c, "function", name)["callers"]
        assert [(r["function"], r["line"], r["proof"]) for r in found] == [("Reset_Handler", line, "binary")]


def test_a_symbol_shows_who_changes_it(c):
    record(c)
    found = ask(c, "symbol", "g_pressure")
    assert {r["in"] for r in found["write"]} == {
        "HandleRead",
        "HandleErase",
        "Forgotten",
        "Forward",
        "Reset_Handler",
        "RaisePressure",
        "GcManager::Recover",
    }
    states = {r["in"]: r["state"] for r in found["write"]}
    assert (states["HandleRead"], states["HandleErase"]) == ("ran", "missed")
    macro = ask(c, "symbol", "FREE_LIMIT")
    assert [(m["value"], m["compiled_files"]) for m in macro["active_values"]] == [("(4 + 1)", 2)]
    assert [r["text"] for r in ask(c, "symbol", "FEATURE_GC")["condition"]] == ["#if FEATURE_GC == 0"]
    assert [d["kind"] for d in ask(c, "symbol", "JOB_STOP")["definitions"]] == ["enumerator"]


def test_what_ran_without_a_known_caller_is_a_hole_in_the_map(c):
    found = ask(c, "unexplained")  # Without a recording, every function of the AXF is checked.
    assert (found["recorded"], found["checked"]) == (False, 11)
    assert [r["function"] for r in found["unexplained"]] == ["Forgotten"]
    record(c)
    found = ask(c, "unexplained")
    assert (found["checked"], [r["function"] for r in found["unexplained"]]) == (6, ["Forgotten"])


def test_the_same_name_twice_asks_which_one(c, tmp_path):
    root = tmp_path / "two"
    root.mkdir()
    (root / "a.cpp").write_text("static int Init() { return 1; }\n")
    (root / "b.cpp").write_text("static int Init() { return 2; }\nint x = Init();\n")
    add_project(c, name="two", source_root=root)
    prepared(c)
    found = ask(c, "function", "Init", image="")
    assert [d["file"] for d in found["choose"]] == ["a.cpp", "b.cpp"]
    assert "return 2" in ask(c, "function", "Init", image="", file="b.cpp")["source"]


def test_grep(c):
    found = ask(c, "grep", r"g_job\.\w+ =", path="*.cpp")
    assert [(m["file"], m["line"], m["function"]) for m in found["matches"]] == [
        ("dispatch.cpp", 12, "OnTimer"),
        ("dispatch.cpp", 38, "Reset_Handler"),
        ("gc.cpp", 9, "GcManager::Recover"),
    ]
    assert (found["total"], ask(c, "grep", "G_JOB", path="gc")["total"]) == (3, 0)
    assert ask(c, "grep", "G_JOB", path="gc", ignore_case=True)["total"] == 2


def test_a_slow_expression_is_stopped(tmp_path):
    (tmp_path / "src").mkdir()
    (tmp_path / "src/a.c").write_text("int x = " + "a" * 5000 + ";\n")
    sources.build(tmp_path / "src", tmp_path / "i.db", lambda *_: None)
    with pytest.raises(ValueError, match="too long"):
        sources.grep(tmp_path / "i.db", "(a?){60}a{60}!", seconds=0.2)


def test_long_functions_are_read_as_a_whole(tmp_path):
    (tmp_path / "src").mkdir()
    body = "".join(f"  step({n});\n" for n in range(500))
    (tmp_path / "src/a.c").write_text("void Long() {\n" + body + "  g_flag = 1;\n}\n")
    sources.build(tmp_path / "src", tmp_path / "i.db", lambda *_: None)
    ((use,), more) = sources.uses(tmp_path / "i.db", "g_flag")
    assert (use["line"], use["kind"], use["function"], more) == (502, "write", "Long", False)


def test_an_old_index_is_built_again(c, tmp_path):
    index = next(p for p in (tmp_path / "index").iterdir() if not p.name.startswith("axf-"))
    with sqlite3.connect(index) as old:
        old.execute("PRAGMA user_version=0")
    next((tmp_path / "index").glob("axf-*")).unlink()
    again = client(tmp_path)
    assert prepared(again)["state"] == "ready" and not index.exists()
    assert ask(again, "function", "Evaluate")["callers"]


def test_an_unreadable_map_does_not_block_the_project(tmp_path, monkeypatch):
    monkeypatch.setattr(codemap, "build", lambda *_: 1 / 0)
    c = client(tmp_path)
    add_project(c, source_root=FIRMWARE / "src")
    upload(c, "axf", "FCore.axf", (FIRMWARE / "calls.axf").read_bytes(), image="F")
    assert prepared(c)["state"] == "ready"
    assert "division" in view(c)["maps"]["F"]["problem"]
    assert "not read yet" in ask(c, "function", "Evaluate")["note"]
