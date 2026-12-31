# Test runs

One run records one test command on one core and merges its coverage. Only one run can be active on a PC, because the procedure controls one board and closes other TRACE32 windows.

## Start a run

Choose a core, ADB device, driver and tester, and enter a test command. The command must start the chosen tester as `./<file name>`, otherwise an old copy on the board could run. **Preflight** lists what is missing. The server repeats these checks when the run starts.

Closing the harness during a run asks first. Then it ends the tester, lets the core run again if TRACE32 still answers, and gives up the recording.

A run can restart TRACE32, reload the driver and write to `/data` on the board. In demo mode nothing is touched, and every result is marked as simulated.

## What happens

| Phase | Steps |
|---|---|
| Board | Find the board, push the driver and tester, reload the driver, run `tl_init` |
| Trace check | Start TRACE32, run the CMM script, arm the trace, record for one second and check it |
| Recording | Run the test command while PowerTrace records |
| Coverage | Decode and export the recording, check it for errors, merge it |
| Triage | Optional. Explain the first gaps that have no reason yet |
| Summary | Put the calculated result into words, if the summary agent is on |

[PLAN.md](../../PLAN.md) describes the hardware steps in detail.

## When TRACE32 does not answer

The harness keeps no copy of the state of TRACE32. It asks each time, and waits for the answer. While a step takes longer than 10 seconds, the page of the run shows a strip with the command and one of these states:

| State | Meaning | What happens |
|---|---|---|
| Runs the script | The CMM script is at work | Waits, up to the time limit of the script |
| Waits for you | The script opened a dialog or stopped for an input | Answer it in TRACE32 and the run goes on |
| Busy | No answer, but the program uses the processor | Waits, up to the time limit of the command |
| Blocked by a message | Windows shows a message box of TRACE32. The strip has its text | Close it and the run goes on. After 2 minutes the step fails with that text |
| Does not answer | No answer, no message and no work | After 5 minutes the step fails |

The time limits are 1 minute for a short command, 10 minutes for the CMM script and 1 hour for saving or exporting the coverage. Commands that decode the whole recording, such as `COVerage.ADD`, have no limit of their own, because their time depends on its length. Whichever limit comes first ends the step.

A step that fails this way names the command and the last output of the script. Reading message boxes works on Windows only. A TRACE32 that hangs while it uses the processor counts as busy, so only a time limit or **Stop** ends it.

A CMM script that is meant to run without a person should use `PRINT` instead of `DIALOG.OK` or `DIALOG.YESNO`.

## Pages of a run

| Page | Shows |
|---|---|
| Agent graph | Every part of the harness, which ones are at work, and the tokens of each agent. Select a part for its state and output |
| Trace monitor | Throughput, trace errors and the test bench |
| Console | Every event in order, with search |
| Artifacts | The files of the run, with a button that opens their folder |
| Summary | See [Summaries](summaries.md) |
| Usage & effort | Tokens per agent, tokens per gap, cost, and manual and assisted time by stage |

### Trace monitor

While the test runs, the harness asks TRACE32 every two seconds how many records it holds. The chart shows the records per second between two samples. A run keeps at most 240 samples. When there are more, every second one is dropped and the interval doubles, so a long run costs no more than a short one.

| Figure | Definition |
|---|---|
| Throughput now | Records gained since the previous sample, per second |
| Average throughput | All records divided by the recording time |
| Flow errors, FIFO overflows | Counted in the whole recording after the export. The burst check has its own counts |
| Passed, failed | Lines of the tester output with PASSED or FAILED |
| Source seen | Sampled addresses of the burst whose source file exists on this PC |
| Board time | From preparing the board until it is released. Triage and the summary are not part of it |

Runs from before this version have no samples. The page says so instead of drawing an empty chart.

## Results

The state of the run and the result of the test are separate. A test can fail and still give a good recording.

| Test result | When |
|---|---|
| Passed | The test ended by itself with exit code 0, at least one PASSED and no FAILED |
| Test failed | A FAILED line, or an exit code other than 0 |
| Finished | It ended, but nothing shows that it passed |

| Use of the coverage | When |
|---|---|
| Hits and misses count | No flow error, no overflow, and the whole test was recorded |
| Only hits count | An overflow, a full buffer, a stop, a timeout or a lost connection. The page lists the reasons |
| Not merged | Flow errors, or their number is unknown. The export stays in the run folder |

**Stop** during the recording ends the tester and merges the hits so far. In any other step it ends the run. During the export this gives up the recording, so the page asks first.

## Import a test run

**Import test run** on the Test runs page adds a recording that was made by hand. It takes a TRACE32 `COVerage.EXPORT.ListLine` XML file, its core and a name. The project needs the AXF of that core first.

Switch on **Full capture with no trace errors or overflow** only when the whole test was recorded without flow errors or FIFO overflows. Otherwise the run only adds hits and proves no miss.

The import gets a run number like any other run. Board, trace check and recording are shown as skipped, because only the XML data exists. Coverage, triage and the summary work as usual. An export is refused when it was already imported for this core, or when it lists different code than earlier exports of the same AXF.

## Triage of one run

The page of an ended run has a **Triage** panel. It explains gaps next to code that this run executed. For all runs together, use **Gap review**. [Triage](triage.md#run-it) describes both.

## Test runs page

It lists every attempt, including imported, failed, stopped and interrupted ones. Filter by core, status or command. **Use again** on the page of a run copies its inputs into a new run, where they are checked against the current project. **Export runs** writes the runs of this project as CSV.

Delete runs with **Delete selected** on this page, or with **Delete run** on the page of a run. A filter also limits what is deleted. An active run has to be stopped first, and so does triage that works for the run. Deleting a run:

- removes its log, results and summary, and the coverage it recorded. Lines that no other recording reached no longer count as covered
- keeps the findings about gaps, and the tokens it used stay in the totals of the project
- keeps the saved files, unless **Also delete the saved files** is on. Then every file that the run saved is deleted, but not files that someone added to its folder. If a file is in use, the page says which one. The run then stays in the list, so it can be deleted again later

Code: `api/runs.py`, `imports.py`, `api/preflight.py`, `runner.py`, `recorder.py`, `trace32.py`, `powerview.py`, `telemetry.py`, `demo.py`, `ui/src/features/runs`.
