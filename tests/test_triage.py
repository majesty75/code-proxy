import pytest
from test_app import add_project, client, prepared, save_settings
from test_coverage import add, export, get, summary, with_states

from harness.agents import Toolbox
from harness.triage import TRIAGE, Triage

CODE = """\
int seen;
int cold(int x) {
  return x * 2;
}
int hot(int x) {
  if (x > 3) {
    x = cold(x);
    x++;
  }
  x--;
  if (x == 7) {
    x = 0;
  }
  return x;
}
"""
NONE, ONE_WAY = (0, 0, 0, 0), (0, 0, 1, 0)
STATES = {5: "ok", 6: "ok", 7: "never", 8: "never", 10: "ok", 11: "ok", 12: "never", 14: "ok"}


def rows(states=STATES, cold="never"):
    """Both functions start at 0x1000, because the AXF has to know every start."""
    hot = [
        (
            "hot(int)",
            0x1000 + 4 * n,
            0x1003 + 4 * n,
            rf"\{line}",
            state,
            4 * (state == "ok"),
            ONE_WAY if line in (6, 11) else NONE,
        )
        for n, (line, state) in enumerate(states.items())
    ]
    return hot + [
        ("cold(int)", 0x1000 + 4 * n, 0x1003 + 4 * n, rf"\{line}", cold, 4 * (cold == "ok"), NONE)
        for n, line in enumerate((2, 3))
    ]


@pytest.fixture
def c(tmp_path):
    source, tester = tmp_path / "fw/src", tmp_path / "tester"
    source.mkdir(parents=True)
    tester.mkdir()
    (source / "main.cpp").write_text(CODE)
    (tmp_path / "fw/secret.txt").write_text("in the folder")
    (tmp_path / "outside.cpp").write_text("int outside;\n")
    (tester / "tc.cpp").write_text("int tc_hot() {\n  return send(7);\n}\n")
    c = client(tmp_path / "data")
    add_project(c, ["F"], source_root=tmp_path / "fw")
    prepared(c)
    c.first = add(c, export(rows()), complete=True, name="tc_one").json()["coverage"]
    c.with_tester = lambda: (
        c.put(
            f"/api/projects/{c.project}",
            json={"name": "a", "source_root": str(tmp_path / "fw"), "tester_root": str(tester)},
        ),
        prepared(c),
    )
    return c


def gaps(c, **params):
    return get(c, "F/gaps", **params)["gaps"]


def choose(c, gap, category, note=""):
    """An answer of the agent that a person accepted."""
    store = c.app.state.services.store
    axf = store.file(store.project(c.project)["axfs"]["F"])["sha256"]
    finding = store.add_finding(c.project, axf, gap, category, note, "agent", "high")
    store.review_finding(finding, "accepted")
    return finding


def session(c, agent=TRIAGE, line=7):
    """Calls a tool the way the agent does."""
    services = c.app.state.services
    store, agents = services.store, services.agents
    triage = Triage(store, services.coverage, services.projects.code)
    project = store.project(c.project)
    gap = next(g["id"] for g in gaps(c) if line in g["lines"])
    axf = store.file(project["axfs"]["F"])["sha256"]
    target = triage.gap(project, "F", axf, gap, {"model": "test"})
    token = agents.publish(Toolbox(agent, target))

    def call(tool, **arguments):
        return c.post(f"/api/agents/{token}/{tool}", json=arguments)

    call.target, call.end = target, lambda: agents.withdraw(token)
    return call


FINDING = {
    "category": "GENUINE_TEST_GAP",
    "confidence": "high",
    "summary": "No test sends more than 3.",
    "controlling_condition": {"file": "src/main.cpp", "line": 6, "text": "if (x > 3)"},
    "evidence": [{"claim": "The call is behind the check", "type": "source", "ref": "src/main.cpp:7"}],
}


