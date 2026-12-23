# Stack and checks

[architecture.md](architecture.md) explains how the parts work together.

## Libraries

| Area | Library | Used for |
|---|---|---|
| Interface | React 19, TypeScript, Vite | The web page and its build |
| | Lucide | Icons |
| | Fontsource Geist and JetBrains Mono | Fonts that work without internet |
| Server | FastAPI, Uvicorn, Pydantic | JSON API, event stream, validation |
| | SQLite | All stored data, and the source search index |
| | pywebview | The desktop window on Windows |
| Hardware | lauterbach-trace32-rcl | The TRACE32 Remote API |
| | psutil | Whether a TRACE32 that does not answer is still at work |
| | ADB, installed separately | The board |
| Analysis | pyelftools, itanium-demangler | AXF symbols, lines, overlays and calls, and readable C++ names |
| | tree-sitter with the C++ grammar | Splitting source into functions and definitions |
| | regex | Pattern search with a time limit |
| Agents | OpenCode, installed separately | Runs the model with your sign-in |
| | mcp | The tool servers of the agents |
| Reports | XlsxWriter | Excel reports |

Dialogs, menus and charts use native HTML and SVG with shared components. There is no telemetry, and the page loads nothing from the internet. Only the agents send data out, to the model that OpenCode is set up with.

Licenses are in [NOTICE](../NOTICE), [LICENSES](../LICENSES) and `ui/public/licenses`. The package includes all of them. Add the license text when you bundle another font or script.

## Checks

From the root:

```sh
uv run ruff check src tests tools
uv run ruff format --check src tests tools
uv run pytest -q -n auto
```

In `ui`:

```sh
npm run check
npm test
npm run build
```

`npm run check` runs oxlint, the type check and Prettier. `npm run format` fixes the formatting.

The browser test needs Chrome and a finished build:

```sh
uv run python tests/workbench_ui.py
```

It starts two harnesses with temporary data folders. In the simulated one it goes through setup, a run, coverage, review and history. In the other one the real recorder works with the stand-ins for the board and TRACE32, including a TRACE32 that stops answering. Set `HARNESS_BROWSER` to use another Chromium channel.

[The Checks workflow](../.github/workflows/checks.yml) runs all of this on GitHub for every pull request and for `main`.

| Tests | Cover | Stand-ins |
|---|---|---|
| `tests/` | Recording, coverage, agents, figures, API, migrations | `fake_adb.py`, `fake_trace32.py`, `fake_opencode.py` |
| `ui/src/**/*.test.*` | Screens, live updates, calculations | `ui/src/test`: sample data and an API that answers from a table |
| `ui/e2e` | The whole app in a browser | The simulated run, and the recorder with `fake_adb.py` and `fake_trace32.py` |

The stand-in for the board needs a POSIX shell, so the recorder tests are skipped on Windows.

Not covered by any of these: the real board and TRACE32, and a real model with its sign-in. Check them in the lab. [architecture.md](architecture.md#not-confirmed-yet) lists the open points.

## Make a package

```sh
cd ui && npm ci && npm run build && cd ..
uv run python tools/record_checks.py
uv build --wheel
```

The build writes the page to `src/harness/web`, and `record_checks.py` writes the test results for the Software checks page to `src/harness/checks.json`. Neither is in the repository, but both belong in the package.

## Before a release

Use an empty folder with `--data`. Create two projects with different cores, edit one and check that the other did not change. Run the demo once with a normal command and once with one that contains `fail`, and stop a third run. Look at both themes, a narrow window and a very long command. Import a coverage file and follow a gap from the summary to its source.
