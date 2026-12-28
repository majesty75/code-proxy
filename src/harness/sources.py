"""Splits firmware source into functions and definitions, and makes them searchable.

The index is a word search with ranking, not embeddings. It finds identifiers whole and
by their parts, so "unmap region" finds MTM_UnmapRegion. It holds the whole text, so grep and
the search for uses need no other file. It knows nothing about what was built.
"""

import os
import re
import sqlite3
import time
from collections import Counter
from collections.abc import Callable, Iterator
from contextlib import closing
from fnmatch import fnmatch
from pathlib import Path

import regex

from . import relations
from .syntax import base_name, outline, parse, places

CPP_FILES = {".c", ".cc", ".cpp", ".cxx", ".h", ".hh", ".hpp", ".hxx", ".inc", ".inl"}
OTHER_FILES = {".s", ".asm", ".scat", ".mk"}
MAX_FILE = 4 * 1024 * 1024  # Larger ones are generated tables.
CHUNK_LINES = 80
MAX_FUNCTION_LINES = 400
FORMAT = 3  # Raise it when the tables change. An older index is then built again.

SCHEMA = """
CREATE TABLE chunk (id INTEGER PRIMARY KEY, file TEXT, kind TEXT, name TEXT, first INTEGER, last INTEGER, text TEXT);
CREATE INDEX chunk_place ON chunk (file, first);
CREATE TABLE definition (name TEXT, base TEXT, kind TEXT, file TEXT, first INTEGER, last INTEGER);
CREATE INDEX definition_base ON definition (base);
CREATE INDEX definition_place ON definition (file, first);
CREATE VIRTUAL TABLE word USING fts5(name, body, content='', tokenize="unicode61 tokenchars '_'");
"""


def source_files(root: Path) -> Iterator[Path]:
    for folder, subfolders, names in os.walk(root):
        subfolders[:] = sorted(d for d in subfolders if d not in (".git", ".svn"))
        for name in sorted(names):
            if Path(name).suffix.lower() in CPP_FILES | OTHER_FILES:
                yield Path(folder, name)


def decode(data: bytes) -> str:
    for encoding in ("utf-8-sig", "cp949"):  # cp949: Korean Windows.
        try:
            return data.decode(encoding)
        except UnicodeDecodeError:
            pass
    return data.decode("latin-1")


def chunks(text: str, found: list[tuple[str, str, int, int]]) -> Iterator[tuple[str, str, int, int, str]]:
    """Kind, name, first line, last line and text. Every line that is not blank is in one chunk."""
    lines = text.removesuffix("\n").split("\n")
    spans = sorted((d[1:] for d in found if d[0] == "function"), key=lambda s: (s[1], -s[2]))
    pieces, at = [], 1
    for name, first, last in spans:
        if first < at:  # Shares a line with the one before it.
            continue
        pieces.append(("other", "", at, first - 1, CHUNK_LINES))
        pieces.append(("function", name, first, last, MAX_FUNCTION_LINES))
        at = last + 1
    pieces.append(("other", "", at, len(lines), CHUNK_LINES))
    for kind, name, first, last, size in pieces:
        for start in range(first, last + 1, size):
            end = min(start + size - 1, last)
            body = "\n".join(lines[start - 1 : end])
            if body.strip():
                yield kind, name, start, end, body


def words(text: str) -> str:
    """Identifiers, plus the parts of names like MTM_UnmapRegion."""
    found = []
    for token in re.findall(r"\w+", text):
        found.append(token)
        parts = re.findall(r"[A-Z]+(?![a-z])|[A-Z]?[a-z]+|\d+|[^\W\d_a-zA-Z]+", token)
        if len(parts) > 1:
            found.extend(parts)
    return " ".join(found)


