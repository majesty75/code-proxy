# OpenCode headless probes

Checks on the lab PC whether the harness can drive OpenCode 2.x as its agent runner through the SSO login, before any runner code is written.

| Probe | Question |
|---|---|
| `1_basic` | Does `opencode run` work headless with the SSO login? Is a custom `--session` ID accepted? |
| `2_continue` | Does `--session` continue the same conversation? The harness needs this to send a rejected answer back |
| `3_shell_denied` | Is a denied action refused cleanly, or does the run hang on a permission prompt? |
| `4_triage` | Does the model call MCP tools, and fix an answer that `record_finding` rejects? |

The probe config in [opencode.json](opencode.json) denies every action except the tools of [probe_mcp.py](probe_mcp.py), which serves one fake gap. Nothing in this folder touches the board, TRACE32 or real source.

## Run

From this folder, with `uv` and `opencode` on PATH:

```powershell
uv run --no-project python run_probes.py
uv run --no-project python run_probes.py --service      # if --standalone fails to log in
uv run --no-project python run_probes.py --model <provider/model>
```

## Send back

- `out/summary.json`
- `out/1_basic.stdout.jsonl`, for the shape of the `--format json` output
- `out/findings.jsonl`
- Any `out/*.stderr.txt` that is not empty

Check them for anything sensitive before sharing. They contain only the probe prompts and the fake gap, plus whatever the model and OpenCode print.

If OpenCode rejects `opencode.json`, the V2 config keys differ from the docs. Send the error text.
