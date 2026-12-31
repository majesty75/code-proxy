# Triage policy

The triage agent reads the source around a missed region and says why no test reached it. The policy under **Project setup → Agents** controls which answers it may give and how they are ranked.

## Settings

| Setting | Default | Meaning |
|---|---|---|
| Model | Empty | Model name for OpenCode. Empty uses its default. All agents use this model |
| Minutes per gap | 10 | After that, the attempt ends |
| Run triage after a clean capture | Off | Explains the gaps next to this run after a complete recording without errors |
| Gaps per triage | 10 | How many gaps one start explains at most |
| Gaps at the same time | 3 | From 1 to 8. Each gap has a session of its own. Use 1 if OpenCode or the model cannot take more |
| Skip files and folders | Empty | Patterns separated by commas. Gaps in matching files are left out |
| Smallest gap in lines | 1 | Shorter gaps are left out |
| Importance of areas | Empty | Files and folders that are important or minor. Triage takes gaps in important ones first and in minor ones last. Patterns work as in **Skip files and folders**, and the first one that fits counts |
| Allowed categories | All | Applies to new answers. **Genuine test gap** cannot be switched off, because the agent needs an answer when nothing else fits |

## Categories

The triage agent assigns the category. A person accepts or rejects its answer, or chooses another category, also one that is switched off for the agent. No fixed rule in the harness assigns one.

| Category | When it applies | What to do next |
|---|---|---|
| Background / idle code | Runs with no test running. Reached only from the idle loop, a timer or background work. | Record the device while no test runs |
| Init / boot code | Power-on and reset path. Reached only from the reset handler or start-up code, before the trace starts. | Record a power cycle with a separate method |
| Config-disabled in build | Feature switched off in the test firmware. Build config macros, and functions that the build reduced to a stub. | Nothing to test in this configuration |
| Emulator / model-only | Runs only on an emulator, FPGA or virtual platform. Platform #ifdefs and code that detects the board. | Nothing to test on the board |
| Dead code | Unreachable from real entry points. No caller, table or function pointer in the call graph, and no coverage. | Ask the code owner whether it can go |
| Fault-injection-required | ECC, defect, power-loss and thermal recovery paths. Callers under an error path, and tests that inject errors. | Inject the error with a test that can do it |
| Load / performance-only | Reachable only under high queue depth, timing or stress. Conditions on queues, timing or resources in the source. | Add queue depth, stress or time |
| Test-harness-only (FW) | Test firmware hooks that only serve the tester. Symbols and sections that only the tester uses. | Leave it out of the product figures |
| Debug / instrumentation | Debug output, trace hooks and diagnostic logging. Logging and diagnostic functions in the source. | Leave it out of the product figures |
| Unattributable (no FW flow mapped) | No test case maps to this firmware flow. Protocol-only code or a stub, with no command or message that leads to it. | Find out which command leads to this code |
| Unit-test-covered elsewhere | Covered by unit tests, not by tests on the target. A unit test in the source folder that calls it. | Check that the unit test still runs |
| Trace-quality suspect | Not covered because of a measurement problem. Inlined code, a tiny out-of-line copy, or source that says the line must have run. | Check the trace and record again |
| Genuine test gap | Reachable with normal feature commands, but not covered. All other categories are ruled out, and the call graph reaches it. | Write or extend a test |

Two states are no categories. **Not triaged yet** is a proven miss that the agent has not explained, or whose answer was rejected. **Not measured** is a line that no recording can judge, because there is no complete recording or it shares its address with another overlay. The agent does not get these.

### What the harness cannot prove

Some categories would need data that the harness does not collect. The agent then judges by the source, and its answer always waits for a review.

| Category | What is missing |
|---|---|
| Background / idle code | A recording without a test |
| Init / boot code | A recording of a power cycle. The trace starts after boot |
| Unit-test-covered elsewhere | Coverage of the unit tests. The agent can only see that a unit test exists |
| Unattributable, Trace-quality suspect | A marker in the export. The agent can only name what does not fit |
| Dead code | Proof that nothing calls it. The call graph can be incomplete |

## Importance

Rate each category from 0 to 5 for four factors. The weights must add up to 100.