def test_missed_lines_become_ranked_gaps(c):
    found = gaps(c)
    assert [(g["function"], g["lines"], g["whole"]) for g in found] == [
        ("hot(int)", [7, 8], False),
        ("hot(int)", [12], False),
        ("cold(int)", [2, 3], True),
    ]
    assert sum(len(g["lines"]) for g in found) == summary(c)["missed"] == 5
    assert (summary(c)["gaps"], summary(c)["causes"]) == (3, {"OPEN": 5})
    assert get(c, "F/gaps", limit=1)["total"] == 3 and len(gaps(c, limit=1)) == 1


def test_gaps_are_found_by_file_and_function(c):
    places = get(c, "F/gaps/places")
    assert [(f["function"], f["gaps"]) for f in places["functions"]] == [("cold(int)", 1), ("hot(int)", 2)]
    (file,) = places["files"]
    assert file["gaps"] == 3 == len(gaps(c, file=file["file"]))
    hot = {k: v for k, v in places["functions"][1].items() if k != "gaps"}
    assert [g["lines"] for g in gaps(c, **hot)] == [[7, 8], [12]]
    assert gaps(c, **hot | {"entry": 1}) == [] == gaps(c, file="main")


def test_lines_have_the_category_of_their_gap(c):
    first, second, third = (g["id"] for g in gaps(c))
    choose(c, first, "GENUINE_TEST_GAP", "Needs a big x")
    assert summary(c)["causes"] == {"GENUINE_TEST_GAP": 2, "OPEN": 3}
    assert [g["id"] for g in gaps(c, unexplained=True)] == [second, third]
    (part,) = get(c, "F/lines", module="main", function="hot(int)", entry=0x1000)
    assert [(g["lines"], g["finding"] and g["finding"]["summary"]) for g in part["gaps"]] == [
        ([7, 8], "Needs a big x"),
        ([12], None),
    ]
    assert {line["line"]: line["cause"] for line in part["lines"] if line.get("cause")} == {
        7: "GENUINE_TEST_GAP",
        8: "GENUINE_TEST_GAP",
        12: "OPEN",
    }
    assert [f["name"] for f in get(c, "F/functions", module="main", cause="GENUINE_TEST_GAP")] == ["hot(int)"]
    assert (len(get(c, "F", cause="OPEN")), get(c, "F", cause="BACKGROUND_IDLE")) == (1, [])

    # Another recording reaches line 8. What is left of the gap is not explained, and comes back when that is removed.
    more = add(c, export(rows(STATES | {8: "ok"}))).json()["coverage"]
    assert summary(c)["causes"] == {"OPEN": 4}
    c.delete(f"/api/coverage/{more}")
    assert summary(c)["causes"] == {"GENUINE_TEST_GAP": 2, "OPEN": 3}


def test_a_person_overrules_the_agent(c):
    first = gaps(c)[0]["id"]
    decide = lambda gap, category: c.post(  # noqa: E731
        f"/api/projects/{c.project}/coverage/F/gaps/{gap}",
        json={"category": category, "note": " Only a dump "},
    )
    choose(c, first, "GENUINE_TEST_GAP")
    policy = c.get("/api/projects").json()[0]["settings"]["triage"]
    save_settings(c, triage=policy | {"allowed": ["GENUINE_TEST_GAP"]})  # This only limits the agent.
    mine = decide(first, "DEBUG").json()["id"]
    choose(c, first, "DEAD_CODE")  # A later answer of the agent changes nothing.
    found = gaps(c)[0]["finding"]
    assert (found["author"], found["category"], found["summary"]) == ("person", "DEBUG", "Only a dump")
    assert summary(c)["causes"] == {"DEBUG": 2, "OPEN": 3} and not found["to_review"]

    review = lambda accept: c.post(f"/api/findings/{mine}/review", json={"accept": accept}).status_code  # noqa: E731
    assert review(True) == 422 and review(False) == 200
    assert summary(c)["causes"] == {"DEAD_CODE": 2, "OPEN": 3}  # Without it, the agent counts again.
    for category in ("OPEN", "NOT_MEASURED", "UNKNOWN"):
        assert decide(first, category).status_code == 422
    assert decide("0" * 16, "DEBUG").status_code == 404


