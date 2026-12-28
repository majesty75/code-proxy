# Projects and setup

A project is one product. It owns its source folders, AXF files, cores, drivers, testers, recording settings, agent settings, runs and coverage. Two projects never share coverage, even with the same AXF.

[Prerequisites](../prerequisites.md) lists the files, tools and hardware a project needs.

## Create a project

Enter a name and the firmware source folder on the Projects page. A new project starts without cores. Add the ones this product has under **General**. You can also copy the cores and recording settings of the newest project. CMM scripts are never copied, because they belong to a product.

## General

| Setting | Meaning |
|---|---|
| Firmware source | Root folder of the source that the AXF files were built from. It is read in place |
| Tester source | Optional. Without it, the triage agent cannot know which tests exist, and the test writer cannot start |
| Core ID | Name of a core in this project, such as `H0`. Letters, digits, `_` and `-`, up to 48 characters |
| Image key | Name of the image the core executes. Cores with the same key share one AXF and get a merged view |
| CMM path | TRACE32 script that attaches to the core and sets up the trace. It stays in place, because it can call other scripts next to it |
| Launch command, port | How to start PowerView for this core, and its Remote API port |

A shared image needs a name of its own. For example, `H0` and `H1` can share the image `H`, but not an image called `H0`. Older projects keep their mapping of H0 and H1 to H, F to F and M to M.

Removing a core keeps its earlier runs and recordings. They stay in the run history with the core they used.

## Images and files

Add one AXF per image, then the drivers and testers. The harness copies them, stores them by hash and never changes them. After an upload it prepares the project in the background:

1. Index the functions of both source folders for search.
2. Read the symbols, lines and overlays of each AXF.
3. Read which functions call each other, which tables hold their addresses, and the active macros.
4. Compare the source files named in the AXF with the source folder. A low match means that the wrong folder was chosen.

Use **Rebuild index** after changing source files in place. If preparation fails, the page says why, and setup stays usable. Coverage only needs the AXF, so it works without a source index.

**Source search** under General asks the same questions as the triage agent:

| Search for | Finds |
|---|---|
| Words | Whole names and their parts, so `unmap region` finds `MTM_UnmapRegion` |
| Pattern | Every line that matches a regular expression |
| Function | Its source, callers, tables that hold it, what it calls, and what of that ran |
| Variable, macro or type | Its definition, the value of a macro in the build, and who writes, tests or reads it |

**Code map** under each AXF shows what was read from it, and what could not be read. **Find functions without a caller** lists functions without a known way in. Without a recording it checks the whole AXF, so entry points, interrupts and unused code are listed too. With a recording it checks only what ran. [Agents](../agents.md#source-retrieval) explains how to read it.

## Recording

| Setting | Default | Meaning |
|---|---|---|
| Export format | XML | JSON is written in addition to XML. Coverage always comes from the XML |
| Timeout | 180 minutes | 0 means no timeout |
| Artifact folder | Data folder | Where the files of each run go |
| Raw trace | On | Keeps the recording itself. It can take many gigabytes |
| FIFO check | On | Off lets the test start although the burst check found FIFO overflows. Such a recording only adds hits and proves no miss. Flow errors still end the run |

## Agents

See [Triage policy](triage.md), [Summaries](summaries.md#summary-agent) and [Test writer](test-writer.md#set-it-up).

**Indirect calls** shows how many calls through pointers the source has, and for how many the harness finds a possible target by itself. **Find rules** starts the link agent. It describes how the firmware calls functions without naming them, for example through a command table or an overlay loader.

| State of a rule | Effect |
|---|---|
| To confirm | None. Read the sentence, the place in the source and the examples first |
| Confirmed | Its links appear in **Source search** and in the tools of the triage agent, with the proof `rule` |
| Rejected | None. The agent does not propose it again |

A decision can be changed at any time. The agent uses the model of the triage policy and stops after an hour. It works without a recording, but recordings help it, because they show functions that ran without a known way in.

## Rules

- Settings cannot change during a run or triage job of the same project. The page says what is busy.
- A run keeps the inputs it started with. Editing the project later does not change it.
- Every setting is checked again on the server when a run starts.
- Deleting a project, on the **Projects** page or at the end of **General**, removes its runs, coverage, findings, uploaded files and agent sessions. An option also deletes the files in its run folders. The source folders always stay. Export the reports you need first.

Code: `api/projects.py`, `api/code.py`, `projects.py`, `sources.py`, `codemap.py`, `relations.py`, `codebase.py`, `linker.py`, `axf.py`, `configuration.py`, `ui/src/features/projects`.
