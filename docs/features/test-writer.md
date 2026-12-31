# Test writer

The test writer takes a gap with an accepted reason and proposes a test that reaches it. Today it only proposes commands for tests that exist. A person approves and records each one, or starts a [loop](#loop) that does both for one gap. The recording shows whether the lines ran. New test code is [planned](../test-writer.md).

It was tested with stand-ins only, not with a real model, tester source or board.

## Set it up

1. **Project setup → General:** choose the **Tester source** folder.
2. **Project setup → Agents → Test writer agent:** enter the **Test registration macro**, only its name. The harness finds tests by lines of the form `MACRO(Function, "SHORT", "{Category}")`.
3. **Test writer → Existing tests:** check that the list is right.

| Setting | Default | Meaning |
|---|---|---|
| Test registration macro | Empty | Without it, no test is known and the agent cannot start |
| Minutes per proposal | 20 | After that, the agent ends without a proposal |
| Tries per gap | 3 | Proposals for the same lines, by the loop and by hand together, 10 at most |

The model is the one of the [triage policy](triage.md).

**Parameters** are the names that the code of a test asks for, also in helpers that get the list. **The list may be incomplete** means that the code asks for some in a way the harness does not understand.

## From a gap to a result

1. In **Gap review**, accept the reason of a gap, or choose one yourself.
2. On **Test writer → Next targets**, choose **Propose a test** for the gap at the top. The button is also at the gap itself.
3. Under **Proposals**, read the command, why it should work, the warnings and the evidence. Correct the command if needed, then **Approve** or **Reject** it.
4. **Fill in test run** opens **New test run** with the command. Start it there. The command cannot be changed at this point, because the result counts for what was approved.
5. After the run, the proposal shows what happened. **Record again** confirms a gap that was reached.

| Category | Test writer |
|---|---|
| Genuine test gap, Load / performance-only, Background / idle code | Yes |
| Fault-injection-required | Yes, but only with a test that already injects the error |
| All others | No |

### Next targets

The list holds every gap with a reason that a person accepted or chose, and that a test can help with, on all cores. A gap leaves it while a proposal is open, after the last try, and when its lines ran.

The order is fixed: first the [importance](triage.md#importance) of the category, then the area, then the number of lines. Select a column header for another order. The page also says how many more gaps wait for a review of their reason.

## Loop

A loop works on one gap until all of its lines ran:

1. The agent proposes a command.
2. The harness approves it, starts a normal test run and merges its coverage with all earlier recordings.
3. It looks up the lines of the gap in the combined coverage. If some did not run, the agent gets the result and tries another command. If a part ran, it goes on with the rest, under the reason that was accepted for the whole gap.

Choose **Start loop** on **Next targets**, or **Start test loop** at the gap. The dialog shows the board, the files and the number of tries. They are the ones of the last **New test run**, and stay the same until the loop ends. **Starting the loop approves its recordings. Nobody reads the commands first.**

| It ends when | Then |
|---|---|
| Every line of the gap ran | The gap is closed. One recording is enough. Record it again to confirm it |
| The tries are used up | A person looks at the gap |
| No test that exists can do it | The proposal says what is missing |
| The code of the test suggests a change for good, or something must be prepared first | The proposal waits for a review. Nothing was recorded |
| Lines of the gap ran, but the test failed | A person looks at the run. This can be a firmware error |
| The recording failed or was not complete | It proves no miss, so another command would be a guess |
| **Stop** | A recording that runs is ended as with its own Stop button, and what it reached is kept |

- Automatic triage is skipped for the runs of a loop.
- No other run can start while the loop records. If one runs when the loop wants to record, the loop ends.
- A loop does not go on after the harness was closed. Its proposals and runs are kept.
- The loop runs `tl_init` before each recording, as every run does. It does not reset the device or undo what a test changed.

## Answers

| Answer | Meaning |
|---|---|
| Existing test | A command to review |
| Needs a new test | The tester can send what is needed, but no test does it |
| Needs a tester feature | The tester cannot do it yet, such as injecting an error |
| No host test | Nothing a host sends reaches it. Check the reason of the gap |

The last three say what is missing. Reject one to let the agent try again.

## Results

| Result | Meaning |
|---|---|
| Reached twice | Two recordings ran all lines, and the test passed. The gap is closed |
| Reached once | One recording did. Record it again |
| Reached, test failed | The lines ran, but the test failed. This can be a firmware error |
| Partly reached | Some lines ran. The others are a new gap and need their own reason |
| Not reached | A complete recording without these lines |
| Not proven | The recording was not complete, so it proves no miss |
| Recording failed | The run ended without coverage |
| Simulated only | A demo run. It proves nothing |

The result is calculated from the recordings each time. Deleting a run takes its result back.

## What code enforces

- The agent has no shell, no board and no write access. The harness builds the command from a test name and parameters. A value may only have letters, digits and `. : + - _`.
- The test must exist, and every file, line, symbol and recording in the evidence too.
- A parameter that the test does not seem to read is sent back once. After that it is a warning for the reviewer.
- Tests that write the RPMB key, set permanent write protection, lock or write the configuration, or switch off firmware updates are refused by their names and parameters. The same words in the code of a test are a warning. **A list of words can miss one, so read the test before you approve it, and before you start a loop on a gap that such a test could reach.**
- There is one open proposal per gap, and a limit of tries. A command that was tried is not proposed again.
- The command starts like the last one of the project, so the path and options stay the same.

Restoring the device after a test is not solved yet. Do it by hand if a test needs it.

Code: `testwriter.py`, `testlist.py`, `api/tests.py`, `ui/src/features/tests`, [skill](../../skills/test-writer-agent/SKILL.md).