| Factor | Default weight | Rate by |
|---|---|---|
| Failure impact | 40 | What happens to the user or the data |
| Field exposure | 25 | How often this happens in products in use |
| Release relevance | 20 | Whether it is in the scope of the release |
| Defect history | 15 | Earlier failures of this kind |

Importance = sum of weight × rating, divided by 5 and rounded. The result is 0 to 100. With ratings of 5, 3, 4 and 2 and the default weights it is (200 + 75 + 80 + 30) / 5 = 77.

Importance orders the review and the summaries. 70 or more counts as high importance. It is a judgement about a kind of gap, not a measured risk of one line. Confidence is separate: it says how strong the evidence for the reason is.

The ratings start with a suggestion that puts Genuine test gap (86), Fault-injection-required (83) and Load / performance-only (77) on top. They are not measured, so correct them for your product.

Importance decides the order of the **Next targets** of the [test writer](test-writer.md). It cannot decide the order of triage, because a gap has no category before that. Use **Importance of areas** for it.

## Run it

The **Triage** panel says how many open gaps are worth explaining and why the others are left out. **Explain gaps** starts with the most useful ones, as many as **Gaps per triage** says.

| Where | What it explains |
|---|---|
| Gap review, all recordings combined | Gaps next to code that any recording ran |
| Gap review with a run selected, or the page of a run | Gaps next to code that this run executed. Lines that another recording reached are no gaps |
| A function, file or module in Coverage | All its open gaps, up to 200, also those that are left out elsewhere |

There is one set of gaps and findings per view. Triage of one run chooses where to look and adds to the same findings.

Each gap gets a new session, and several of them work at the same time. **Stop triage** ends them all. Findings are saved one by one, so stopping only loses the gaps at work.

### Follow the agent

**Reasoning, messages and tool calls** lists the gaps and shows what the agent does for the selected one. Nothing there can be edited. Without a selection it follows a gap at work.

| Entry | Content |
|---|---|
| Reasoning | What the model thinks. It appears when a block is finished, not word by word. Some models send none, and the page says so |
| Message | What the model writes between its steps |
| Tool call | The tool with its arguments. Open it to read the answer. A refused call says why |
| Problem | Why an attempt ended without an answer |

The entries of the last triage stay until the next one starts or the harness closes. Long texts are cut. Reasoning is only shown and never checked, so judge a finding by its evidence.

A rejected gap is not asked again unless you start triage for its function, file or module.

### Which gaps are worth explaining

A gap needs code next to it that ran, because that is where a test could have gone further. It counts when one of these is true:

- Its function ran partly.
- Its function did not run, but a line that calls it or takes its address did.
- Its function did not run and is entered only through a table, a confirmed rule or a caller without coverage.

| Left out | Why |
|---|---|
| Follows from another gap | Nothing that calls the function ran. The gap where the calls stop explains it |
| No known caller | Neither the AXF nor the source shows how the function is entered |
| Callers unknown | The AXF is not read yet, so nothing shows who calls the function |
| No source | The project folder does not have the file, such as for a library of the compiler |
| Skipped folder, Too small | The two settings above |
| Not next to this run | Only for one run: another recording ran the code next to it |

The rules are fixed in code and use no model. A left out gap stays in the list and in all figures.

The agent can read the gap, both source folders, the calls and macros of the AXF, and what ran in which recording. It cannot write files, run commands or see another project. An answer is saved only if every file, line, symbol and recording it names exists. It waits for review when its confidence is not high, when its category is one that the harness [cannot prove](#what-the-harness-cannot-prove), or when it is a genuine test gap and there is no tester source to check. An answer with low confidence must say what is missing.

## When it fails

| Message | Do this |
|---|---|
| OpenCode was not found on this PC | Install it or add it to PATH, then restart the harness |
| OpenCode has no valid login | Open OpenCode, sign in, and start again |
| No answer within … minutes | The gap is tried twice, then skipped. Raise the time limit if this repeats |
| Triage stops early | Three gaps in a row had no answer. Check the last message, and try **Gaps at the same time** with 1 |

## Data

The agent sends source code of the gap to the model that OpenCode uses. Only use a model that is approved for this source. Session output stays in the data folder and can contain source text. It is removed with the project.

Code: `scope.py`, `triage.py`, `explain.py`, `agents/`, `gaps.py`, `configuration.py`, [skill](../../skills/triage-agent/SKILL.md).
