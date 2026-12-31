"""A report of one view for people without the harness: one HTML file, or an Excel workbook.

It names files, functions and lines, but holds no source text.
"""

import io
import time
from html import escape
from pathlib import PureWindowsPath

import xlsxwriter

from . import gaps

STYLE = """
:root { color-scheme: light; --soft: #6f6f6f; --line: #e8e8e8; }
* { box-sizing: border-box; }
body { max-width: 1040px; margin: 0 auto; padding: 32px 24px 64px; font: 14px/1.5 system-ui, 'Segoe UI', sans-serif; color: #171717; background: #fff; }
h1 { margin: 0; font-size: 24px; } h2 { margin: 36px 0 10px; font-size: 17px; } h3 { margin: 20px 0 6px; font-size: 14px; }
p { margin: 6px 0; } .soft, small { color: var(--soft); }
.big { margin: 20px 0 6px; font-size: 40px; line-height: 1.1; font-weight: 600; }
.bar { display: flex; gap: 2px; height: 12px; margin: 8px 0; } .bar i { flex: 1 1 0; min-width: 2px; }
.key { display: inline-block; width: 10px; height: 10px; margin-right: 6px; border-radius: 3px; }
.totals { display: flex; flex-wrap: wrap; gap: 4px 28px; } .totals b { margin-left: 6px; }
table { width: 100%; border-collapse: collapse; font-size: 13px; font-variant-numeric: tabular-nums; }
th, td { padding: 5px 16px 5px 0; text-align: right; vertical-align: top; font-weight: 400; border-top: 1px solid var(--line); }
th { color: var(--soft); font-size: 12px; } td { overflow-wrap: anywhere; } td.t, th.t { text-align: left; }
details { border-top: 1px solid var(--line); padding: 5px 0; } summary { cursor: pointer; } summary b { margin-right: 10px; }
details table { margin: 6px 0 10px 18px; width: calc(100% - 18px); }
@media print { body { max-width: none; padding: 0; } tr, summary { break-inside: avoid; } }
"""
STATES = (
    ("hit", "Fully ran", "#198b43"),
    ("partial", "Partly ran", "#e0a21a"),
    ("missed", "Missed", "#b82d35"),
    ("unknown", "Unknown", "#a3a3a3"),
)

AUTHORS = {"person": "Person", "agent": "Triage agent"}


def _share(part: int, whole: int) -> str:
    return f"{100 * part / whole:.1f}%" if whole else "–"


def _ran(n: dict) -> int:
    return n["hit"] + n["partial"]


def _all(n: dict) -> int:
    return _ran(n) + n["missed"] + n["unknown"]


def _spans(lines) -> str:
    """12, 13 and 14 become 12–14. Lines without code in between do not split a span."""
    return f"{lines[0]}" if len(lines) == 1 else f"{lines[0]}–{lines[-1]}"


def _file(path: str) -> str:
    return PureWindowsPath(path).name


def _day(ts: float) -> str:
    return time.strftime("%Y-%m-%d %H:%M", time.localtime(ts))


def _status(finding: dict | None) -> str:
    if not finding:
        return ""
    return (
        "Waits for a review"
        if finding["to_review"]
        else "Accepted"
        if finding["review"] == "accepted"
        else ""
    )


def _notes(summary: dict) -> list[str]:
    said = []
    if summary["why"]["recording"]:
        missing = " and ".join(core for core, state in summary["cores"].items() if state != "complete")
        said.append(
            f"{summary['why']['recording']:,} lines did not run, but count as missed only after a complete recording on {missing}."
        )
    if summary["why"]["overlay"]:
        said.append(
            f"{summary['why']['overlay']:,} lines share addresses with another overlay, so hits there cannot be trusted yet."
        )
    return said


def _causes(summary: dict) -> list[tuple[str, int]]:
    return [(c, summary["causes"][c]) for c in gaps.TITLES if summary["causes"].get(c)]


