"""SQLite storage for projects, their files and runs, run events, AXF statistics and coverage."""

import json
import sqlite3
import threading
import time
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS kv (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS runs (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  project_id INTEGER REFERENCES projects(id),
  created REAL NOT NULL,
  finished REAL,
  status TEXT NOT NULL,
  message TEXT NOT NULL DEFAULT '',
  simulated INTEGER NOT NULL,
  inputs TEXT NOT NULL,
  result TEXT NOT NULL DEFAULT '{}'
);
CREATE TABLE IF NOT EXISTS events (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  run_id INTEGER NOT NULL REFERENCES runs(id),
  ts REAL NOT NULL,
  step TEXT NOT NULL,
  kind TEXT NOT NULL,
  node TEXT NOT NULL,
  text TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS events_by_run ON events (run_id, id);
CREATE TABLE IF NOT EXISTS files (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  kind TEXT NOT NULL,
  name TEXT NOT NULL,
  label TEXT NOT NULL,
  size INTEGER NOT NULL,
  sha256 TEXT NOT NULL,
  added REAL NOT NULL,
  UNIQUE (kind, sha256)
);
CREATE TABLE IF NOT EXISTS projects (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  name TEXT NOT NULL,
  source_root TEXT NOT NULL,
  tester_root TEXT NOT NULL DEFAULT '',
  axfs TEXT NOT NULL DEFAULT '{}',
  files TEXT NOT NULL DEFAULT '[]',
  settings TEXT NOT NULL DEFAULT '{}',
  inputs TEXT NOT NULL DEFAULT '{}',
  prepared TEXT
);
CREATE TABLE IF NOT EXISTS axf (sha256 TEXT PRIMARY KEY, stats TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS coverage_blocks (
  axf TEXT NOT NULL,
  n INTEGER NOT NULL,
  start INTEGER NOT NULL,
  end INTEGER NOT NULL,
  overlay TEXT NOT NULL,
  file TEXT NOT NULL,
  line INTEGER NOT NULL,
  module TEXT NOT NULL,
  function TEXT NOT NULL,
  entry INTEGER NOT NULL,
  bytes INTEGER NOT NULL,
  branches INTEGER NOT NULL,
  PRIMARY KEY (axf, n)
) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS coverage_runs (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  project_id INTEGER REFERENCES projects(id),
  axf TEXT NOT NULL,
  core TEXT NOT NULL,
  name TEXT NOT NULL,
  added REAL NOT NULL,
  recorded INTEGER,
  complete INTEGER NOT NULL,
  sha256 TEXT NOT NULL,
  run_id INTEGER REFERENCES runs(id),
  results BLOB NOT NULL
);
"""


class Store:
    def __init__(self, path: Path):
        path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._db = sqlite3.connect(path, check_same_thread=False, isolation_level=None)
        self._db.row_factory = sqlite3.Row
        self._db.execute("PRAGMA journal_mode=WAL")
        self._db.executescript(SCHEMA)
        self._upgrade(path)
        # A run cannot survive a restart: its worker thread is gone.
        self._db.execute(
            "UPDATE runs SET status='interrupted', finished=?, message='The harness was closed during this run'"
            " WHERE status='running'",
            (time.time(),),
        )

    def _upgrade(self, path: Path) -> None:
        """Older versions had one list of firmware, files and runs, and one set of settings.
        Every firmware becomes a project. The old database is kept next to the new one."""
        def add_column(table: str, name: str, kind: str) -> None:
            if name not in {row["name"] for row in self._db.execute(f"PRAGMA table_info({table})")}:
                self._db.execute(f"ALTER TABLE {table} ADD COLUMN {name} {kind}")

        add_column("runs", "result", "TEXT NOT NULL DEFAULT '{}'")
        add_column("projects", "tester_root", "TEXT NOT NULL DEFAULT ''")
        add_column("runs", "project_id", "INTEGER REFERENCES projects(id)")
        add_column("coverage_runs", "project_id", "INTEGER REFERENCES projects(id)")
        if not self._all("SELECT 1 FROM sqlite_master WHERE name='firmware'"):
            return
        settings, picked = self.get("settings", {}), self.get("selection", {})
        files = [f["id"] for f in self.files() if f["kind"] != "axf"]
        hashes = {f["id"]: f["sha256"] for f in self.files()}
        backup = path.with_name("before-projects.db")
        if not backup.exists():
            self._db.execute("VACUUM INTO ?", (str(backup),))
        self._db.execute("BEGIN")
        try:
            owner: dict[str, int] = {}  # Project of an AXF. The oldest one, if several use it.
            for old in self._db.execute("SELECT * FROM firmware ORDER BY id").fetchall():
                inputs = {k: v for k, v in picked.items() if k != "firmware"} if picked.get("firmware") == old["id"] else {}
                self._db.execute(
                    "INSERT INTO projects (id, name, source_root, axfs, files, settings, inputs, prepared) VALUES (?,?,?,?,?,?,?,?)",
                    (old["id"], old["name"], old["source_root"], old["axfs"], json.dumps(files), json.dumps(settings), json.dumps(inputs), old["prepared"]))
                for file_id in json.loads(old["axfs"]).values():
                    owner.setdefault(hashes.get(file_id, ""), old["id"])
            # A simulated run may have had no firmware. It stays in the database without a project.
            self._db.execute(
                "UPDATE runs SET project_id = (SELECT id FROM projects WHERE id = json_extract(runs.inputs, '$.picked.firmware')) WHERE project_id IS NULL")
            for sha, project_id in owner.items():
                self._db.execute(
                    "UPDATE coverage_runs SET project_id = coalesce((SELECT project_id FROM runs WHERE runs.id = run_id), ?) WHERE axf = ? AND project_id IS NULL",
                    (project_id, sha))
            self._db.execute("DROP TABLE firmware")
            self._db.execute("DELETE FROM kv WHERE key IN ('settings', 'selection')")
            self._db.execute("COMMIT")
        except BaseException:
            self._db.execute("ROLLBACK")
            raise

    def _all(self, sql: str, args=()) -> list[sqlite3.Row]:
        with self._lock:
            return self._db.execute(sql, args).fetchall()

    def _write(self, sql: str, args=()) -> int:
        with self._lock:
            return self._db.execute(sql, args).lastrowid

    def get(self, key: str, default):
        rows = self._all("SELECT value FROM kv WHERE key=?", (key,))
        return json.loads(rows[0]["value"]) if rows else default

    def set(self, key: str, value) -> None:
        self._write("INSERT OR REPLACE INTO kv VALUES (?, ?)", (key, json.dumps(value)))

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
        return self.file(self._write(
            "INSERT INTO files (kind, name, label, size, sha256, added) VALUES (?,?,?,?,?,?)",
            (kind, name, name, size, sha256, time.time()),
        ))

    def rename_file(self, file_id: int, label: str) -> None:
        self._write("UPDATE files SET label=? WHERE id=?", (label, file_id))

    def remove_file(self, file_id: int) -> None:
        self._write("DELETE FROM files WHERE id=?", (file_id,))

    @staticmethod
    def _project(row: sqlite3.Row) -> dict:
        return dict(row) | {k: json.loads(row[k]) for k in ("axfs", "files", "settings", "inputs")} | {"prepared": json.loads(row["prepared"] or "{}")}

    def projects(self) -> list[dict]:
        return [self._project(r) for r in self._all("SELECT * FROM projects ORDER BY id DESC")]

    def project(self, project_id: int) -> dict | None:
        rows = self._all("SELECT * FROM projects WHERE id=?", (project_id,))
        return self._project(rows[0]) if rows else None

    def add_project(self, name: str, source_root: str, settings: dict) -> int:
        return self._write("INSERT INTO projects (name, source_root, settings) VALUES (?,?,?)", (name, source_root, json.dumps(settings)))

    def change_project(self, project_id: int, **values) -> None:
        """values: columns of the project."""
        texts = [v if isinstance(v, str) else json.dumps(v) for v in values.values()]
        self._write(f"UPDATE projects SET {', '.join(f'{name}=?' for name in values)} WHERE id=?", (*texts, project_id))

    def remove_project(self, project_id: int) -> None:
        """With its runs. Its coverage must be gone already."""
        self._write("DELETE FROM events WHERE run_id IN (SELECT id FROM runs WHERE project_id=?)", (project_id,))
        self._write("DELETE FROM runs WHERE project_id=?", (project_id,))
        self._write("DELETE FROM projects WHERE id=?", (project_id,))

    # Coverage. The results of a run are in the order of the blocks.

    def coverage_blocks(self, axf: str) -> list[tuple]:
        return [tuple(r) for r in self._all(
            "SELECT start, end, overlay, file, line, module, function, entry, bytes, branches FROM coverage_blocks WHERE axf=? ORDER BY n", (axf,))]

    def coverage_runs(self, project_id: int, axf: str, results: bool = False) -> list[dict]:
        columns = "id, core, name, added, recorded, complete, sha256, run_id" + (", results" if results else "")
        rows = self._all(f"SELECT {columns} FROM coverage_runs WHERE project_id=? AND axf=? ORDER BY id", (project_id, axf))
        return [dict(r) | {"complete": bool(r["complete"])} for r in rows]

    def add_coverage(self, blocks: list[tuple] | None, values: dict) -> int:
        """blocks: only for the first run of an AXF."""
        with self._lock:
            self._db.execute("BEGIN")
            try:
                if blocks:
                    rows = ((values["axf"], n, *block) for n, block in enumerate(blocks))
                    self._db.executemany(f"INSERT INTO coverage_blocks VALUES (?,?{',?' * len(blocks[0])})", rows)
                names = ", ".join(values)
                added = self._db.execute(
                    f"INSERT INTO coverage_runs ({names}) VALUES ({', '.join('?' * len(values))})", tuple(values.values())
                ).lastrowid
                self._db.execute("COMMIT")
            except BaseException:
                self._db.execute("ROLLBACK")
                raise
        return added

    def coverage_ids(self, project_id: int) -> list[int]:
        return [r["id"] for r in self._all("SELECT id FROM coverage_runs WHERE project_id=?", (project_id,))]

    def remove_coverage(self, coverage_id: int) -> str:
        """Returns the hash of its export if no other run uses that file."""
        rows = self._all("SELECT sha256 FROM coverage_runs WHERE id=?", (coverage_id,))
        if not rows:
            return ""
        self._write("DELETE FROM coverage_runs WHERE id=?", (coverage_id,))
        self._write("DELETE FROM coverage_blocks WHERE axf NOT IN (SELECT axf FROM coverage_runs)")
        return "" if self._all("SELECT 1 FROM coverage_runs WHERE sha256=?", (rows[0]["sha256"],)) else rows[0]["sha256"]

    def old_measurements(self) -> list[dict]:
        """Coverage of the first version, which kept no functions or branches."""
        if not self._all("SELECT 1 FROM sqlite_master WHERE name='measurements'"):
            return []
        return [dict(r) for r in self._all("SELECT axf, core, name, complete, sha256, run_id FROM measurements ORDER BY id")]

    def drop_old_measurements(self) -> None:
        self._write("DROP TABLE IF EXISTS measurements")
        self._write("DROP TABLE IF EXISTS blocks")
