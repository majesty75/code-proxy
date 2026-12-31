import io
import json
import re
from pathlib import Path

import openpyxl
from test_coverage import add, export, get, summary
from test_triage import FINDING, STATES, c, choose, gaps, rows, session  # noqa: F401  c is the fixture.

from harness import gaps as g


def test_what_each_recording_adds(c):  # noqa: F811
    add(c, export(rows({**STATES, 7: "ok", 6: "never"})), name="tc_two")
    add(c, export(rows({**STATES, 7: "ok", 11: "never"})), name="tc_three")
    newest, middle, first = summary(c)["runs"]
    assert [(r["hits"], r["new"], r["only"], r["adds"]) for r in (first, middle, newest)] == [
        (5, 5, 0, True),
        (5, 1, 0, True),
        (5, 0, 0, False),
    ]
    assert sum(r["new"] for r in summary(c)["runs"]) == summary(c)["hit"] + summary(c)["partial"] == 6
    assert (first["new_ways"], middle["new_ways"]) == (2, 0)

    where = {"module": "main", "entry": 0x1000}
    hot = get(c, "F/recordings", function="hot(int)", **where)
    assert [(r["name"], r["lines"], r["only"]) for r in hot] == [
        ("tc_one", 5, 0),
        ("tc_two", 5, 0),
        ("tc_three", 5, 0),
    ]
    assert get(c, "F/recordings", function="cold(int)", **where) == []
    c.delete(f"/api/coverage/{newest['id']}")
    assert [(r["name"], r["only"]) for r in get(c, "F/recordings", function="hot(int)", **where)] == [
        ("tc_one", 1),
        ("tc_two", 1),
    ]


def report(c, **params):  # noqa: F811
    return c.get(f"/api/projects/{c.project}/coverage/F/report", params=params)


def test_the_reports(c):  # noqa: F811
    session(c)("record_finding", finding=FINDING)
    choose(c, gaps(c)[1]["id"], "BACKGROUND_IDLE", '=1+1 <script>alert("x")</script>')
    page = report(c)
    assert re.fullmatch(
        r'attachment; filename="coverage-[\w.-]+-F-[\d-]+\.html"', page.headers["content-disposition"]
    )
    text = page.text
    assert (
        "No test sends more than 3." in text
        and "50.0%" in text
        and "Waits for a review" in text
        and "main.cpp:7–8" in text
    )
    assert "<script" not in text and "&lt;script&gt;" in text
    assert "if (x" not in text  # No source.

    book = openpyxl.load_workbook(io.BytesIO(report(c, format="xlsx").content))
    assert book.sheetnames == ["Summary", "Modules", "Functions", "Gaps", "Recordings"]
    first, second, third = ([cell.value for cell in row] for row in book["Gaps"].iter_rows(min_row=2))
    assert (
        first[1:8] == ["hot(int)", "main.cpp", 7, 8, 2, "Genuine test gap", "No test sends more than 3."]
        and first[-1] == "Waits for a review"
    )
    assert second[7].startswith("=1+1") and book["Gaps"]["H3"].data_type == "s"  # Text and no formula.
    assert third[6] == "Not triaged yet"
    (module,) = book["Modules"].iter_rows(min_row=2, values_only=True)
    assert module == ("main", 2, 0.5, 10, 5, 0, 5, 0, 0.5)
    assert not any(
        "if (x" in str(cell) for page in book for row in page.iter_rows(values_only=True) for cell in row
    )


def test_no_report_without_a_recording(c):  # noqa: F811
    c.delete(f"/api/coverage/{c.first}")
    assert report(c).status_code == 404


def test_the_ui_and_the_reports_use_the_same_words():
    path = Path(__file__).parents[1] / "ui/src/lib/categories.json"
    categories = json.loads(path.read_text(encoding="utf-8"))
    assert {key: (row["title"], row["next"]) for key, row in categories.items()} == g.TITLES
