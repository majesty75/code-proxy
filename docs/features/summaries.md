# Summaries

Every run gets a summary, and every project has one across its runs. Code calculates all figures. If the summary agent is on, it puts the result of a run into plain words.

## Run summary

| Part | Content |
|---|---|
| Findings | Outcome, what changed, what is still at risk, and what to do next |
| Coverage of this core | Lines reached after this run, divided by all lines of the core |
| Before and after | Lines reached before, new in this run, and not reached |
| Run validation | Trace errors, test checks, and how the coverage may be used |
| Findings and evidence | Up to five gaps that this run reached (`R1`, `R2`, …) and up to five that are left (`G1`, `G2`, …), the most important first. Each links to its lines |
| Remaining gaps | Gaps and lines per category, with importance and the next step |

**Gaps closed** counts gaps that were proven missed by an earlier complete recording and whose lines all ran in this run. Lines that nobody had measured before are new lines, not closed gaps. The first recording of a core therefore closes none.

A failed run, or one whose coverage was not merged, gets a summary without coverage claims. A simulated run says that it is simulated.

## Summary agent

After a finished recording, the agent gets the calculated facts and the evidence rows. It gets no source code. It writes a headline, a sentence or two per evidence row, the remaining risk and the next step.

The harness refuses a text when it

- contains a number that is not in the facts,
- refers to evidence that this run does not have,
- claims that something was fixed, resolved, prevented or guaranteed, or
- is too long or incomplete.

The agent can correct a refused text within its time limit. If there is still no valid text, OpenCode is missing or the sign-in has expired, the calculated summary is shown with the reason. The recording and its coverage are never affected.

The checks cover numbers, references and some words. They do not judge the reasoning, so read the text as a suggestion and follow its links.

Switch the agent on or off under **Project setup → Agents**. It is on by default, with a limit of 5 minutes per summary, and uses the model of the triage agent. Its tokens are listed separately under **Usage & effort**.

## Project summary

| Part | Content |
|---|---|
| Overview text | Runs, coverage reached, recent change, failures and open work. Calculated, without a model |
| Cumulative coverage | Lines reached after each recording. Shared images count once |
| Runs by core | Attempts and results per core |
| Run comparison | The latest 30 runs next to the 30 before them and all runs |
| Follow-up | Failed attempts, pending reviews and cores without a recording, each with a link |

The project summary covers the AXF files that are set now. Runs of an earlier AXF stay in the history, but do not count towards its coverage. Without a recording it says so, and does not show 0%.

## What a summary may claim

| Claim | Needs |
|---|---|
| This path ran | A hit in the recording |
| This path was tested | A hit in a run whose test checks passed |
| This behaviour is verified | A check in the test that would fail otherwise. The harness does not know this |
| A defect was fixed | A reproduced failure, a change, and a passing test for it. The harness does not know this |

Code: `insights/summary.py`, `insights/evidence.py`, `narrator.py`, `agents/`, `insights/project.py`, `ui/src/features/runs/Summary.tsx`, `ui/src/features/insights/Overview.tsx`, [skill](../../skills/summary-agent/SKILL.md).
