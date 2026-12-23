"""Splits firmware source into functions and makes them searchable.

The index is a word search with ranking, not embeddings. It finds identifiers whole and
by their parts, so "unmap region" finds MTM_UnmapRegion.
"""

import os
import re
import sqlite3
from collections.abc import Callable, Iterator
from pathlib import Path

import tree_sitter_cpp
from tree_sitter import Language, Node, Parser

CPP = Language(tree_sitter_cpp.language())
CPP_FILES = {".c", ".cc", ".cpp", ".cxx", ".h", ".hh", ".hpp", ".hxx", ".inc", ".inl"}
OTHER_FILES = {".s", ".asm", ".scat", ".mk"}
MAX_FILE = 4 * 1024 * 1024  # Larger ones are generated tables.
CHUNK_LINES = 80
MAX_FUNCTION_LINES = 400

SCHEMA = """
CREATE TABLE chunk (id INTEGER PRIMARY KEY, file TEXT, kind TEXT, name TEXT, first INTEGER, last INTEGER, text TEXT);
CREATE INDEX chunk_place ON chunk (file, first);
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


def _functions(source: bytes) -> Iterator[tuple[str, int, int]]:
    """Name, first and last line of every function body."""
    stack: list[Node] = [Parser(CPP).parse(source).root_node]
    while stack:
        node = stack.pop()
        if node.type != "function_definition":
            stack.extend(node.named_children)
            continue
        name = node.child_by_field_name("declarator")
        while name and name.type != "function_declarator":
            name = name.child_by_field_name("declarator") or next(
                (c for c in name.named_children if c.type == "function_declarator"), None
            )
        name = name and name.child_by_field_name("declarator")
        if not name:  # A macro confused the parser, and this may be a whole class. Look inside.
            stack.extend(node.named_children)
            continue
        text = " ".join(name.text.decode("utf-8", "replace").split())
        if not text.startswith("operator"):
            text = re.sub(r"^(?:[\w$]+ )+", "", text)  # "bool Map::Find" after an unknown macro.
        outer = node.parent if node.parent and node.parent.type == "template_declaration" else node
        yield text, outer.start_point[0] + 1, node.end_point[0] + 1


def chunks(text: str, is_cpp: bool) -> Iterator[tuple[str, str, int, int, str]]:
    """Kind, name, first line, last line and text. Every line that is not blank is in one chunk."""
    lines = text.removesuffix("\n").split("\n")
    spans = sorted(_functions(text.encode()), key=lambda s: (s[1], -s[2])) if is_cpp else []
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
        db.executescript("PRAGMA journal_mode=OFF; PRAGMA synchronous=OFF;" + SCHEMA)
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
            for kind, function, first, last, body in chunks(text, path.suffix.lower() in CPP_FILES):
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


def _rows(index: Path, sql: str, args: tuple) -> list[dict]:
    db = sqlite3.connect(f"{index.resolve().as_uri()}?mode=ro", uri=True)
    try:
        db.row_factory = sqlite3.Row
        return [dict(r) for r in db.execute(sql, args)]
    finally:
        db.close()


def users(index: Path, name: str, limit: int = 200) -> list[dict]:
    """Functions whose text holds this name, without those called that. The text decides, so a comment also counts."""
    rows = _rows(
        index,
        "SELECT file, chunk.name, first, last, text FROM word JOIN chunk ON chunk.id = word.rowid"
        " WHERE word MATCH ? AND kind = 'function' ORDER BY file, first LIMIT ?",
        (f'body : "{name.lower()}"', limit),
    )
    return [
        r for r in rows if base_name(r["name"]) != name and re.search(rf"\b{re.escape(name)}\b", r["text"])
    ]


def defined(index: Path, name: str) -> bool:
    return bool(
        _rows(
            index,
            "SELECT 1 FROM chunk WHERE name = ? OR name LIKE ? ESCAPE '!' LIMIT 1",
            (name, "%::" + re.sub(r"([!%_])", r"!\1", name)),
        )
    )


def base_name(function: str) -> str:
    """CEXECom::Handle(int) is Handle."""
    return function.split("(")[0].split("::")[-1].strip()


def search(index: Path, query: str, limit: int = 10) -> list[dict]:
    terms = dict.fromkeys(words(query).lower().split())
    if not terms:
        return []
    return _rows(
        index,
        "SELECT file, kind, chunk.name, first, last, text FROM word JOIN chunk ON chunk.id = word.rowid"
        " WHERE word MATCH ? ORDER BY bm25(word, 6.0, 1.0) LIMIT ?",
        (" OR ".join(f'"{t}"' for t in terms), limit),
    )
