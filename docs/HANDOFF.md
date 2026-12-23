# UFS firmware coverage agent — engineering handoff

**Last updated 15 December 2026 · Internal working document · Project `code-proxy` · Branch `flash-insights`**

<details>
<summary>Table of contents</summary>

- [1. Start here](#1-start-here)
- [2. Scope and decisions to carry forward](#2-scope-and-decisions-to-carry-forward)
- [3. System architecture and responsibilities](#3-system-architecture-and-responsibilities)
- [4. Hardware, builds and executable ownership](#4-hardware-builds-and-executable-ownership)
- [5. Firmware navigation and feature discovery](#5-firmware-navigation-and-feature-discovery)
- [6. Overlay model and why the decoder matters](#6-overlay-model-and-why-the-decoder-matters)
- [7. Lab experiment A — F-core baseline and export](#7-lab-experiment-a--f-core-baseline-and-export)
- [8. Lab experiments B–D — H0, H1 and M](#8-lab-experiments-bd--h0-h1-and-m)
- [9. Power behavior and lost observability](#9-power-behavior-and-lost-observability)
- [10. Coverage data model and accounting](#10-coverage-data-model-and-accounting)
- [11. Gap investigation and model behavior](#11-gap-investigation-and-model-behavior)
- [12. Phase 2 — Test generation and verification](#12-phase-2--test-generation-and-verification)
- [13. Implementation sequence and acceptance tests](#13-implementation-sequence-and-acceptance-tests)
- [14. Competition and pilot measurement plan](#14-competition-and-pilot-measurement-plan)
- [15. Outstanding decisions and prompts for the internal environment](#15-outstanding-decisions-and-prompts-for-the-internal-environment)
- [16. Technical references](#16-technical-references)

</details>

## 1. Start here

Build an on-premises agent that uses the existing Linux UFS tester and Lauterbach PowerTrace/TRACE32 PowerView to discover which parts of a specific firmware release the suite exercises. Produce an auditable explanation for each important gap. In Phase 2, extend existing tester cases and use a new hardware trace plus a functional check to decide whether the experiment succeeded.

**First deliverable** — For one frozen release, import one F-core runtime recording and its matching symbols, reproduce the line coverage of a small, independently reviewed function set, then explain one real uncovered region with source evidence. Repeat the import without changing the result. Run this offline first if a saved recording or coverage export is available.

**State at handoff** — The target repository was empty and had no commits when this document was prepared. This is a design and knowledge transfer. The production source, binaries, board connection, existing CMM scripts, trace recordings, tester invocation and model endpoint have not been provisioned here. No hardware experiment, importer or agent implementation has been validated in this repository. A separate preliminary presentation exists. Its proposed numbers are not measurements.

### Reading paths

- For the next engineer, start with sections 2–4, then build the F-core pilot in sections 7 and 13.
- For the lab owner, run the checks in sections 7–9 and return the evidence listed there.
- For the source analysis owner, use the release-specific anchors in sections 4–6 and the prompts in section 15.
- For coverage review and the competition, use sections 10–12 and 14. Keep the uncertainty and exclusions visible.

### Provenance and confidence

| Label | Meaning |
|---|---|
| Agreed | Explicit user requirement or decision in the design discussions |
| Reported | Finding from the internal source agent or the user's lab observations, transcribed here for continuity. Recheck against the target release |
| Documented | Capability described by Lauterbach. The local product version, license and board can affect availability |
| Proposed | Implementation choice or experiment that can be revised after the pilot |
| Open | Evidence still needed before making the corresponding claim |

The internal reviews were done against a Windows source tree rooted at `C:\source`, mostly under `01_SRC`. Source paths and line numbers below are search anchors from those reports. The original source and AXFs were not independently inspected here. Build-specific findings outrank guesses from the early brainstorming. A new build requires a new inventory.

**Project history** — The [preliminary competition deck](ETM_Coverage_Agent_Loop.pptx) predates the second source investigation. Where the deck and this document disagree, this document takes precedence.

## 2. Scope and decisions to carry forward

| Topic | Decision or constraint |
|---|---|
| Primary objective | Suite-wide firmware and feature gaps for a selected product. Per-test observations support attribution, replay and test selection |
| Phase 1 | Executable **source-line coverage** is required. Function summaries are useful for navigation. Preserve partial execution and inline context. Add systematic branch coverage later |
| Phase 2 | Generate or modify C++ tester cases, compile, deploy through ADB, execute, remeasure and verify the intended behavior |
| Firmware | Bare-metal multicore Cortex-M7, predominantly optimized C++. No firmware rebuild, instrumentation or new firmware hooks inside the loop |
| Product variants | Pin the exact build. Simulator, FPGA, IFP and other variants get separate inventories and results |
| Hardware | PowerTrace plus PowerView, one recorded physical core at a time. Multi-hour streaming works. Offline processing can be expensive. Per-core FIFO problems are infrequent, never assumed absent |
| Visibility | Instruction flow, functions, call hierarchy, counts, timestamps, source lines and branch information are available in PowerView. No data trace, reliable live firmware variable reads or targeted operation trigger in the current workflow |
| Device state | Fresh initialization is available. Exact free blocks, mapping, wear, GC and scheduler state cannot be restored on demand |
| Tester | Hundreds of existing C++ cases. Linux userspace tester plus separately loaded kernel driver on a custom board. A single case can run by name via ADB. Some runs take hours |
| AI environment | Keep proprietary source, logs, traces and embeddings internal. An in-house model works through OpenCode. Endpoint, automation, context limits and tool reliability are open |
| Scope boundary | H, F and M firmware are in scope. N is excluded. Code from shared FIL sources which is actually linked into H, F or M remains in scope |
| Attribution | Keep host-driven, vendor-injected and debugger-forced evidence separate. Ordinary host-driven coverage is the primary measure |
| Power | Preserve which events actually occurred. Notification-only, reboot, power loss, warm wake and debugger reset have different semantics |

**Critical distinction** — The same test can execute different internal paths on different runs. A hit means the code executed in the observed interval. It does not establish that a particular UPIU caused the execution or that the feature worked correctly. Absence in an incomplete trace tells us little about the firmware.

### Decisions that supersede the initial sketch

1. H is one logical image with at least two relevant physical execution contexts. A complete H0, H1, F, M matrix costs up to four planned captures per case before retries. H1 remains an observability question. A three-context pilot can proceed with its limitation declared.
2. Use the union of valid suite observations against the selected build. Predicting every function a long test must execute is unnecessary for the first release.
3. A source function absent from a compiled image needs build analysis. An emitted function missing from trace needs measurement and reachability analysis. Keep these queues separate.
4. Avoid multiplying every exploratory test by four. Record the target context first, then fill missing cells when the campaign calls for them.
5. Prefer the F runtime path for the first end-to-end measurement. H0 and M introduce reused instruction addresses. H1 introduces a separate capture-quality risk.

## 3. System architecture and responsibilities

```text
Once per release, inside the approved environment
  final AXFs + scatter files + build metadata + source revision
               |                               |
        executable inventory          C++ and configuration index
               +---------------+---------------+
                               |
                 mappings, dispatch, IPC, feature roots
                               |
Per campaign                   v
  test catalog ----> persistent orchestrator <---- internal model and code search
                            |         |
                       ADB adapter    TRACE32 adapter / existing CMM
                            |         |
                         test board + PowerTrace
                                  |
                 run manifest + tester result + trace health
                                  |
                 coverage import, mapping and quality checks
                                  |
              per-run evidence -> suite union -> ranked gaps
                                                  |
                          Phase 1 report <--------+
                                                  |
               Phase 2 test proposal -> review/build -> run again
```

### Division of work

| Component | Owns | Failure behavior |
|---|---|---|
| Release indexer | Identity, executable ranges, DWARF lines, inline instances, region ownership and configuration | Flag unknown mappings and produce a discrepancy report |
| Tester adapter | Named test, parameters, binary hash, board identity, timestamps, outcome and logs | Distinguish infrastructure failure, timeout, failed assertion and incomplete run |
| TRACE32 adapter | Existing CMM invocation, core selection, symbol setup, capture, stop, processing completion, export and health | Preserve diagnostics and isolate incomplete captures |
| Coverage engine | Deterministic mapping, de-duplication, set union, percentages, comparisons and evidence links | Reject incompatible builds and unsupported granularity |
| Source retrieval | Exact symbols, files, source spans, definitions, call sites, predicates and similar tests | Return ambiguity and provenance with each match |
| Internal model | Investigate small source slices, explain likely causes, rank hypotheses and propose tester changes | Return unknown when evidence is insufficient |
| Orchestrator | Scheduler, lab resource ownership, durable state, retry limits, checkpoints and audit | Resume after interruption without rerunning a completed test |
| Reviewer | Resolve uncertain categories and exclusions, check test intent and assess changes to the lab workflow | Preserve rationale and scope with the decision |

Logical roles can share one process and model. The preliminary architecture describes several agent roles, a TRACE32 MCP interface and code retrieval. Begin with typed adapters and a durable workflow. **Agreed:** TRACE32 control, board setup and recording are plain code, not MCP, and are called by the harness. See [PLAN.md](../PLAN.md). Keep deterministic operations independently testable without an LLM.

## 4. Hardware, builds and executable ownership

### Physical execution versus image ownership

| Recorded context | Principal image | Work and caveats |
|---|---|---|
| H0 | `UFS_UHP.axf` | Host command reception, UPIU validation, scheduling, DMA coordination, H runtime overlay manager. Can run some H1 scheduler work while H1 is suspended |
| H1 | Same H image | IO and buffer work through `Run_JSC1`. Startup, interrupts and scheduling can differ. No expected H runtime overlay calls according to the review |
| F | `IT_ASIC_FCore.axf` | Routes work and services, handles H IPC, dispatches to M and other services. Predominantly static during normal runtime |
| M | `IT_ASIC_MCore.axf` | Metadata, GC, background work, recovery, runtime and power-off overlays |
| N | Out of scope | Refer to external interactions only where necessary to understand an in-scope path |

The reported H0/H1 boot path uses shared boot code. H0 releases H1 through `ClearSlaveCoreWait()`. A capture started after release cannot establish absence of H1 startup coverage. If H1 appears to execute H overlay code, investigate core selection, address mapping and firmware assumptions before calling it a defect.

### Reported size estimates for the inspected release

| Image | Compiled source units, approx. | Functions, approx. | Code bytes | Relevant region contents |
|---|---:|---:|---:|---|
| H | 260 | 2,184 | 216,424 | H0 main 61,092 B, H1 main 32,748 B, runtime overlays 37,036 B |
| F | 126 | 1,368 | 69,124 | Main 63,240 B, F init overlay 504 B |
| M | 173 | 2,163 | 239,522 | Runtime overlays 53,492 B, POFF overlays 46,064 B, init 37,780 B |

Function estimates came from compiler listings and may include static and inlined code. The code totals came from toolchain output. Region contents can include data or padding. None of these figures establishes an executable-line denominator. Recompute against the final images. Roughly 17% of H and 22% of M by the reported code-byte comparison are associated with runtime overlays. For M the additional POFF and init regions are large enough to materially change the reported result.

### Shared execution rules

- `MQM.o` code was reported at `0x00026400`, owned by F and executable by M. The M scatter reserves the corresponding range. Check `IT_ASIC_MCore.scat` around lines 195–198.
- `COMMON_FINO_CODE` begins at `0x00036000`, reported length 14,432 bytes, owned by M and executable by F. Check `FcoreObj.cpp` around lines 47–83.
- The common F/M scatter contains RW, ZI, NV, IPC and register data. Its existence does not make those bytes executable. H has a private FIL subset and shares IPC data with F.
- Build an explicit per-executor list of executable ranges and owning images. Import only the required additional peer ranges into the decoder's memory model. Verify the bytes. Blindly loading two full overlapping images can overwrite mappings.
- Count a single physical implementation once, with executor evidence retained. Count separately compiled copies separately even if the original C++ path and line match. H0 and H1 contribute to one H image total.

### Build and product evidence

Reported toolchain is ARM Compiler 5.05 Update 2 build 169, using `armcc` and `armlink`. H/F/M use `-O2 -Otime` with debug information and feedback passes. C++ inlining, virtual methods, function pointers, thunks, veneers, occasional templates and optimized-away code all affect attribution. Some files ending in `.c` compile as C++. Use the **final** feedback pass.

| Search anchor in the internal tree | Why it matters |
|---|---|
| `02_HIL/01_BUILD/_VNAND/RVDS4.1/UHP_IT/UHP.mk` around 140–203 and 708–710 | H compiler and linker flags, map cleanup |
| `03_ATL/00_BUILD/Fcore.mk` around 157–222, especially 182 | F/M shared flags, overlay debug metadata and retained symbols |
| `Fcore_ASIC_FCore.mk`, `Fcore_ASIC_MCore.mk`, `Fcore_Build.bat` | Core entries and feedback build order |
| `UHP.scat`, `IT_ASIC_FCore.scat`, `IT_ASIC_MCore.scat` | Execution addresses, load addresses, boot, overlay and reserved ranges |
| `UFSConfig.h`, `UFSBuild.h`, `UFSBuild_Arm.h`, `UFSFeature.h`, product header and `UFSProject.h` | Product selection and configuration chain |
| `UHP_ConfigManager.h`, `BCONFIG_TargetSetup.h`, `FTL_Config.h`, `Config_Feature.h` | Additional per-layer conditional compilation |

The source reports found linker requests for call graphs, maps, symbols, cross-references and unused-code information. The inspected release tree had already cleaned the maps. H and M build rules reportedly include `--emit-debug-overlay-section`. Confirm the actual AXF contents. For future releases archive outputs before cleanup in the build pipeline if practical. The agent must also work with an existing release where those extras are absent.

**Configuration resolution** — Track the top-level build environment, command-line defines, include order, generated headers and per-translation-unit overrides. The separate Visual Studio emulator selects `_WIN32` / `CONFIG_SIM`. Confirm the active conditional chain before labeling emulator-only code. Distinguish compile-time exclusions from runtime NAND ID, timing, boot mode, wear or capacity choices. Keep a source-only candidate with an unknown exclusion reason when the necessary flags or reports are missing.

### Release package to request once

1. Final H/F/M AXFs with full DWARF, matching programmed image identity, source revision, product and board revisions, compiler version and release identifier.
2. Effective scatter files, available `.sym` files, per-region binaries, size reports, interleaved listings and any surviving linker maps, call graphs or cross-references.
3. Build configuration and preprocessed examples for each image. Preserve path remapping from build-machine paths to the source checkout.
4. Existing CMM scripts with their intended start/stop behavior, PowerView version, trace setup and an example of a known-good run.
5. Tester source revision, executable hash, named-case catalog, argument format, exit status and a small representative log.
6. Compute SHA-256 for immutable artifacts. Record final image-to-device association separately. A symbol file digest alone does not prove which firmware was flashed.

## 5. Firmware navigation and feature discovery

These source anchors reduce the amount of C++ a model needs to read. Treat table entries as candidate edges until matched to the active configuration and linked code. Counts below identify useful validation checks for the reviewed release.

### Host command dispatch

| Path | Reported entry and evidence |
|---|---|
| Poll and decode | `JSCCom::Run_JSC0` → `JSCType::_gapfJobScheduler` → `CEXECom::HandleReceivedCommand`. See `UHP_JobSchedulerCom.cpp` near 263, `UHP_JobSchedulerType.cpp` near 43–131 and `UHP_CommandExecutorCom.cpp` near 317 and 437–531 |
| SCSI command | Validation assigns `pfStart`. `UCS::START::StartCommand` dispatches that pointer. Inspect `UHP_UcsPropertyCom.h`, `UHP_UcsManagerVar.cpp` and `UHP_ScsiCommandSetComIOCom.cpp` near 50 and 187 for READ(10) and WRITE(10) |
| Query | `DMFCom::Start` selects descriptor, attribute, flag or NOP-query operations in `UHP_DeviceManagerCom.cpp` near 168–224 |
| Task management | `TMFCom::Start` in `UHP_TaskManagerCom.cpp` near 49 and 81 |
| NOP OUT | Inline path leading to `UTPMCom::SendNopIn` in `UHP_UtpManagerCom.cpp` near 693 |
| UIC | Separate interrupt path through `UNIPROCom::HandleIsr` and `UICMCom::IsrHandler`. Do not classify as a UPIU |

The source review reported 31 real scheduler entries plus 33 callable null stubs in 64 slots. It found 52 distinct `pfStart` handlers, including 24 SCSI and 26 vendor handlers plus TMF and query. Retain reserved entries and defaults in the index with explicit roles. Avoid counting a repeated stub as 33 behaviors.

### IPC and asynchronous work

| Direction | Send and receive anchors | Interpretation |
|---|---|---|
| H → F | `IPCCom::InsertEntry` → `SWIPCQueue::Push`, then `HAL_IPC_CheckNewIpc` / `GetPopEntry` → `FSCD_LM_ExternalHcoreOperation` | Inspect `UHP_IpcManagerCom.cpp` near 215–297, `HAL_FclusterIpc.h` near 1613–1715 and `FSCD.cpp` near 236–300 |
| F → H | `HAL_IPC_F2HPushEntry` → `IOMCom::HandleIpcEvent` | Switch on opcode in `UHP_IoManagerCom.cpp` near 63–132 and 234 |
| F ↔ M | `MQM_SendMessageOnly` → `HAL_IPC_PushEntry`, service dispatch on `nServiceId` | Inspect `MQM.cpp` near 1147 and 1484, `MSVC_Handler.cpp` near 821–1008, `MSEM.cpp` near 336–403 |

- H/F `ENUM_IPC_COMMAND_TYPE` has approximately 150 real opcodes. Inspect `UHP_IpcCommand.h` near 892–1103 and routing tables near 92–612. Directional memberships overlap.
- F/M `ENUM_SERVICE_TYPE` has 26 reported types in `SEM.h` around 232–270. F's `apfServiceFunc` in `FSVC.cpp` around 56–112 has 41 populated slots out of 45 with 18 distinct handlers. M switch alternatives depend on preprocessing.
- Queues use shared memory, producer/consumer state and interrupt or polling mechanisms. There is no universal runtime command identifier across the whole system. Task IDs are local evidence. Never join H, F and M recordings as if timestamps or reused IDs identify one physical command.
- Include scheduler, vector, interrupt, background, completion, vendor, power and recovery roots. A static graph limited to direct calls from command reception will misclassify reachable code.
- Record edge kind, source location, configuration guard, target resolution and confidence. Distinguish a possible IPC route from an observed handler hit. A dynamic hit in another run does not establish an observed causal edge.

### Suggested feature catalog

Start with normal read/write, query, task management, metadata updates, GC policy selection, background maintenance and power transitions. For each feature record product applicability, roots, required behaviors, optional paths, qualifying contexts, matching tests, expected functional checks and review owner. Use M registration groups for initial tags. Keep shared helpers many-to-many. A common utility hit alone cannot satisfy a feature.

## 6. Overlay model and why the decoder matters

A shared execution window can contain different instruction bytes at different times. ETM reconstruction uses program bytes to recover flow. With the wrong overlay, the decoder can misidentify a function or lose synchronization before the next wrapper exit. A post-processed function list may already be wrong. The absence of flow errors alone cannot certify overlay attribution.

### H runtime

| Field | Reported behavior |
|---|---|
| Window | Half-open range `[0x00023000, 0x00026000)`, 12 KiB, five `ER_HCORE_OVERLAY_0..4` sections |
| Mapping | OV0 default / non-IO, OV1 RPMB, OV2 selected vendor operations, OV3 FFU and other commands, OV4 L2P defragger and related work. Check the actual call site for each command |
| Entry | Approximately 110 production sites use roughly 30 `OVMCom::ExecuteOverlayFunction` overloads with constant section arguments. The loader calls a function pointer |
| Source | `UHP_OverlayManagerCom.cpp` around 70, 85–217, 252–935 and 941–979. `UHP_OverlayManagerType.h` around 34–36 and 48–268 |
| State | `OVMType::gstOvmNvContext.nOverlayBitMap` denotes a single selected section. Empty-stack restore is reported as section 0 |
| Other lifetimes | H INIT and EXT share the base `0x00020000` across different phases. EXT remains resident during ordinary runtime. Also handle H bootloader and POFF regions independently |

For candidate stimuli inspect `UHP_RPMBVar.cpp` around 1107–1384, `UHP_IoSchedulerVar.cpp` around 150–287 and `UHP_VendorCommandSet*Var.cpp`. A generic vendor command can select different sections. Verify the concrete handler and use an existing benign lab test. Ordinary READ(10) and WRITE(10) are reported resident paths. Background work can still change the observed trace. Normal IO alone does not prove which overlay is active.

### M runtime and POFF

- Five runtime sections named `FCORE_OVERLAY_0..4` in the M image reuse `[0x00033000, 0x00036000)`. The section naming is easy to misinterpret. Use the owning AXF.
- GC uses physical section 2. Section 4 includes some DLM, metadata merge, logging and bad-block handling. Nested loads are possible during GC. Other sections include command-specific work.
- Four POFF regions are reported at `0x27000`, `0x2A000`, `0x2D000` and `0x30000`. Model POFF and runtime state independently. M init is also separate.
- `REGISTER_OVERLAY` and `REGISTER_POFF_OVERLAY` in `OVM_OverlayManager.h` near 80–110 create resident `$Sub$$FUNC` wrappers around `$Super$$FUNC`. Confirm that the released binary contains distinguishable wrappers and maps. Direct POFF calls in `MSVC_ControlCommand.cpp` near 1952–1957 and 2910–2915 require separate handling.
- Inspect `OVM_OverlayList.h` around GC 347–413, DLM 298–328, bad-block 85–99, meta merge 758, power-fail meta flush 770 and POFF 787–1102. Product-specific files may differ.
- Inspect `OVM_OverlayManager.cpp` around 209–440. `gstSmlOverlayManager.nOverlayBitMap` and `nPoffBitMap` are useful source evidence. Live reads are unavailable in the present workflow. The reported runtime empty-stack restore is `OVERLAY_GC`.

### Proposed overlay reconstruction rules

1. Build a release-specific table of resident H call sites and M wrappers with the intended section, executable target and expected return location. Confirm addresses and constants in the final disassembly. Account for veneers and tail calls.
2. Model a requested load separately from a completed transfer into that overlay. A failed load, early return, interrupted copy or missing trace segment must not be treated as confirmed execution.
3. Both managers reportedly push before testing for an already-loaded section. Preserve balanced same-section entries and exits. Both have a reported stack depth of 20. Restore the caller's section after nested unloads.
4. Initialize the state to unknown on mid-run capture, trace loss, reset or an inconsistent stack. A reset boundary does not imply a particular overlay is already installed. Require an independent resynchronization point before attributing more reused addresses.
5. Preserve the ordered timeline and evidence for each state transition. Keep unresolved intervals out of positive coverage and out of confident negative findings. If decoding also fails outside the window, extend the affected interval until a demonstrable recovery point.
6. Prefer native decoding if verified on the local version. If it fails, evaluate supported offline segmentation with correct synchronization and code bytes. Only then assess an external ETMv4 decoder with a memory provider that can select the current overlay during decoding. None of these fallback implementations has been demonstrated here.

**Open source-review note** — One report mentioned a possible H section-name mismatch between `IS_OVM_NV_CONTEXT` and `IS_OVM_CONTEXT`. Check placement in the final binary and intended lifetime before treating this as a bug or counting on persistence through hibernation.

## 7. Lab experiment A — F-core baseline and export

**Purpose** — Prove the path from one named test to reproducible source-line evidence before spending board time on a suite.

### Preparation

- Use an approved development board and a known, short, deterministic case from the existing tester. Prefer ordinary read or an already approved read/write verification case with no reset. Record setup, parameters, seed, address range and expected response.
- Identify the current PowerView build, hardware model, local command help, existing CMM files, selected trace core, clock settings, host capacity and export method. An older discussion reported PowerView 2023.09 and a hanging `COVerage.EXPORT.JSONE`. Current status is unknown.
- Check that the F runtime and any M-owned code executable on F correspond to the programmed release. Verify a few resident instructions in PowerView against the final AXF. Keep the working setup intact. Do not use a default ELF download command as a substitute for a symbols-only or debugger-VM load.
- Define the measured interval. Keep initialization, warm-up, workload, teardown and background tail labeled. Record an idle control if practical. Compare idle hits with workload hits without automatically subtracting shared code.

### Run and acceptance

1. Create a fresh run ID and isolated coverage database. A previous run's counters must not appear in this test. Verify core selection and clean starting state.
2. Arm trace, confirm recording, launch the named test through the existing ADB interface, record tester outcome and allow the agreed completion interval. Stop capture even on timeout.
3. Wait for the actual processing/export completion signal supported by this installation. Save logs, capture boundaries, health counters, recording metadata and a diagnostic recording for this pilot.
4. Inspect FIFO loss, protocol errors, missing instructions, flow errors, unexpectedly short windows and disconnected periods. Separate tester success from capture quality.
5. Export machine-readable **line-level** results. Confirm field semantics with a known executed line, an unexecuted executable line, a partially hit region, an inline instance if available and an unmapped range. A function-only export cannot satisfy Phase 1.
6. Compare the importer with the PowerView listing and independent disassembly for the reviewed sample. Resolve differences or label them explicitly. Repeat the same import and ensure no hit or denominator changes.
7. Repeat the hardware case, then run a different case. Verify the second case starts clean, per-test results differ where expected, and the campaign union retains previous valid hits.

### TRACE32 routes to evaluate

| Route | Use | Validation |
|---|---|---|
| Existing CMM and offline processing | Reference path. Preserve the known working setup | Measure capture duration, processing time, export time, disk size and health |
| `Trace.Mode STREAM` with incremental processing | Long recordings and later analysis through `COVerage.ADD` where supported | Ensure the full required window survived and the correct image bytes were used |
| RTS | Concurrent decode and coverage processing, first on F runtime | Verify program bytes in debugger VM, required preprocessing, sustained throughput, completion and parity with offline results |
| SPY | Alternative if appropriate on the installed system | Verify trace interruption behavior, loss and supported metrics |
| `COVerage.EXPORT.JSONE` | Candidate structured interchange | Use a small sample first. Confirm line details, paths, inline handling and source sensitivity before relying on it |
| Scoped coverage listings | Fallback when JSONE stalls or lacks fields | Inspect `COVerage.ListLine`, `COVerage.ListInlineBlock` and supported export/listing options. Check truncation and totals against the UI |

Check command spelling and options against installed help. Do not assume examples from newer manuals support the reported 2023.09 version. RTS can discard raw trace unless configured to retain it. Preserve raw evidence for initial comparisons and problematic runs. Only switch to compact campaign artifacts after equivalence and storage policies are established.

**Pass criterion** — Every discrepancy in the reviewed sample has an explanation. No stale per-test hits, no silent mapping failures, no acceptance of a deliberately incomplete fixture and no double counting on repeat import. A percentage alone is insufficient.

## 8. Lab experiments B–D — H0, H1 and M

### B. H0 native overlay attribution

Use the existing CMM as the base. Candidate commands to inspect in local help include `SYStem.Option.OVERLAY`, `sYmbol.OVERLAY.List`, `Trace.List`, `Trace.Find FLOWERROR /ALL` and `Trace.FLOW.ERRORS()`. Confirm all five H runtime sections and their actual debugger IDs. Firmware section numbers, ELF section indices and TRACE32 segment IDs can differ.

1. Pick two existing benign test operations A and B. Verify from source and linked call sites that A enters OV1 and B enters OV2. A read-only RPMB operation and a reviewed read-only vendor operation are candidates. Include a resident IO operation R as a control.
2. Choose discriminating source lines and opcode bytes in each overlay, preferably where the same PC has different bytes in A and B. Identify the expected resident call site and return site for each.
3. Capture A alone and B alone, then `R A R B R A R` and `R B R A R B R`. Use the same build and trace settings. Record actual handler selection. The default overlay may be restored after every operation.
4. For each visit inspect the resident entry, code bytes, function/line interpretation, return, restored state and later resident instructions. Check coverage export attribution independently of the trace listing.
5. Verify that attribution follows visit order even when the final resident contents match. Where supported, replay a saved capture against the correct static images independently of current target RAM.

| Observation | Next action |
|---|---|
| All reviewed visits and negative controls agree | Accept only the tested build, mode and transitions. Repeat for other sections and nested calls before generalizing |
| Plausible names but wrong bytes, lines or overlay credit | Mark the decoder unreliable for that range, retain the recording and investigate alternate mapping |
| Flow errors extend beyond the window | Quarantine affected flow until resynchronization. Do not salvage later code by address alone |
| No independent transition evidence | Leave attribution uncertain and obtain better controls |

`sYmbol.OVERLAY.FRIEND` can hint at one likely successor. Its documented limitation for different opcodes at the same address makes it insufficient as proof. Current-memory overlay detection also cannot establish a historical sequence by itself.

### C. H1 frequency and AutoFocus

First identify H1 clock states, H0 control points, clock gating, sleep and whether TRACECLK changes with the core. Frequency variation is a hypothesis. Also check trace configuration, signal integrity and board-specific routing.

If the board can hold each relevant level and the local version supports accumulated calibration, Lauterbach describes the following sequence. The harness must arrange the level change between passes. These lines alone do not control the clock.

```text
; At the highest confirmed frequency
Trace.AutoFocus
; At each successively lower confirmed frequency
Trace.AutoFocus /Accumulate
; Inspect the combined result
Trace.ShowFocus
```

Use `Trace.TestFocus` or `Trace.TestFocus /Accumulate` to validate an existing configuration. Inspect `Trace.ShowFocusEye` and `Trace.ShowFocusClockEye` where supported. Calibration may use a pattern generator or a test program. Perform calibration outside the measured workload and follow the board's existing procedure.

Test steady levels, transitions, idle and sustained IO. Record the setup, eye captures and trace integrity for each. An AutoFocus pass is insufficient if normal execution produces errors. If H1 remains unreliable, publish H0-only evidence with H1 unmeasured. Running the scheduler on H0 may illuminate shared paths while leaving H1-specific behavior untested.

### D. M overlay progression

Begin with a plain IO recording, then an established GC-producing workload, then a workload known to exercise a nested transition if one exists. Validate resident wrapper identification, section 2 entry, any section 4 nesting, restoration and shared code at the upper boundary. Test POFF separately. Do not transfer H0 acceptance to M without its own evidence.

## 9. Power behavior and lost observability

The tester review reported that `--no-power-reset` suppresses the physical rail action at `CUfsPass::IoControl` in `UfsPass.cpp` near 777. Notification logic can still execute. The firmware review reported defined behavior for subsequent commands and a supported `SSU(Active)` path when power never dropped. Verify the actual command sequence per case. The flag changes the meaning of a real power-cycle test even if the tester reports success.

| Requested scenario | Evidence with rails held up | Missing or uncertain evidence |
|---|---|---|
| No power event | Normal runtime workload if otherwise unchanged | Confirm the test does not depend on reset during setup or teardown |
| Normal notified power-off | Notification and graceful POFF work if sent and observed | Physical shutdown, subsequent cold initialization and any rail-dependent effects |
| Sudden power-off (SPO) | Pre-event work only if the drop was suppressed | Low-voltage handling, emergency persistence and recovery caused by the drop |
| Real power cycle | Segments before loss and after reconnection | Last packets before collapse, early boot and time before ETM is rearmed |
| Debugger or reset-pin reset | The measured reset path | Not equivalent to real rail loss or SPO recovery |
| Hibernate/wake | Relevant warm entry and exit when verified | Cannot be treated as cold boot by default |

**Open experiment** — Check reset wiring and the board-approved procedure for holding reset across reconnection. Verify whether the installed TRACE32 standby workflow can rearm before boot. Measure the first trustworthy PC per context, especially H1 following release. A possible future tester change would coordinate rail control with harness readiness. Readiness to restore power and readiness to release reset may be separate stages. Never wait for an unpowered target to acknowledge trace arming.

Store each segment with a common parent run, monotonic segment number, reason for discontinuity, expected and observed power action, first/last reliable instruction and health. Clear overlay assumptions on reset. A disconnect is never evidence that an entire handler went unexecuted.

Useful source anchors include H `BL_BootMain`, `EXPMCom::_LvdfReset`, `PWMCom::ProgressHibernationEventMasterCore`, F `SML_FBOOT_FCore_SysMain`, and M `MSTM_SysMain`. M rollback, metadata and firmware-block recovery routines can also run during other recovery paths. Their presence alone does not prove SPO.

## 10. Coverage data model and accounting

### Proposed minimal entities

| Entity | Required information |
|---|---|
| Release | Product, revision, firmware identity, compiler, effective configuration, artifact digests and path mappings |
| Image and region | Owner, AXF hash, address space, load and execution intervals, section, lifetime, overlay family and selector, permitted executors |
| Code unit | Region-qualified instruction or known executable range, function and aliases, source mappings, discriminator and inline context where present |
| Source instance | Release, owning image, source identity and line, region and concrete inline or translation-unit context where distinguishable |
| Feature | Reviewed feature ID, applicability, roots, behavior obligations, links to code and tester checks |
| Test definition | Tester version and hash, named case, parameters, expected result, setup, seed, power needs and allowed evidence class |
| Run and segment | IDs, physical context, board, configuration, mode, times, parent, observed events, tester result and capture health |
| Observation | Run segment, stable code identity, hit state, available granularity, source of evidence, decoder version and trust status |
| Gap | Target, scope, nearest covered evidence, blockers, classification, confidence, suggested next step and review history |
| Experiment | Baseline, hypothesis, proposed change, trial budget, outcome, evidence links and disposition |

Key a machine location by `(release, owning image, address space, region, overlay identity, execution address)`. Represent resident code explicitly. Record the executing core separately. An unresolved overlay is an unknown observation, never an alias for section 0. Preserve original addresses as well as normalized execution addresses. Normalize Thumb symbol conventions only when appropriate. Treat all ranges as half-open.

**DWARF details** — Preserve line table sequences and end markers, discontiguous function ranges, call-site context, aliases, thunks, and inline instances when available. Do not infer an executable line from a blank line, declaration, data literal, missing symbol or the distance to the next arbitrary symbol. Track executable assembly and library code without a source mapping separately. Validate optimized mappings against disassembly. File basenames and demangled names alone are unsafe identifiers.

### Example run manifest

Illustrative fields only. The case name is fictional and all unset measurements remain unknown.

```json
{
  "schema_version": 1,
  "run_id": "example-run-0001",
  "campaign_id": "example-pilot",
  "release_id": "example-release",
  "image_hashes": {"H": null, "F": null, "M": null},
  "executor": "F",
  "board_id": null,
  "test": {
    "name": "example_read_verify",
    "tester_sha256": null,
    "parameters": {},
    "seed": null,
    "initial_state": "fresh_requested",
    "result": "unknown"
  },
  "evidence_class": "host",
  "power": {"requested": "none", "observed": "unknown"},
  "trace": {
    "powerview_version": null,
    "cmm_sha256": null,
    "mode": "unknown",
    "capture_complete": null,
    "processing_complete": null,
    "fifo_losses": null,
    "flow_errors": null,
    "mapping_checked": false,
    "quality": "pending"
  },
  "segments": [],
  "artifacts": []
}
```

A pending manifest cannot be included in the validated union. Populate timestamps, actual setup result, configuration hashes, evidence locations and output digests on completion. Unknown counters must stay distinct from zero. Record both the tester's verdict and the measurement verdict. A failed test can have informative execution evidence. Report it separately from the passing-suite baseline.

### Mapping and roll-up algorithm

1. Freeze a release-specific inventory before computing results. Start with executable code, map to source where possible, and record executable bytes with no usable line mapping.
2. Match the run to the release, executor and measurement scope. Check symbol availability and address permissions. Hold conflicting or incomplete matches for investigation.
3. Resolve each observation to the owning region and active overlay within a reliable segment. Keep unresolved evidence available for replay.
4. Import at native granularity. A function hit does not establish a line hit. A line hit does not imply every associated instruction or branch ran. If only aggregate percentages are available, do not union them as if they were hit sets.
5. Union stable hit identities over eligible observations in the same release and evidence class. Preserve the reverse index from each location to test, run, executor and segment.
6. Compute detailed and rolled-up line results. Count the same executable source instance once even when it has many instructions. A review view can collapse equivalent source lines, with drill-down to image, overlay and call site.
7. Reconcile totals with a sampled PowerView report and disclose discrepancies. Report compiler-generated or unmapped instructions in a separate binary-level metric.

### Proposed line status and metrics

For each executable source instance keep separate fields for observed hits, completeness of execution and measurement eligibility. A known hit stays a hit even when another contributing capture is incomplete.

- **Fully covered** means all required mapped code units were hit, where available granularity supports that claim.
- **Partially covered** means some units were hit and other known measurable units were missed. If granularity is insufficient, record hit with unknown completeness.
- **Uncovered in measured scope** means no observed hit with adequate capture and decoding for the declared scope. This is an observation, not a reachability proof.
- **Unresolved** includes absent executor coverage, broken intervals, unknown active overlays and incomplete source mappings that prevent a trustworthy negative claim.

Use a mutually exclusive reporting partition for the chosen release and source-instance definition. Let `D` be all in-scope executable source instances, `H` those with a validated hit including partial hits, `U` those with no hit and adequate observation, and `X` those with no hit and insufficient evidence. Require `D = H + U + X`. Unknown inventory outside the source mapping is disclosed separately.

| Metric | Definition |
|---|---|
| Confirmed line-hit coverage | `100 × H / D`, a lower bound within the known inventory |
| Coverage among measurable instances | `100 × H / (H + U)`, always accompanied by unresolved count and scope |
| Unresolved fraction | `100 × X / D` |
| Incremental coverage | Size of the new valid hit set minus previously observed hits, using set difference |
| Coverage uplift | Difference in percentage points with a frozen denominator and evidence policy |
| Feature completion | Reviewed behavior obligations satisfied divided by applicable obligations, with unknowns visible |
| Matrix completion | Valid requested test/context cells divided by planned cells, separate from code coverage |

Report an undefined ratio as unavailable when its denominator is zero. Example only — with 100 executable instances, 65 hits including 5 partials, 20 measured misses and 15 unresolved, confirmed coverage is 65% and coverage among measurable instances is 76.47%. Removing the unresolved portion from the headline would overstate what was demonstrated.

Avoid adding percentages between cores or evidence classes. If reporting incremental vendor or debugger evidence, compute the set difference against host hits. Keep all raw provenance. For another release, rebuild the denominator and only compare mapped equivalents with explicit confidence.

## 11. Gap investigation and model behavior

### Keep three separate questions

| Question | Candidate labels | Required evidence |
|---|---|---|
| Was executable code emitted for this product? | `BUILT`, `PRODUCT_EXCLUDED`, `EMULATOR_ONLY`, `OPTIMIZED_OUT`, `LINK_REMOVED`, `BUILD_UNKNOWN` | Effective preprocessor guards, build listings, AXF, linker evidence. Inlining is a mapping property |
| Could this campaign observe it? | `MEASURABLE`, `CORE_UNMEASURED`, `OVERLAY_UNRESOLVED`, `POWER_UNOBSERVABLE`, `TRACE_INVALID`, `MAPPING_UNCERTAIN` | Run matrix, verified decoder context, health, segment and mapping evidence |
| Why was measurable code missed? | `HOST_TEST_GAP`, `STATE_DEPENDENT`, `ERROR_RECOVERY`, `BACKGROUND`, `DEVICE_VARIANT`, `EXPECTED_NOT_OBSERVED`, `DEAD_CODE_CANDIDATE`, `UNKNOWN` | Relevant roots, controlling conditions, tester and source evidence, feasible stimuli and alternative explanations |

Never turn missing source symbols into a dead-code finding. A candidate requires investigation of conditional builds, vectors, callbacks, table dispatch, virtual targets, aliases, external entry points, asynchronous tasks, boot and recovery. Require a firmware-owner decision before excluding emitted code as unreachable. Track approved exclusions with a specific release, reviewer and reason. Preserve the original denominator alongside any adjusted view.

### Per-gap procedure

1. Group related misses into regions. Prefer a single explanation for many lines behind one controlling condition.
2. Verify build, physical context, overlay, trace health and whether another valid run already hit the target. Search all tests in the same evidence class.
3. Walk backwards to the nearest observed predecessor or dispatch point. List alternative entries. With line-only data, label inferred branch outcomes as hypotheses unless independently established.
4. Retrieve the relevant guard expressions, active macros, assignments, callbacks, state writers and IPC send/receive candidates. Keep citations to the exact revision and source spans.
5. Separate controllable inputs such as workload, flags and timing from hidden state such as free blocks or GC scheduling. For a compound condition, never invent the failed operand or its value.
6. Search existing tester cases and helpers for the closest stimulus and correctness checks. Rank by likely relevance, observed neighboring coverage, cost and uncertainty.
7. Propose the smallest experiment that could distinguish competing causes. Use a structured result with evidence, alternatives, uncertainty, recommended next action and a measurable success condition.
8. Review uncertain exclusions and high-impact claims. Correct the classification when a later run provides contradictory evidence.

**Illustrative investigation** — A GC evaluation function executed in several M runs while a particular recovery region never appeared. First establish that section attribution is reliable and the handler belongs to this release. If the source checks pressure, recovery and pending work together, the trace cannot establish a specific free-block count. Compare two existing workloads differing in one relevant parameter, inspect the newly reached region and retain functional results. If overlay identity is unknown, the next experiment concerns the decoder.

### Proposed internal tools

| Tool group | Minimum operations |
|---|---|
| Release | `get_release`, `resolve_location`, `lookup_symbol`, `get_inline_instances`, `get_active_config` |
| Source and IPC | `get_source_span`, `get_callers`, `get_dispatch_targets`, `get_ipc_routes`, `find_state_writers` |
| Tester | `list_cases`, `get_case_source`, `describe_parameters`, `run_named_case`, `get_test_result` |
| Trace | `select_context`, `prepare_capture`, `start_capture`, `stop_capture`, `get_health`, `export_coverage` |
| Analysis | `get_uncovered_regions`, `find_tests_hitting`, `get_nearest_hit`, `compare_runs`, `record_finding` |
| Phase 2 | `propose_test_patch`, `build_tester`, `deploy_test_binary`, `evaluate_experiment` |

These names describe proposed contracts. No such tools are assumed installed. Prefer exact source and symbol search first. Use local embeddings to find conceptually similar tests or documentation. Give the model a small evidence bundle and validate its structured response, including referenced paths, symbols, line numbers and run IDs. An unsupported conclusion should return to review. Coverage arithmetic and hardware state transitions belong in code.

### Durable run workflow

```text
planned -> reserved -> prepared -> armed -> running -> capture_stopped
        -> processing -> exported -> validated -> imported -> reviewed
```

Store failures and timeouts at the step where they occur. Persist the board lease, run ID, attempt number, parameters, last known hardware state and artifact hashes. Make import idempotent by release, run, segment and artifact identity. After interruption reconcile the active tester and PowerView session before issuing any new execution. Retry an export from a saved recording before consuming another board run. Avoid holding a model request open across a multi-hour job.

## 12. Phase 2 — Test generation and verification

1. Start with a reviewed, host-reachable gap in a reliably measurable region. Find the closest existing test, its setup and its oracle. Try existing parameters before writing new C++.
2. State the hypothesis, expected target region, allowed workload, actual response or data-integrity assertions, comparison baseline and stopping rule.
3. Generate a minimal tester-only change using the existing framework. Keep firmware unchanged. Compile through the team's supported Linux/GCC toolchain and preserve build output, patch and tester hash.
4. Deploy the selected tester binary through the existing ADB path to the assigned development board. Keep board selection, setup, test limits and recovery explicit. Prefer a short targeted trial where duration is not itself a precondition.
5. Re-run on the relevant physical context. Compare against the frozen baseline using the same build, ownership mapping, power semantics and evidence class.
6. Count a verified closure only when the intended region was newly reached with valid measurement and functional checks passed. Repeat promising results to determine whether they are reproducible or state-dependent.
7. Retain meaningful, reviewed cases with their oracle and trace evidence. Preserve failed experiments as negative evidence. Stop when budget is exhausted, the target is unobservable or engineering input is needed.

**Injection evidence** — Later source inspection narrowed earlier claims of vendor hooks. Program-failure injection, patrol-read control, erase-count controls and some debug operations were reported. VPC injection and the LBA-checker failure route were reported inactive for the inspected build. INFA requires an IFP variant. Check the actual compiled path, side effects and existing lab procedure before treating any as available. Some debug modes can halt firmware or alter persistent state. Keep them outside the routine host-driven pilot. Debugger-forced execution cannot demonstrate that a host workload reaches that state.

**Scheduling** — Prioritize expected new, relevant and trustworthy coverage per board-hour. Reserve some budget for unexplored features. Track execution, preparation, processing and retry time separately. If one case costs three hours, 50 cases × four contexts × three hours is 600 serial recording hours before retries. This is an illustrative capacity calculation. Measure actual per-case durations before committing to the pilot.

## 13. Implementation sequence and acceptance tests

### Proposed starting stack

Begin with Python, typed records, a CLI and SQLite for release metadata and run provenance. Use compact sets or bitmaps for hit identities. Add Parquet/DuckDB for larger datasets and a shared database when concurrency requires it. Keep captures in an artifact store with paths and hashes in the database. Defer a dashboard and dedicated graph infrastructure until the underlying results reconcile.

Candidate analysis tools include the local ARM `fromelf` for cross-checks, `pyelftools` for ELF/DWARF, a Thumb-aware disassembler for selected ranges and a C++ indexer for reference lookup. Validate support for ARMCC overlay extensions and optimized line tables. A generic ELF library may need help from the scatter file or toolchain listings. Clang compatibility with ARMCC extensions and preprocessor behavior requires testing. A text parser can locate syntax without proving it was compiled.

### Suggested layout, currently unimplemented

```text
code-proxy/
  src/
    release/       inventory, DWARF, region and configuration mapping
    sources/       symbols, C++ retrieval, IPC and feature roots
    adapters/      TRACE32, CMM and ADB integrations
    coverage/      importers, integrity checks, hit sets and metrics
    workflow/      durable jobs, leases, retries and scheduling
    reasoning/     evidence bundles, model adapter and output checks
    reporting/     run diagnostics, gap reports and pilot scorecard
  tests/
    fixtures/      synthetic or approved sanitized samples
    integration/   offline replay and separately enabled lab tests
  docs/            HANDOFF.md, agent design, experiment outcomes and adapter contracts
```

Keep real AXFs, source trees, raw trace streams, prompts containing proprietary material and full lab logs in approved storage outside the tracked repository. Use a configurable artifact root. A local handoff can contain internal implementation details and should be reviewed before external distribution.

### Milestones

| Order | Deliverable | Exit condition |
|---|---|---|
| 0 | Resolve local inputs | One release manifest, example tester invocation, known-good CMM sequence, export sample and version recorded |
| 1 | Offline inventory | F executable regions and representative lines reconcile against independent listings. Unmapped and ambiguous ranges visible |
| 2 | Offline importer | One real or sanitized export round-trips to per-line observations with traceable IDs. Re-import is idempotent |
| 3 | Live F pilot | One named case captured twice and a second case once. Clean per-test state, measured processing costs and correct union |
| 4 | H1 capture and H0/M overlay validation | Per-context evidence of trusted regions, unsupported transitions and unresolved scope |
| 5 | Suite and feature reports | Coverage denominator, matrix, exclusions and evidence agree with manual review |
| 6 | Model-assisted classification | Blind comparison against reviewed gaps, confidence and abstentions recorded. No automatic dead-code exclusions |
| 7 | Phase 2 pilot | Tester changes compile and run with an independent oracle. Verified closures and failed attempts both recorded |

### Regression fixtures to write early

| Fixture | Required result |
|---|---|
| Same PC, different H runtime sections | Independent attribution. Missing section identity yields unresolved |
| Same source line compiled into H and M | Separate image instances in detailed counts |
| Same H code observed from H0 and H1 | One implementation hit with two executor records |
| F executes M-owned shared code | Hit credited to M-owned region. Executor stays F |
| H range end and M range end | `0x26000` and `0x36000` are outside their respective half-open runtime windows |
| Same inline function at two call sites | A hit at one site cannot mark both instances complete |
| Same-section nesting and nested A → B → A | Balanced stack, correct restore and independent POFF state |
| Lost packets between load and return | Affected state becomes unknown until an independently verified synchronization point |
| No H1 recording or no real power loss | Missing observations remain explicit and out of confirmed test-gap claims |
| Wrong AXF hash, stale previous run or truncated export | Reject or quarantine before aggregation |
| Same export processed twice | Stable totals, provenance and incremental coverage |
| A test reaches the target and fails verification | Diagnostic evidence retained. No successful Phase 2 closure |
| Incomplete metadata or missing error counter | Unknown stays unknown. No silent default to clean capture |
| Product-specific exclusion with missing configuration | Reason unresolved until confirmed, no dead-code inference |

## 14. Competition and pilot measurement plan

The user reported that AI evaluation may carry 70–80% of the competition score. No official rubric has been verified. Present a reproducible chain from input to evidence to outcome. Show the problem, the two phases, the agent's actual decisions, the harness, a worked gap, a failed or uncertain case, and measured engineering benefit. Keep forecasts and completed measurements visibly separate.

### Earlier slide 8 proposals and required adjustments

| Earlier proposal | Adjustment before running |
|---|---|
| Time 10 H tests manually and classify 30 gaps | Retain a manual comparator but name the physical context, build, time units, task boundaries and selection rule |
| 50 tests, five power-related, three cores, 150 captures | Four contexts would give 200 base captures. Explicitly label H1 missing if limited to three. Cost repeats, calibration, failed runs and power recovery separately |
| STREAM plus JSONE on every run | Confirm actual export support on the installed build and benchmark RTS or alternate exports before fixing this protocol |
| Repeat 10 cases three times and blind-review 100 gaps | Define whether three includes the original, how contexts are sampled, which reset policy applies, and whether review cases overlap tuning data |
| ≥85% classification agreement, ≥95% clean captures, ≤1 percentage point spread | Provisional goals. Define spread as the maximum minus minimum across like-for-like repeated runs. Publish category counts, disagreements and unknowns |
| 20 H gaps, up to three attempts each, ≥50% closure, under 30 minutes per closure | Select genuinely host-reachable targets with verified observability. Split engineer touch time from board and end-to-end time. Multi-hour tests make the elapsed-time goal questionable |
| ≥50% reduction in cycle effort | Compare active engineer time for equivalent reviewed outcomes. Report absolute hours, sample sizes, setup costs and failures |

All targets above originated in the earlier proposal. They are not achieved results or binding commitments. Freeze definitions and trial selection before measuring.

### Scorecard to capture

- **Reliability** — clean captures / attempted captures, usable segments, FIFO and flow errors, exports completed, retried board-hours, ambiguous mapping counts and honest unresolved scope.
- **Coverage value** — new validated line instances, newly exercised features, incremental hits per board-hour and change in percentage points on the same inventory.
- **Reasoning quality** — exact agreement with blind engineering review, confusion matrix by category, abstention rate, unsupported claims and incorrectly excluded genuine gaps.
- **Generation quality** — proposed patches, compilation success, functional pass rate, distinct verified closures / frozen eligible target set, reproducibility and regression failures.
- **Business impact** — manual versus assisted active minutes per reviewed gap, board utilization, processing backlog, throughput and estimated annual savings using disclosed volumes and labor assumptions. Count review, failed runs and maintenance.
- **Demonstration packet** — one release identity, two test manifests, before/after coverage evidence, relevant source excerpt, explanation of the guard, tester change, functional assertion and final re-trace. Use approved sanitized material for external judging.

## 15. Outstanding decisions and prompts for the internal environment

### Highest-value outstanding evidence

| Priority | Owner | Question or evidence needed |
|---|---|---|
| P0 | Lab | Current PowerView version, known-good CMM sequence, actual coverage mode and a small export. Is the earlier JSONE hang resolved? |
| P0 | Build | Exact final AXFs, active configuration, matching source revision, available listings, installed Python and ARM tool access |
| P0 | Tester | One named, short, low-risk F-relevant case with setup, seed support, command syntax, exit and verification logs |
| P0 | Lab | Controlled H0 overlay A/B evidence with bytes, source lines and export identity |
| P1 | Hardware | H1 clock states, TRACECLK coupling, calibration results and trace integrity across transitions |
| P1 | Hardware and tester | Debug reset wiring, power reconnection sequence and earliest reliable instruction after a real cycle |
| P1 | Firmware | M wrapper mapping, nested GC/metadata example, POFF transitions and peer execution mappings |
| P1 | AI platform | Supported local non-interactive invocation, model and context limits, tool access, schema reliability, concurrency and request limits |
| P2 | Feature owners | Reviewed obligations, valid exclusions, acceptable stimuli, eligible target set and blind-review sample |

### Prompt A — Release inventory

> Work read-only against the exact final H, F and M release. Identify the source revision and product. List final AXF paths, SHA-256 values, scatter files, surviving linker reports, feedback pass, effective configuration and tool versions. For F provide three representative functions with execution address ranges, DWARF file and line mappings, any inline sites and a matching disassembly excerpt. Check the executable peer regions at 0x26400 and 0x36000. Separate facts verified in the binary from source assumptions. Report missing inputs without rebuilding firmware.

### Prompt B — H0 overlay ground truth

> Find two existing benign tester operations that reach H runtime OV1 and OV2 respectively in this product. For each, provide tester case and parameters, validation and dispatch chain, source anchor, resident call-site address, compiled section constant, actual target, return site and evidence of restore behavior. Identify overlapping addresses where the two final overlay images have different opcodes and source locations. Describe how to recognize success, an early exit and an unexpected default-section execution. Do not execute the tests or change the firmware.

### Prompt C — H1 clocks

> Trace H0's control of H1 frequency and sleep through this product's active code. List available levels, clock source and divider changes, the workloads or supported settings that hold each state, and the effect on the trace port clock if documented. Distinguish core frequency, trace clock and clock gating. Return source spans, missing hardware documentation and a proposed transition test. Do not assume a clock coupling without evidence.

### Prompt D — Tester and measurement contract

> For one short existing named test, document the ADB invocation, driver prerequisites, parameters, seed, setup, verification, timeout, logs, result codes and cleanup. Trace normal POFF and SPO handling through the no-power-reset option. Identify which notifications and physical actions still occur. Separately document the current CMM commands for selecting F, initializing per-test coverage, starting and stopping trace, checking processing completion, collecting health and exporting line results. Redact credentials, device identifiers and unrelated logs.

### What the next session should do

Start with the smallest available artifact pair. If a matching F export and AXF are available, derive an importer contract from them. If only a listing is available, first inventory mappings and design an explicitly provisional fixture. If no proprietary artifacts can leave the internal machine, build synthetic fixtures here and run the real comparison internally. Keep live execution separate from offline development. The first reviewed output should let an engineer answer **which build, which physical context, which code, which test, how trustworthy and what next** for one gap.

## 16. Technical references

These references support the proposed trace work. The installed PowerView documentation is the final check for command availability and syntax.

- [TRACE32 PowerView remote control](https://support.lauterbach.com/kb/articles/how-to-remotely-control-trace32-powerview) covers remote interfaces for driving existing scripts.
- [Saving and replaying trace recordings](https://support.lauterbach.com/kb/articles/offline-trace-analysis) describes `Trace.SAVE`, offline loading and alternate exports.
- [Application note for trace-based code coverage](https://repo.lauterbach.com/pdfnew/app_code_coverage.pdf#page=92) describes continuous measurement, preparation and processing modes.
- [Real-time processing reference](https://www2.lauterbach.com/pdf/general_ref_r.pdf#page=21) covers RTS prerequisites and raw recording retention.
- [Coverage merging and JSONE export](https://support.lauterbach.com/news/posts/introducing-t32covtool-the-code-coverage-merging-and-reporting-tool) describes structured interchange and the loaded-symbol restriction.
- [Coverage command reference](https://www2.lauterbach.com/pdf/general_ref_c.pdf#page=145) and [inline function guidance](https://support.lauterbach.com/kb/articles/can-i-debug-and-trace-inline-functions) cover block-level inline reporting and compiler dependencies.
- [Overlay identification and friend segments](https://www2.lauterbach.com/pdf/general_ref_s.pdf#page=238) explains the successor hint and its overlapping-opcode limitation.
- [How TRACE32 reconstructs program flow](https://support.lauterbach.com/kb/articles/tracelist-show-unknown) explains the importance of matching code bytes.
- [AutoFocus command reference](https://www2.lauterbach.com/pdf/general_ref_t.pdf#page=138) and [AutoFocus user guide](https://www2.lauterbach.com/pdf/autofocus_user.pdf#page=33) describe accumulated calibration and validation across relevant frequencies.

---

**End of handoff.** Record new results with the date, release, physical context, capture configuration and a link to the evidence. Replace open questions with measured outcomes as the pilot progresses.
