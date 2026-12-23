# Implementation plan

Working plan, built up part by part. [HANDOFF.md](docs/HANDOFF.md) holds the background and design rationale. [docs/agents.md](docs/agents.md) holds the findings on code retrieval and the agent runtime. Where either disagrees with this plan, this plan wins.

## Part 1 — Board setup and trace recording flow

### Principle

TRACE32 control and board setup are **plain code, not an MCP server and not AI-driven**. The AI never issues ADB or TRACE32 commands for this flow. The harness calls the flow as a single function. The flow runs every step deterministically and returns a structured result.

### Inputs

Everything belongs to a project. A project is one product, with its own test runs and coverage.

| Input | Description | Where it is set |
|---|---|---|
| Source folder | Root folder of the source code that the AXF files were built from | Project |
| UfsTester source folder | Optional. Root folder of the tester's source code. It tells the triage agent which tests exist | Project |
| AXF files | The final AXF files for H, F and M | Project |
| CMM scripts | One TRACE32 script per core | Project |
| TRACE32 launch command | Command line that starts PowerView for a core, run as given | Project, per core |
| Remote API port | Port the code uses to control that PowerView instance | Project, per core |
| Drivers | Kernel modules (`.ko`) | Project, one picked per run |
| Testers | Tester binaries (`UfsTester`) | Project, one picked per run |
| Export format | XML (default), or XML and JSON | Project |
| Raw trace | Save the recording itself, on by default. It can take many gigabytes | Project |
| Timeout | Default 3 hours. `0` means no timeout | Project |
| ADB device | The connected device that gets every ADB command, by serial | Per run |
| Core | H0, H1, F or M | Per run |
| Test command | One tester command line, run in `/data`. It can contain several test cases. One command is recorded per run | Per run |

Each project remembers the last choices for a run.

**Files** — AXF files, drivers and testers are copied into the harness folder, so a project never changes when the original is rebuilt. The source folder stays in place and is only read. CMM scripts also stay in place, because they can call other scripts next to them. Every run stores the names and SHA-256 hashes of the files it used.

### Setup (runs before every recording)

1. **Check the board** — Confirm that the ADB device picked for this run is connected and ready. Then run `adb root`, which `insmod` and `rmmod` need, and wait until the device is back. Every ADB command names it with `adb -s <serial>`, so another connected board is never touched.
2. **Push files** — Always push the tester and the driver to `/data/<filename>` with `adb push`, overwriting any existing copy. This guarantees that the board runs the selected binaries.
3. **Load the driver** — Always reload.
   - Check loaded modules with `lsmod`.
   - If a driver is loaded, run `rmmod ufsstor.ko`. This applies even when the loaded driver is the selected one.
   - Run `insmod /data/<driver>.ko`.
   - Verify with `lsmod` that the module is loaded.
4. **Make the tester executable** — Run `chmod +x` on it.
5. **Initialize** — In `/data`, run `./UfsTester -i tl_init`. Setup passes only if the output contains `PASSED`. Save the full output with the run.

If any step fails, stop, report the failing step with its output, and do not start TRACE32.

### Trace recording

6. **Start TRACE32**
   - Kill every running TRACE32 process on the host so that no old instance conflicts with the new one.
   - Run the user's launch command for the selected core as given on the command line.
   - Wait until the new instance accepts remote commands on the configured port.
7. **Run the CMM script** — Run that core's CMM script and wait for it to finish without errors. The script attaches to the core and sets up ETM. It does **not** run `Trace.Arm`. It depends on other files next to it, so the code runs it with `ChDir.DO "<path>"`, which makes the script's own folder the TRACE32 working directory first. The user selects one script per core, and a core cannot be recorded without one.
8. **Arm** — The code runs `Trace.Arm`.
9. **Burst check** — Verify that trace data is arriving correctly before running the test.
   - Record a short burst of 1 second, then stop.
   - Confirm that the recording holds at least 100 records.
   - Confirm that it contains zero flow errors: `Trace.Find FLOWERROR /ALL` with `FOUND.COUNT()` for the exact number, and `Trace.FLOW.ERRORS()`, which also counts hard errors.
   - Confirm that no FIFO overflow occurred: `Trace.Find FIFOFULL /ALL`.
   - Confirm that `Trace.List` can show source code. The code takes about 40 recorded addresses, asks TRACE32 for the source file of each, and needs at least one that exists on this PC. This proves that symbols and source paths are loaded correctly.
   - If any check fails, stop and report it. Do not run the test case.
