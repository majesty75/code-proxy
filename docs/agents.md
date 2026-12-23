# Agents — code retrieval and runtime

**23 December 2026 · Findings from the design discussion on ELF analysis, code retrieval and how the harness runs the agents**

This document covers what the triage and test-writer agents read and how the harness runs them. [PLAN.md](../PLAN.md) Part 3 defines the agents and the rules code enforces. [HANDOFF.md](HANDOFF.md) holds the firmware background. Where this document disagrees with PLAN.md, PLAN.md wins.

Labels follow HANDOFF.md §1, plus **Built**: **Agreed** means decided in PLAN.md, **Built** means implemented in the harness, **Documented** means stated by a vendor or project, **Proposed** means a choice that can change after the probes, and **Open** means still to be checked.

## 1. Summary

| Topic | Proposal |
|---|---|
| ELF analysis | Do not write a full ELF/DWARF analyzer. TRACE32 already maps addresses to lines, including inlining, and its `ListLine` XML export is the line inventory. Keep our ELF code thin: identity, regions and the core map |
| Source retrieval | Keep the built word search (`search_source`) first. Add clangd through an existing MCP wrapper for definitions and references, with one `compile_commands.json` per image. Use Serena for the test writer, because it edits by symbol |
| Our own retrieval code | Only the coverage tools and the join between coverage lines and source functions. Custom call graphs, guard chains, an IPC extractor and embeddings (bge-m3 is available) wait until triage shows they are needed |
| Agent runtime | **Agreed in PLAN.md:** the agents run in OpenCode. The harness drives it headless, because OpenCode holds the SSO login to the in-house model. All agent tools are ours and call the harness's local API |
| Agent output | The agent's last step is a call to `record_finding` on our MCP server. Our code checks it and sends errors back to the model in the same session |
| Later | An `AgentRunner` interface with an OpenCode backend now and a direct Python loop when a sanctioned API credential exists |

Each product's source and AXF files are fixed, so every index is built once per product and keyed by the AXF SHA-256.

## 2. Principle

**The binary decides what exists, and the source explains why.** Whether a line was built, which core runs it and which overlay holds it come from the AXF and TRACE32. Source tools explain the conditions and callers around a gap. A source tool's answer is never evidence that code was built.

Size is not the hard part. H, F and M together are about 560 compiled units and 5,700 functions. The hard parts are overlays, inlining, the active configuration and indirect calls.

## 3. ELF analysis

### What TRACE32 already provides

PowerView loads the AXF, reads DWARF, handles inline instances and maps addresses to source lines. `COVerage.EXPORT.ListLine` works on the lab PC (PLAN.md step 11). For every line with code it gives the address range, source path and coverage state, including `never`. So the export is the line inventory and the D denominator in HANDOFF.md §10, and no DWARF line walker of our own is needed for it.

PLAN.md "What the XML tells us" covers the details: overlay IDs in addresses such as `P:0:10000`, the `metric="object"` tags, and line ranges, which are credited to their last line.

### Thin ELF module (`release/`)

| Item | Source | Use |
|---|---|---|
| Identity | SHA-256 of each AXF, `.comment`, build attributes | Ties every run and index to one exact image |
| Sections and function ranges | `pyelftools`, Thumb bit cleared, `$t`/`$d` mapping symbols | Function containing an address. `$d` marks literal pools, which are never executable lines |
| Regions and executors | Parsed scatter file | (image, region, load address, run address, overlay group, which cores run it), including the shared ranges at `0x26400` and `0x36000` |
| Cross-check | `fromelf --text -c -s` and TRACE32 `sYmbol.List` on about 50 functions | Every line in a coverage export must map to the inventory. An unmapped line is an indexer bug |

Overlays share run addresses, so the key is (image, region), never the address alone. H0 and H1 both run the H image, so H lines are counted once for the image, with each line also recording which core ran it.

### Deferred, built only if triage needs it

- Call graph from Thumb-2 disassembly (`capstone`): `BL` and `B.W` give direct and tail calls, and `BLX reg` marks indirect call sites.
- Address-taken functions: literal-pool and RO-data words equal to `func|1`. This finds dispatch tables such as `_gapfJobScheduler` and vtables, and DWARF variable info names them.
- Line-sequence to overlay assignment from DWARF, if TRACE32's export does not attribute overlays cleanly.

## 4. Source retrieval

### Options

All LSP-based options run clangd underneath, so their answers are the same for the same `compile_commands.json`. They differ only in the tools they give the model.

