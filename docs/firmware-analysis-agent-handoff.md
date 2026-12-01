# Agent handoff for product-specific UFS firmware analysis

## Assignment

You are taking over a project for engineers who maintain a configurable UFS controller and a Linux host tester. Your first deliverable is a **readable view of the C actually selected for one product and core**, plus a way for a human and a local AI agent to navigate that same code. Your first demonstration should answer a specific question: **given one existing tester operation, where does the active host-interface firmware queue work, and which handler is registered to receive it on the next core?** Cite the original source and identify the build used for every answer.

The controller was described as having five Arm Cortex-M7 processing cores with host-interface, metadata, and NAND responsibilities. Discover the actual core topology, image boundaries, boot order, and IPC mechanisms from the product build. Several cores might run the same image with different runtime identities. The tester runs on Linux across different hosts. It issues SCSI and UFS operations, including READ, WRITE, UNMAP, and vendor commands, and can control gear and voltage. FBO is an example of a scenario composed of multiple operations and background work. The team also has an ETM hardware trace setup. These are requirements supplied by the owner. The public example below is the executable reference available in this workspace.

**Delivery order:** establish product selection, validate semantic navigation, resolve one IPC handoff, then add runtime evidence if available. The first three steps are useful without an emulator. Keep proprietary sources, extracted snippets, indexes, traces, and model inference within the project's local environment. Use primary documentation for tooling questions without including firmware content in external queries. The original FineTune project records its local-source and confidentiality decisions in its DECISIONS.md.

## Start here on Windows

Use Windows as the engineering workstation. The controller still executes Arm firmware and the original tester uses the Linux kernel. Choose the analysis environment from the **production compiler and SDK**. A Windows workstation with WSL 2 gives you two practical routes.

| Where the production build works | Where to run the tools |
|---|---|
| Linux SDK supported in WSL 2 | Build, preprocess, index with clangd and run Serena inside the same WSL distribution. Keep the checkout and generated files in its Linux filesystem. Launch the editor in WSL mode. |
| Windows-only vendor IDE, compiler or licensed SDK | Build and preprocess in the vendor's Windows developer shell. Run Windows clangd and Serena against the Windows database. Use WSL independently for the public demo. |
| Only an ELF and debug symbols are available | Source navigation still requires the matching source and configuration. The ELF can be moved to the Renode host together with its platform model. Record its hash before and after transfer. |

