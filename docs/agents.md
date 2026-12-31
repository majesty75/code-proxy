# Agents: source retrieval and runtime

What the agents read, how they run, and what could be added. [architecture.md](architecture.md#agents) describes the code, [features/triage.md](features/triage.md) the settings, and [PLAN.md](../PLAN.md) the decisions.

## Principle

**The binary decides what exists, and the source explains why.** Whether a line was built and which overlay holds it come from the AXF and TRACE32. Source tools explain the conditions and callers around a gap. Their answer is never evidence that code was built.

Which lines a recording covers comes from the TRACE32 `ListLine` export alone. The harness also reads the AXF itself, but only for the statistics and the code map below.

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

Three sources are joined in `codebase.py`, and each answer says which one it comes from:

| Source | Read by | Says |
|---|---|---|
| Source folder | `sources.py`: tree-sitter splits every file into functions and definitions, SQLite holds the text and a ranked word index | What is written, also in code that was not built |
| AXF | `codemap.py`: one map per AXF | What was built, and which functions refer to each other |
| Recordings | `coverage/` | What ran |

**The code map** holds:

- **Direct calls and jumps,** from the Thumb-2 instructions. Jumps that armlink puts between distant functions are followed to the real target.
- **Function addresses** in constants, tables and code. This finds handlers in dispatch tables and registered callbacks. A table entry counts as proven when the source lists the function in the same table. Otherwise it is only possible, because a number can look like an address.
- **Lines per function,** from the debug information. They show inlined copies.
- **Active macros** with their values, from `.debug_macinfo`.
- **Calls through pointers,** only marked. The target is not in the instruction. [Indirect calls](#indirect-calls) says how it is found.

Two overlays can hold a function at the same address. The source line of the call decides which one is meant, if it names one. Lines of functions in shared addresses are not read, because the line table does not name the overlay.

**The check.** Every function that ran must have been started by something. **Project setup → AXF files → Code map → Find functions without a caller** lists those for which the map knows no way in. Each one is a hole in the map. Before the first recording it lists all such functions of the AXF, and some of those are entry points or unused code. So look at it before trusting an agent that says "nothing calls this". Possible reasons are a convention without a rule, pointers that are filled at run time, or tables in compressed RW data.

The map is built once per AXF. If it cannot be built, the project still works, and the tools answer from the source alone.

**Tools of the triage agent:** `function` and `symbol` answer whole questions, `search`, `grep` and `read` are the fallback. **Source search** in the project setup asks the same questions without a model.

### Indirect calls

Names, tables, enums, switches and stored functions are read into the source index during preparation. Confirmed rules are in the database. The two are joined when an agent asks, so a new decision counts at once and nothing has to be indexed again.

`relations.py` finds them in three steps, and each keeps its own proof:

| Step | Finds | Proof |
|---|---|---|
| Code follows the source | Every function that is stored in the pointer, field, table or parameter that is called | `possible`, because two structures can have a field of the same name |
| The link agent proposes a rule | How this firmware passes control: a command table, IPC messages, timers, an overlay loader | None. A proposed rule is not used |
| A person confirms the rule | Every link that follows from it, in the whole source | `rule` |

The agent describes conventions, not single links. So a person reads a few rules instead of thousands of links, and one rule covers code that the agent never opened. The code applies each rule before it is saved, and refuses it when no link follows, when a name does not exist, or when no AXF contains the functions it leads to.

The triage agent sees a confirmed rule from every side: the handler names its message and who sends it, the sender names the handler, and the message ID names both. It is also told when no sender is found, which is often the reason for a gap.

Start it under **Project setup → Agents → Indirect calls**. It is not a part of a run, so the run page does not show it. Once per firmware is enough, and again when **Find functions without a caller** lists functions without a known way in. Its instructions are in [link-agent](../skills/link-agent/SKILL.md).

It cannot find what the source does not say: tables that are only filled in RAM, calculated pointers, and names that a macro puts together. Reading such tables with TRACE32 after a test could help. That needs a trial on the board first.

**Not built.** Add only what the triage check shows to be missing:

| Need | Candidate | Note |
|---|---|---|
| Tables that are filled at run time | Save them from RAM with TRACE32 after a test | Needs a trial on the board |
| Exact types, virtual methods | clangd through an MCP wrapper, read only | Needs the build flags, see below |
| Who writes through a pointer | CodeQL | Needs a paid licence for this source. Support for ARM Compiler 5 is not confirmed |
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

The in-house model has a context of 262k tokens and is reached through OpenCode, which holds the SSO login. The harness starts one OpenCode session per gap, run or search for rules. The tools, checks and limits are in the harness, so OpenCode can be replaced. [The agent layer](architecture.md#the-agent-layer) says how.

**Confirmed on the lab PC with OpenCode 2.3.2:**

| Flag | Use |
|---|---|
| `opencode run` | Runs without a window and uses the login |
| `--standalone` | A server of its own, apart from interactive work |
| `--agent`, `--model provider/model#variant` | The agent definition and the model |
| `--format json` | One JSON event per line, with the tokens of every step |
| `--thinking` | Adds the reasoning of the model to these events. It is in the help, but was not tried yet |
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
| Lab PC | Several sessions at the same time. OpenCode keeps all sessions in one database, and users report failures with many at once. Also whether the model limits parallel requests |
| Lab PC | Whether the background service of OpenCode goes on with a session that the harness has stopped, which users report for `--standalone` |
| Platform team | An approved credential for automation, and whether the model has an OpenAI-compatible address |
| Build tree | One full `armcc` command line from a real build |