def html(
    project: str,
    axf: dict,
    summary: dict,
    modules: list[dict],
    functions: dict[str, list[dict]],
    found: list[dict],
) -> bytes:
    """axf: the stored file. functions: by module. found: the gaps, as Coverage.gap_list returns them."""
    e, out = escape, []
    add = out.append
    total, ran = _all(summary), _ran(summary)
    cores = " and ".join(summary["cores"])
    add(
        f"<!doctype html><html lang=en><meta charset=utf-8><meta name=viewport content='width=device-width'><title>Coverage of {e(project)}, {cores}</title><style>{STYLE}</style>"
    )
    add(
        f"<h1>Coverage of {e(project)}</h1><p class=soft>Core {cores}, {e(axf['name'])}, SHA-256 {axf['sha256'][:12]}, written {_day(time.time())}</p>"
    )
    add(
        f"<p class=big>{_share(ran, total)}</p><p>{ran:,} of {total:,} lines ran in {len(summary['runs'])} recordings.</p><div class=bar>"
    )
    add(
        "".join(
            f"<i style='flex-grow:{summary[s]};background:{colour}'></i>"
            for s, _, colour in STATES
            if summary[s]
        )
    )
    add(
        "</div><div class=totals>"
        + "".join(
            f"<span><i class=key style='background:{colour}'></i>{title}<b>{summary[s]:,}</b></span>"
            for s, title, colour in STATES
        )
    )
    add(f"<span>Branch directions seen<b>{_share(summary['ways_seen'], summary['ways'])}</b></span></div>")
    add("".join(f"<p class=soft>{e(note)}</p>" for note in _notes(summary)))

    causes, lost = _causes(summary), summary["missed"] + summary["unknown"]
    if causes:
        add(
            f"<h2>Why {lost:,} lines did not run</h2><table><tr><th class=t>Reason<th class=t>What it leads to<th>Lines<th>Share</tr>"
        )
        for cause, lines in causes:
            title, step = gaps.TITLES[cause]
            add(f"<tr><td class=t>{title}<td class=t>{step}<td>{lines:,}<td>{_share(lines, lost)}</tr>")
        add("</table>")
        if summary["to_review"]:
            add(
                f"<p class=soft>{summary['to_review']:,} reasons of the triage agent still wait for a review.</p>"
            )

    add(
        "<h2>Recordings</h2><table><tr><th class=t>Name<th>Core<th>Added<th>Lines that ran<th>New lines<th>Only in this one<th>Recording</tr>"
    )
    for r in reversed(summary["runs"]):
        add(
            f"<tr><td class=t>{e(r['name'])}<td>{r['core']}<td>{_day(r['added'])}<td>{r['hits']:,}<td>{r['new']:,}<td>{r['only']:,}<td>{'Complete' if r['complete'] else 'Hits only'}</tr>"
        )
    add("</table>")

    add("<h2>Modules and functions</h2><p class=soft>Open a module to see its functions.</p>")
    for m in sorted(modules, key=lambda m: -m["missed"]):
        add(
            f"<details><summary><b>{e(m['name'] or 'No module')}</b>{_share(_ran(m), _all(m))} of {_all(m):,} lines, {m['missed']:,} missed</summary>"
        )
        add("<table><tr><th class=t>Function<th>Ran<th>Lines<th>Partly<th>Missed<th>Unknown<th>Branches</tr>")
        for f in functions[m["name"]]:
            add(
                f"<tr><td class=t>{e(f['name'] or 'Outside functions')}<td>{_share(_ran(f), _all(f))}<td>{_all(f):,}<td>{f['partial']:,}<td>{f['missed']:,}<td>{f['unknown']:,}<td>{_share(f['ways_seen'], f['ways'])}</tr>"
            )
        add("</table></details>")

    add("<h2>Gaps</h2>" if found else "")
    for cause in gaps.TITLES:
        own = [g for g in found if (g["finding"]["category"] if g["finding"] else gaps.OPEN) == cause]
        if not own:
            continue
        add(
            f"<details{'' if cause == gaps.OPEN else ' open'}><summary><b>{gaps.TITLES[cause][0]}</b>{len(own):,} {'gap' if len(own) == 1 else 'gaps'}</summary><table><tr><th class=t>Function<th class=t>Where<th>Lines"
        )
        add("</tr>" if cause == gaps.OPEN else "<th class=t>Explanation<th class=t>By</tr>")
        for g in own:
            add(
                f"<tr><td class=t>{e(g['function'])}<td class=t>{e(_file(g['file']))}:{_spans(g['lines'])}<td>{len(g['lines']):,}"
            )
            if f := g["finding"]:
                step = f["detail"].get("next_step")
                add(
                    f"<td class=t>{e(f['summary'])}{f'<br><small>Next: {e(step)}</small>' if step else ''}<td class=t>{AUTHORS[f['author']]}<br><small>{_status(f)}</small>"
                )
            add("</tr>")
        add("</table></details>")
    return "\n".join(out).encode()