def build(root: Path, target: Path, progress: Callable[[int, int], None]) -> dict:
    """Writes a new index to target. Only reads below root."""
    target.parent.mkdir(parents=True, exist_ok=True)
    target.unlink(missing_ok=True)
    files = list(source_files(root))
    functions = count = 0
    skipped = []
    db = sqlite3.connect(target)
    try:
        db.executescript(
            f"PRAGMA journal_mode=OFF; PRAGMA synchronous=OFF; PRAGMA user_version={FORMAT};"
            + SCHEMA
            + relations.SCHEMA
        )
        for n, path in enumerate(files):
            progress(n, len(files))
            name = path.relative_to(root).as_posix()
            try:
                if path.stat().st_size > MAX_FILE:
                    skipped.append(name)
                    continue
                text = decode(path.read_bytes()).replace("\r\n", "\n")
            except OSError:
                skipped.append(name)
                continue
            defined = []
            if path.suffix.lower() in CPP_FILES:
                tree = parse(text)
                defined = list(outline(tree))
                relations.save(db, name, tree)
            db.executemany(
                "INSERT INTO definition VALUES (?,?,?,?,?,?)",
                ((n, base_name(n), kind, name, first, last) for kind, n, first, last in defined),
            )
            for kind, function, first, last, body in chunks(text, defined):
                count += 1
                functions += kind == "function"
                db.execute(
                    "INSERT INTO chunk VALUES (?,?,?,?,?,?,?)",
                    (count, name, kind, function, first, last, body),
                )
                db.execute(
                    "INSERT INTO word (rowid, name, body) VALUES (?,?,?)",
                    (count, words(f"{function} {path.stem}"), words(body)),
                )
        db.commit()
    finally:
        db.close()
    return {"files": len(files) - len(skipped), "functions": functions, "chunks": count, "skipped": skipped}


def rows(index: Path, sql: str, args: tuple = ()) -> list[dict]:
    db = sqlite3.connect(f"{index.resolve().as_uri()}?mode=ro", uri=True)
    try:
        db.row_factory = sqlite3.Row
        return [dict(r) for r in db.execute(sql, args)]
    finally:
        db.close()


def current(index: Path) -> bool:
    """Whether this version of the harness can use the index."""
    try:
        return rows(index, "PRAGMA user_version")[0]["user_version"] == FORMAT
    except sqlite3.Error:
        return False


def files(index: Path) -> list[str]:
    return [r["file"] for r in rows(index, "SELECT DISTINCT file FROM chunk ORDER BY file")]


def definitions(index: Path, name: str) -> list[dict]:
    """Everything with this name. A::Find finds only that one, Find also finds A::Find."""
    found = rows(
        index,
        "SELECT * FROM definition WHERE base = ? ORDER BY kind = 'declaration', file, first",
        (base_name(name),),
    )
    return [r for r in found if "::" not in name or f"::{r['name']}".endswith(f"::{name.split('(')[0]}")]


def around(index: Path, file: str, line: int, *kinds: str) -> dict | None:
    """The smallest definition of these kinds that holds a line."""
    found = rows(
        index,
        f"SELECT * FROM definition WHERE file = ? AND kind IN ({','.join('?' * len(kinds))})"
        " AND first <= ? AND last >= ? ORDER BY last - first LIMIT 1",
        (file, *kinds, line, line),
    )
    return found[0] if found else None


def excerpt(index: Path, file: str, first: int, last: int) -> str:
    """The indexed text of these lines. Blank parts can be missing in the index and stay blank."""
    lines = [""] * (last - first + 1)
    for part in rows(
        index,
        "SELECT first, text FROM chunk WHERE file = ? AND first <= ? AND last >= ? ORDER BY first",
        (file, last, first),
    ):
        for n, line in enumerate(part["text"].split("\n"), part["first"] - first):
            if 0 <= n < len(lines):
                lines[n] = line
    return "\n".join(lines)


def _whole(index: Path, chunk: dict) -> tuple[int, str]:
    """First line and text of the function that a chunk is part of, because long ones are split."""
    own = around(index, chunk["file"], chunk["first"], "function") if chunk["kind"] == "function" else None
    if not own or (own["first"], own["last"]) == (chunk["first"], chunk["last"]):
        return chunk["first"], chunk["text"]
    return own["first"], excerpt(index, own["file"], own["first"], own["last"])