10. **Record the test case** — Clear the burst recording and arm again. Start recording on the selected core, then run the user's test command in `/data` through ADB. Stop recording when the test finishes. The default timeout is 3 hours; `0` disables it. If the timeout expires, kill the tester process on the board and stop the recording. **Stop** does the same. The recorded part is still exported and merged, but only its hits count. Save the tester output, its outcome and the capture.

### Coverage export

11. **Export the coverage.** The XML is always written, because the coverage store reads it. The user can add JSON in the configuration, for other tools. Both work on the lab PC with PowerView R.2023.09.
    1. Stop the trace, then halt the core with `Break`.
    2. `COVerage.RESet`, then `COVerage.METHOD INCremental` and `COVerage.Option.SourceMetric ObjectCode`, because the reset also restores the default settings. Then `COVerage.ADD`. This decodes the recording and can take long after a multi-hour run. For JSON also run `ISTATistic.RESet` and `ISTATistic.ADD`, which supply the execution counts.
    3. `COVerage.SAVE` to an `.acd` file. This keeps the result even if the export fails. Then count flow errors and FIFO overflows in the whole recording.
    4. `Trace.AutoArm OFF`, then resume the core with `Go`. By default the trace arms when the core starts, which could overwrite the capture. Without `Go` the board stays halted and `tl_init` can fail on the next run.
    5. Export with a time limit: `COVerage.EXPORT.ListLine <file>` for XML, and `COVerage.EXPORT.JSON <file>` for JSON.
    6. Check that the file is complete and well formed. If not, the run has no coverage. Its lines do not count as missed.
    7. Save the raw trace, if wanted. If this or the JSON export fails or is stopped, the coverage still counts.
12. **Merge.** Code decides what the recording is worth, then imports it into the coverage store.

    | Recording | Result |
    |---|---|
    | Flow errors, or their number is unknown | Not merged. The export stays in the run folder and can be imported by hand |
    | FIFO overflow, timeout, Stop, lost ADB connection, or recording ended before the test | Only hits count |
    | Everything passed | Hits count, and lines without a hit count as missed |

    A test that reports `FAILED` does not change this: the code it ran, it ran.

The next run kills TRACE32, so it must not start until step 11 has finished.

| | XML (always) | JSON (in addition) |
|---|---|---|
| Command | `COVerage.EXPORT.ListLine` | `COVerage.EXPORT.JSON` |
| Per line | Address range, source path, coverage state, branch counts, bytes covered | Gcov format: source file, line, execution count |
| Grouping | Module, function, line | Source file |
| Can be tied to the AXF by address | Yes | No |
| Overlay | Probably, see below | No |
| Size of one real export | 18.2 MB | 4.3 MB |

`COVerage.EXPORT.JSONE` hangs PowerView on the lab PC and is not used.

**What the XML tells us:**
- **Overlays.** Addresses look like `P:0:10000`. With overlay support on, TRACE32 writes addresses as `<overlay_id>:<address>`, so the middle number is most likely the overlay ID. Exports so far show only `P:0:`. If lines from the M runtime overlays carry other numbers, each line can be credited to the right overlay. This does not yet prove that the trace decoder picked the right overlay.
- **Metric.** The file says `metric="object"`. That is stricter than line coverage. Its tags for a line are `never`, `partial`, `ok`, `only exec`, `not exec` and `cond exec`. The last three mean that all instructions ran but a branch went only one way, so for line coverage they count as fully run. An unknown tag or another metric stops the import.
- **Line ranges.** One entry can span several source lines, such as `520--530`. A range also takes in earlier lines without code: a real export shows `1--339` for a single 6-byte instruction range. The importer therefore never counts a whole range as covered. It credits the last line of the range, which is where the code starts. The user compared a real export with TRACE32's own coverage list, and both agree.

