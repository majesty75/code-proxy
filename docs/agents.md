# Agents: source retrieval and runtime

What the agents read, how they run, and what could be added. [architecture.md](architecture.md#agents) describes the code, [features/triage.md](features/triage.md) the settings, and [PLAN.md](../PLAN.md) the decisions.

## Principle

**The binary decides what exists, and the source explains why.** Whether a line was built and which overlay holds it come from the AXF and TRACE32. Source tools explain the conditions and callers around a gap. Their answer is never evidence that code was built.

The TRACE32 `ListLine` export already lists every line with code, including inlined code and lines that never ran. So the harness has no DWARF line reader of its own. Its AXF code only reads symbols, statistics and overlay ranges.

Size is not the hard part: H, F and M have about 5,700 functions together. Overlays, inlining, the active configuration and indirect calls are.

## Agents that are not connected

Code does the work of these two agents today. Their skills describe the job for a model, with tools in the style of the triage and summary agents.

| | Coverage agent | Orchestrator agent |
|---|---|---|
| Question | Is there a sign that this recording says something wrong? | Where does the next hour of work help most? |
| Code does today | Verdict from counted errors, `recorder.py` | Fixed order of gaps, `gaps.py`, and the first ones after a run, `analysis.py` |
| A model could add | Notice a test that did nothing, or hits that do not fit the command | Pick gaps with a common cause, give a starting point, propose the next recording |
| Skill | [coverage-agent](../skills/coverage-agent/SKILL.md) | [orchestrator-agent](../skills/orchestrator-agent/SKILL.md) |

To connect one, add an `Agent` with the tools its skill lists and a class that answers them and checks the result, as in `narrator.py`. Most of the data is already there: the result of the run, the recordings, the gaps and the tester log. These rules belong in that code, not only in the skill:

- **Coverage agent:** refuse a more lenient verdict. Keep the verdict of the harness when there is no answer. Ask before the merge, or be able to lower a recording afterwards.
- **Orchestrator agent:** only accept gaps that are open, at most as many as the project allows. Use the fixed order when there is no answer. Pass the hint on to the triage agent as a hint.

Connect them after the triage check, so that their effect on the labels can be measured.

## Source retrieval

**Built:** every C, C++ and assembly file is split into functions with tree-sitter. A ranked word search in SQLite finds names and their parts. `search_source` and `search_tests` use it, and `get_source_span` reads the lines.

**Candidates**, if the triage check shows a need:

| Need | Candidate | Note |
|---|---|---|
| Definitions, references, direct callers | clangd through an MCP wrapper, read only | Needs the build flags, see below |
| Entries of dispatch tables | clangd references, or `func\|1` words in the read-only data of the AXF | `&Handler` in a table counts as a reference |
| Direct calls in the binary | Thumb-2 disassembly with `capstone` | `BLX reg` only marks an indirect call |
| Who writes a flag or a function pointer | CodeQL | Needs a paid licence for this source. Support for ARM Compiler 5 is not confirmed |
| Search by meaning | bge-m3, which is available in house | Only next to the word search |
| Editing tests, phase 2 | Serena on the tester project | Set `SERENA_USAGE_REPORTING=false` |

Limits of clangd on this firmware:

- **One configuration per file.** Shared sources are compiled into H, F and M with different defines, so each image needs its own instance.
- **Inactive `#if` blocks are invisible.** With wrong defines the answers are wrong without a warning. The word search covers all code.
- **No download on a closed network.** Install clangd by hand and point the tools at it.

### Build flags for clangd

One `compile_commands.json` per image: H, F and M. Ways to get the real commands, the most reliable first:

1. A script in place of the compiler during a normal build, which logs its arguments and then calls `armcc`. Keep only the last feedback pass.
2. `make -n -B` in the environment that `Fcore_Build.bat` sets up. It can miss recursive makes and generated headers.
3. An existing verbose build log.

The flags are in `UHP.mk` (around lines 140–203) for H, and in `Fcore.mk` (around lines 157–222) for F and M.

| armcc | clang |
|---|---|
| `-I`, `-D`, `-U` | The same. `-J` becomes `-isystem` |
| `--cpp`, or a `.c` file compiled as C++ | `-x c++ -std=c++03` |
| `--c90`, `--c99` | `-std=c89`, `-std=c99` |
| `--cpu=Cortex-M7`, `--fpu=…` | `--target=thumbv7em-none-eabi -mcpu=cortex-m7`, and a matching `-mfpu` |
| `-O2 -Otime`, `--feedback`, `--split_sections`, `--diag_*`, `--md`, `-o` | Leave out |
| Built-in macros | Define `__CC_ARM`, `__ARMCC_VERSION`, `__TARGET_CPU_*` and `__TARGET_ARCH_*` |
| Keywords such as `__packed`, `__align(n)`, `__irq`, `__svc` | A header with replacements, through `-include` |

Check each database before trusting it: every compile unit of the AXF has an entry, `armcc -E` and `clang -E` keep the same source lines for a few files, and `clangd --check=<file>` reports few errors.

## Runtime

The in-house model has a context of 262k tokens and is reached through OpenCode, which holds the SSO login. The harness starts one OpenCode session per gap or run. The tools, checks and limits are in the harness, so OpenCode can be replaced. [The agent layer](architecture.md#the-agent-layer) says how.

**Confirmed on the lab PC with OpenCode 2.3.2:**

| Flag | Use |
|---|---|
| `opencode run` | Runs without a window and uses the login |
| `--standalone` | A server of its own, apart from interactive work |
| `--agent`, `--model provider/model#variant` | The agent definition and the model |
| `--format json` | One JSON event per line, with the tokens of every step |
| `--session <id>` | Continues a session. An ID has to start with `ses_`, so the harness lets OpenCode make its own |
| `--auto` | Approves everything that is not denied. **The harness never passes it** |

It accepts the config of the harness, and the model called our tools and handed in a valid answer at the first try.

**Permissions** are an ordered list of rules, and the last match wins. An action without a rule asks a person, which nobody can answer here. So each agent starts with a rule that denies everything, and then allows only its own tools. This is not a lock of the operating system. Use a Windows account without write access to the source, or a read-only copy.

**Never reuse the login token that OpenCode stores.** It expires, and the audit trail would show a person calling the model. A direct connection needs an approved credential, such as a service account or an API key.

## Open

| Where | Check |
|---|---|
| Lab PC | One real gap and one real summary through the harness |
| Lab PC | A denied action is refused without waiting for a person. Stop ends OpenCode and everything it started. What OpenCode prints without a login |
| Lab PC | How long the login lasts, which matters for a night of triage |
| Platform team | An approved credential for automation, and whether the model has an OpenAI-compatible address |
| Build tree | One full `armcc` command line from a real build |
