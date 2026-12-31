# Impact and quality

The page answers three questions: what the harness saves, how good the triage answers are, and whether the harness itself was tested.

Each figure shows the counts behind it. A dash means that the data is missing. Simulated runs never count.

## Engineering impact

| Figure | Definition |
|---|---|
| Est. effort saved | (manual − assisted minutes per gap) × reviewed gaps ÷ 60 |
| Clean captures | Runs that finished and whose hits and misses count, divided by all ended runs. Failed and stopped runs are in the total. Imported runs are not, because the harness did not record them |
| Gaps closed by runs | Gaps that a recording had proven missed and a later run reached completely. *With passing test checks* counts those from runs whose test passed |
| Time to diagnosis | Median time from the start of a run to its first saved finding. It includes the recording, and only runs with triage count. Triage that was started after the run had ended is left out |
| Cost per reviewed gap | Cost of all metered tokens of the project divided by the reviewed gaps |
| New lines per board hour | New lines of the timed runs divided by their board time |
| Repeatability | Reached lines that at least two recordings reached, divided by all reached lines |
| False exclusions | Findings of the agent that said a normal test cannot or need not reach the code, and a later run did, divided by all such findings |

A reviewed gap is one with an accepted or rejected answer of the agent. It counts once, for the run of its first reviewed answer. False exclusions cover the categories init / boot, config-disabled, emulator-only, dead code, test-harness-only, debug, unattributable and unit-test-covered.

### Time

Enter active minutes per reviewed gap for four stages, with and without the harness:

| Stage | Includes |
|---|---|
| Collect evidence | Preparing the recording and gathering what is needed |
| Investigate the cause | Finding out why the code did not run |
| Review the answer | Checking the reason |
| Correct and repeat | Correcting it and repeating work that failed |

Measure comparable gaps. Leave out waiting for the board or the model. The result stays empty until all four stages are filled in, because an empty stage is not a stage that took no time. A negative result is shown as it is.

**First-year capacity** multiplies the saved time by the gaps you expect per year and takes off the hours for onboarding. It is a forecast of time that becomes free, not of money saved.

### Tokens

| Column | Meaning |
|---|---|
| Sessions | Agent sessions with a token receipt, out of all sessions. Retries are sessions of their own |
| Input | New and cached input together |
| Of it cached | The part that was read from the cache. It is not added again |
| Output | Text and reasoning |

Receipts are read from the steps that OpenCode reports, and each step counts once. If a session has no receipt or cannot be read, the total gets a `≥`. The orchestrator and the coverage agent run as code on this PC and use no tokens.

Cost = new input × input price + cached input × cached price + output × output price, per million tokens. Enter the prices of your contract. Without all three, cost stays empty.

**Tokens per gap** on a run divides the tokens of its triage agent by the gaps it classified.

## Triage quality

**Review acceptance** is accepted answers divided by accepted and rejected ones. It shows how useful the answers are to reviewers. It is not accuracy, because the reviewers saw the answer first.

**Independent accuracy** compares the agent with labels that engineers agreed on without seeing its answers. Import them as a JSON file. The file is read in the browser and not uploaded.

```json
[
  { "id": "case-01", "reference": "GENUINE_TEST_GAP", "prediction": "GENUINE_TEST_GAP", "confidence": "high" },
  { "id": "case-02", "reference": "FAULT_INJECTION", "prediction": "DEBUG", "confidence": "low" },
  { "id": "case-03", "reference": "BACKGROUND_IDLE", "prediction": null }
]
```

`reference` is the label of the engineers. The keys of all categories are in `ui/src/lib/categories.json`. `prediction` is the answer of the agent, or `null` if it gave none.

| Figure | Definition |
|---|---|
| Exact accuracy | Correct answers divided by all cases, including missing answers |
| Accuracy when answered | Correct answers divided by cases with an answer |
| High-confidence errors | Wrong answers among those with high confidence. Look at these first |
| Wrong exclusions | “Cannot be tested” answers whose label is another kind of category |
| Accuracy by confidence | Shows whether high confidence is right more often than low |
| Recall per category | Correct answers divided by the cases with that label |

Ranges are 95% Wilson intervals. With 30 cases they are wide: 24 of 30 correct is 80%, with a range of 63% to 90%.

Choose the cases before the agent has run on them, spread over modules and difficulty. Two engineers label each case without seeing the agent's answer, and settle differences before they see it. Keep cases that were used to tune the skill out of the comparison.

## Software checks

The results of the harness's own tests, recorded with

```sh
uv run python tools/record_checks.py
```

The page shows each suite and test, when they ran and for which commit. The tests use stand-ins for the board, TRACE32 and OpenCode, so they say nothing about the hardware or about the quality of an answer. **Readiness of this project** lists what the project still needs before a run.

Code: `insights/operations.py`, `insights/usage.py`, `insights/project.py`, `ui/src/features/insights`.
