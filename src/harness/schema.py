"""The database schema."""

import sqlite3
from pathlib import Path

VERSION = 1  # Raise it whenever older data no longer fits, also for the values in it.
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
  decided_by TEXT NOT NULL DEFAULT '',
  created REAL NOT NULL,
  detail TEXT NOT NULL DEFAULT '{}'
);
CREATE INDEX IF NOT EXISTS findings_by_axf ON findings (project_id, axf);
"""


class WrongVersion(Exception):
    """The data folder is from another version of the harness."""


def prepare(db: sqlite3.Connection, path: Path) -> None:
    """Creates the tables of a new database. There are no upgrades, so an older one is left alone."""
    if db.execute("SELECT 1 FROM sqlite_master WHERE name='runs'").fetchone():
        if db.execute("PRAGMA user_version").fetchone()[0] != VERSION:
            raise WrongVersion(
                f"The data in {path.parent} is from another version of the harness, which cannot be read. "
                "Rename this folder, or choose a new one with --data"
            )
    db.executescript(SCHEMA)
    db.execute(f"PRAGMA user_version={VERSION}")
