# Implementation plan

What the harness does on the hardware, what was decided, and what comes next. Other documents hold the rest:

| Question | Document |
|---|---|
| How is the code organized? | [docs/architecture.md](docs/architecture.md), [docs/stack.md](docs/stack.md) |
| What does each screen do, and how is each figure defined? | [docs/features](docs/features) |
| What do I need on the PC and in a project? | [docs/prerequisites.md](docs/prerequisites.md) |
| How do the agents read source, and how do they run? | [docs/agents.md](docs/agents.md) |

Scope: phase 1, from a recording to a list of gaps with reasons. Writing tests is phase 2. Its first stage, commands for tests that exist, is built. The [next stages](docs/test-writer.md) are not decided yet.

# Recording

Board setup and TRACE32 control are **plain code, not an MCP server and not AI**. No agent ever issues an ADB or TRACE32 command. The steps always run in this order. If one fails, the run stops and reports it with its output.

A project holds the source folders, AXF files, CMM scripts, launch commands, drivers and testers. A run picks a core, an ADB device, a driver, a tester and one test command. AXF files, drivers and testers are copied into the harness, so a project never changes when the original is rebuilt. Source folders and CMM scripts stay in place. Every run stores the names and SHA-256 hashes of its files.

## Setup (runs before every recording)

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

## Trace recording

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
   - Confirm that `Trace.List` can show source code. The code takes about 40 recorded addresses, asks TRACE32 for the source file of each, and needs at least one that exists on this PC. For paths of the build PC, it first tells TRACE32 to use the firmware source folder of the project (`sYmbol.SourcePATH.Translate`). If TRACE32 still shows no source but the project has the file, the run goes on. This proves that symbols and source paths are loaded correctly.
   - If any check fails, stop and report it. Do not run the test case.
10. **Record the test case** — Clear the burst recording and arm again. Start recording on the selected core, then run the user's test command in `/data` through ADB. Stop recording when the test finishes. The default timeout is 3 hours; `0` disables it. If the timeout expires, kill the tester process on the board and stop the recording. **Stop** does the same. The recorded part is still exported and merged, but only its hits count. Save the tester output, its outcome and the capture.

## Coverage export

11. **Export the coverage.** The XML is always written, because the coverage store reads it. The user can add JSON in the configuration, for other tools. Both work on the lab PC with PowerView R.2023.09.
    1. Stop the trace, then halt the core with `Break`.
    2. `COVerage.RESet`, then `COVerage.METHOD INCremental` and `COVerage.Option.SourceMetric ObjectCode`, because the reset also restores the default settings. Then `COVerage.ADD`. This decodes the recording and can take long after a multi-hour run. For JSON also run `ISTATistic.RESet` and `ISTATistic.ADD`, which supply the execution counts.
    3. `COVerage.SAVE` to an `.acd` file. This keeps the result even if the export fails. Then count flow errors and FIFO overflows in the whole recording.
    4. `Trace.AutoArm OFF` and `Trace.AutoInit OFF`, then resume the core with `Go`. Otherwise the start of the core could overwrite or clear the capture. Without `Go` the board stays halted and `tl_init` can fail on the next run.
    5. Export with a time limit: `COVerage.EXPORT.ListLine <file>` for XML, and `COVerage.EXPORT.JSON <file>` for JSON.
    6. Check that the file is complete and well formed. If not, the run has no coverage. Its lines do not count as missed.
    7. Save the raw trace, if wanted. If this or the JSON export fails or is stopped, the coverage still counts.
12. **Merge.** Code decides what the recording is worth, then imports it into the coverage store.

    | Recording | Result |
    |---|---|
    | Flow errors, or their number is unknown | Not merged. The export stays in the run folder and can be imported as a test run |
    | The test did not start (exit code 126 or 127, and no line with a result) | The run fails. No export |
    | FIFO overflow, timeout, Stop, crash of the test, lost ADB connection, core not running after the test, or recording ended before the test | Only hits count |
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
- **Overlays.** Addresses look like `P:0:10000`. With overlay support on, TRACE32 writes addresses as `<overlay_id>:<address>`, so the middle number is most likely the overlay ID. A real H0 export has such addresses, for example `P:E:`, so each line can be credited to its overlay. M is not checked yet. This does not yet prove that the trace decoder picked the right overlay.
- **Metric.** The file says `metric="object"`. That is stricter than line coverage. Its tags for a line are `never`, `partial`, `ok`, `only exec`, `not exec` and `cond exec`. The last three mean that all instructions ran but a branch went only one way, so for line coverage they count as fully run. An unknown tag or another metric stops the import.
- **Line ranges.** One entry can span several source lines, such as `520--530`. A range also takes in earlier lines without code: a real export shows `1--339` for a single 6-byte instruction range. The importer therefore never counts a whole range as covered. It credits the last line of the range, which is where the code starts. The user compared a real export with TRACE32's own coverage list, and both agree.

