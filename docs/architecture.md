# Architecture

How the harness is put together, how data moves through it, and where to change it. [stack.md](stack.md) lists the libraries and the checks. The [feature documents](features) describe what each screen does and how its figures are defined. [PLAN.md](../PLAN.md) holds the hardware procedure step by step.

## Overview

The harness is one local process. It serves the web page, controls the board and TRACE32, keeps the results in SQLite and starts the agents.

```mermaid
flowchart LR
  UI[Web page] -- JSON requests --> API[harness/api]
  API -- server-sent events --> UI
  API --> Runner
  Runner --> Recorder
  Recorder --> Board[Board over ADB]
  Recorder --> T32[TRACE32 PowerView]
  Recorder --> Coverage[Coverage store]
  Runner --> Analysis[Triage after a run]
  Runner --> Narrator[Run summary]
  Analysis --> Explainer
  Explainer --> Agents[Agent layer]
  Narrator --> Agents
  Agents --> OpenCode[OpenCode backend]
  OpenCode -- tools of one session --> API
  Coverage --> DB[(SQLite)]
  Runner --> DB
```

Four rules shape the design:

1. **Hardware control is plain code.** No agent issues an ADB or TRACE32 command.
2. **Code calculates, a model explains.** Every number comes from the harness. A model chooses a reason for a gap, or puts a finished result into words. Code checks its answer before it is saved.
3. **The recording comes first.** Coverage is saved before triage and the summary begin. Whatever fails after that cannot cost the recording.
4. **Unknown is not zero.** A line without a complete recording is unknown, not missed. A figure without data is a dash, not 0.

## Backend

Everything is under [src/harness](../src/harness).

