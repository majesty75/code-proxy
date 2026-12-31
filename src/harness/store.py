"""SQLite storage for projects, their files and runs, run events, AXF statistics and coverage."""

import json
import sqlite3
import threading
import time
from pathlib import Path

from . import schema


class Store:
    def __init__(self, path: Path):
        path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._db = sqlite3.connect(path, check_same_thread=False, isolation_level=None)
        self._db.row_factory = sqlite3.Row
        self._db.execute("PRAGMA journal_mode=WAL")
        schema.prepare(self._db, path)
        # A run cannot survive a restart: its worker thread is gone.
        self._db.execute(
            "UPDATE runs SET status='interrupted', finished=?, message='The harness was closed during this run'"
            " WHERE status='running'",
            (time.time(),),
        )

    def _all(self, sql: str, args=()) -> list[sqlite3.Row]:
        with self._lock:
            return self._db.execute(sql, args).fetchall()

    def _write(self, sql: str, args=()) -> int:
        with self._lock:
            return self._db.execute(sql, args).lastrowid

    def create_run(self, project_id: int, inputs: dict, simulated: bool) -> int:
        return self._write(
            "INSERT INTO runs (project_id, created, status, simulated, inputs) VALUES (?, ?, 'running', ?, ?)",
            (project_id, time.time(), simulated, json.dumps(inputs)),
        )

    def finish_run(self, run_id: int, status: str, message: str) -> None:
        self._write(
            "UPDATE runs SET status=?, message=?, finished=? WHERE id=?",
            (status, message, time.time(), run_id),
        )

    def set_result(self, run_id: int, result: dict) -> None:
        self._write("UPDATE runs SET result=? WHERE id=?", (json.dumps(result), run_id))

    @staticmethod
    def _run(row: sqlite3.Row) -> dict:
        run = dict(row)
        run["inputs"], run["result"] = json.loads(run["inputs"]), json.loads(run["result"])
        run["simulated"] = bool(run["simulated"])
        return run

    def runs(self) -> list[dict]:
        return [self._run(r) for r in self._all("SELECT * FROM runs ORDER BY id DESC")]

    def run(self, run_id: int) -> dict | None:
        rows = self._all("SELECT * FROM runs WHERE id=?", (run_id,))
        return self._run(rows[0]) if rows else None

    def remove_run(self, run_id: int) -> None:
        """Its coverage must be gone already. The tokens it used stay in the totals of the project."""
        with self._lock:
            self._db.execute("BEGIN")
            try:
                self._db.execute("UPDATE usage_attempts SET run_id=NULL WHERE run_id=?", (run_id,))
                self._db.execute("DELETE FROM events WHERE run_id=?", (run_id,))
                self._db.execute("DELETE FROM runs WHERE id=?", (run_id,))
                self._db.execute("COMMIT")
            except BaseException:
                self._db.execute("ROLLBACK")
                raise

    def add_event(self, run_id: int, step: str, kind: str, node: str, text: str) -> dict:
        ts = time.time()
        event_id = self._write(
            "INSERT INTO events (run_id, ts, step, kind, node, text) VALUES (?,?,?,?,?,?)",
            (run_id, ts, step, kind, node, text),
        )
        return dict(id=event_id, run_id=run_id, ts=ts, step=step, kind=kind, node=node, text=text)

    def events(self, run_id: int) -> list[dict]:
        return [dict(r) for r in self._all("SELECT * FROM events WHERE run_id=? ORDER BY id", (run_id,))]

    def axf(self, sha256: str) -> dict | None:
        rows = self._all("SELECT stats FROM axf WHERE sha256=?", (sha256,))
        return json.loads(rows[0]["stats"]) if rows else None

    def save_axf(self, sha256: str, stats: dict) -> None:
        self._write("INSERT OR REPLACE INTO axf VALUES (?, ?)", (sha256, json.dumps(stats)))

    def files(self) -> list[dict]:
        return [dict(r) for r in self._all("SELECT * FROM files ORDER BY id DESC")]

    def file(self, file_id: int | None) -> dict | None:
        rows = self._all("SELECT * FROM files WHERE id=?", (file_id,))
        return dict(rows[0]) if rows else None

    def file_by_hash(self, kind: str, sha256: str) -> dict | None:
        rows = self._all("SELECT * FROM files WHERE kind=? AND sha256=?", (kind, sha256))
        return dict(rows[0]) if rows else None

    def add_file(self, kind: str, name: str, size: int, sha256: str) -> dict:
        return self.file(
            self._write(
                "INSERT INTO files (kind, name, label, size, sha256, added) VALUES (?,?,?,?,?,?)",
                (kind, name, name, size, sha256, time.time()),
            )
        )

    def rename_file(self, file_id: int, label: str) -> None:
        self._write("UPDATE files SET label=? WHERE id=?", (label, file_id))

    def remove_file(self, file_id: int) -> None:
        self._write("DELETE FROM files WHERE id=?", (file_id,))

    @staticmethod
    def _project(row: sqlite3.Row) -> dict:
        return (
            dict(row)
            | {k: json.loads(row[k]) for k in ("axfs", "files", "settings", "inputs")}
            | {"prepared": json.loads(row["prepared"] or "{}")}
        )

    def projects(self) -> list[dict]:
        return [self._project(r) for r in self._all("SELECT * FROM projects ORDER BY id DESC")]

    def project(self, project_id: int) -> dict | None:
        rows = self._all("SELECT * FROM projects WHERE id=?", (project_id,))
        return self._project(rows[0]) if rows else None

    def add_project(self, name: str, source_root: str, settings: dict) -> int:
        return self._write(
            "INSERT INTO projects (name, source_root, settings) VALUES (?,?,?)",
            (name, source_root, json.dumps(settings)),
        )

    def change_project(self, project_id: int, **values) -> None:
        """values: columns of the project."""
        texts = [v if isinstance(v, str) else json.dumps(v) for v in values.values()]
        self._write(
            f"UPDATE projects SET {', '.join(f'{name}=?' for name in values)} WHERE id=?",
            (*texts, project_id),
        )

    def save_attempt(
        self, project_id: int, session: str, run_id: int | None, receipt: dict, agent: str = "triage"
    ) -> None:
        self._write(
            "INSERT INTO usage_attempts (project_id, session, run_id, created, receipt, agent)"
            " VALUES (?,?,?,?,?,?) ON CONFLICT(project_id, session) DO UPDATE SET receipt=excluded.receipt",
            (project_id, session, run_id, time.time(), json.dumps(receipt), agent),
        )

    def attempts(self, project_id: int) -> list[dict]:
        rows = self._all("SELECT receipt, agent FROM usage_attempts WHERE project_id=?", (project_id,))
        return [json.loads(row["receipt"]) | {"agent": row["agent"]} for row in rows]

    def agent_decisions(self, project_id: int) -> list[dict]:
        rows = self._all(
            "SELECT f.axf, f.gap, f.category, f.confidence, f.review, f.created, a.run_id FROM findings f"
            " LEFT JOIN usage_attempts a ON f.project_id=a.project_id"
            " AND json_extract(f.detail,'$.session')=a.session"
            " WHERE f.project_id=? AND f.author='agent' ORDER BY f.id",
            (project_id,),
        )
        return [dict(row) for row in rows]

    def remove_project(self, project_id: int) -> None:
        """With its runs. Its coverage must be gone already."""
        self._write("DELETE FROM usage_attempts WHERE project_id=?", (project_id,))
        self._write(
            "DELETE FROM events WHERE run_id IN (SELECT id FROM runs WHERE project_id=?)", (project_id,)
        )
        self._write("DELETE FROM runs WHERE project_id=?", (project_id,))
        self._write("DELETE FROM findings WHERE project_id=?", (project_id,))
        self._write("DELETE FROM link_rules WHERE project_id=?", (project_id,))
        self._write("DELETE FROM test_proposals WHERE project_id=?", (project_id,))
        self._write("DELETE FROM projects WHERE id=?", (project_id,))

    # Coverage. The results of a run are in the order of the blocks.

    def coverage_blocks(self, axf: str) -> list[tuple]:
        return [
            tuple(r)
            for r in self._all(
                "SELECT start, end, overlay, file, line, module, function, entry, bytes, branches FROM coverage_blocks WHERE axf=? ORDER BY n",
                (axf,),
            )
        ]

    def coverage_runs(self, project_id: int, axf: str, results: bool = False) -> list[dict]:
        columns = "id, core, name, added, recorded, complete, sha256, run_id" + (
            ", results" if results else ""
        )
        rows = self._all(
            f"SELECT {columns} FROM coverage_runs WHERE project_id=? AND axf=? ORDER BY id", (project_id, axf)
        )
        return [dict(r) | {"complete": bool(r["complete"])} for r in rows]

    def add_coverage(self, blocks: list[tuple] | None, values: dict) -> int:
        """blocks: only for the first run of an AXF."""
        with self._lock:
            self._db.execute("BEGIN")
            try:
                if blocks:
                    rows = ((values["axf"], n, *block) for n, block in enumerate(blocks))
                    self._db.executemany(
                        f"INSERT INTO coverage_blocks VALUES (?,?{',?' * len(blocks[0])})", rows
                    )
                names = ", ".join(values)
                added = self._db.execute(
                    f"INSERT INTO coverage_runs ({names}) VALUES ({', '.join('?' * len(values))})",
                    tuple(values.values()),
                ).lastrowid
                self._db.execute("COMMIT")
            except BaseException:
                self._db.execute("ROLLBACK")
                raise
        return added

    def add_import(
        self, coverage_id: int, project_id: int, at: float, inputs: dict, result: dict, message: str
    ) -> int:
        """Makes an ended run for an imported recording."""
        with self._lock:
            self._db.execute("BEGIN")
            try:
                run_id = self._db.execute(
                    "INSERT INTO runs (project_id, created, finished, status, message, simulated, inputs, result)"
                    " VALUES (?, ?, ?, 'done', ?, 0, ?, ?)",
                    (project_id, at, at, message, json.dumps(inputs), json.dumps(result)),
                ).lastrowid
                self._db.execute("UPDATE coverage_runs SET run_id=? WHERE id=?", (run_id, coverage_id))
                self._db.execute("COMMIT")
            except BaseException:
                self._db.execute("ROLLBACK")
                raise
        return run_id

    def run_of_coverage(self, coverage_id: int) -> dict | None:
        rows = self._all("SELECT run_id FROM coverage_runs WHERE id=?", (coverage_id,))
        return self.run(rows[0]["run_id"]) if rows and rows[0]["run_id"] else None

    def coverage_ids(self, project_id: int) -> list[int]:
        return [r["id"] for r in self._all("SELECT id FROM coverage_runs WHERE project_id=?", (project_id,))]

    def coverage_of_run(self, run_id: int) -> list[int]:
        return [r["id"] for r in self._all("SELECT id FROM coverage_runs WHERE run_id=?", (run_id,))]

    def remove_coverage(self, coverage_id: int) -> str:
        """Returns the hash of its export if no other run uses that file."""
        rows = self._all("SELECT sha256 FROM coverage_runs WHERE id=?", (coverage_id,))
        if not rows:
            return ""
        self._write("DELETE FROM coverage_runs WHERE id=?", (coverage_id,))
        self._write("DELETE FROM coverage_blocks WHERE axf NOT IN (SELECT axf FROM coverage_runs)")
        return (
            ""
            if self._all("SELECT 1 FROM coverage_runs WHERE sha256=?", (rows[0]["sha256"],))
            else rows[0]["sha256"]
        )

    # Findings: why a gap did not run. Older ones are kept.

    @staticmethod
    def _finding(row: sqlite3.Row) -> dict:
        return dict(row) | {"needs_review": bool(row["needs_review"]), "detail": json.loads(row["detail"])}

    def findings(self, project_id: int, axf: str) -> list[dict]:
        return [
            self._finding(r)
            for r in self._all(
                "SELECT * FROM findings WHERE project_id=? AND axf=? ORDER BY id", (project_id, axf)
            )
        ]

    def finding(self, finding_id: int) -> dict | None:
        rows = self._all("SELECT * FROM findings WHERE id=?", (finding_id,))
        return self._finding(rows[0]) if rows else None

    def add_finding(
        self,
        project_id: int,
        axf: str,
        gap: str,
        category: str,
        summary: str,
        author: str,
        confidence: str = "",
        needs_review: bool = False,
        detail: dict | None = None,
    ) -> int:
        """author: agent or person."""
        return self._write(
            "INSERT INTO findings (project_id, axf, gap, category, summary, confidence, needs_review, author, created, detail) VALUES (?,?,?,?,?,?,?,?,?,?)",
            (
                project_id,
                axf,
                gap,
                category,
                summary,
                confidence,
                needs_review,
                author,
                time.time(),
                json.dumps(detail or {}),
            ),
        )

    def review_finding(self, finding_id: int, review: str) -> None:
        """review: accepted or rejected."""
        self._write("UPDATE findings SET review=? WHERE id=?", (review, finding_id))

    # Rules of the link agent. Rejected ones stay, so that they are not proposed again.

    def rules(self, project_id: int) -> list[dict]:
        rows = self._all("SELECT * FROM link_rules WHERE project_id=? ORDER BY id", (project_id,))
        return [dict(r) | {k: json.loads(r[k]) for k in ("rule", "detail")} for r in rows]

    def add_rule(self, project_id: int, rule: dict, reason: str, detail: dict) -> int:
        return self._write(
            "INSERT INTO link_rules (project_id, rule, reason, created, detail) VALUES (?,?,?,?,?)",
            (project_id, json.dumps(rule), reason, time.time(), json.dumps(detail)),
        )

    def decide_rule(self, project_id: int, rule_id: int, state: str) -> bool:
        """state: confirmed or rejected."""
        with self._lock:
            done = self._db.execute(
                "UPDATE link_rules SET state=? WHERE id=? AND project_id=?", (state, rule_id, project_id)
            )
            return done.rowcount > 0

    # Proposals of the test writer. The runs that try one name it in their inputs.

    def proposals(self, project_id: int) -> list[dict]:
        rows = self._all("SELECT * FROM test_proposals WHERE project_id=? ORDER BY id DESC", (project_id,))
        return [dict(r) | {k: json.loads(r[k]) for k in ("target", "detail")} for r in rows]

    def proposal(self, project_id: int, proposal_id: int) -> dict | None:
        return next((p for p in self.proposals(project_id) if p["id"] == proposal_id), None)

    def add_proposal(
        self,
        project_id: int,
        axf: str,
        view: str,
        gap: str,
        target: dict,
        kind: str,
        command: str,
        detail: dict,
    ) -> int:
        """target: the lines to reach. They stay the same when the gap gets another ID."""
        return self._write(
            "INSERT INTO test_proposals (project_id, axf, view, gap, target, kind, command, created, detail)"
            " VALUES (?,?,?,?,?,?,?,?,?)",
            (project_id, axf, view, gap, json.dumps(target), kind, command, time.time(), json.dumps(detail)),
        )

    def decide_proposal(self, proposal_id: int, state: str, command: str, by: str = "person") -> None:
        """state: proposed, approved or rejected. by: person or loop."""
        self._write(
            "UPDATE test_proposals SET state=?, command=?, decided_by=? WHERE id=?",
            (state, command, "" if state == "proposed" else by, proposal_id),
        )