def test_unknown_lines_get_no_category(c):
    c.delete(f"/api/coverage/{c.first}")
    overlay = add(c, export(with_states("ok", "ok", "ok", "ok", "never", "never")), complete=True).json()[
        "id"
    ]
    assert summary(c)["causes"] == {"NOT_MEASURED": 2}
    c.delete(f"/api/coverage/{overlay}")
    add(c, export(rows()))
    assert (summary(c)["causes"], gaps(c)) == ({"NOT_MEASURED": 5}, [])
    add_project(c, ["H", "F"], name="b")
    prepared(c)
    add(c, export(rows()), core="H0", complete=True)
    assert summary(c, "H")["causes"] == {"NOT_MEASURED": 5}


def test_the_tools_answer_for_their_gap(c):
    call = session(c)
    gap = call("get_gap").json()
    assert (
        gap["file"],
        gap["first"],
        gap["last"],
        gap["tester_source"],
        [r["name"] for r in gap["recordings"]],
    ) == ("src/main.cpp", 7, 8, False, ["tc_one"])
    assert gap["source"].split("\n")[0].split() == ["7", "missed", "x", "=", "cold(x);"]
    source = call("read", file="src/main.cpp", first=6, last=9).json()["source"].split("\n")
    assert [line.split()[:2] for line in source] == [
        ["6", "ran"],
        ["7", "missed"],
        ["8", "missed"],
        ["9", "}"],
    ]
    near = call("get_nearest_hit").json()
    assert (near["before"]["line"], near["after"]["line"], near["before"]["recordings"][0]["id"]) == (
        6,
        10,
        c.first,
    )
    assert call("search", text="cold").json()["results"][0]["name"] == "cold"
    hot, cold = (call("function", name=name).json() for name in ("hot", "cold(int)"))
    assert (hot["state"], hot["recordings"][0]["name"]) == ("ran", "tc_one")
    assert (cold["state"], cold["recordings"]) == ("missed", [])
    assert call("grep", pattern=r"x\s*>").json()["matches"][0]["line"] == 6
    assert call("symbol", name="seen").json()["definitions"][0]["kind"] == "variable"

    caller = session(c, line=3)("get_nearest_hit").json()["callers"]
    assert [(u["function"], u["line"], u["state"], u["line_state"]) for u in caller] == [
        ("hot", 7, "ran", "missed")
    ]


@pytest.mark.parametrize(
    "tool, arguments, says",
    [
        ("read", {"file": "../outside.cpp", "first": 1, "last": 1}, "not a file"),
        ("read", {"file": "/etc/hosts", "first": 1, "last": 1}, "not a file"),
        ("read", {"file": "src/main.cpp", "first": 900, "last": 901}, "only 15 lines"),
        ("read", {"file": "src/main.cpp", "first": 9, "last": 1}, "first must"),
        (
            "read",
            {"file": "tc.cpp", "first": 1, "last": 1, "code": "tester"},
            "no UfsTester source",
        ),
        ("read", {"file": "src/main.cpp"}, "Wrong arguments"),
        ("search", {"text": "hot", "code": "tester"}, "no UfsTester source"),
        ("function", {"name": "nothing"}, "no function nothing"),
        ("symbol", {"name": "nothing"}, "nothing called nothing"),
        ("grep", {"pattern": "("}, "Not a regular expression"),
        ("read", {"file": "x", "first": 1, "last": 1, "code": "secret"}, "Wrong arguments"),
        ("record_finding", {"finding": {"category": "UNKNOWN"}}, "finding.summary: Field required"),
        ("_file", {"file": "x", "code": "firmware"}, "Unknown"),
    ],
)
def test_the_tools_refuse_what_they_cannot_answer(c, tool, arguments, says):
    answer = session(c)(tool, **arguments)
    assert answer.status_code == 422 and says in answer.json()["detail"]