| Option | What it is | Fit |
|---|---|---|
| OpenCode LSP | Built-in clangd, off by default, enabled with `"lsp": true` | **Documented:** in the current docs it only sends compiler errors back after an edit. No agent tool for references or definitions is documented. Not enough for triage |
| Serena | MCP server around clangd with symbol-level editing | Best for the test writer. GPL-3.0 for the application, MIT for its LSP layer. Sends anonymous usage data at startup unless `SERENA_USAGE_REPORTING=false` |
| mcp-language-server, Clangaroo | Thin MCP wrappers around clangd | Simple read-only option for triage |
| CodeQL | Records the real build into a queryable database | Strongest for "who writes this flag" and "what is assigned to `pfStart`". An older docs snapshot lists Arm Compiler 5 support as preliminary. Current support is **Open**. Proprietary code needs a paid licence |
| SciTools Understand, Parasoft C/C++test, Sonar | Commercial analyzers. Parasoft and Sonar list ARM Compiler 5 | Worth checking whether the company already has a licence |
| Tree-sitter graph tools | Syntax only | Not for the firmware: they cannot tell which `#if` branch is active |

**Proposed:**
- For triage, use a read-only clangd wrapper (mcp-language-server or Serena with editing tools excluded).
- For the test writer, use Serena on the tester project.
- If triage struggles with function pointers and state writers, try CodeQL before writing libclang extractors, if a licence is available.

### Mapping to the triage tools

| Triage tool | Provided by |
|---|---|
| `search_source` | **Built:** the harness's function-level word search in SQLite (PLAN.md "Preparing a project") |
| `lookup_symbol` | clangd `find_symbol` / `find_declaration` |
| `get_source_span` | Harness API, reading the read-only source copy |
| `get_callers` (direct) | clangd references |
| `get_dispatch_targets` (partly) | clangd references to a handler. `&Handler` in a table initializer counts as a reference |
| `search_tests` | text search on the tester project |
| `get_region`, `get_nearest_hit`, `find_tests_hitting`, `record_finding` | Our coverage MCP server |
| `get_active_config`, `get_ipc_routes`, `find_state_writers` | Word search first. Custom tools only if triage needs them. Active macros, callers and dispatch tables are step F of "Adding the agents" in PLAN.md |

### clangd limits on this firmware

- **One configuration per file.** Shared FIL sources are compiled into H, F and M with different defines, so each image needs its own clangd instance and its own `compile_commands.json`.
- **Inactive `#if` blocks are invisible.** References inside them are not found. With wrong defines, answers are wrong without any warning. Text search covers all code, and the configuration checks in §5 compare the configuration against the binary.
- **Flags still need translating.** clangd tolerates parse errors, so rough flags are enough for navigation. Its answers remain navigation, not proof.
- **Lab PC setup.** Serena and OpenCode download clangd on first use. On a closed network, install clangd and point the tools at it. For OpenCode, set `OPENCODE_DISABLE_LSP_DOWNLOAD=true`.

## 5. `compile_commands.json` per image

One per image, not per core: **H** (run by H0 and H1), **F** and **M**. A shared FIL file appears in each database with that image's flags.

### Capture the real armcc commands

Most reliable first:

1. **Compiler wrapper during a normal build.** Point the makefile's compiler variable at a logging script. It records the arguments and working directory, expands `--via` option files and calls the real armcc. Keep only the final feedback pass.
2. **Make dry run.** `make -n -B` in the environment `Fcore_Build.bat` sets up, then parse the armcc lines. This can miss recursive makes and generated headers.
3. **Existing verbose build log**, if one exists.
4. **Cross-check with the shipped AXF.** armcc may record its options in `.comment` or the DWARF producer string. **Open:** check on a real AXF with `fromelf --text -v`. The fixture `tests/fixtures/sample_FCore.axf` is a dummy and cannot answer this.

Search anchors for the flags are in HANDOFF.md §4: `UHP.mk` around 140–203 and `Fcore.mk` around 157–222.

### Translate armcc flags to clang