**Two consequences for the recording steps:**
- The burst check decodes trace while the core is still running. TRACE32 then needs the program code in its virtual memory, so the CMM script must load it there.
- `Trace.STREAMFileLimit` ends a recording when the file is full. The code checks the trace state during and after the test, and whether a buffer that is not in STREAM mode was full.

Sources: TRACE32 manuals `general_ref_c.pdf`, `app_code_coverage.pdf` and `general_func.pdf`.

### Result

Everything a run saves is in `<artifact folder>/<project name>/run-0001`: `tl_init.log`, `cmm.log`, `tester.log`, `coverage.acd`, `results.xml`, `trace.sad` and `result.json`. The last one is the record of the run, with these fields:

- Step reached and pass/fail for each step
- Files used and their hashes
- Driver load state
- `tl_init` output
- TRACE32 instance details
- Burst check results: record count, flow-error count, FIFO overflow, source visible in `Trace.List`
- Test outcome
- Paths to all saved artifacts

These steps map onto the durable workflow states in HANDOFF.md §11: `prepared → armed → running → capture_stopped`.

### Decisions for Part 1

- Files are always pushed.
- The driver is always reloaded.
- Each core has its own CMM script, which attaches and sets up ETM. It runs with its own folder as the working directory. The code runs `Trace.Arm`.
- `tl_init` runs before every recording.
- The user supplies the TRACE32 launch command and remote API port. The port is configurable in the harness. The flow kills all TRACE32 processes before launching.
- The burst check requires at least 100 records, zero flow errors, no FIFO overflow and source visible in `Trace.List`.
- The user supplies the test command line. The timeout defaults to 3 hours, and `0` means no timeout. On timeout, the flow kills the tester and stops recording.

- Coverage is exported as XML. JSON can be added in the configuration. JSONE is not used.
- One command line is recorded per run. Coverage therefore belongs to the whole command: when it contains several test cases, the trace does not show which one reached a line.

## Part 2 — Harness UI and tech stack

### TRACE32 control: official Python API plus logic ported from `t32mcp`

Python is the language for the whole harness. The later components rely on Python libraries:
- ELF/DWARF analysis with `pyelftools`
- Code retrieval and embeddings
- C++ indexing through `libclang` or tree-sitter bindings
- DuckDB and Parquet
- Clients for the in-house model

A single language keeps the recorder, the coverage engine and the AI harness in one codebase.

**Base: `lauterbach-trace32-rcl` (pyrcl)** — Lauterbach's official Python Remote API, MIT licence, v1.1.6 inspected. It provides:
- `connect(node, port, protocol="TCP")`
- `cmd()` for commands
- `fnc()` for PRACTICE functions, such as `Trace.FLOW.ERRORS()`
- `cmm(path, timeout=…)`, which runs a script and waits on the PRACTICE stack
- `error_occurred()`, `error_message()` and `error_cmdline()` helpers