@pytest.mark.parametrize(
    "change, says",
    [
        ({"category": "PRODUCT_EXCLUDED"}, "category must be"),
        ({"confidence": "sure"}, "confidence must be"),
        ({"summary": " "}, "summary is empty"),
        ({"controlling_condition": None}, "controlling_condition is missing"),
        ({"category": "UNKNOWN"}, "category must be"),
        ({"confidence": "low"}, "missing_evidence is empty"),
        (
            {"controlling_condition": {"file": "src/main.cpp", "line": 6, "text": "if (x > 4)"}},
            "text is not at line 6",
        ),
        ({"controlling_condition": {"file": "src/other.cpp", "line": 6, "text": "if"}}, "not a file"),
        ({"evidence": []}, "at least one entry of type source"),
        ({"evidence": [{"claim": "a", "type": "source", "ref": "src/main.cpp:99"}]}, "no code at line 99"),
        (
            {
                "evidence": [
                    {"claim": "a", "type": "source", "ref": "src/main.cpp:6"},
                    {"claim": "b", "type": "run", "ref": "77"},
                ]
            },
            "no recording 77",
        ),
        (
            {
                "evidence": [
                    {"claim": "a", "type": "source", "ref": "src/main.cpp:6"},
                    {"claim": "b", "type": "symbol", "ref": "Ghost"},
                ]
            },
            "no function Ghost",
        ),
        ({"alternatives": [{"category": "GUESS"}]}, "alternatives"),
    ],
)
def test_an_invented_finding_is_refused(c, change, says):
    call = session(c)
    answer = call("record_finding", finding=FINDING | change).json()
    assert not answer["saved"] and says in " ".join(answer["errors"])
    assert summary(c)["causes"] == {"OPEN": 5}
    assert call("record_finding", finding=FINDING).json()["saved"]  # The agent may correct itself.


def test_a_finding_is_saved_once_and_reviewed(c):
    call = session(c)
    evidence = FINDING["evidence"] + [
        {"claim": "It ran", "type": "run", "ref": str(c.first)},
        {"claim": "Called", "type": "symbol", "ref": "cold"},
    ]
    # Without the tester source nobody knows which tests exist, so even high confidence is reviewed.
    assert call("record_finding", finding=FINDING | {"evidence": evidence}).json() == {
        "saved": True,
        "needs_review": True,
    }
    assert call("record_finding", finding=FINDING).status_code == 422
    saved = gaps(c)[0]["finding"]
    assert (saved["author"], saved["to_review"], saved["detail"]["model"], saved["detail"]["recordings"]) == (
        "agent",
        True,
        "test",
        [c.first],
    )
    assert (summary(c)["to_review"], len(get(c, "F", cause="REVIEW"))) == (1, 1)
    assert call.target.saved == saved["id"]
    call.end()
    assert call("get_gap").status_code == 422

    def review(finding, accept):
        return c.post(f"/api/findings/{finding}/review", json={"accept": accept}).status_code

    assert review(saved["id"], True) == 200
    assert (summary(c)["to_review"], summary(c)["causes"]["GENUINE_TEST_GAP"]) == (0, 2)
    review(saved["id"], False)
    assert summary(c)["causes"] == {"OPEN": 5} and review(999, True) == 404


def test_with_the_tester_source_a_sure_finding_needs_no_review(c):
    c.with_tester()
    call = session(c)
    assert call("search", text="hot", code="tester").json()["results"][0]["name"] == "tc_hot"
    assert "send(7)" in call("read", file="tc.cpp", first=1, last=3, code="tester").json()["source"]
    evidence = FINDING["evidence"] + [{"claim": "It sends 7", "type": "test", "ref": "tc.cpp:2"}]
    assert call("record_finding", finding=FINDING | {"evidence": evidence}).json() == {
        "saved": True,
        "needs_review": False,
    }
    c.delete(f"/api/projects/{c.project}")
    assert c.app.state.services.store._all("SELECT * FROM findings") == []


@pytest.mark.parametrize("change", [{"category": "DEAD_CODE"}, {"confidence": "low"}])
def test_an_answer_without_a_condition_goes_to_a_person(c, change):
    c.with_tester()
    unsure = FINDING | {"controlling_condition": None, "missing_evidence": ["Who calls it"]} | change
    assert session(c)("record_finding", finding=unsure).json() == {"saved": True, "needs_review": True}
