# Triage policy

The triage agent reads the source around a missed region and says why no test reached it. The policy under **Project setup → Agents** controls which answers it may give and how they are ranked.

## Settings

| Setting | Default | Meaning |
|---|---|---|
| Model | Empty | Model name for OpenCode. Empty uses its default. All agents use this model |
| Minutes per gap | 10 | After that, the attempt ends |
| Run triage after a clean capture | Off | Explains gaps after a complete recording without errors |
| Gaps per run | 10 | How many gaps one run explains at most |
| Allowed categories | All | Applies to new answers. `Reason unknown` cannot be switched off, because the agent must be able to say so |

## Categories

| Category | What to do next |
|---|---|
| Missing host test | Write a test |
| Needs a device state | Add setup steps, such as filling the device |
| Background work | Add idle time or load |
| Test should have reached it | Check the test and the trace |
| Error handling | Inject the error |
| Power loss or boot | Use a separate method. Attaching after boot cannot record it |
| Hardware or NAND variant | Run on that hardware |
| Possibly dead code | Ask the code owner |
| Reason unknown | An engineer looks at it |

Three more states come from the harness and not from the agent: the core was not recorded, there is no complete recording, or an overlay is unclear. The agent does not explain these lines, because they are not proven misses. A person can use any category, including one that is switched off for the agent.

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

All ratings start at 0. Until you set them, importance says nothing.

## Run it

Choose **Explain gaps** on the Coverage page for the first gaps, as many as **Gaps per run** says, or **Explain function** for one function. Each gap gets a new session. The page shows what the agent is doing and has a Stop button. Findings are saved one by one, so stopping loses nothing.

A rejected gap is not asked again unless you start triage for its function.

The agent can read the gap, both source folders, the calls and macros of the AXF, and what ran in which recording. It cannot write files, run commands or see another project. An answer is saved only if every file, line, symbol and recording it names exists. It waits for review when its confidence is not high, when it says that the reason is unknown, that the code may be dead or that a test should have reached it, or when it blames a missing test and there is no tester source to check.

## When it fails

| Message | Do this |
|---|---|
| OpenCode was not found on this PC | Install it or add it to PATH, then restart the harness |
| OpenCode has no valid login | Open OpenCode, sign in, and start again |
| No answer within … minutes | The gap is tried twice, then skipped. Raise the time limit if this repeats |
| Triage stops early | Three gaps in a row had no answer. Check the last message |

## Data

The agent sends source code of the gap to the model that OpenCode uses. Only use a model that is approved for this source. Session output stays in the data folder and can contain source text. It is removed with the project.

Code: `triage.py`, `explain.py`, `agents/`, `gaps.py`, `configuration.py`, [skill](../../skills/triage-agent/SKILL.md).
