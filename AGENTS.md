# Coverage Harness engineering guide

These rules apply to the repository. Read README.md and the relevant feature contract in docs/features before changing a workflow. PLAN.md gives the hardware procedure and the decisions. Keep decisions, proposals and verified results distinct.

## Organization and boundaries

- Keep the React composition root, navigation and live synchronization in ui/src/app. Put shared primitives in ui/src/components/ui, charts in ui/src/components/charts, contracts and formatting in ui/src/lib, and screens and their tests in ui/src/features/<area>. Shared code never imports a screen. Keep global tokens and layout rules in ui/src/styles.
- Keep Python composition and CLI in src/harness/app.py and nothing else there. Group HTTP contracts and routes in src/harness/api, one routes(services) function per area. Keep product calculations in src/harness/insights, free of HTTP and processes, and device and analysis adapters in focused modules under src/harness. Only src/harness/agents may know which program or API runs a model. Store owns SQLite and migrations. Use tests/ for Python and co-locate UI tests with their unit.
- Prefer a small library with a maintained API when it solves a real integration or accessibility problem. Commit lockfile updates. Keep bundled fonts and licenses available offline. Never hand edit generated web assets or copy the design prototype into the runtime.
- Keep each change reviewable. Update affected docs, tests and both ends of a contract together. Preserve local work, license notices and operational provenance. Omit code-generation credits. Do not include credentials, proprietary source, session logs or personal paths in fixtures or exports.

## Interaction and visual system

- Match the look of the existing screens. Use neutral surfaces, an indigo action color, one primary action per context and compact, consistent spacing. Support light and dark through semantic CSS variables. Use sans for interface text and mono for identifiers, paths, numbers where aligned, and logs.
- Build from shared Button, Field, Input, Select, Dialog, Panel, Badge, table and navigation primitives. Extend variants centrally. Use standard elements with keyboard access, visible focus, labels, textual status and accessible names for icon actions. Dialogs must trap focus and allow Escape. Respect reduced motion.
- Use equal flexible tracks with zero minimum content width. Keep long values readable via wrapping, scrolling or an accessible detail view. Test narrow and wide views. Keep forms terse with visible labels and “Enter …” placeholders. Never prefill sample values. Use real defaults only for settings. Confirm destructive actions and show actionable failures.
- Every screen needs a useful empty state. Show loading, disconnected, partial and unavailable states accurately. Never rely on color alone. Preserve unsaved edits across stream events. Avoid controls with no action.

## TypeScript and React

- Strict TypeScript, two spaces, single quotes, no semicolons. Use named function components and typed props, PascalCase component files, camelCase values and use-prefixed hooks. Prefer literal unions, unknown at trust boundaries and exhaustive narrowing. Avoid any, blanket type assertions and suppressed errors.
- Derive display data from the server snapshot and local form state. Use stable IDs, scoped query keys and cleanup for subscriptions and timers. Cancel or ignore stale requests. Keep mutations in explicit handlers, handle rejections and prevent duplicate submission. Keep business calculations independent from JSX.
- Use the typed HTTP helper. Test screens with the helpers in ui/src/test. Preserve the backend's snake_case on the wire. No raw HTML injection. Put reusable styles in classes, reserve inline variables for calculated data. Format with the checked-in formatter.

## Python and firmware

- Python 3.12+, PEP 8, four spaces, double quotes, snake_case functions and PascalCase models. Annotate new public functions. Validate external inputs with Pydantic. Keep HTTP status translation at the boundary and calculations independently testable. Document units, invariants and non-obvious hardware constraints.
- Keep blocking I/O off the event loop. Bound external processes and honor cancellation. Use parameterized SQL, transactions for dependent writes, and backwards compatible defaults for existing databases. Preserve local-only access, path validation, file ownership and agent tool permissions.
- A core belongs to a project. Resolve images from project configuration. Preserve run snapshots after edits. Never merge incompatible builds, credit missing evidence, convert a partial capture to a miss or let an agent override a human decision.
- Track observed usage separately from estimates. Unknown is distinct from zero. Count cached input once and preserve retries. Document metric cohorts and denominators. Never infer an avoided defect from coverage alone. Mark demo data at every boundary.
- Models explain and code calculates. Check every agent answer against recorded facts before saving it, and keep a calculated fallback for summaries.

## Verification

Run uv run ruff check, uv run ruff format --check and uv run pytest -n auto, then in ui run npm run check, npm test and npm run build. Run uv run python tests/workbench_ui.py after a change to navigation or a screen. CI repeats all of them. Fix lint findings, or switch a rule off with the reason next to it. Use fixtures for board, TRACE32 and agent calls. Exercise a clean data directory, legacy configuration, both themes, navigation, validation, long content and failure paths. Never use a real board or a production database for a smoke test. Record any checks that could not be run.