From **PowerShell**, list the installed distributions and enter the intended WSL 2 environment. Replace Ubuntu with the installed distribution name. [Microsoft WSL commands](https://learn.microsoft.com/en-us/windows/wsl/basic-commands)

```powershell
wsl --list --verbose
wsl --distribution Ubuntu
```

For the **public demo** on Ubuntu in WSL, install prerequisites in that distribution and run the following from its checkout. The shell scripts use Linux LLVM and QEMU with software emulation. Expected evidence is seven passing guest tests and the callback observed on both guest CPUs. Record tool versions and any build errors. The original verified execution was on macOS.

```bash
sudo apt update
sudo apt install build-essential clang clangd llvm lld unifdef qemu-system-arm git python3
cd demo
git clone https://github.com/littlekernel/lk.git lk
git -C lk checkout --detach eb22a08f10ec147b2522f7f1de35112572e035ad
./build.sh
python3 inspect_source.py
python3 run.py
```

For **private firmware built natively on Windows**, first capture the exact production build as described below. Use the vendor's own preprocess-only switch. Preserve Windows working directories, response-file encoding and argument quoting. Avoid passing a Windows command string through POSIX shell tokenization. In the vendor's PowerShell environment, this checks whether clangd can parse one representative source using the captured database:

```powershell
$DbDir = 'C:\fw-build\product-A\host-interface'
$Unit = 'C:\firmware\src\actual-handler.c'
Get-Command clangd
clangd "--check=$Unit" "--compile-commands-dir=$DbDir" --log=verbose
```

Replace both paths. Inspect the selected command and require one known active handler and one known excluded implementation before calling preprocessing successful. A Windows database can contain drive letters, SDK paths and generated headers that a Linux parser cannot resolve. For WSL indexing, prefer regenerating the database with a supported Linux toolchain and comparing its preprocessor result against the production result. If only the Windows toolchain reproduces the build, keep its output authoritative.

For **scip-clang**, check the pinned release and run `uname -m` inside WSL. Upstream lists x86-64 Linux binaries. On Windows Arm64, check tool availability separately. For **Serena**, launch the server and clangd in the environment containing the database. A Windows MCP client can start a Linux installation using `wsl.exe -d Ubuntu --exec /absolute/path/to/serena start-mcp-server --project /absolute/linux/workspace`. For **Renode**, choose a supported installation and first run a bundled board example there. Windows vendor ETM capture tools can stay on their supported host; export decoded records or trace files for offline analysis. Verify USB probe and Linux UFS-device access independently before treating WSL as a hardware tester. [scip-clang platforms](https://github.com/sourcegraph/scip-clang#supported-platforms) · [Serena C/C++ setup](https://oraios.github.io/serena/03-special-guides/cpp_setup.html) · [Renode installation](https://renode.readthedocs.io/en/latest/introduction/installing.html)

## Reference result you can replay on this Mac

The demo uses Little Kernel at commit `eb22a08f10ec147b2522f7f1de35112572e035ad`. It boots a debug-symbolized Arm64 kernel on two emulated Cortex-A76 CPUs using the workspace's QEMU. This demonstrates source selection, a real cross-core queue, an interrupt, and an indirect callback. It uses a different Arm profile and device model from the UFS product. [Upstream source at the tested revision](https://github.com/littlekernel/lk/tree/eb22a08f10ec147b2522f7f1de35112572e035ad)

To reproduce the reference on macOS arm64, use Apple Command Line Tools, Python with pip, make, unifdef, and a QEMU build with qemu-system-aarch64 on PATH. Alternatively set QEMU_SYSTEM_AARCH64 to the absolute executable path. From this checkout, prepare the demo once:

```sh
cd demo
git clone https://github.com/littlekernel/lk.git lk
git -C lk checkout --detach eb22a08f10ec147b2522f7f1de35112572e035ad
python3 -m pip install --target tools ziglang==0.14.1
./build.sh
python3 inspect_source.py
python3 run.py
clangd --check=lk/kernel/mp.c --compile-commands-dir=lk/build-qemu-virt-arm64-test > clangd.log 2>&1
```

The [build script](../demo/build.sh) uses Apple Clang and the demo-local Zig linker. The [inspection script](../demo/inspect_source.py) and [runner](../demo/run.py) regenerate local outputs. The artifact links below resolve after setup and execution. The measurements were taken on the original Mac.

| Evidence | What was verified |
|---|---|
| [Compilation database](../demo/lk/compile_commands.json) | 343 build commands. The entry for `kernel/mp.c` selected the Arm target and force-included global and module configuration headers. |
| [Readable C](../demo/mp.product.c) and [expanded C](../demo/mp.expanded.i) | The compiler verified `WITH_SMP=1`. Applying that one choice with unifdef produced 187 lines. Full preprocessing produced 1,764 lines. The readable file demonstrates selective projection of one conditional. |
| [AST-derived calls](../demo/static-calls.txt) | The small Clang AST extractor found 28 syntactic call sites across three functions. They include direct calls, macro expansions and indirect callbacks. A syntactic call can be optimized away. |
| [Source of the handoff](../demo/lk/kernel/mp.c) | The sender enqueues a callback and signals remote CPUs. The interrupt handler drains its queue and invokes the stored function pointer. |
| [Test source](../demo/lk/kernel/test/mp_tests.c), [serial log](../demo/console.log), [filtered entries](../demo/function-entries.txt) | All seven multicore tests passed. The callback `count_hit` executed on both emulated CPUs. QEMU logged selected entry addresses. Entry order can vary and individual entries carry no request ID. |
| [clangd diagnostics](../demo/clangd.log) | The check reported six refactoring-action failures involving overlapping replacements inside assertion macros. The actual build passed. Treat parser diagnostics, editor refactoring failures, and guest test results as separate findings. |

**Validation boundary.** The Mac exercise ran unifdef, Clang preprocessing and AST extraction, a clangd check, and QEMU. The scip-clang, Serena, and Renode procedures below are replication instructions. Their compatibility with the private firmware, vendor compiler, and board must be established on that project.

## Tool selection

The executable names to search for are **clangd**, **scip-clang**, **Serena**, and **Renode**. They serve different parts of the workflow.

| Tool | Use in this project | Result the agent can consume |
|---|---|---|
| Production compiler and build system | Resolve generated headers, ordered definitions, target built-ins, packing and file selection | Per-image compile commands, preprocessed translation unit, config, ELF and link map |
| unifdef | Export selected feature branches while retaining readable C | Small source projection for review |
| Clang preprocessing records and AST | Identify inactive ranges, declarations, direct calls, indirect call sites and registration initializers | Original source spans and structural facts |
| clangd | Interactive symbol navigation for a configured workspace | Definitions, references, hover types, and diagnostics through the Language Server Protocol |
| scip-clang | Batch indexing of a fixed build | Portable SCIP symbol and occurrence index for repeatable queries |
| Serena | Expose semantic code navigation to the AI through the Model Context Protocol (MCP) | Symbol bodies, reference locations and bounded snippets from the selected workspace |
| SQLite and a small firmware-specific extractor | Record the meaning of message tables, queues and interrupt registration macros | Queryable relationships with build, image and source evidence |
| grep or ripgrep | Discover spellings, build scripts, generated names and registration conventions | Fast text matches for follow-up with the configured parser |
| SciTools Understand or CodeCompass | Offer engineers a visual code browser when an editor is insufficient | Interactive code navigation and diagrams. Understand also offers a Python API. [Understand](https://scitools.dev/help/apis/which-api.html) · [CodeCompass](https://github.com/Ericsson/CodeCompass) |
| Host C harness and debugger | Execute a selected real handler with explicit inputs and modeled dependencies | Reproducible call sequence, inputs, return values and state changes |
| Frama-C Eva | Explore possible variable values in an isolated sequential C handler | Abstract value ranges under stated assumptions. [Eva](https://www.frama-c.com/fc-plugins/eva.html) |
| QEMU, Renode, hardware ETM | Run a supported virtual platform, build a device-specific virtual platform, or observe the physical product, respectively | Runtime observations whose meaning depends on the platform, image and trace completeness |

## 1. Capture the build before parsing

1. Locate the real build invocation used for the product. Record source and submodule revisions, board/product identifier, selected features, core or image, compiler executable/version, SDK or sysroot, and the working directory. Locate generated directories and any response files referenced by compiler commands. Capture the Linux tester build separately.
2. Build using the project's normal entry point. Prefer its native compilation database exporter. For CMake with a supporting generator, set `CMAKE_EXPORT_COMPILE_COMMANDS=ON` in the same preset/toolchain configuration as production. For Make or a vendor IDE, capture compiler invocations during a full build in a separate output directory, using the vendor exporter, verbose build log, or Bear where supported. An incremental no-op build can produce an empty capture.
3. Preserve argument boundaries. Prefer the database's `arguments` array where available. Retain ordered include paths, forced includes, `-D` and `-U`, language and ABI flags, working directory, generated source files, and compiler-built-in behavior. Preserve the original database. Make a derived copy if a navigation tool needs path translation.
4. Separate commands by **image and build identity**. A file compiled more than once can legitimately have different commands. Record object output and translation unit as well as source path. Preserve generated files from each build before another configuration overwrites them.
5. For execution work, obtain the exact symbolized ELF corresponding to each flashed image, link map, load addresses, and build identifiers or hashes. If release images are stripped, match the unstripped build artifact to the deployed bytes using the team's build records. Record runtime relocation or overlays if used.
6. Inspect one shared header through two owning C files in different images. Choose a real product flag with a known value difference. Confirm that both commands select the expected includes and implementations. If there are no per-core differences for this header, choose a known product variant or stub selection as the control.

Suggested working layout, with names resolved from the private repo:

```text
analysis/<product>/<build-id>/
  manifest.json
  <image>/
    compile_commands.json
    generated/
    source-view/
    index.scip
    index-diagnostics.log
    symbols/
  runs/<run-id>/
```

The manifest can reference large artifacts in their existing build locations if they are immutable. For a copied database, every `directory`, file, compiler, include path and response file must resolve in the environment running the parser. If the product builds in a Linux container with a vendor SDK, running the indexer alongside that SDK often avoids a fragile Mac path translation. [Compilation database specification](https://clang.llvm.org/docs/JSONCompilationDatabase.html)

## 2. Produce readable product C

Choose one translation unit with a genuine product-specific branch and one file selected entirely by the build. Show both mechanisms. For a GCC- or Clang-compatible driver, replay the selected command from its recorded directory. Preserve the flags affecting semantics. Remove compile/output/dependency-generation arguments such as `-c`, the original `-o` and its value, and `-MD/-MMD/-MF/-MT/-MQ` with their appropriate operands. Direct preprocessing output to the analysis directory. Use the vendor equivalent for a different compiler. The demo inspection script assumes a particular command layout. Adapt it to the private build with argument-aware handling.

| Operation | How to interpret it |
|---|---|
| Run the production driver with `-E` | Produces the compiler's expanded source. Keep the line markers for original file and line attribution. |
| Run with `-dM -E` if supported | Dumps final macro definitions. Use this to check a known flag. A final dump loses the sequence of redefinitions inside a translation unit. |
| Run GCC with `-E -fdirectives-only` where supported | Processes directives and retains ordinary macro invocations in the body. Header inclusion can still make the output large. |
| Run `unifdef -DFEATURE_X=1 -UEMU_BUILD input.c > product.c` with **verified** values | Exports a readable selection. Undefined and defined-as-zero differ under `#ifdef`. Exit status 1 normally means output changed. Unknown predicates may remain. |
| Use Clang skipped ranges for a durable viewer | Attach active/inactive information to original source spans per translation unit. Keep include and macro expansion locations. Validate tricky cases against the production driver. |

Label each finding with the strongest available evidence: **selected by preprocessing**, **present in linked image**, or **observed during a named run**. A weak symbol can select a production override at link time. A source function can disappear as a standalone symbol through inlining. A runtime product-ID branch can leave both arms in the binary. These require link, debug or runtime evidence. A flattened C export is useful for reading. Preserve the original file coordinates as navigation and ETM anchors. [GCC preprocessor options](https://gcc.gnu.org/onlinedocs/gcc/Preprocessor-Options.html) · [unifdef](https://dotat.at/prog/unifdef/) · [Clang preprocessing records](https://clang.llvm.org/doxygen/classclang_1_1PreprocessingRecord.html)

## 3. Replicate clangd on the firmware

Install or select clangd in the analysis environment. On macOS first check the existing developer tools with `xcrun --find clangd`. Record `clangd --version`. Set these example variables to real absolute paths in your shell. Use an output directory reserved for this image.

```sh
FW_ROOT=/absolute/path/to/firmware
DB_DIR=/absolute/path/to/selected/image/build
TU=/absolute/path/to/firmware/selected_module.c
OUT=/absolute/path/to/analysis/product/build/image
mkdir -p "$OUT"
clangd --check="$TU" --compile-commands-dir="$DB_DIR" --log=verbose > "$OUT/clangd-check.log" 2>&1
```

Read the log and verify that the selected command came from the database and that the target, config header and source match the build. Resolve missing generated files first. If a GCC-compatible cross compiler supplies implicit target headers, use a tightly scoped `--query-driver=/absolute/path/to/the/trusted/cross-gcc` where needed. clangd can execute a matching driver to discover its configuration. A proprietary compiler may require an analysis command with explicit target, built-ins or equivalent headers. Record each adaptation and compare layouts, conditional choices and declarations to production output. [clangd system-header guide](https://clangd.llvm.org/guides/system-headers)

Configure the editor or LSP client to launch clangd with the same database directory. Let background indexing finish. From the real call site, go to the definition of one product-selected handler, find references to a message enum across files, and inspect the type of a callback field. Repeat the configuration-control query from step 1. Opening a header by itself can cause command inference from another file. Validate the result from a known owning translation unit. For simultaneous variants, keep independent workspace roots/processes and build artifacts. Save the resolved symbols, paths, lines, target and diagnostics as evidence. A successful single-file check alone establishes only that file's parse. [clangd index design](https://clangd.llvm.org/design/indexing.html)

## 4. Replicate scip-clang for a persistent index

Use this when the agent needs a repeatable, queryable snapshot across runs. Obtain a pinned release for the indexing host from the upstream project. Record its release identifier and checksum. Confirm `scip-clang --help` on that executable. The upstream project documents macOS arm64 and Linux x86-64 releases and limitations around precompiled headers and compiler compatibility. Check the pinned release against your SDK. [scip-clang setup and restrictions](https://github.com/sourcegraph/scip-clang)

1. Start with a filtered database containing the chosen handler, its dispatch table, and the C files that call or register it. Preserve complete command entries and working directories.
2. Run the tool **from the firmware project root**, even for a subset. Use a fresh analysis checkout or confirm its default output path is free, because the tool writes `index.scip` there. Move the completed file into the per-image output directory. A shared project root needs serialized runs or isolated checkouts.
3. Decode the index locally using the public SCIP protobuf schema or a compatible local SCIP reader. Inspect document paths, symbol IDs, definition roles and reference occurrences. Resolve a known use to the correct definition and back to a source range. Check a known sibling variant is absent from the selected active code. Expand to the full image only after the small index passes.
4. Report translation units attempted, diagnostics, missing or unexpected documents, indexed definitions and the three hand-checked queries. Verify generated headers appear where expected. Mark an index with failed or omitted units as partial. Keep separate indexes for host tester and firmware images.

```sh
cd "$FW_ROOT"
scip-clang --compdb-path="$DB_DIR/compile_commands.json" > "$OUT/index-diagnostics.log" 2>&1
# After a successful exit and inspection of diagnostics:
mv index.scip "$OUT/index.scip"
```

SCIP provides symbols and occurrences. A call graph requires an additional step to identify call expressions and their owning functions. Use the Clang AST to extract direct calls, address-taking, function-pointer assignments and table initializers. Keep each unresolved indirect call as an explicit query target. Indexing both sides of an IPC boundary gives you useful names. The message route itself comes from product conventions described in step 6. [SCIP schema](https://github.com/sourcegraph/scip/blob/main/scip.proto)

## 5. Replicate Serena as the AI interface

Serena gives a coding agent semantic source tools through MCP. Its C/C++ language-server backend can use clangd. A SCIP index is independently useful for batch analysis. Serena can start working as soon as clangd resolves the product correctly. Use a local MCP client connected to the project's local model and check where the client sends tool results. A local MCP process alone does not determine where model inference occurs. [Serena C/C++ setup](https://oraios.github.io/serena/03-special-guides/cpp_setup.html)

1. Install a pinned Serena release in the analysis environment using its documented installation method. Record the Serena version and the actual clangd executable it launches. If using a separately provisioned clangd, set the C/C++ backend's executable using the installed version's language-server settings. Some releases manage their own clangd.
2. In a **dedicated workspace for the selected image**, make the validated database available as `compile_commands.json` at the project root. Preserve any developer-owned database. Ensure database paths point at this workspace and the right generated headers. Inspect any path-normalized database Serena produces.
3. From that workspace, run the following after checking the installed CLI help. Select the C/C++ clangd backend (`cpp` in the linked guide). Complete code generation before indexing. Restart or refresh the language server after changing build configuration.
4. Configure the local AI client's MCP server entry to start the pinned executable over stdio with the absolute project path. Let the client launch the server. Inspect the actual tool inventory exposed to the agent, which varies with Serena version and context.

```sh
cd "$FW_ROOT"
serena project create
serena project index
serena project health-check
serena start-mcp-server --help
```

Example client configuration shape. Substitute real paths and use the MCP schema of the installed client:

```json
{
  "mcpServers": {
    "firmware-host-interface": {
      "command": "/absolute/path/to/serena",
      "args": ["start-mcp-server", "--project", "/absolute/path/to/image-specific-workspace"]
    }
  }
}
```

**First prompt to the connected agent**

> For the selected build and host-interface image, retrieve the implementation of the operation handler named in the test fixture. Follow its direct calls to the first enqueue operation. Return the original source location of the enqueue, the queue identifier, the message ID expression and any unresolved indirect call. For the receiver, identify the registration evidence in its own image. Give the tool result behind each claim. Label any remaining uncertainty. Limit excerpts to the relevant functions.

Check the answer against raw source, compiler configuration and an engineer-known route. Then ask a negative control about an emulator-only handler that is excluded for this product. Record accuracy of file/line and product choice, elapsed time, files opened and context consumed. Run the same questions with the same model and plain text search. Measure the benefit on these tasks. [Serena CLI and MCP startup](https://oraios.github.io/serena/02-usage/020_running.html)

## 6. Add the firmware-specific relationships

Start with one READ-family request that an engineer can follow manually. Locate the actual sender wrapper, message type, destination queue, registration table or registration macro, and receiving dispatch function. Look for generated dispatch tables, weak overrides, linker sections, initialization functions and runtime handler selection. A numeric message ID can repeat between queues or protocols.

For each relationship, store the build ID, sender and receiver image, source symbol, queue or channel, message ID, handler symbol, original file and line, and evidence type. SQLite tables for symbols, occurrences, IPC routes and trace observations suffice for a pilot. Keep a source range for the registration as well as the send site. Preserve multiple candidates if runtime state selects among them. An example local query is “show handlers registered for this queue and message ID in this receiver image, with the registration site.” Add full-text or embedding retrieval later if engineers need natural-language discovery. Exact symbols, configuration and source locations should remain directly queryable.

Validate with one known handler, one duplicate ID in another context if available, and one excluded stub. For callbacks such as Little Kernel's `task->fn`, correlate assignments/enqueues with registration or runtime observations. Textual adjacency, a shared function name or a timestamp close to a send provides insufficient evidence of the receiver for one specific request.

## 7. Replicate Renode for one executable path

Use this stage when you need a concrete execution of target instructions with modeled interrupts or peripherals. The inputs are the **target ELF and platform behavior**. The human and agent can work in C using symbols and source mapping. Renode runs the machine code. The QEMU Arm64 demo did not validate a Renode Cortex-M7 platform for this product.

**Collect hardware facts first.** For the first core, identify the actual CPU variant/features, boot entry or vector table, initial stack, ROM, RAM, address aliases, interrupt controller, interrupt numbers and reset sequence. Determine what initializes the request buffer, who owns it, and how firmware learns it is ready. Obtain just the register semantics used along the chosen path. Use product documentation or an existing trusted simulator model. Record unknown reset values, clear-on-read behavior, write-one-to-clear bits, queue ownership and acknowledgment semantics where relevant.

**Bring it up in small increments.**

1. Install a pinned Renode build for the host according to its platform instructions. Record version and run a bundled board example to confirm installation. Identify the closest supported CPU/platform components. Record any unmodeled feature on the chosen path.
2. Describe the product subset in a `.repl` platform file. Begin with the boot core, its interrupt controller, memories, and peripherals required to reach a known initializer. Use the actual map from the linker script and hardware documentation. Avoid deriving plausible MMIO register responses from names alone.
3. Write a `.resc` script to create the machine, load the platform and symbolized firmware, enable tracing, and run from reset. The following **Monitor template** assumes a CPU named `cpu` on `sysbus`. Replace paths and names with verified values. It becomes runnable after the product platform exists.

```text
mach create
machine LoadPlatformDescription @/absolute/path/to/product-subset.repl
sysbus LoadELF @/absolute/path/to/host-interface.elf
using sysbus
cpu LogFunctionNames true
cpu CreateExecutionTracing "host_trace" @/absolute/path/to/host-pc.trace PC
start
```

4. Check that reset reaches the expected initializer and then the known ready/wait state. A hang during boot often identifies a missing interrupt, clock-ready bit, watchdog behavior, or incorrect memory alias. Use peripheral access logs to identify the exact poll or access. Document what the firmware expected and how the model supplies it. Stop a run after a bounded interval and preserve the first divergence.
5. Use one valid existing fixture. Reproduce the product's request delivery mechanism, for example a descriptor written into modeled RAM followed by the actual doorbell or IRQ. Capture the input, selected functions, and an observable completion or enqueue. Confirm a functional result such as the expected outgoing message fields. A log that only reaches the first function is a boot smoke test.
6. If the modeled mailbox merely records a write, report the sender's enqueue as the endpoint. Add the receiving core only when its memory view, reset/release control, queue storage, interrupt routing and ELF load mapping are understood. Manage per-core private address spaces explicitly when images use overlapping addresses. Verify each core's initial PC/vector configuration after loading. Compare one complete send/receive with ETM or another trusted product trace.
7. Report where emulation ended and which peripherals responded with modeled behavior. Use hardware measurements for physical voltage and link behavior. Use a host harness when a pure parser or policy function can answer the question with fewer platform assumptions.

For an AI-driven runner, expose named, deterministic fixtures with a timeout and return the input ID, build ID, core, functional result, trace path and modeled endpoints. This gives the agent a reproducible observation it can cite. [Renode installation](https://renode.readthedocs.io/en/latest/introduction/installing.html) · [Platform descriptions](https://renode.readthedocs.io/en/latest/basic/describing_platforms.html) · [Machine and ELF loading](https://renode.readthedocs.io/en/latest/basic/machines.html) · [Execution tracing](https://renode.readthedocs.io/en/latest/execution-tracing/execution-tracing.html)

## 8. Extend to real tester cases and ETM after the source pilot

For each run, capture tester build, host/kernel, starting device state, case and step ID, request tag plus generation where available, submitted operation, completion and assertion result. Timestamp gear and voltage steps and distinguish requested settings from observed settings. A UPIU is a UFS protocol unit. The Arm TPIU is a trace interface. Record which protocol fields the host path actually lets the tester control.

Decode ETM per captured core using the matching image. Establish core trace IDs, synchronization points, trace loss and whether timestamps share a usable clock. Start with a single outstanding operation and one IPC boundary. Join enqueue/dequeue through a real request context, queue slot with generation, or sequence identifier. Record ambiguous ownership as unknown. Collapse repeated idle iterations for display while retaining first entry, wake-up cause, last iteration, and exit. Background FBO work may begin during a wait or continue after host completion. [Arm trace overview](https://developer.arm.com/-/media/Arm%20Developer%20Community/PDF/Learn%20the%20Architecture/Understanding%20Trace.pdf)

A useful coverage candidate is a decision reached during this scenario whose alternate executable outcome has yet to be observed in a complete capture. Look for an existing test that exercises it. If needed, have the assistant propose one variation using the tester's supported operations, with a predicted path and a functional assertion. Evaluate the variation with a matching trace and passing assertion. Keep the measured hardware result separate from the simulation result.

The existing UFS spec corpus and BM25 retrieval can supply citations and command semantics. For exact constants use a version-qualified ground-truth lookup where available. The Phase 5 evaluation found that retrieval substantially improved factual answers and that a common few-shot block sometimes caused code conventions to transfer to unrelated operations. Use product code, operation-specific examples and execution evidence for implementation questions. Defer adapter training until recurring errors can be measured against this baseline. See eval/RESULTS.md in the original FineTune workspace.

## Failure diagnosis

| Symptom | Next diagnostic |
|---|---|
| Editor navigates into an emulator stub | Inspect the selected TU's actual command, generated header, include order and link map. Check for weak overrides and registration-time selection. |
| The same header looks identical across cores | Inspect it through each owning TU. Verify image-specific generated headers and separate database/cache locations. |
| Source export changes semantics | Compare against the production preprocessor at the disputed location. Check undefined versus zero, macro redefinition, forced includes and vendor extensions. Retain uncertain conditionals. |
| clangd parses one file but references are sparse | Count build entries, confirm background indexing completed, compare root and working directories, and check generated source inclusion. |
| SCIP artifact exists but a handler is missing | Inspect diagnostics, the indexed document's path and symbol roles. Check whether an omitted TU, generated file or compiler-incompatible flag removed the declaration. |
| Serena disagrees with the editor | Compare active project, actual clangd version, transformed database, generated file age and backend logs. Run the configuration-control query again. |
| Static analysis loses the path at a callback or queue | Inspect initializers and registrations. Store possible targets and their evidence. Use a known fixture or trace to resolve runtime selection. |
| Emulator executes the handler but stalls after enqueue | Check mailbox ownership, receiver boot state, shared-memory mapping, IRQ delivery and expected acknowledgment. Record the last trustworthy event. |
| Trace shows both cores but request ownership is unclear | Check trace loss and correlation keys. Reduce concurrency for the reference run or add a minimal diagnostic enqueue/dequeue event in a designated trace build. |

## What the receiving agent should return

Deliver an evidence report for **one product, one build, and one known route**. Include the exact commands and tool versions, product/core manifest, readable C excerpt linked to original lines, symbol lookup results, IPC registration evidence, diagnostics, and a record of unavailable inputs. If execution was requested and the platform exists, attach the fixture, expected result, actual result, and source-mapped trace. Label each claim as source-selected, linked, registered, simulator-observed, hardware-observed, or unresolved. Describe the smallest additional artifact that could resolve each material uncertainty.

Start with this task:

> Inspect the provided firmware checkout and discover how one product's host-interface image is built. Capture its compilation database and generated config. Demonstrate one active C branch and one excluded branch, resolve a handler through clangd, and give original file/line evidence. Then configure Serena on that same image and repeat the query. Add scip-clang when producing a persistent index. For the first IPC hop, give both the sender and the registered receiver, with evidence and build identity. If only the sender image is available, finish the sender analysis and identify the receiver image needed. Treat Renode as a separate executable milestone with a documented platform and a known fixture.
