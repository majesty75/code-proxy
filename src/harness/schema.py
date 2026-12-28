"""The database schema and the upgrades from older versions."""

import json
import sqlite3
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
CREATE TABLE IF NOT EXISTS usage_attempts (
  project_id INTEGER NOT NULL REFERENCES projects(id),
  session TEXT NOT NULL,
  run_id INTEGER REFERENCES runs(id),
  created REAL NOT NULL,
  receipt TEXT NOT NULL,
  agent TEXT NOT NULL DEFAULT 'triage',
  PRIMARY KEY (project_id, session)
);
CREATE TABLE IF NOT EXISTS findings (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  project_id INTEGER NOT NULL REFERENCES projects(id),
  axf TEXT NOT NULL,
  gap TEXT NOT NULL,
  category TEXT NOT NULL,
  summary TEXT NOT NULL,
  confidence TEXT NOT NULL DEFAULT '',
  needs_review INTEGER NOT NULL DEFAULT 0,
  review TEXT NOT NULL DEFAULT '',
  author TEXT NOT NULL,
  created REAL NOT NULL,
  detail TEXT NOT NULL DEFAULT '{}'
);
CREATE TABLE IF NOT EXISTS link_rules (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  project_id INTEGER NOT NULL REFERENCES projects(id),
  rule TEXT NOT NULL,
  reason TEXT NOT NULL,
  state TEXT NOT NULL DEFAULT 'proposed',
  created REAL NOT NULL,
  detail TEXT NOT NULL DEFAULT '{}'
);
CREATE TABLE IF NOT EXISTS test_proposals (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  project_id INTEGER NOT NULL REFERENCES projects(id),
  axf TEXT NOT NULL,
  view TEXT NOT NULL,
  gap TEXT NOT NULL,
  target TEXT NOT NULL,
  kind TEXT NOT NULL,
  command TEXT NOT NULL,
  state TEXT NOT NULL DEFAULT 'proposed',
  created REAL NOT NULL,
  detail TEXT NOT NULL DEFAULT '{}'
);
CREATE INDEX IF NOT EXISTS findings_by_axf ON findings (project_id, axf);
"""


def prepare(db: sqlite3.Connection, path: Path) -> None:
    """Creates what is missing and brings older data up to date. Safe to repeat."""
    db.executescript(SCHEMA)
    _add_column(db, "runs", "result", "TEXT NOT NULL DEFAULT '{}'")
    _add_column(db, "projects", "tester_root", "TEXT NOT NULL DEFAULT ''")
    _add_column(db, "runs", "project_id", "INTEGER REFERENCES projects(id)")
    _add_column(db, "coverage_runs", "project_id", "INTEGER REFERENCES projects(id)")
    _add_column(db, "usage_attempts", "agent", "TEXT NOT NULL DEFAULT 'triage'")
    if db.execute("SELECT 1 FROM sqlite_master WHERE name='firmware'").fetchone():
        backup = path.with_name("before-projects.db")
        if not backup.exists():
            db.execute("VACUUM INTO ?", (str(backup),))
        db.execute("BEGIN")
        try:
            _firmware_to_projects(db)
            db.execute("COMMIT")
        except BaseException:
            db.execute("ROLLBACK")
            raise


def _add_column(db: sqlite3.Connection, table: str, name: str, kind: str) -> None:
    if name not in {row["name"] for row in db.execute(f"PRAGMA table_info({table})")}:
        db.execute(f"ALTER TABLE {table} ADD COLUMN {name} {kind}")


def _firmware_to_projects(db: sqlite3.Connection) -> None:
    """Older versions had one list of firmware, files and runs, and one set of settings.
    Every firmware becomes a project."""
    kept = {row["key"]: json.loads(row["value"]) for row in db.execute("SELECT key, value FROM kv")}
    settings, picked = kept.get("settings", {}), kept.get("selection", {})
    stored = db.execute("SELECT id, kind, sha256 FROM files ORDER BY id DESC").fetchall()
    files = [file["id"] for file in stored if file["kind"] != "axf"]
    hashes = {file["id"]: file["sha256"] for file in stored}
    owner: dict[str, int] = {}  # Project of an AXF. The oldest one, if several use it.
    for old in db.execute("SELECT * FROM firmware ORDER BY id").fetchall():
        chosen = picked.get("firmware") == old["id"]
        inputs = {k: v for k, v in picked.items() if k != "firmware"} if chosen else {}
        db.execute(
            "INSERT INTO projects (id, name, source_root, axfs, files, settings, inputs, prepared)"
            " VALUES (?,?,?,?,?,?,?,?)",
            (
                old["id"],
                old["name"],
                old["source_root"],
                old["axfs"],
                json.dumps(files),
                json.dumps(settings),
                json.dumps(inputs),
                old["prepared"],
            ),
        )
        for file_id in json.loads(old["axfs"]).values():
            owner.setdefault(hashes.get(file_id, ""), old["id"])
    # A simulated run may have had no firmware. It stays in the database without a project.
    db.execute(
        "UPDATE runs SET project_id = (SELECT id FROM projects"
        " WHERE id = json_extract(runs.inputs, '$.picked.firmware')) WHERE project_id IS NULL"
    )
    for sha, project_id in owner.items():
        db.execute(
            "UPDATE coverage_runs SET project_id = coalesce("
            "(SELECT project_id FROM runs WHERE runs.id = run_id), ?) WHERE axf = ? AND project_id IS NULL",
            (project_id, sha),
        )
    db.execute("DROP TABLE firmware")
    db.execute("DELETE FROM kv WHERE key IN ('settings', 'selection')")
