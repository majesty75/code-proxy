"""The tests of the tester, read from its source.

A test is a function that one macro line registers: MACRO(Function, "SHORT" or NULL, "{Category}"). Only the
function is required. The tester does not declare the parameters of a test, so they are the names that its
code asks for. A name that is put together at run time cannot be found this way.
"""

import re
from functools import lru_cache
from pathlib import Path

from . import sources

NAME = r"[A-Za-z_]\w*"
DEPTH = 3  # How far the parameters are followed into helpers.
KEYWORDS = {"if", "while", "for", "switch", "return", "sizeof", "catch"}


def read(index: Path, macro: str) -> list[dict]:
    """By name. parameters_complete: false when the code asks for some in a way that is not understood."""
    return _read(index, macro, index.stat().st_mtime_ns) if macro else []


@lru_cache(maxsize=4)
def _read(index: Path, macro: str, _changed: int) -> list[dict]:
    line = re.compile(rf"^[ \t]*{re.escape(macro)}[ \t]*\(((?:\"[^\"\n]*\"|[^()\"\n])*)\)", re.M)
    found = {}
    for chunk in sources.rows(
        index, "SELECT file, first, text FROM chunk WHERE instr(text, ?) ORDER BY file, first", (macro,)
    ):
        for match in line.finditer(chunk["text"]):
            function, *rest = (a.strip() for a in re.findall(r'(?:"[^"]*"|[^,"])+', match[1])) or [""]
            if not re.fullmatch(NAME, function) or function in found:
                continue
            short, category = (_string(a) for a in (*rest, "", "")[:2]) if rest else ("", "")
            found[function] = {
                "name": function,
                "short": short,
                "category": category.strip("{} "),
                "registered": f"{chunk['file']}:{chunk['first'] + chunk['text'].count(chr(10), 0, match.start())}",
            } | _function(index, function)
    return sorted(found.values(), key=lambda t: t["name"].lower())


def _string(argument: str) -> str:
    match = re.fullmatch(r'"([^"]*)"', argument)
    return match[1] if match else ""


def _function(index: Path, name: str) -> dict:
    own = _definition(index, name)
    if not own:
        return {"file": "", "line": 0, "parameters": [], "parameters_complete": False}
    names, complete = _parameters(index, own, {name}, DEPTH)
    return {
        "file": own["file"],
        "line": own["first"],
        "parameters": list(dict.fromkeys(names)),
        "parameters_complete": complete,
    }


def _definition(index: Path, name: str) -> dict | None:
    return next((d for d in sources.definitions(index, name) if d["kind"] == "function"), None)


def code(index: Path, name: str) -> str:
    """The code of a function without its comments. Empty when it was not found."""
    own = _definition(index, name)
    return _plain(sources.excerpt(index, own["file"], own["first"], own["last"])) if own else ""


def _plain(text: str) -> str:
    return re.sub(r'("(?:\\.|[^"\\\n])*")|//[^\n]*|/\*.*?\*/', lambda m: m[1] or " ", text, flags=re.S)


def _parameters(index: Path, own: dict, seen: set[str], depth: int) -> tuple[list[str], bool]:
    text = _plain(sources.excerpt(index, own["file"], own["first"], own["last"]))
    head, _, body = text.partition("{")
    # The list of parameters is the last argument, in tests as well as in most helpers.
    given = re.search(rf"({NAME})\s*(?:\[\s*\])?\s*\)[^()]*$", head)
    if not given:
        return [], True
    variables, names, complete = [given[1]], [], True
    for statement in re.split(r"[;{}]", body):
        own_use = re.compile(rf"\b(?:{'|'.join(variables)})\b")
        if not own_use.search(statement):
            continue
        asked = re.findall(rf'"({NAME})"', statement)
        names += asked
        # Parameters[name], where name is not a text.
        if re.search(rf"{own_use.pattern}\s*(?:\[|(?:\.|->)\s*Contains\s*\()\s*[A-Za-z_]", statement):
            complete = False
        for before, callee in _handed_to(statement, own_use):
            if callee in KEYWORDS or callee in seen:
                continue
            if before:  # Parser parser(Parameters): the names are asked from the new object.
                variables.append(callee)
                continue
            seen.add(callee)
            definition = _definition(index, callee) if depth else None
            if definition:
                more, all_found = _parameters(index, definition, seen, depth - 1)
                names, complete = names + more, complete and all_found
            elif not asked:
                complete = False
    return names, complete


def _handed_to(statement: str, variable: re.Pattern) -> list[tuple[str, str]]:
    """The calls that get the variable itself, each with the type before it when it is a declaration."""
    found = []
    for use in re.finditer(variable.pattern + r"\s*[,)]", statement):
        depth, at = 0, use.start()
        while at and depth <= 0:
            at -= 1
            depth += {"(": 1, ")": -1}.get(statement[at], 0)
        call = re.search(rf"(?:({NAME})\s*[&*]?\s+)?({NAME})\s*$", statement[:at]) if depth > 0 else None
        if call:
            found.append(("" if call[1] in (None, "return", "else") else call[1], call[2]))
    return found


def find(tests: list[dict], name: str) -> dict | None:
    """By its name or its short name."""
    return next((t for t in tests if name and name in (t["name"], t["short"])), None)