def xlsx(
    project: str,
    axf: dict,
    summary: dict,
    modules: list[dict],
    functions: dict[str, list[dict]],
    found: list[dict],
) -> bytes:
    data = io.BytesIO()
    # Names and notes are text, also when they start with "=".
    book = xlsxwriter.Workbook(
        data,
        {
            "in_memory": True,
            "strings_to_formulas": False,
            "strings_to_urls": False,
            "strings_to_numbers": False,
        },
    )
    bold, percent = book.add_format({"bold": True}), book.add_format({"num_format": "0.0%"})

    def sheet(name: str, columns: list[tuple[str, int]], rows) -> None:
        """Columns that end in % hold a share, or nothing."""
        page, n = book.add_worksheet(name), 0
        for i, (title, width) in enumerate(columns):
            page.set_column(i, i, width, percent if title.endswith("%") else None)
        page.write_row(0, 0, [title for title, _ in columns], bold)
        for n, row in enumerate(rows, 1):
            for i, value in enumerate(row):
                if value is not None:
                    page.write(n, i, value[:32000] if isinstance(value, str) else value)
        page.freeze_panes(1, 0)
        page.autofilter(0, 0, n, len(columns) - 1)

    def share(part: int, whole: int) -> float | None:
        return part / whole if whole else None

    def numbers(n: dict) -> tuple:
        return (
            share(_ran(n), _all(n)),
            _all(n),
            n["hit"],
            n["partial"],
            n["missed"],
            n["unknown"],
            share(n["ways_seen"], n["ways"]),
        )

    counts = [
        ("Ran %", 9),
        ("Lines", 9),
        ("Fully ran", 10),
        ("Partly ran", 10),
        ("Missed", 9),
        ("Unknown", 9),
        ("Branches %", 11),
    ]

    first = book.add_worksheet("Summary")
    first.set_column(0, 0, 34)
    first.set_column(1, 1, 40, book.add_format({"align": "left"}))
    rows = [
        ("Project", project),
        ("Core", " and ".join(summary["cores"])),
        ("AXF", axf["name"]),
        ("SHA-256", axf["sha256"]),
        ("Written", _day(time.time())),
        None,
        ("Lines that ran %", share(_ran(summary), _all(summary))),
        ("Lines", _all(summary)),
        *((title, summary[s]) for s, title, _ in STATES),
        ("Branch directions seen %", share(summary["ways_seen"], summary["ways"])),
        ("Recordings", len(summary["runs"])),
        None,
        *((f"{gaps.TITLES[cause][0]}, lines", lines) for cause, lines in _causes(summary)),
        ("Reasons to review", summary["to_review"]),
        None,
        *((note,) for note in _notes(summary)),
    ]
    left_percent = book.add_format({"num_format": "0.0%", "align": "left"})
    for n, row in enumerate(rows):
        if row:
            first.write(n, 0, row[0])
            if len(row) > 1 and row[1] is not None:
                first.write(n, 1, row[1], *([left_percent] if row[0].endswith("%") else []))

    sheet(
        "Modules",
        [("Module", 34), ("Functions", 10), *counts],
        ((m["name"], m["functions"], *numbers(m)) for m in modules),
    )
    sheet(
        "Functions",
        [("Module", 28), ("Function", 48), *counts],
        ((m["name"], f["name"], *numbers(f)) for m in modules for f in functions[m["name"]]),
    )
    sheet(
        "Gaps",
        [
            ("Module", 28),
            ("Function", 48),
            ("File", 28),
            ("First line", 10),
            ("Last line", 10),
            ("Lines", 8),
            ("Reason", 28),
            ("Explanation", 60),
            ("Next step", 40),
            ("Confidence", 11),
            ("By", 14),
            ("Status", 20),
        ],
        (
            (
                g["module"],
                g["function"],
                _file(g["file"]),
                g["lines"][0],
                g["lines"][-1],
                len(g["lines"]),
                gaps.TITLES[f["category"] if f else gaps.OPEN][0],
                *(
                    (
                        f["summary"],
                        f["detail"].get("next_step") or gaps.TITLES[f["category"]][1],
                        f["confidence"],
                        AUTHORS[f["author"]],
                        _status(f),
                    )
                    if f
                    else ()
                ),
            )
            for g in found
            for f in (g["finding"],)
        ),
    )
    sheet(
        "Recordings",
        [
            ("Name", 60),
            ("Core", 7),
            ("Added", 17),
            ("Lines that ran", 14),
            ("New lines", 10),
            ("New branch directions", 21),
            ("Only in this one", 16),
            ("Complete", 10),
        ],
        (
            (
                r["name"],
                r["core"],
                _day(r["added"]),
                r["hits"],
                r["new"],
                r["new_ways"],
                r["only"],
                "Yes" if r["complete"] else "No",
            )
            for r in reversed(summary["runs"])
        ),
    )
    book.close()
    return data.getvalue()
