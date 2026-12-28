# Coverage Harness

A local workbench for firmware trace capture, line coverage, gap investigation and review. One project owns its source trees, executable images, cores, recording settings and triage policy.

## Run locally

[Prerequisites](docs/prerequisites.md) lists everything a PC needs, including the hardware for real recordings.

Use Python 3.12 or newer with uv, and Node 24 with npm. From the repository root run

```sh
uv sync --locked
cd ui
npm ci
npm run build
cd ..
uv run harness --demo --browser
```

Open http://127.0.0.1:8737. Create a project pointing to a local source directory. For a small local example use the absolute path to tests/fixtures. Select a project core and enter a test command. In demo mode a command containing “fail” simulates a burst failure. Demo uses a separate data directory. Never use demo activity as evidence of performance.

For development keep the backend running and run `npm run dev` in ui. Vite proxies /api. For real recording omit --demo only on a provisioned lab machine. Real runs can restart TRACE32 and reload the board driver. Review the selected device, script and launch command first. The default data directory is ~/.coverage-harness. Back it up with the service stopped before upgrading. Use --data to select an isolated directory.

## Guide

- [Prerequisites](docs/prerequisites.md): PC, hardware, TRACE32, board, project files and software
- [Architecture](docs/architecture.md): parts, data flow, storage, agents, API and how to extend it
- [Stack and checks](docs/stack.md): libraries, tests, CI and packaging
- [Engineering rules](AGENTS.md)

Features:

- [Projects and setup](docs/features/projects.md)
- [Test runs and live graph](docs/features/runs.md)
- [Coverage and review](docs/features/coverage.md)
- [Triage policy and runtime](docs/features/triage.md)
- [Test writer](docs/features/test-writer.md), which proposes a test for a gap
- [Run and project summaries](docs/features/summaries.md), with the summary agent
- [Usage, engineering impact and quality](docs/features/impact.md), with the definition of every figure

[PLAN.md](PLAN.md) holds the recording procedure, the decisions and the next steps. [docs/agents.md](docs/agents.md) covers source retrieval and the agent runtime.