def uses(index: Path, name: str, limit: int = 400) -> tuple[list[dict], bool]:
    """Every place in code that names this, and whether there are more.

    function: the one around it, or empty. inside: outside of functions, what is defined there.
    kind: see syntax.use. Also condition for #if, and list for the initial value of a variable, such as a table."""
    name = base_name(name)
    hits = rows(
        index,
        "SELECT file, kind, chunk.name, first, last, text FROM word JOIN chunk ON chunk.id = word.rowid"
        " WHERE word MATCH ? ORDER BY file, first LIMIT ?",
        ('body : "' + name.lower().replace('"', "") + '"', limit + 1),
    )
    seen, found, defined = set(), [], {}
    for own in definitions(index, name):
        defined.setdefault(own["file"], set()).add(own["first"])
    for row in hits[:limit]:
        if name not in row["text"]:
            continue
        first, text = _whole(index, row)
        if (row["file"], first) in seen:
            continue
        seen.add((row["file"], first))
        lines = text.split("\n")
        for n, kind in sorted(set(places(text, name))):
            inside, at = "", first + n
            if row["kind"] != "function" and kind != "condition":
                own = around(index, row["file"], at, "variable", "field", "macro", "enumerator", "type")
                if not own or at in defined.get(row["file"], ()):  # It is declared or defined here.
                    continue
                inside = f"{own['kind']} {own['name']}"
                kind = "list" if own["kind"] == "variable" else kind
            found.append(
                {
                    "file": row["file"],
                    "line": at,
                    "function": row["name"],
                    "inside": inside,
                    "kind": kind,
                    "text": lines[n].strip(),
                }
            )
    return found, len(hits) > limit


def grep(
    index: Path,
    pattern: str,
    path: str = "",
    ignore_case: bool = False,
    limit: int = 100,
    seconds: float = 20,
) -> dict:
    """Lines that match a regular expression. path: part of a file name, or a pattern with *."""
    try:
        wanted = regex.compile(pattern, regex.MULTILINE | (regex.IGNORECASE if ignore_case else 0))
    except regex.error as e:
        raise ValueError(f"Not a regular expression: {e}") from None
    path, end = path.replace("\\", "/").lower(), time.monotonic() + seconds
    found, files, before = [], Counter(), None
    with closing(sqlite3.connect(f"{index.resolve().as_uri()}?mode=ro", uri=True)) as db:
        for file, function, first, text in db.execute(
            "SELECT file, name, first, text FROM chunk ORDER BY file, first"
        ):
            if path and not (fnmatch(file.lower(), path) if "*" in path else path in file.lower()):
                continue
            lines = None
            try:
                for match in wanted.finditer(text, timeout=max(0.01, end - time.monotonic())):
                    at = first + text.count("\n", 0, match.start())
                    if not match[0] or (file, at) == before:
                        continue
                    before, lines = (file, at), lines or text.split("\n")
                    files[file] += 1
                    if len(found) < limit:
                        found.append(
                            {
                                "file": file,
                                "line": at,
                                "function": function,
                                "text": lines[at - first].strip(),
                            }
                        )
            except TimeoutError:
                raise ValueError("This expression takes too long. Use a simpler one") from None
    return {"matches": found, "total": files.total(), "files": len(files), "most": files.most_common(10)}


def search(index: Path, query: str, limit: int = 10) -> list[dict]:
    terms = dict.fromkeys(words(query).lower().split())
    if not terms:
        return []
    return rows(
        index,
        "SELECT file, kind, chunk.name, first, last, text FROM word JOIN chunk ON chunk.id = word.rowid"
        " WHERE word MATCH ? ORDER BY bm25(word, 6.0, 1.0) LIMIT ?",
        (" OR ".join(f'"{t}"' for t in terms), limit),
    )
