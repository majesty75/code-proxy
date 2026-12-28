# Test writer

The test writer takes a gap with an accepted reason and proposes a test that reaches it. Today it only proposes commands for tests that exist. A person approves and records each one, and the recording shows whether the lines ran. New test code is [planned](../test-writer.md).

It was tested with stand-ins only, not with a real model, tester source or board.

## Set it up

1. **Project setup → General:** choose the **Tester source** folder.
2. **Project setup → Agents → Test writer agent:** enter the **Test registration macro**, only its name. The harness finds tests by lines of the form `MACRO(Function, "SHORT", "{Category}")`.
3. **Test writer → Existing tests:** check that the list is right.

| Setting | Default | Meaning |
|---|---|---|
| Test registration macro | Empty | Without it, no test is known and the agent cannot start |
| Minutes per proposal | 20 | After that, the agent ends without a proposal |

The model is the one of the [triage policy](triage.md).

**Parameters** are the names that the code of a test asks for, also in helpers that get the list. **The list may be incomplete** means that the code asks for some in a way the harness does not understand.

## From a gap to a result

1. In **Gap review**, accept the reason of a gap, or choose one yourself.
2. Choose **Propose a test**. The button is only there for the categories below.
3. On **Test writer**, read the command, why it should work, the warnings and the evidence. Correct the command if needed, then **Approve** or **Reject** it.
4. **Fill in test run** opens **New test run** with the command. Start it there. The command cannot be changed at this point, because the result counts for what was approved.
5. After the run, the proposal shows what happened. **Record again** confirms a gap that was reached.

| Category | Test writer |
|---|---|
| Missing host test, Needs a device state, Background work | Yes |
| Error handling | Yes, but only with a test that already injects the error |
| All others | No |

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
- Tests that write the RPMB key, set permanent write protection, lock or write the configuration, or switch off firmware updates are refused by their names and parameters. The same words in the code of a test are a warning. **A list of words can miss one, so read the test before you approve it.**
- There is one open proposal per gap, and three tries at most. A command that was tried is not proposed again.
- The command starts like the last one of the project, so the path and options stay the same.

Restoring the device after a test is not solved yet. Do it by hand if a test needs it.

Code: `testwriter.py`, `testlist.py`, `api/tests.py`, `ui/src/features/tests`, [skill](../../skills/test-writer-agent/SKILL.md).