| armcc | clang |
|---|---|
| `-I`, `-J`, `-D`, `-U` | Keep. `-J` becomes `-isystem` |
| `--cpp`, or a `.c` file compiled as C++ | `-x c++ -std=c++03`. Check armcc 5's C++ level |
| `--c90` / `--c99` | `-std=c89` / `-std=c99` |
| `--cpu=Cortex-M7`, `--fpu=…` | `--target=thumbv7em-none-eabi -mcpu=cortex-m7` and a matching `-mfpu` |
| `-O2 -Otime`, `--feedback`, `-g`, `--split_sections`, `--diag_*`, `--md`, `-o` | Drop |
| armcc built-in macros | Add explicitly: `__CC_ARM`, `__ARMCC_VERSION`, `__TARGET_CPU_*`, `__TARGET_ARCH_*`. Get the real list from armcc (look for `--list_macros` in `armcc --help`, or preprocess a probe file). Consider `-U__clang__ -U__GNUC__` if headers branch on them |
| armcc keywords | `-include armcc_shim.h`, defining `__packed`, `__align(n)`, `__irq`, `__weak`, `__forceinline`, `__value_in_regs`, `__svc`, and intrinsics such as `__nop()` and `__disable_irq()` |

Embedded `__asm` functions do not parse in clang. clangd still indexes the rest of the file.

### Check each database

1. **Compile units match the AXF.** Every `DW_TAG_compile_unit` in the image has an entry. An entry without a compile unit needs a reason, such as not being linked.
2. **Preprocessor output matches.** For sample files, compare which source lines survive `armcc -E` with the real flags and `clang -E` with the translated ones. Any difference means the configuration is wrong.
3. **Parse errors are low.** `clangd --check=<file>` across the sample.

### Serve one database per image

Run one clangd per image with its own `--compile-commands-dir`. A Serena project is a directory, so the simplest layout is three copies of the frozen release source.

The tester builds for Linux, so its database is easier: CMake with `-DCMAKE_EXPORT_COMPILE_COMMANDS=ON`, or `bear -- make`, or the flags as they are if it uses the Android NDK clang.

## 6. Agent runtime

### OpenCode as the runner

The in-house model ("Code Mate", 262k-token context) is reached through OpenCode with an SSO login. The harness drives OpenCode and OpenCode makes every model call. The agent logic, tools, checks and budgets stay in the harness. Each gap gets its own fresh session, as PLAN.md Part 3 requires.

PLAN.md says the agents' tools call the harness's local API. **Proposed:** expose them to OpenCode through a small MCP server that forwards to that API, so the same tools serve both runners in "Our own agent loop" below.

```text
harness (Python, deterministic)
  orchestrator: picks one gap, builds the evidence bundle, enforces budgets
        |  one task = one OpenCode session
        v
  OpenCode 2.3.2 (headless)  <-- holds the SSO login and calls the model
        |  tools come only from MCP servers we run
        +--> harness MCP (Python) -> harness local API:
        |      get_region, get_nearest_hit, find_tests_hitting, search_source, get_source_span, record_finding
        +--> source MCP: clangd wrapper, one per image
        |
  harness reads the result -> schema and reference checks -> store, or mark needs_review
```

### Flags confirmed on the lab PC (OpenCode 2.3.2)

| Flag | Use |
|---|---|
| `opencode run --session <id>` | Creates or continues a session with our ID. The gap ID can be the session ID, so a rejected answer goes back into the same session |
| `--agent`, `--model provider/model#variant` | Picks the agent definition and the model |
| `--format json` | Machine-readable output. **Open:** its exact shape |
| `--file` | Attaches the evidence bundle |
| `--archived` | Keeps harness sessions out of the desktop app's session list |
| `--standalone` | Private server instead of the background service, so harness runs stay apart from interactive work. **Open:** whether it uses the SSO login |
| `--auto` | Approves everything not explicitly denied. **The harness never passes it** |
| `opencode serve --hostname --port` | Long-lived V2 API server, for later: no startup cost per task, progress streamed to the UI |

### Permissions

OpenCode V2 permissions are an ordered list of `{action, resource, effect}` rules. The last matching rule wins, and an unmatched action defaults to `ask`. A headless run cannot answer `ask`, so each agent starts with a deny-all rule and then allows only its own tools.

| Agent | Allowed |
|---|---|
| Triage | Coverage MCP tools, read-only source tools on the release copy |
| Test writer (Phase 2) | Source tools, plus editing on the tester project only. No shell: the harness builds and deploys |

PLAN.md Part 3 already requires that agents have no ADB, shell or TRACE32 tool. The harness enforces this whatever the OpenCode config allows. OpenCode permissions are not an operating-system lock, so PLAN.md also asks for a Windows account without write access to the source, or a read-only copy.

### Structured output through `record_finding`

The OpenCode docs describe no JSON-schema output option. The agent's last step is a call to `record_finding` on our MCP server instead:

1. Our code checks the labels against the triage skill and rejects any file, line, symbol or run ID that does not exist.
2. Errors go back to the model as the tool result, in the same session.
3. After one failed retry, the gap goes to `needs_review`.

### SSO expiry

A login can expire during a long campaign. The harness detects an auth failure and pauses the campaign as `needs_login` instead of failing gaps one after another. **Open:** how long a login lasts, which matters for overnight runs.

### Our own agent loop

The loop is simple: system prompt and tool definitions, call the model, run the tool calls, append the results, repeat until a final answer or the step limit. Model access is the only blocker, because the API is behind SSO.

- **Proposed:** ask the platform team for a sanctioned automation credential, such as a service account, an API key or a token exchange. Ask too whether Code Mate is an OpenAI-compatible endpoint.
- **Avoid:** reusing the token OpenCode stores after the SSO login. It probably breaks corporate policy, it breaks when the token refreshes, and the audit trail would show the model being called as a person.

The harness has one interface, `AgentRunner.run(agent, task_bundle) -> validated finding`, with two backends:

| Backend | When |
|---|---|
| `OpenCodeRunner` | Now, through the SSO login |
| `DirectRunner` | When a sanctioned credential exists. Our Python loop, using the same MCP servers through the Python `mcp` client |

Skills, tools, checks and budgets are shared, so switching backends changes no agent logic.

## 7. Probe kit

[probes/opencode/](../probes/opencode/README.md) checks the runtime on the lab PC before any runner code is written. It touches no board, TRACE32 or real source.

| Probe | Question |
|---|---|
| `1_basic` | Does a headless `--standalone` run use the SSO login? Is a custom session ID accepted? |
| `2_continue` | Does `--session` continue the same conversation? |
| `3_shell_denied` | Is a denied action refused cleanly, or does the run hang on a permission prompt? |
| `4_triage` | Does the Code Mate model call MCP tools, and fix an answer that `record_finding` rejects? This is Risk 2 in PLAN.md: one call to a harness tool and one JSON answer through OpenCode |

Notes:
- The probe MCP server pins `mcp<2`. The Python MCP SDK 2.x renamed `FastMCP` to `MCPServer`.
- The kit calls `uv run --no-project`, so it does not install the harness environment from the repo's `pyproject.toml`.
- The config keys `permissions`, `agents`, `mcp.servers` and `codemode` come from the V2 docs. **Open:** whether 2.3.2 accepts them.

## 8. Open checks

| # | Where | Check |
|---|---|---|
| 1 | Lab PC | Run the probe kit. Send back `out/summary.json`, `out/1_basic.stdout.jsonl`, `out/findings.jsonl` and any non-empty `out/*.stderr.txt` |
| 2 | Real AXF | Does `.comment` or the DWARF producer hold the armcc command lines? Are `.ARM.debug_overlay` sections present in H and M? |
| 3 | Build tree | The compiler and flag lines in `UHP.mk` and `Fcore.mk`, and one full armcc command line from a real build |
| 4 | Source | One-day clangd spike on F: references to `CEXECom::HandleReceivedCommand`, the entries of `_gapfJobScheduler` and the `pfStart` handlers, compared with HANDOFF.md §5 (31 real scheduler entries in 64 slots, 52 handlers) |
| 5 | Platform team | SSO login lifetime, and whether an automation credential is available |
| 6 | Licences | Does the company already license CodeQL, Understand, Parasoft or Sonar? |

Overlay IDs in the XML and `/PlusVM` in the CMM scripts are tracked in PLAN.md's open questions, not here.

## 9. Sources

- [Serena](https://github.com/oraios/serena) and its [C/C++ setup guide](https://oraios.github.io/serena/03-special-guides/cpp_setup.html)
- [OpenCode docs](https://opencode.ai/docs/): CLI, server, LSP, agents, permissions, MCP servers
- [mcp-language-server](https://github.com/isaacphi/mcp-language-server) and [Clangaroo](https://mcpservers.org/servers/jasondk/clangaroo)
- [CodeQL supported languages](https://codeql.github.com/docs/codeql-overview/supported-languages-and-frameworks/) and an [older compiler table](https://github.com/github/codeql/blob/8daa8d78ff7f1769749d21c6215b37678aaaea99/docs/codeql/reusables/supported-versions-compilers.rst)
- [Parasoft ARM compiler support](https://docs.parasoft.com/display/CPPTEST20241/ARM) and [Sonar on ARM compilers](https://www.sonarsource.com/blog/sonarcfamily-now-supports-arm-compilers/)
