"""A stand-in for OpenCode. It reads opencode.json like the real one, starts our MCP server and calls its tools.

There is no model behind it. --model says what it does.
"""

import asyncio
import json
import sys
import time
from pathlib import Path

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

FINDING = {
    "category": "GENUINE_TEST_GAP",
    "confidence": "high",
    "summary": "No test gets here.",
    "evidence": [{"claim": "The gap", "type": "source", "ref": ""}],
}


REASONING = {"type": "reasoning", "part": {"id": "part-1", "type": "reasoning", "text": "\nWho calls it?"}}


async def main(does: str) -> None:
    config = json.loads(Path("opencode.json").read_text())
    agent = config["agents"][sys.argv[sys.argv.index("--agent") + 1]]
    assert agent["permissions"][0]["effect"] == config["permissions"][0]["effect"] == "deny"
    command, *args = config["mcp"]["servers"]["harness"]["command"]
    async with (
        stdio_client(StdioServerParameters(command=command, args=args)) as pipes,
        ClientSession(*pipes) as session,
    ):
        await session.initialize()
        names = sorted(t.name for t in (await session.list_tools()).tools)

        async def call(tool: str, **arguments):
            answer = await session.call_tool(tool, arguments)
            print(json.dumps({"tool": tool, "error": answer.isError}), flush=True)
            return answer.content[0].text if answer.isError else json.loads(answer.content[0].text)

        print(json.dumps(REASONING | {"timestamp": int(time.time() * 1000)}), flush=True)
        print(
            json.dumps(
                {
                    "type": "step_finish",
                    "part": {
                        "id": "step-1",
                        "tokens": {
                            "input": 15,
                            "output": 4,
                            "cache": {"read": 5, "write": 0},
                            "reasoning": 0,
                        },
                    },
                }
            ),
            flush=True,
        )
        await WORK[sys.argv[sys.argv.index("--agent") + 1]](does, agent, names, call)


async def triage(does: str, agent: dict, names: list[str], call) -> None:
    assert "record_finding" in agent["system"]
    assert names == [
        "function",
        "get_gap",
        "get_nearest_hit",
        "grep",
        "read",
        "record_finding",
        "search",
        "symbol",
    ]
    gap = await call("get_gap")
    if does == "slow":
        time.sleep(60)
    near = await call("get_nearest_hit")
    refused = await call("read", file="../outside.cpp", first=1, last=2)
    assert "not a file" in refused
    line = near["before"]["line"] if near["inside_function"] else gap["first"]
    text = (await call("read", file=gap["file"], first=line, last=line))["source"].split(None, 2)[2]
    finding = FINDING | {
        "controlling_condition": {"file": gap["file"], "line": line, "text": "invented"},
        "evidence": [FINDING["evidence"][0] | {"ref": f"{gap['file']}:{gap['first']}"}],
    }
    answer = await call("record_finding", finding=finding)
    assert not answer["saved"] and "text is not at line" in answer["errors"][0]
    finding["controlling_condition"]["text"] = text
    assert (await call("record_finding", finding=finding))["saved"]


async def summarize(does: str, agent: dict, names: list[str], call) -> None:
    assert "record_summary" in agent["system"] and names == ["get_run", "record_summary"]
    facts = await call("get_run")
    if does == "slow":
        time.sleep(60)
    summary = {
        "headline": f"{facts['coverage']['new']} lines ran for the first time.",
        "findings": [{"evidence": facts["evidence"][0]["id"], "text": "This path is still untested."}],
        "risk": "The open path may misbehave.",
        "next": "Repeat the test.",
    }
    answer = await call("record_summary", summary=summary | {"risk": "This prevented 98765 failures."})
    assert not answer["saved"] and len(answer["errors"]) == 2
    if does != "wordless":
        assert (await call("record_summary", summary=summary))["saved"]


async def link(does: str, agent: dict, names: list[str], call) -> None:
    assert "record_rules" in agent["system"] and {"get_work", "try_rule", "function", "grep"} < set(names)
    work = await call("get_work")
    if does == "slow":
        time.sleep(60)
    rule = {"kind": "wrapper", "title": "Task start", "function": "START_TASK", "argument": 0}
    assert "No link" in await call("try_rule", rule=rule)
    rule["argument"] = 1
    assert (await call("try_rule", rule=rule))["explains"] == ["Forgotten"]
    proposal = {"rule": rule, "reason": "The macro starts the function.", "evidence": "boot.cpp:900"}
    answer = await call("record_rules", rules=[proposal])
    assert (
        not answer["saved"]
        and ("no code at", "exists already")[bool(work["known_rules"])] in answer["errors"][0]
    )
    rules = [] if work["known_rules"] else [proposal | {"evidence": "boot.cpp:3"}]
    assert (await call("record_rules", rules=rules))["saved"]


async def write_test(does: str, agent: dict, names: list[str], call) -> None:
    assert "record_test" in agent["system"] and {"get_target", "list_tests", "read", "grep"} < set(names)
    target = await call("get_target")
    if does == "slow":
        time.sleep(60)
    await call("closest_tests")
    test = (await call("list_tests", text="write"))["tests"][0]
    proposal = {
        "kind": "command",
        "test": test["name"],
        "parameters": [{"name": "Ghost", "value": "4"}],
        "why": "It sends more than 3.",
        "evidence": [
            {"claim": "The gap", "type": "source", "ref": f"{target['file']}:{target['first']}"},
            {"claim": "The test", "type": "test", "ref": f"{test['file']}:{test['line']}"},
        ],
    }
    assert "does not seem to read Ghost" in (await call("record_test", proposal=proposal))["errors"][0]
    proposal["parameters"][0]["name"] = test["parameters"][0]
    assert (await call("record_test", proposal=proposal))["saved"]


WORK = {"triage": triage, "summary": summarize, "links": link, "tests": write_test}
does = sys.argv[sys.argv.index("--model") + 1]
if does == "login":
    sys.exit("Error: 401 Unauthorized")
if does == "broken":
    sys.exit("Error: unknown option")
asyncio.run(main(does))
