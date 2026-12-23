"""Links that no direct call shows: what the code finds alone, and what follows from a rule."""

import pytest

from harness import sources
from harness.relations import Relations, Rule, RuleError

CODE = """
enum Opcode { OP_READ, OP_ERASE = 4, OP_FLUSH };
enum Ipc { IPC_GC, IPC_MAP };
typedef void (*Fn)(int);
typedef struct { int id; Fn pfStart; Fn pfDone; } Job;
struct Msg { int opcode; };

void Read(int x) {} void Erase(int x) {} void Flush(int x) {} void Done(int x) {}
void OnGc(int x) {} void OnMap(int x) {} void OnTimer(int x) {} void InOverlay(int x) {} void Named(int x) {}
void Default(int x) {}

static const Job g_jobs[] = {
  { OP_READ, Read, Done },  // Read
  { OP_ERASE, &Erase },
};
static const Job g_one = { .id = 3, .pfDone = Named };
const Fn g_ipc[] = { OnGc, OnMap };
const Fn g_keyed[] = { [IPC_MAP] = OnMap };

void Schedule(int i) {
  const Job* job = &g_jobs[i];
  job->pfStart(1);
  Fn done = g_jobs[i].pfDone;
  if (done) (*done)(2);
}

Fn s_timer;
void SetTimer(int ms, Fn callback) { s_timer = callback; }
void Init() { SetTimer(5, OnTimer); }
void Tick() { s_timer(0); }

void RunIn(int overlay, Fn f, int x) { Load(overlay); f(x); }
void Gc() { RunIn(2, InOverlay, 7); OVL_CALL(3, Flush, 1); }

void Send(int op, int x) { Push(op, x); }
void Host() { Send(IPC_GC, 1); }
void Other(Msg* m) { m->opcode = OP_ERASE; }
void Receive(int op) { g_ipc[op](0); }
void Command(int op) {
  switch (op) {
    case OP_READ:
    case OP_ERASE: { Erase(1); break; }
    case OP_FLUSH: Flush(1); break;
    default: Default(1);
  }
}
void Lost(Msg* m) { m->pfNever(1); printf("x"); }
"""


@pytest.fixture
def links(tmp_path):
    (tmp_path / "src").mkdir()
    (tmp_path / "src/a.cpp").write_text(CODE)
    sources.build(tmp_path / "src", tmp_path / "i.db", lambda *_: None)
    return lambda *rules: Relations(tmp_path / "i.db", rules)


def ways(relations, target):
    return {(w["function"], w["via"]) for w in relations.by_target[target]}


def test_what_a_pointer_can_hold(links):
    found = links()
    assert ways(found, "Read") == ways(found, "Erase") == {("Schedule", "pointer pfStart")}
    assert ways(found, "Done") == ways(found, "Named") == {("Schedule", "pointer pfDone")}
    assert ways(found, "OnGc") == {("Receive", "pointer g_ipc")}
    assert ways(found, "OnTimer") == {("Tick", "pointer s_timer")}  # Stored by SetTimer.
    assert ways(found, "InOverlay") == {("Gc", "parameter of RunIn")}
    assert ways(found, "Flush") == set()  # OVL_CALL is not in the source.
    (timer,) = found.by_target["OnTimer"]
    assert CODE.split("\n")[timer["line"] - 1].startswith("void Tick")
    assert found.figures() == {"pointer_calls": 6, "with_target": 5}


def test_the_agent_gets_what_is_open(links):
    ends = links().open_ends()
    assert [(e["pointer"], e["count"]) for e in ends["calls_without_target"]] == [("pfNever", 1)]
    assert {t["table"] for t in ends["tables_of_functions"]} == {"g_jobs", "g_one", "g_ipc", "g_keyed"}
    assert [(s["function"], s["cases"]) for s in ends["switches_that_call"]] == [("Command", 3)]


@pytest.mark.parametrize(
    "rule, found",
    [
        ({"kind": "wrapper", "function": "OVL_CALL", "argument": 1}, {("Gc", "Flush", "t")}),
        (
            {"kind": "register", "function": "SetTimer", "argument": 1, "pointer": "s_timer"},
            {("Tick", "OnTimer", "t")},
        ),
        (
            {"kind": "dispatch", "sender": "Send", "table": "g_ipc", "enum": "Ipc"},
            {("Host", "OnGc", "t IPC_GC")},
        ),
        ({"kind": "dispatch", "table": "g_keyed"}, {("", "OnMap", "t IPC_MAP")}),
        ({"kind": "dispatch", "field": "opcode", "receiver": "Command"}, {("Other", "Erase", "t OP_ERASE")}),
        (
            {"kind": "dispatch", "receiver": "Command"},
            {("", "Erase", "t OP_READ"), ("", "Erase", "t OP_ERASE"), ("", "Flush", "t OP_FLUSH")},
        ),
        (
            {"kind": "dispatch", "table": "g_jobs"},
            {("", "Read", "t OP_READ"), ("", "Done", "t OP_READ"), ("", "Erase", "t OP_ERASE")},
        ),
    ],
)
def test_a_rule_gives_links(links, rule, found):
    rule |= {"title": "t"}
    assert {(w["function"], w["target"], w["via"]) for w in links().apply(Rule(**rule))} == found
    (target, *_) = {t for _, t, _ in found}
    assert 7 in {w["rule"] for w in links({"id": 7, "rule": rule}).by_target[target]}


@pytest.mark.parametrize(
    "rule, says",
    [
        ({"kind": "wrapper", "function": "Ghost"}, "nothing calls Ghost"),
        ({"kind": "register", "function": "SetTimer", "pointer": "pfGhost"}, "called through pfGhost"),
        ({"kind": "dispatch", "table": "g_ghost"}, "no initial value"),
        ({"kind": "dispatch", "table": "g_ipc"}, "name their type in enum"),
        ({"kind": "dispatch", "table": "g_ipc", "enum": "Ghost"}, "no known values"),
        ({"kind": "dispatch", "receiver": "Tick"}, "has no switch"),
        ({"kind": "dispatch", "field": "ghost", "receiver": "Command"}, "nothing is written"),
        ({"kind": "dispatch"}, "an empty name has no switch"),
    ],
)
def test_a_rule_that_cannot_be_right_is_refused(links, rule, says):
    with pytest.raises(RuleError, match=says):
        links().apply(Rule(title="t", **rule))


def test_a_value_says_what_it_selects_and_who_sends_it(links):
    ipc = {"kind": "dispatch", "title": "IPC", "sender": "Send", "table": "g_ipc", "enum": "Ipc"}
    host = {"kind": "dispatch", "title": "Host", "receiver": "Command"}
    found = links({"id": 1, "rule": ipc}, {"id": 2, "rule": host}).selections
    sent = {(s["value"], s["target"]): s["sent_at"] for s in found}
    assert len(sent["IPC_GC", "OnGc"]) == 1 and sent["IPC_MAP", "OnMap"] == []  # Nobody sends the second.
    assert sent["OP_FLUSH", "Flush"] is None


def test_a_rule_that_no_longer_fits_the_source_is_left_out(links):
    gone = {"kind": "dispatch", "title": "t", "sender": "Gone", "table": "g_gone"}
    found = links({"id": 1, "rule": gone})
    assert found.selections == [] and not any(link["rule"] for link in found.links)