**Port from `t32mcp`** (<https://gitlab.com/lauterbach/t32mcp>, Rust, Apache-2.0, commit `856f461`) — Translate the parts of `t32mcp-rs/src/t32.rs` that pyrcl lacks into Python, and credit them in a NOTICE file:
- Waiting for a script to end, and telling one that stopped at an error from one that waits for the user
- After a script stops, reporting the error message, failing command, file and line

The script output is written to a file with `AREA.OPEN`, which is simpler than the named pipe of `t32mcp`. Every call has a time limit, so a PowerView that is blocked by a dialog is reported.

We do not use its MCP protocol, execution policies, HTTP transport or skills.

**Why pyrcl for the protocol and `t32mcp` for script execution** — Both projects implement the same TRACE32 RCL TCP protocol. `t32mcp` does it in `t32api.rs`, and pyrcl is Lauterbach's own pure-Python version. We use pyrcl, so we don't maintain a second copy of the protocol. The script-running logic is where `t32mcp` is stronger, so we port that.

For example, pyrcl's `cmm()` only waits for the PRACTICE stack depth to return to its starting value. A CMM script that halts at an error stays on the stack, so `cmm()` waits until its timeout, or forever without one. `t32mcp` handles this case:
- It notices that PRACTICE has stopped running for two polls in a row.
- It reads `ERROR.OCCURRED()`, `ERROR.MESSAGE()` and `ERROR.CMDLINE()` and the call stack.
- It returns the error. The harness leaves the script on the stack, so the user can look at it in PowerView. The next run starts a new PowerView anyway.

If pyrcl turns out to be missing something we need, `t32api.rs` is about 670 lines and can be ported too.

**Requirements carried over from `t32mcp`:**
- The user's launch command must enable the Remote API, with `--t32-api-rcl=TCP:<port>` or `RCL=NETTCP` / `PORT=…` in the config file.
- PowerView, the harness and the ADB board must all be on one Windows PC, because they share files.

### Tech stack

| Layer | Choice | Reason |
|---|---|---|
| Language and environment | Python 3.12, managed with `uv` | One language for recorder, coverage and AI parts. `uv` gives a reproducible environment on the lab PC |
| TRACE32 | `lauterbach-trace32-rcl` plus the ported `t32mcp` logic | Official API, with the hard parts already solved upstream |
| Platform | Windows lab PC only | PowerView, ADB and the harness run on the same PC. The server listens on `127.0.0.1` only |
| Board | `adb` via `subprocess` | Every command, exit code and output is recorded per step |
| Storage | SQLite, plus a folder of artifacts per run | Selections, runs, run events and AXF statistics go in the database. Captures and logs stay on disk, with paths and hashes in the database |
| Backend | FastAPI, with the recorder running in a background worker | A 3-hour run never blocks the UI. Run state is in SQLite, so the UI can reconnect |
| Live updates | Server-sent events from backend to UI | Streams step status and output lines. The browser reconnects by itself. Stop and Start are normal requests |
| UI | React + TypeScript (Vite) | Served by the backend |
| Desktop window | `pywebview` around the same UI | Native file dialogs return real absolute paths, which the persisted selection needs |
| TRACE32 process control | End every `t32m*.exe` process before launch, except `t32mcp.exe`, then run the user's launch command | Matches Part 1 step 6 on Windows |
| Agent runtime | OpenCode on the lab PC, started by the harness | The in-house LLM works with it, with a 262k token context. It loads the three skills. Details in Part 3 |

The recorder is plain Python behind the local API. It is tested without hardware: a stand-in board that runs the shell commands for real, and a stand-in TRACE32 that speaks the real Remote API protocol.

### Layout

Built so far:

```text
code-proxy/
  pyproject.toml
  src/harness/
    app.py      local API, checks before a run, desktop window
    runner.py   runs one pipeline in a worker thread and publishes its events
    steps.py    the 14 steps of a run, grouped into 6 phases
    store.py    SQLite: projects, files, runs, events, AXF statistics
    projects.py projects, their uploads, preparing them in the background
    adb.py      lists the connected ADB devices
    board.py    ADB: root, push, driver, run a test, kill the tester
    trace32.py  starts PowerView and controls it, follows CMM scripts
    recorder.py the Part 1 flow, steps 1–12
    coverage.py coverage store: reads XML exports, merges them, finds the source
    axf.py      AXF statistics and matching of source files
    sources.py  splits source into functions and searches them
    hub.py      messages to the open windows
    demo.py     simulated run, no hardware
  ui/           React + TypeScript frontend, built into src/harness/web
  skills/       orchestrator-agent, coverage-agent, triage-agent
  tests/        with fake_adb.py and fake_trace32.py
  NOTICE        attribution for code ported from t32mcp (Apache-2.0)
```

Still to come:

```text
  src/harness/
    symbols/    active macros, call graph, dispatch tables
    agents/     OpenCode start-up, tools for the agents, output checks
```

Run it with `uv run harness`, or with `uv run harness --demo` for simulated runs with their own data. On Windows it opens a desktop window. Elsewhere it prints a local address. After a UI change, run `npm run build` in `ui/`.

### UI screens

1. **Projects** — The first level. One card per project with its coverage per core, what is still missing and its last run. A new project needs a name and a source folder. Then its setup page opens.
2. **Inside a project** (left) — New test run, Coverage, Project setup and the runs of this project, newest first. **Use again** copies an old run's choices into a new one. If a run of another project is active, a link to it stays visible at the top.
3. **New test run** — One page, top to bottom:
   - Dropdowns for driver, tester and ADB device. The device list refreshes every 3 seconds. When there is only one driver, tester or usable device, it is picked if none was chosen. A chosen device is never swapped for another.
   - Four core cards that say what the core does and whether it is ready
   - The test command, Start, and a list of anything still missing
4. **A run** — What the harness is doing now.
   - Six phases in a row: Board, Trace check, Recording, Coverage, Triage, Report. Each shows its state and duration.
   - The whole harness, always in full: the test bench from this PC to TRACE32, then evidence, agents and result. The parts at work light up, finished parts get a check mark, and each part keeps its latest output. The recorded core is highlighted. Clicking a part shows what it does and only its output.
   - The steps of the phase and its output. Clicking another phase shows that one.
   - The burst check numbers, the time left before the timeout, the test result and the saved files with a button that opens their folder.
   - **Stop** during the recording behaves exactly like a timeout: it kills the tester, stops the recording and merges the hits so far. In any other step it ends the run. During the export it asks first, because that gives up the recording.
   - The agents, the gap report and the review are shown as not connected until Part 3 is built. Only the simulation shows them at work.
5. **Coverage** — The coverage of this project. Every recording is added by itself. Exports made by hand can be imported too.
   - One card per core: H0, H1, F and M, plus H0 and H1 together, because both run the H image. The other views follow the chosen card.
   - A tree of modules, functions and lines. Each click opens the next level below it. Every level shows lines that ran, partly ran, were missed or are unknown, and the share of branch directions seen.
   - An open function shows its source with the gap next to each line, such as "Never ran", "Ran partly: 4 of 12 bytes" or "Branch was never taken". This is the branch in the machine code, which the compiler may have turned around.
   - Import of an XML export for a core. The user says whether the recording was complete and free of errors. The list of imports shows how many new lines each one added.
6. **Project setup** — One page in the order in which a project is set up. Each part shows whether it is complete:
   1. **Source code:** name, source folder, optional UfsTester source folder, state of the index, search in either.
   2. **AXF files:** one slot each for H, F and M, with their statistics.
   3. **CMM scripts and TRACE32:** script, launch command and port per core.
   4. **Drivers and testers:** upload, label, remove.
   5. **Recording:** export format, timeout, artifact folder, raw trace.

A new project starts with the launch commands, ports and recording settings of the newest one. The CMM scripts are left empty, because they belong to a product.

Removing a project also removes its runs and coverage from the harness. The source folder and the files that runs saved stay on disk.

Data from before there were projects is converted at the first start. Every firmware entry becomes a project with its runs and coverage. A copy of the old database stays next to it as `before-projects.db`.

### Preparing a project

This runs in the background when the source folder or an AXF file changes, and on request after the source code has changed. A new AXF does not index the source again.

1. **AXF:** code and data size, functions, lines with code, overlays, compiler and source file list.
2. **Source:** every C, C++ and assembly file is split into functions, plus blocks for the code between them. Each piece keeps its file and line numbers.
3. **Search index:** a ranked word search in SQLite. Names are also split into their parts, so "unmap region" finds `MTM_UnmapRegion`. The UfsTester source gets its own index, so a search never mixes tests with firmware. The triage agent uses it as `search_source`, and the user can try it on the same page.
4. **Match:** how many source files named in each AXF exist in the source folder. A low number means the wrong source was chosen.

This is the retrieval part of RAG without embeddings. It needs no model, stays on the PC and finds exact names, which matter most in firmware. Embeddings can be added next to it if the in-house API offers them and the triage check shows that word search misses code.

Only one run can be active at a time, because the flow controls one board and kills all TRACE32 processes.

### Look

The UI follows the light theme of the OpenCode desktop app: light grey window, white rounded main panel, Inter text, thin grey borders and blue for what is active. The colours are in [ui/src/theme.css](ui/src/theme.css). Some grey and orange text is darker than the original so it stays readable.

### Decisions for Part 2

- Python for the whole harness.
- pyrcl handles the Remote API protocol, and the script-execution logic is ported from `t32mcp`.
- The lab PC runs Windows.
- The UI is a desktop window on the lab PC only. No access from other machines.
- Stop during the recording behaves like a timeout.
- The command must start the chosen tester. Otherwise an old copy in `/data` could run.
- The first level is the project. It holds everything that is set up once, and has its own runs and coverage. Two projects never share coverage, even with the same AXF.
- The UI uses the light theme of the OpenCode desktop app. A run shows the whole harness and highlights the parts at work.

## Part 3 — Phase 1 agents

Scope: from recording to a triaged gap list. Test writing (Phase 2) is out of scope.

### Agents

| Agent | Decides | Skill |
|---|---|---|
| Orchestrator | What happens after a recording: coverage check, which gaps to triage, when to ask the user, what to record next. The user starts every recording | [orchestrator-agent](skills/orchestrator-agent/SKILL.md) |
| Coverage | Whether a run's hits and misses can be trusted, and which gaps to triage first | [coverage-agent](skills/coverage-agent/SKILL.md) |
| Triage | Why one region was missed, with evidence and a confidence level | [triage-agent](skills/triage-agent/SKILL.md) |

### Runtime: OpenCode

The in-house LLM works with OpenCode, so the agents run in it instead of in a loop of our own.

- The harness starts OpenCode for a run and gives it one agent definition per skill.
- The agents' tools, such as `get_run` or `get_source_span`, call the harness's local API.
- **The source folder is read only.** The agents may read and search inside it. Editing, shell commands and every other folder are denied in OpenCode's permission settings. Those settings are not an operating system lock, so the lab PC should also use a Windows account without write access, or a read-only copy of the source.
- The context limit is 262k tokens. One gap needs far less, so each gap gets its own fresh triage session.

### Adding the agents

How the findings in [docs/agents.md](docs/agents.md) become part of the harness. **Proposed**, not built yet.

**The triage agent is the only part that needs a model at first.** The verdict of a run, the merging and the list of gaps are fixed rules, and the first two are already code. So the orchestrator and coverage parts of the harness start as plain code. Their skills stay as the description of those rules, until a decision comes up that rules cannot make.

**Code answers the first two triage questions.** The skill asks whether a line was built, whether it could be seen, and why it was missed. The export only lists lines with code in the AXF, so a missed line was built. A line only counts as missed when every core in view has a complete recording. The agent gets both answers with the gap and only has to find the cause. Unknown lines never go to the agent.

**Triage is its own job, not a step of a recording.** It works on the merged coverage of a project, needs no board, and can run while another test is recorded. The user starts it on the Coverage page, for one function or for the first 20 gaps. Starting it after every run can follow once the labels are trusted.

```text
Coverage page: Explain gaps
  -> gaps.py       missed lines of the project, grouped and ranked
  -> triage.py     one job at a time, one fresh OpenCode session per gap
       -> opencode run, in an empty folder, everything denied except our tools
            -> tools.py    MCP server, passes calls on to the local API
                 -> local API: coverage, source, record_finding
  -> findings      checked by code, then accepted or sent to review
  -> Coverage page: cause next to the gap, review list
```

| Step | What is built | Done when | Needs |
|---|---|---|---|
| A. Gaps | Neighbouring missed lines of a function become one gap with a fixed ID. Functions that ran partly come first, because the last line that ran is close by. A branch that only went one way comes later as a second kind of gap | The gap list of a real F export adds up to its missed lines | Nothing |
| B. Tools | `get_gap`, `get_source_span`, `search_source`, `get_nearest_hit`, `find_runs_hitting` and `record_finding`, as API routes that only see the project and gap of their session | Every tool is tested without a model. A finding with an invented file, line, symbol or run is refused | Nothing |
| C. Findings and review | Findings table, cause next to the gap, review list with Accept, Change and Reject. A finding is closed by itself when a later recording reaches its lines | An engineer can label gaps by hand on the same page | Nothing |
| D. OpenCode | One session per gap, time limit, Stop, one retry, `needs_login` when the login has expired. The harness supplies the agent definition and the MCP server | One real gap gets a checked finding on the lab PC | Probe results |
| E. Triage check | An engineer labels about 30 gaps without seeing the agent's answers. The page compares both | The user decides from the numbers which labels can be trusted | A real F export, an engineer |
| F. More source tools | Only what step E shows to be missing: callers, dispatch tables, active macros, clangd with `compile_commands.json`, bge-m3 | The same 30 gaps, again | Build flags for clangd |

D is tested here with a stand-in for `opencode`, like the board and TRACE32.

**Rules for the tools**

- The skill names 13 tools. The agent only gets the ones that exist, and its skill lists only those. A tool never returns a guess in place of a missing answer.
- `get_nearest_hit` first looks inside the function. For a function that never ran, the callers come from the word search and are marked as candidates.
- `search_tests` searches the UfsTester source folder of the project, which is optional. The folder and its index are **built**. Without them, the agent cannot say that no test sends a command, so these answers go to review.
- OpenCode runs in an empty folder and has no file access of its own. All source comes through `get_source_span` and `search_source`, which only read below the project's source folder.
- Every finding stores the model, a hash of the skill and the recordings it was based on. The full session stays in a file next to it.

**Gap categories:** 14, approved. Every uncovered line gets exactly one. They replace the three separate labels in HANDOFF.md.

| Group | Category | Label | Set by |
|---|---|---|---|
| A test can fix it | Missing host test | `HOST_TEST_GAP` | Agent |
| | Needs a device state | `STATE_DEPENDENT` | Agent |
| | Background work | `BACKGROUND` | Agent |
| | Test should have reached it | `EXPECTED_NOT_OBSERVED` | Agent |
| Needs a special setup | Error handling | `ERROR_RECOVERY` | Agent |
| | Power loss or boot | `POWER_OR_BOOT` | Agent |
| | Hardware or NAND variant | `DEVICE_VARIANT` | Agent |
| No test needed | Not in this product | `PRODUCT_EXCLUDED` | Code |
| | Removed by compiler or linker | `COMPILED_OUT` | Code |
| | Possibly dead code | `DEAD_CODE_CANDIDATE` | Agent |
| Can't judge yet | Core not recorded | `CORE_UNMEASURED` | Code |
| | Overlay unclear | `OVERLAY_UNRESOLVED` | Code |
| | Trace or line mapping unreliable | `TRACE_UNRELIABLE` | Code |
| | Unknown | `UNKNOWN` | Agent |

Code that is not in the product or was removed never appears in an export. Those two labels are only for source that someone asks about, and are not part of the first version.

**Order of the cores:** F first. Lines of H0, H1 and M that share addresses with another overlay stay unknown until the overlay test is done, and are not triaged.

**Changes to the UI:** on a run, the Triage phase becomes a link to the gaps of that core. The review list belongs to the project, next to Coverage.

### What code enforces

The skills state these rules, but the harness must not rely on the model to follow them.

- Agents have no ADB, shell or TRACE32 tool, and cannot start a recording.
- One active run. No new run while an export is pending.
- One export retry per run, plus the triage budget.
- An agent can make a run's verdict stricter, never more lenient.
- All coverage numbers come from the coverage engine.
- Agent output is checked against a schema. Files, lines, symbols and run IDs that do not exist are rejected.
- The rules for `needs_review` are applied again in code.

### Feasibility

| Slide component | Feasibility | Notes |
|---|---|---|
| Tester tool | High | Push, load driver, run. Building the tester is Phase 2 |
| TRACE32 control and capture | High for F | Plain code instead of the MCP server shown on the slide |
| Coverage store | High | SQLite plus set operations |
| Coverage export | High | XML and JSON both work on the lab PC. JSONE hangs |
| ELF analysis: symbols and lines | High | `pyelftools`, checked against `fromelf` for ARM Compiler 5 output |
| ELF analysis: call graph | Medium | Direct calls are reliable. Function pointers, virtual calls and IPC routes are only candidates |
| Code RAG | High for names, medium for meaning | Function-level word search is built. Embeddings are a later option. Active macros are medium, because they need the real build flags |
| In-house LLM API | High | Works with OpenCode, 262k context. Tool calls with our own tools still need a test. Risk 2 |
| Orchestrator agent | High | Most of the loop is fixed rules in code |
| Coverage agent | High for F | H0 and M overlay ranges stay unresolved until validated. H1 stays unmeasured until capture is proven |
| Triage agent | Medium | Good for host-command gaps and product exclusions. Weaker for state-dependent and indirect-call gaps, which go to review |
| Human reviewer | High | A review list in the UI |

### Coverage store rules

- The code base of a product is static, so the AXF files of a project never change. Coverage is never carried over between builds.
- Coverage belongs to the hash of the AXF file. Exports of different builds are never merged. An import is refused when under 90% of its functions start where the AXF has a function, or when it lists other code than earlier imports.
- Lines are counted per function, as in TRACE32. A header line compiled into two functions counts in both. So lines add up to functions, functions to modules, and modules to the total.
- A line has exactly one state, so `D = H + U + X` always holds. `H` is fully or partly run.
- `COVerage.EXPORT.ListLine` is enough. It already contains the module and function entries with their branch counts, so `ListModule` and `ListFunc` are not needed.
- For a line with one branch, the directions seen in different recordings are added up. With more branches the export does not say which one went which way, so the best single recording counts.
- A line is missed (`U`) only when every core in view has a complete recording. For H0 and H1 together that means both. Otherwise it is unknown (`X`).
- Lines at addresses shared by overlays are unknown, both hits and misses, until the overlay test is done. The ranges come from the AXF.
- Partly run in two recordings stays partly run, because the export does not say which instructions ran.
- Not handled yet: F code that also runs on M, and M code that also runs on F. A miss there can be wrong until both cores are considered.
- The original export is kept, compressed, so it can be imported again after a change.

### Risks to settle first

1. **Overlay IDs in the XML** — Check that lines from different overlays carry different IDs.
2. **LLM API** — Test one call to a harness tool and one JSON answer through OpenCode.
3. **Overlays** — Normal decoding may credit the wrong H0 or M overlay without any flow error. HANDOFF.md §8 has the test.
4. **Idle cores** — The burst check runs before the test. An idle core may sleep and give fewer than 100 records, which would fail a good setup. Check this on each core.

### Build order

1. Run screens, configuration, AXF statistics and source index, with a simulated run. **Done.**
2. Recorder with automatic import, tested with a stand-in board and a stand-in TRACE32. **Done.**
3. Recorder on the lab PC with one short F test. **Next.** See the list below.
4. Coverage store: XML import, merging, Coverage page. **Done**, and checked by the user against TRACE32 on a real export.
5. Gaps, tools for the agent, findings and review: steps A to C of "Adding the agents". No model or board needed.
6. Triage agent through OpenCode: step D, after the probes on the lab PC.
7. Triage check: compare about 30 gaps with an engineer's answers before trusting the labels. Step E, then more source tools where it shows a need.
8. H0 and M, after the overlay test.

### First test on the lab PC

Neither the board commands nor the TRACE32 commands have run on real hardware yet, and nothing has run on Windows. Start with a test of a minute or two on core F and look at these points:

1. Closing old TRACE32 windows and starting the new one with the launch command.
2. The burst check while the core runs. Flow errors there usually mean that the code is not in virtual memory.
3. How `Trace.Find FLOWERROR /ALL` answers when there is none.
4. Whether the output of the tester arrives while it runs. If the tester buffers it, it comes at the end, and what was buffered is lost when the tester is killed.
5. Stop during the test: is `UfsTester` gone from the board, and does the next `tl_init` pass?
6. The size of `trace.sad` and how long the steps after the test take.
7. In STREAM mode, PowerTrace can lose data when the PC is too slow. TRACE32 marks this as OVERRUN in its trace windows and has no function to ask for it. Look for it once after a long test.

### Open questions for Part 3

1. **Overlay IDs** — In an XML export of M, are there addresses such as `P:1:` or `P:2:`, or only `P:0:`? Only `P:0:` seen so far. The user tests this separately.
2. **Virtual memory** — The user's CMM scripts load the AXF files. Still to check on the lab PC: do they use `/PlusVM`? The burst check needs the code in virtual memory.
3. **Gap labels** — Answered: the 14 categories in "Adding the agents" are approved, and the triage skill uses them.
4. **Embeddings** — Answered: bge-m3 is available. ELF analysis and source search are planned separately.