| Part | Files | Job |
|---|---|---|
| Composition | `app.py` | Creates every part once, registers the routes, starts the server and the window |
| HTTP | `api/` | One module per area. Each has `routes(services)`, which returns a router. `services.py` holds what the routes share, `contracts.py` the request bodies, `preflight.py` the checks before a run |
| Runs | `runner.py`, `steps.py`, `demo.py` | One run at a time in a worker thread, the 14 steps, and the simulated run |
| Hardware | `recorder.py`, `artifacts.py`, `board.py`, `adb.py`, `trace32.py`, `powerview.py`, `telemetry.py` | The recording procedure, deleting the files of a run, ADB, the TRACE32 Remote API, what Windows knows about a TRACE32 that does not answer, and the samples for the trace monitor |
| Coverage | `coverage/`, `imports.py`, `gaps.py`, `scope.py`, `axf.py` | Reads exports, adds an imported export as a run, merges recordings, groups missed lines into gaps, decides which gaps are worth explaining, reads AXF files |
| Source | `projects.py`, `syntax.py`, `sources.py`, `codemap.py`, `relations.py`, `codebase.py` | Uploads, background preparation, the search index, the calls in an AXF, calls through pointers and rules, and the answers that join all of it with coverage |
| Agent layer | `agents/` | Runs any agent on any backend. The only code that knows OpenCode. See [Agents](#agents) |
| Agents | `triage.py`, `explain.py`, `narrator.py`, `analysis.py`, `linker.py`, `testwriter.py`, `testlist.py`, `jobs.py`, `codetools.py` | What the four agents are, their tools, and the checks of their answers. `testlist.py` reads the tests of the tester, and `jobs.py` runs an agent outside of a run |
| Figures | `insights/`, `report.py` | Calculated summaries, evidence, usage, project figures, and the HTML and Excel reports |
| Storage | `store.py`, `schema.py`, `configuration.py` | SQLite and the validated project settings |
| Live updates | `hub.py` | Sends messages from worker threads to every open page |

`insights/` only calculates. It starts no process and knows nothing about HTTP, so its functions are tested with plain dictionaries.

## Frontend

Everything is under [ui/src](../ui/src).

| Folder | Holds |
|---|---|
| `app/` | The root component, the shell, navigation and the live connection |
| `components/ui/` | Buttons, fields, dialogs, panels, tables and tabs |
| `components/charts/` | The area chart and the bars. SVG and CSS, without a chart library |
| `lib/` | The API contracts and the request helper, formatting, gap categories |
| `features/` | One folder per area: `projects`, `runs`, `coverage`, `tests`, `insights`. Tests are next to the screens |
| `styles/` | Colour tokens for both themes, layout, charts |
| `test/` | Sample data and a stand-in server for screen tests |

`useHarness` owns the server state. It loads `/api/state` when it connects and after a project changes or a run ends. In between it follows the event stream. Events of a run are merged by ID, so a reconnect neither loses nor repeats one. Screens get their data as props and keep only their own form state.

A place in the app is a hash, `#project/page/filter`, so every page can be linked and reloaded. Links from a summary to a gap use the filter.

`lib/harness.ts` lists the parts that the live graph shows, and which of them work in which step.

## A run

```mermaid
sequenceDiagram
  participant P as Page
  participant A as API
  participant R as Runner thread
  participant T as Triage thread
  P->>A: POST projects/1/runs
  A->>A: preflight, snapshot of inputs and settings
  A->>R: start
  R-->>P: events and results, live
  R->>R: board, trace check, recording, export
  R->>R: check errors, merge coverage
  opt automatic triage and a complete capture
    R->>T: start with the gaps next to this run
    T-->>R: progress and usage
  end
  R->>R: list the gaps that are left
  R->>R: calculated summary, then the worded one
  R-->>P: run finished
```

- **Snapshot.** A run keeps the names and hashes of its files, its core, command and settings. Later edits do not change it.
- **Verdict.** `accept`: no flow error and nothing that limits the capture, so a line without a hit is a miss. `hits_only`: the capture is incomplete, so only its hits count. `quarantine`: flow errors, so nothing is merged and the export stays in the run folder.
- **Stop.** During the recording it acts like a timeout: the tester ends and the hits so far are merged. In other steps it ends the run.
- **Status.** `done`, `failed`, `stopped`, or `interrupted` when the harness closed during the run. `failed` is about the run. A test that reports failures can still be a good recording, so its checks are shown separately.

## Threads

| Thread | Works on | Limit |
|---|---|---|
| Server | Requests and the event stream | Blocking work goes to a thread pool |
| `run-<id>` | One run, including its summary | One at a time, because there is one board |
| `explain` | One triage job. It starts a thread `explain-<n>` per gap at work | One job at a time, with up to 8 gaps at once. It can run during a recording |
| `links`, `tests` | The link agent, and the test writer for one gap. A loop of the test writer starts runs and waits for them | One of each at a time |
| Preparation | AXF files and the source index | A queue |

Threads talk to the page through `Hub.send` only. A second run or triage job is refused with status 409.

## Storage

The data folder is `~/.coverage-harness`, or the one given with `--data`. Demo runs use its `demo` subfolder.

| Path | Content |
|---|---|
| `harness.db` | Projects, runs, events, coverage, findings and token receipts |
| `files/` | Copies of AXF files, drivers and testers, stored by hash |
| `index/` | One search index per source folder, and one code map per AXF. Both are built again when missing |
| `coverage/` | Every imported export, compressed |
| `triage/`, `summary/`, `links/`, `tests/` | What OpenCode printed, per project and session |
| `runs/` | The artifacts of each run, unless the project sets another folder |

The data folder can hold firmware source in agent sessions, so treat it as confidential.

| Table | Content |
|---|---|
| `projects` | Name, folders, AXF per image, files, settings and last inputs as JSON |
| `runs`, `events` | Inputs, status, result as JSON, and the ordered log |
| `files`, `axf` | Stored files, and the statistics of each AXF |
| `coverage_blocks` | The code of an AXF, once per AXF |
| `coverage_runs` | The result of each recording for those blocks |
| `findings` | Every answer of the triage agent with its review, and every decision of a person |
| `link_rules` | Rules for indirect calls: proposed, confirmed or rejected |
| `test_proposals` | Proposals of the test writer with the lines they should reach. A run names its proposal in its inputs |
| `usage_attempts` | One token receipt per agent session, with the agent and run |

`schema.py` creates the tables of a new database. There are no upgrades: `VERSION` is stored in the database, and the harness does not start with data of another version. Raise it when a table, a category or a required setting changes. Settings are stored as JSON and validated by `configuration.py`, so a new setting with a default needs no new version.

An AXF never changes. Coverage and findings belong to its hash, and a different AXF starts at zero.

## Coverage model

1. **Block.** An address range with its source line, from the export. All exports of one AXF must list the same blocks.
2. **Line.** All blocks of one source line in one function. Its state is `hit`, `partial`, `missed` or `unknown`.
3. **View.** One core, or an image that several cores run. The recordings of its cores are merged.
4. **Gap.** Neighbouring missed lines of a function. Its ID is made from its lines, so a gap that is partly reached becomes a new gap without a reason.

A line only counts as missed when every core of the view has a complete recording. Lines in shared overlay addresses stay unknown.

## Agents

All agents run through the agent layer in `agents/`. Its backend today is OpenCode, which holds the sign-in to the model.

| | Triage agent | Summary agent | Link agent | Test writer |
|---|---|---|---|---|
| Task | Why one gap was missed | What one run means, in plain words | How the firmware reaches functions without a direct call | Which test reaches one gap |
| Starts | From the Coverage page, or after a run if switched on | After a finished run that added coverage | From the project setup. Not a part of a run | From a gap with an accepted reason. Not a part of a run |
| Sees | One gap, the project's source and tests | The calculated facts of one run. No source | The source, and what ran without a known way in | One gap, its reason and earlier tries, the source, and the tests that exist |
| Tools | `triage.py`, `codetools.py` | `narrator.py` | `linker.py`, `codetools.py` | `testwriter.py`, `codetools.py` |
| Instructions | [triage-agent](../skills/triage-agent/SKILL.md) | [summary-agent](../skills/summary-agent/SKILL.md) | [link-agent](../skills/link-agent/SKILL.md) | [test-writer-agent](../skills/test-writer-agent/SKILL.md) |
| Without an answer | One more try, then the gap stays open | The calculated summary stays | The rules stay as they are | No proposal is saved |

### The agent layer

| File | Holds |
|---|---|
| `contract.py` | `Agent` (instructions, tools, limits), `Toolbox` (the tools of one session), `Work` (one session) and `Backend` (what runs the model) |
| `service.py` | `Agents`: opens a session, gives it a folder and a one-time token, saves its token usage, checks that there is an answer |
| `opencode.py` | The OpenCode backend: starts the program, its config, time limit, Stop, sign-in errors and token receipts |
| `tool_server.py` | MCP server for a backend that runs in another process. It asks the harness for the tools of its token and passes each call on |

An agent hands in its answer by calling its last tool, and that tool checks it. So a backend never has to read an answer from text. All backends call the tools through the `Toolbox`, so the limits and the checks of the arguments are the same for each.

OpenCode works in an empty folder, with every action denied except the harness tools. The token opens one session and stops working when the session ends.

**To replace OpenCode**, write a class with `name`, `problem()` and `run(work)`, and use it in `build()` in `app.py`. For the API of a model, `run` is a loop:

1. Send `work.instructions`, `work.agent.message` and the tools with their `schema()`.
2. Call `work.tools.call(name, arguments)` for each tool the model asks for, and send back the result. Send the text of a `ToolError` back too, so the model can correct itself.
3. Report the tokens so far with `work.used()`.
4. End when `work.tools.saved` is true. Raise `Stopped` when `work.stop` is set, and `AgentFailed` after `work.seconds` or `work.agent.steps`.

It needs no MCP and no web address. `Direct` in `tests/test_agents.py` is a small example that runs agents this way.

### Answers

Answers are checked before they are saved:

- **Finding:** the category must be allowed. Every file, line, symbol and recording it names must exist. The quoted condition must be in the source at that line.
- **Rule:** links must follow from it, and an AXF must contain the functions it leads to. It must be new, and its evidence must be a line of code. It is used only after a person confirms it.
- **Summary:** every number must be in the facts. Every reference must be an evidence row of this run. Words that claim a fix or a prevented failure are refused.

These checks catch invented references and figures. They do not prove that the reasoning is right, which is why people review findings.

Tokens are read from the step receipts in the OpenCode output, not from session totals. See [Impact and quality](features/impact.md#tokens).

## API

All paths start with `/api`. Request bodies are JSON unless noted. Errors are `{"detail": "text for the user"}`: 404 for something that does not exist, 409 when something is busy, 422 for a problem the user can fix.

| Path | Purpose |
|---|---|
| `GET state` | Projects, runs, steps, the active run, and the jobs of the triage agent, link agent and test writer |
| `GET events` | Server-sent events: `run`, `event`, `projects`, `coverage`, `explain` |
| `GET devices`, `GET checks`, `POST pick` | ADB devices, recorded software checks, the native file dialog |
| `projects`, `projects/{id}` | List, create, change and delete projects. `?files=true` also deletes the files of their runs |
| `projects/{id}/settings`, `/inputs`, `/files`, `/prepare` | Settings, last run inputs, uploads (raw body), preparation |
| `projects/{id}/code/…` | `search`, `grep`, `function`, `symbol`, and `unexplained` for the check of the code map |
| `projects/{id}/code/links`, `links/stop`, `rules/{rule}` | Rules for indirect calls, starting and stopping the link agent, confirming or rejecting a rule |
| `projects/{id}/check`, `/runs` | Checks before a run, and starting it |
| `runs/{id}`, `/stop`, `/open` | One run with its events, deleting it (`?files=true` for its files too), stop, open its folder |
| `projects/{id}/runs/import` | Add an export (raw body) as a test run |
| `projects/{id}/coverage` | Views |
| `projects/{id}/coverage/{view}` | Summary, with `/functions`, `/lines`, `/gaps`, `/scope`, `/recordings` and `/report`. `/scope?run=` counts the gaps that triage takes, for one run or all |
| `projects/{id}/coverage/{view}/explain`, `explain/stop` | Start and stop triage, for all runs, one run, or a module, file or function |
| `explain/gaps/{gap}` | What the agent thought, wrote and called for a gap of the last triage |
| `projects/{id}/coverage/{view}/gaps/{gap}`, `findings/{id}/review` | Classify a gap, accept or reject a finding |
| `projects/{id}/tests`, `tests/loop`, `tests/targets`, `tests/list`, `tests/stop`, `tests/{proposal}` | Proposals of the test writer, asking for one, starting a loop, the next targets, the tests that exist, stopping the agent, approving or rejecting a proposal |
| `projects/{id}/insights` | Figures of the project |
| `agents/{token}`, `agents/{token}/{tool}` | The tools of one agent session, and calling one |

The server listens on 127.0.0.1. `security.py` also refuses requests with another host name or origin, so a website that is open in the browser cannot use the API. There are no user accounts. Anyone who can use the PC account can use the harness.

## Extending it

| To add | Change |
|---|---|
| A project setting | The model in `configuration.py` with a default, `Settings` in `ui/src/lib/api.ts`, and a form in `features/projects` |
| A figure | A function in `insights/` with its counts, its type in `lib/api.ts`, a tile, and its definition in the feature document |
| A route | The module in `api/` for its area. Put calculations elsewhere |
| A step of a run | `steps.py`, the code that starts it, the simulated run, and the parts in `ui/src/lib/harness.ts` |
| A gap category | `CATEGORIES` in `gaps.py`, `RATINGS` in `configuration.py`, `ui/src/lib/categories.json` and `api.ts`, a color in `theme.css` and `charts.css`, `EXCLUSIONS` in `insights/evidence.py` or `TESTABLE` in `testwriter.py` with their copies in `causes.ts`, the triage skill, and `VERSION` in `schema.py` |
| An agent | An `Agent` with its tools, a skill, and a class with a method per tool that checks the answer. Run it with `Agents.session()` |
| Another model API | A backend, see [the agent layer](#the-agent-layer) |
| A page | `app/navigation.ts`, a feature folder, and the switch in `App.tsx` |

## Not confirmed yet

The tests use stand-ins for the board, TRACE32 and OpenCode. These points need the lab:

- A full recording with this version on the real board, including `Trace.RECORDS()` every few seconds while recording. It only reads a counter, but its effect on a long capture has not been measured.
- One real gap and one real summary through OpenCode. A made-up gap worked on the lab PC with OpenCode 2.3.2: sign-in, config, tool calls and token receipts. Still open are what it prints when the sign-in is missing, that it refuses a denied action without waiting for a person, and that Stop ends it on Windows.
- The text of a real TRACE32 message box, and how a TRACE32 that has crashed looks from the outside. `tests/test_powerview.py` checks the reading with a message box of its own, on Windows only.
- Whether TRACE32 tells overlays with the same address apart. Until then their lines stay unknown.
