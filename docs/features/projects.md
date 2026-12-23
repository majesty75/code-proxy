# Projects and setup

A project is one product. It owns its source folders, AXF files, cores, drivers, testers, recording settings, agent settings, runs and coverage. Two projects never share coverage, even with the same AXF.

[Prerequisites](../prerequisites.md) lists the files, tools and hardware a project needs.

## Create a project

Enter a name and the firmware source folder on the Projects page. A new project starts without cores. Add the ones this product has under **General**. You can also copy the cores and recording settings of the newest project. CMM scripts are never copied, because they belong to a product.

## General

| Setting | Meaning |
|---|---|
| Firmware source | Root folder of the source that the AXF files were built from. It is read in place |
| Tester source | Optional. Without it, the triage agent cannot know which tests exist |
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
3. Compare the source files named in the AXF with the source folder. A low match means that the wrong folder was chosen.

Use **Rebuild index** after changing source files in place. If preparation fails, the page says why, and setup stays usable. Coverage only needs the AXF, so it works without a source index.

The search on this page is the same one that the triage agent uses. It finds whole names and their parts, so `unmap region` finds `MTM_UnmapRegion`.

## Recording

| Setting | Default | Meaning |
|---|---|---|
| Export format | XML | JSON is written in addition to XML. Coverage always comes from the XML |
| Timeout | 180 minutes | 0 means no timeout |
| Artifact folder | Data folder | Where the files of each run go |
| Raw trace | On | Keeps the recording itself. It can take many gigabytes |

## Agents

See [Triage policy](triage.md) and [Summaries](summaries.md#summary-agent).

## Rules

- Settings cannot change during a run or triage job of the same project. The page says what is busy.
- A run keeps the inputs it started with. Editing the project later does not change it.
- Every setting is checked again on the server when a run starts.
- Removing a project removes its runs, coverage, findings and agent sessions from the harness. The source folders and the files in run folders stay on disk. Export the reports you need first.

Code: `api/projects.py`, `projects.py`, `sources.py`, `axf.py`, `configuration.py`, `ui/src/features/projects`.
