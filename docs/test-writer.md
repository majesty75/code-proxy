# Test writer: next stages

**Stage 1 is built**, see [features/test-writer.md](features/test-writer.md). **Everything else here is a proposal and not decided.** [PLAN.md](../PLAN.md) holds the decisions.

Goal: turn a gap with an accepted reason into a test that reaches it. A recording proves it, not the model.

## Stages

| Stage | What | Done when |
|---|---|---|
| 0 | Triage on real gaps, checked by an engineer | The labels **Genuine test gap** and **Load / performance-only** can be trusted |
| 1 | Built: commands for tests that exist, review, and the comparison after the run | Tried on 10 real gaps, and it is known how many a new command closes |
| 2 | Patches as a diff. A person builds and adds the tester to the project | Three new tests are built, pass and reach their gap |
| 3 | The harness builds in a copy and returns errors to the agent | A build error is corrected without a person |
| 4 | Tries again after a miss. Built for commands, see [Loop](features/test-writer.md#loop). Open for new test code | Fewer tries by a person than in stage 3 |

Stage 1 shows whether the agent understands the tester, before a build system is connected. Its answers **Needs a tester feature** show which feature is worth building, such as error injection.

## How the tester works

As described by the user, and not checked against the source by the harness yet:

- A test is a function that gets a list of parameters. One macro line in a header per category registers it: function, optional short name, category.
- A command names the test and its parameters: `NAME?A=1,B=2`. Parameters are not registered.
- The test reads them by name in its body, or with a newer parser class that can also print a help text.
- So a new test is a body in a source file and one line in a header.
- It is built with `make` in WSL on the Windows PC.
- It has no direct access to the device yet, so only a test that exists can inject an error.

## Rules for patches

- The source folder stays read only. A patch is applied to a copy.
- A patch only touches the test folders that the project allows, applies cleanly, and does not change or remove existing tests.
- It adds one body and one macro line, and the new name is not taken.
- A new test checks a result. Reaching a line without a check is not a test.
- No patch is built or recorded without approval. Whether a loop may do that is open.
- If the lines run but the test fails, that goes to a person and never back to the agent, so that it does not weaken the check.

Project setup then also needs the allowed test folders, and from stage 3 the WSL distribution and the `make` command. Search by meaning with bge-m3 comes only if the agent misses tests that exist.

## Open questions

1. **Restoring the device.** A power reset and `tl_init` are the way back. A reset does not undo settings that the device keeps, and it may switch the trace off, so it has to stay outside the recording.
2. **Good examples.** Which tests should a new one copy, and does it use the old or the newer way to read parameters?
3. **Build, stage 3.** The exact `make` command and target, and whether the source is on a Windows drive or inside WSL. The harness would build a copy through `wsl.exe`.
4. **Review.** Who approves a new test, and where does it go: a branch, a patch file or a review tool?