**Two consequences for the recording steps:**
- The burst check decodes trace while the core is still running. TRACE32 then needs the program code in its virtual memory, so the CMM script must load it there.
- `Trace.STREAMFileLimit` ends a recording when the file is full. The code checks the trace state during and after the test, and whether a buffer that is not in STREAM mode was full.

Sources: TRACE32 manuals `general_ref_c.pdf`, `app_code_coverage.pdf` and `general_func.pdf`.

## Result

Everything a run saves is in `<artifact folder>/<project name>/run-0001`: `tl_init.log`, `cmm.log`, `tester.log`, `coverage.acd`, `results.xml`, `trace.sad` and `result.json`. The last one is the record of the run: every step, the files with their hashes, the burst check, the trace errors, the test result and the paths.

## TRACE32 control

- **Protocol:** `lauterbach-trace32-rcl`, Lauterbach's own Python Remote API.
- **CMM scripts:** logic translated from [t32mcp](https://gitlab.com/lauterbach/t32mcp), credited in `NOTICE`. The script call of the Python API waits forever when a script stops at an error. Ours notices it and reports the message, command, file and line.
- **State:** the harness keeps no copy of it and asks each time. When PowerView does not answer, `powerview.py` looks from the outside at its message boxes and processor time. [Test runs](docs/features/runs.md#when-trace32-does-not-answer) lists the states and limits.
- The launch command has to switch on the Remote API, with `--t32-api-rcl=TCP:<port>` or `RCL=NETTCP` and `PORT=` in the config file.

# Decisions

**Recording**
- Files are always pushed, the driver is always reloaded, and `tl_init` runs before every recording.
- All TRACE32 processes end before a new one starts. One run at a time.
- The burst check needs at least 100 records, no flow error, no FIFO overflow and visible source. A project can switch off the FIFO part. A recording with overflows then only adds hits.
- One command line per run. When it holds several test cases, the trace does not show which one reached a line.
- The command must start the chosen tester. Otherwise an old copy in `/data` could run.
- Timeout 3 hours, 0 for none. Stop during the recording behaves like a timeout.

**Harness**
- Python for everything but the web page. Windows lab PC only, with no access from other machines.
- The project is the first level. Two projects never share coverage, even with the same AXF.
- The code base of a product is static, so its AXF files never change. Coverage is never carried over between builds.

**Coverage**
- Coverage belongs to the hash of the AXF. An import is refused when under 90% of its functions start where the AXF has a function, or when it lists other code than earlier imports.
- Lines are counted per function, as in TRACE32. A header line compiled into two functions counts in both.
- A line is missed only when every core in view has a complete recording. For H0 and H1 together that means both. Otherwise it is unknown.
- Lines at addresses shared by overlays stay unknown, hits and misses, until the overlay test is done.
- For a line with one branch, the directions seen in different recordings are added up. With more branches, the best single recording counts, because the export does not say which one went which way.
- Partly run in two recordings stays partly run, because the export does not say which instructions ran.

**Agents**
- Only the triage, summary, link and test writer agents use a model. Verdict, merging and the order of gaps are fixed rules in code.
- The orchestrator and coverage agents are **not connected**. Their [skills](skills) are ready for the day a model takes over those decisions. [docs/agents.md](docs/agents.md#agents-that-are-not-connected) says what is missing.
- The link agent proposes **rules** for calls that the binary does not show. Code applies them, and only a rule that a person confirmed is used. It is started from the project setup and is not a part of a run.
- The test writer proposes a command for a gap whose reason a person accepted. A person approves and records it, or starts a loop for one gap, which records command after command until its lines ran. The coverage of the recordings decides, never the agent. For now it must not change the configuration of the device.
- Triage is a job of its own. It works on the merged coverage, needs no board, and can run during a recording.
- 13 gap categories. The triage agent assigns them, and a person can overrule it. No rule in code assigns one. Before triage, a line is **Not triaged yet** or **Not measured**, which are no categories.
- Importance decides what a test should reach first. Before triage a gap has no category, so the project can name important and minor areas instead.
- F first, then H0 and M after the overlay test.

**What code enforces, whatever a skill says**
- Agents have no ADB, shell or TRACE32 tool, no file access of their own, and cannot start a recording. In a loop, code starts it, with a command that code built and checked.
- The source folder is read only.
- No agent can change the verdict of a recording today. A connected coverage agent may only make it stricter.
- All numbers come from the coverage engine.
- Every file, line, symbol and run that an agent names must exist. A person overrules the agent.

# Status and next steps

| Step | State |
|---|---|
| Recorder with automatic import | Built, tested with stand-ins. **Next:** one short F test on the lab PC |
| Coverage store and Coverage page | Built. The user compared a real export with TRACE32's own list, and both agree |
| Gaps, tools of the triage agent, review | Built |
| Triage and summary through OpenCode | Built. A made-up gap worked on the lab PC. **Next:** one real gap |
| Code map from the AXF, and the tools `function`, `symbol`, `search`, `grep`, `read` | Built, tested with a small AXF linked for Cortex-M7. **Next:** the real F AXF on the lab PC, then its check against a recording |
| Triage check | An engineer labels about 30 gaps without seeing the answers. The numbers decide which labels can be trusted |
| Calls through pointers, and the link agent with its rules for commands, IPC and overlays | Built, tested with stand-ins. **Next:** run it on the real source once the map works, and check its rules |
| Test writer: commands for tests that exist, one by one or in a loop | Built, tested with stand-ins. **Next:** check the list of existing tests on the lab PC, then try 10 real gaps with a checked reason |
| Tables that are filled at run time | Not built. Reading RAM after a test needs a trial on the board |
| More source tools | Only what the triage check shows to be missing. Candidates are in [docs/agents.md](docs/agents.md#source-retrieval) |
| H0 and M | After the overlay test |

## First test on the lab PC

Neither the board commands nor the TRACE32 commands have run on real hardware yet, and nothing has run on Windows. Start with a test of a minute or two on core F and look at these points:

1. Closing old TRACE32 windows and starting the new one with the launch command.
2. The burst check while the core runs. Flow errors there usually mean that the code is not in virtual memory.
3. How `Trace.Find FLOWERROR /ALL` answers when there is none.
4. Whether the output of the tester arrives while it runs. If the tester buffers it, it comes at the end, and what was buffered is lost when the tester is killed.
5. Stop during the test: is `UfsTester` gone from the board, and does the next `tl_init` pass?
6. The size of `trace.sad` and how long the steps after the test take.
7. Whether a test that resets the device switches the trace off. The code only sees a core that does not run at the end. A reset in the middle could look like missed lines.
8. In STREAM mode, PowerTrace can lose data when the PC is too slow. TRACE32 marks this as OVERRUN in its trace windows and has no function to ask for it. Look for it once after a long test.

## Overlay test for H0 and M

Overlays put different code at the same addresses at different times. Normal decoding can credit the wrong one without any flow error.

1. Choose two harmless commands A and B that load different overlays, and a plain read R that needs none. For H0, a read-only RPMB command and a read-only vendor command are candidates.
2. For each overlay, find a few source lines whose address holds different instructions in the other one.
3. Record A alone and B alone, then `R A R B R A R` and `R B R A R B R`, with the same build and settings.
4. Check that every visit shows the right function and lines, in the order of the commands, and that the export credits the same lines.
5. Look at the addresses in the XML. With `P:1:` or `P:2:` instead of only `P:0:`, the export tells overlays apart.

H0 passing says nothing about M. Test M with garbage collection, and its power-off overlays separately.

# Open questions

1. **Overlay IDs:** a real H0 export carries them. Open: whether the trace decoder picks the right overlay, and M. The user tests this separately.
2. **Virtual memory:** do the CMM scripts load the AXF with `/PlusVM` or `/VM`? The burst check needs the code in virtual memory.
3. **Idle cores:** an idle core may sleep and give fewer than 100 records, which would fail a good setup. Check this on each core.
4. **H1:** its clock may change during a test, which can disturb the trace. H1 counts as unproven until a recording of it is clean.
5. **Shared code of F and M:** each of them runs some code of the other's image. A miss there can be wrong until both cores are considered. Not handled yet.
6. **Which error freezes PowerView** on the lab PC. The strip on the page of the run shows its message.
