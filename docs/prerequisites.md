# Prerequisites

What has to be in place before the harness can record coverage on a real board. Work through the sections in order, then use the [checklist](#checklist) at the end.

## What you need for what

| To do this | You need |
|---|---|
| Try the harness with simulated runs (`--demo`) | [Software](#software) without ADB, TRACE32 and OpenCode, and any folder with C or C++ files |
| Import and review coverage recorded elsewhere | The same, plus the [project files](#project-files): source and AXF |
| Record coverage on a board | Everything on this page except [OpenCode](#agents) |
| Explain gaps and word the summaries | OpenCode with an approved model, and the tester source |

## One PC for everything

The harness must run on the Windows PC that the hardware is connected to. It cannot control a board or a TRACE32 on another PC. This PC needs all of the following:

- The PowerDebug and PowerTrace connection
- The ADB connection to the board
- TRACE32 PowerView
- The firmware source, the tester source, the AXF files and the CMM scripts

TRACE32 writes its exports to the harness folders and reads the source by path, so both have to see the same files.

| Requirement | Reason |
|---|---|
| 64-bit Windows | The harness finds and closes old PowerView windows only on Windows. TRACE32 needs a 64-bit PC to stream long recordings. macOS and Linux are enough for the demo, imports and development |
| Free disk space for recordings | See [Disk space](#disk-space) |
| No sleep, hibernation or automatic restart | A run can take hours, and the harness does not keep the PC awake |
| One Windows user for the harness and TRACE32 | The harness has to be able to close PowerView |
| TCP port 8737 free | The page of the harness. `--port` selects another one |
| One free TCP port for TRACE32 | 20000 by default, set per core. A run stops if another program uses it |

The page is only served to this PC, at `127.0.0.1`. You cannot open it from another one.

## Hardware

| Part | Requirement |
|---|---|
| Lauterbach PowerDebug | Connected to this PC and to the debug port of the board |
| Lauterbach PowerTrace | Connected to PowerDebug, with a trace probe that fits the ETM trace port of the board |
| TRACE32 licenses | Debugging and trace for the core you record |
| Board | Powered, with the debug port, the trace port and ADB all connected |
| Firmware | Running on the board, and built from exactly the AXF you add to the project |

The core must execute code while the trace is checked. A core that sleeps delivers too few records.

Use a board whose data you can lose. Every run initialises the device with `tl_init` before your test, and tests can write to it.

One PC controls one board at a time. Reserve the board for the whole run, because nobody else can use it over ADB or TRACE32 in the meantime.

## Board and ADB

| Requirement | Reason |
|---|---|
| `adb devices` lists the board as `device` | `unauthorized` means that USB debugging has to be allowed on the board. `offline` boards cannot be used |
| A serial number of its own | ADB picks the board by serial. Two boards with the same serial are refused |
| `adb root` works | Loading the driver needs root |
| `/data` is writable, has free space and may execute programs | The driver and the tester are copied there, and the tester runs there |
| The shell has `id`, `lsmod`, `insmod`, `rmmod`, `chmod`, `pidof` and `kill` | The harness uses them to load the driver and to end the tester |

Other boards can stay connected. Every command names the chosen serial.

## TRACE32

| Requirement | Details |
|---|---|
| PowerView version | Software build 126615 or newer, which the Remote API library needs. The XML and JSON exports are known to work with R.2023.09 |
| Remote API over TCP | The launch command must switch it on, see below |
| A launch command per core | Starts PowerView with your configuration file. PowerView must answer within 2 minutes |
| A CMM script per core | See [CMM script](#cmm-script) |

Switch on the Remote API in the launch command:

```text
C:\T32\bin\windows64\t32marm.exe -c C:\T32\config.t32 --t32-api-rcl=TCP:20000
```

or in the TRACE32 configuration file, as a block with an empty line before and after it:

```text
RCL=NETTCP
PORT=20000
```

The port must be the one in **Project setup** for this core.

> **Save your work in TRACE32 first.** Every run closes all PowerView windows on this PC, including those that the harness did not start.

### CMM script

The script of a core must do the following without help:

1. Attach to the running core. It must not leave the core down.
2. Set up ETM, the trace port and PowerTrace. Use STREAM mode for recordings that do not fit into the trace memory.
3. Load the symbols of the same AXF that is in the project.
4. Load the program code into the TRACE32 virtual memory. The trace is checked while the core runs, and TRACE32 then may not be able to read the code from the board. `/PlusVM` also writes to the target, so do not use it where the firmware must stay untouched. `/VM` only fills the virtual memory.
5. Load the symbols with their source paths. They may be those of the build PC. The harness then points TRACE32 to the firmware source folder of the project.

It must not:

- Run `Trace.Arm`. The harness does that.
- Open a dialog or wait for input. A run stops when the script takes longer than 10 minutes.

The script runs in its own folder and can call other scripts next to it. Keep them together, because the harness does not copy them.

## Project files

| File | Needed for | Requirement |
|---|---|---|
| Firmware source folder | Every project | The exact revision that the AXF was built from. Read in place and never changed |
| AXF, one per image | Recording and import | The final build that runs on the board, not stripped: with symbols and DWARF line information. Cores that run the same image share one |
| Driver (`.ko`) | Recording | Built for the kernel of the board. It must appear as `ufsstor` in `lsmod` |
| Tester binary | Recording | Runs on the board. `-i tl_init` must print `PASSED` within 5 minutes |
| Tester source folder | Triage | The harness records without it, but the triage agent then cannot tell which tests exist |
| CMM script and launch command, per core | Recording | See [TRACE32](#trace32) |
| Test command | Every run | Starts the chosen tester as `./<file name>`, in `/data`. It must end by itself and need no input |

The harness copies the AXF files, drivers and testers. The source folders and CMM scripts stay where they are, so do not move or change them during a run.

An AXF from another build gives flow errors or wrong lines. After you add one, **Project setup** shows how many of its source files were found in the source folder. A low number means that the folder is the wrong one or has another revision.

## Software

| Software | Version | Needed for |
|---|---|---|
| [uv](https://docs.astral.sh/uv/) | Current | Installs the Python packages, and Python itself if it is missing |
| Python | 3.12 or newer | The harness |
| Node.js with npm | 24 | Building the page. Not needed with a finished package |
| Microsoft Edge WebView2 Runtime | Current | The desktop window. Most Windows PCs have it. Without it, start with `--browser` |
| Current browser | | Only with `--browser` |
| ADB (Android SDK Platform Tools) | Current | Recording. `adb` must be on `PATH` |
| TRACE32 PowerView | See [TRACE32](#trace32) | Recording |
| OpenCode | 2.x | The agents. `opencode` must be on `PATH` |

Restart the harness after a change to `PATH`.

The installation downloads packages from PyPI and npm, so the PC needs internet access or an internal mirror once. After that, only the agents use the network. [README](../README.md#run-locally) has the commands.

## Agents

Recording, coverage and the calculated summaries work without this section.

| Requirement | Details |
|---|---|
| OpenCode is signed in | Open it once and sign in with the Windows user that runs the harness |
| The model can call tools | The agents read the source and save their answers only through tools |
| The PC can reach the model | Including VPN or proxy, if your network needs them |
| The model is approved for the firmware source | The triage agent sends parts of the firmware and tester source to it |

## Disk space

Nothing checks the free space before a run. A full disk ends the recording early, and then only its hits count.

| Location | What grows there |
|---|---|
| Temporary folder of TRACE32 | The recording itself in STREAM mode, unless the CMM script sets another file with `Trace.STREAMFILE` |
| Artifact folder of the project | Logs and exports, about 20 MB per export for a large image. With **Raw trace** on, also a copy of the recording, which can take many gigabytes |
| Data folder, `~/.coverage-harness` | Database, copies of the AXF files, source index and compressed exports |

With STREAM mode and **Raw trace** on, a recording needs its space twice. There is no measured size per hour yet. Do a short run, look at the size of `trace.sad`, and estimate the long one from it.

Use a fast local disk. TRACE32 loses trace data in STREAM mode when the PC cannot keep up.

## Access and confidentiality

- The source, the AXF files and the data folder are confidential. The data folder can contain source text from agent sessions.
- Everyone who can use the Windows account can use the harness. It has no accounts of its own.
- The harness only reads the source folders. An account without write access to them, or a read-only copy, is an extra safeguard.

## Checklist

Run these in PowerShell. Replace `SERIAL` with the serial number of the board.

| Check | Expected |
|---|---|
| `uv --version` | A version number |
| `node --version` | `v24` or newer. Skip it with a finished package |
| `adb devices -l` | The board, with the state `device` |
| `adb -s SERIAL root`, then `adb -s SERIAL shell id -u` | `0` |
| `adb -s SERIAL shell df /data` | Enough space for the driver and the tester |
| `opencode --version` | `2.` and more. Only for the agents |

Then by hand, once per core:

1. Start PowerView with the launch command and run the CMM script. It finishes without a dialog or an error, and the core runs.
2. Record for a second and open `Trace.List`. It shows source code, no `FLOWERROR` and no `FIFOFULL`.
3. Enter `PRINT SOFTWARE.BUILD()`. The number is 126615 or higher.
4. Load the driver and run the tester on the board with `-i tl_init`. It prints `PASSED`.

Now create the project and choose a core, the board, the driver and the tester. **Preflight** on the page for a new run lists what is still missing. It checks the files, the settings and the ADB connection. The hardware, the CMM script and the trace are checked when the run starts, before the test.

Start with a test of one or two minutes. This version has not been run on a real board or on Windows yet. [Architecture](architecture.md#not-confirmed-yet) and [PLAN.md](../PLAN.md#first-test-on-the-lab-pc) list what to look at.
