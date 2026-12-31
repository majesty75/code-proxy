"""Answers questions about the firmware from its source, its AXF files and its coverage together.

The source says what is written, the AXF what was built and which functions refer to each other,
and the coverage what ran. Every relation carries its proof, because they do not weigh the same:
PROVEN is in the binary, RULED follows from a rule that a person confirmed, LIKELY could also be
another function or a number that looks like an address, and WRITTEN is only in the source.
"""

import re
from collections import defaultdict
from functools import cache, cached_property
from pathlib import Path, PurePosixPath
from typing import NamedTuple

from . import codemap, sources
from .coverage import Merged
from .relations import Relations

PROVEN, RULED, LIKELY, WRITTEN = "binary", "rule", "possible", "source only"
ORDER = {PROVEN: 0, RULED: 1, LIKELY: 2, WRITTEN: 3}
MARKS = {"hit": "ran", "partial": "partly", "missed": "missed", "unknown": "unknown"}
NOT_BUILT, NO_COVERAGE = "not built", "no coverage"
MAX_SPAN = 200  # Lines per call.
MAX_HIT_LINES = 40  # Of each search result.
MAX_USES = 40  # Of each kind.
MAX_LINKS = 60


class Ways(NamedTuple):
    """How a function can be entered."""

    places: list[tuple]  # Coverage keys of the lines that call it or take its address.
    open: bool  # It can also be entered from a place without coverage, such as a table of handlers.


class CodeError(Exception):
    """The question cannot be answered. The message is shown to the user and to agents."""


class Codebase:
    """One image of one project, with the coverage of one view."""

    def __init__(
        self,
        roots: dict[str, str],
        indexes: dict[str, Path | None],
        maps: dict[str, Path],
        image: str,
        merged: Merged | None,
        rules: list[dict] = (),
    ):
        """roots and indexes: by firmware and tester. maps: of every image that has one. rules: confirmed ones."""
        self._rules = rules
        self._roots, self._indexes, self._maps, self.image, self._merged = roots, indexes, maps, image, merged
        # Per object, so that nothing outlives the session or request.
        self.lines, self.locate = cache(self.lines), cache(self.locate)
        self._built, self._function = cache(self._built), cache(self._function)

    # Files

    def has(self, code: str) -> bool:
        return bool(self._indexes.get(code))

    def index(self, code: str = "firmware") -> Path:
        index = self._indexes.get(code)
        if not index:
            raise CodeError(
                "This project has no UfsTester source, so it is unknown which tests exist"
                if code == "tester"
                else "The source is not indexed yet"
            )
        return index

    def path(self, file: str, code: str = "firmware") -> Path:
        root = self._roots.get(code)
        if not root:
            raise CodeError("This project has no UfsTester source")
        path = Path(root, file.replace("\\", "/")).resolve()
        if not path.is_relative_to(Path(root).resolve()) or not path.is_file():
            raise CodeError(f"{file} is not a file of the {code} source. Use a path as the search returns it")
        return path

    def lines(self, file: str, code: str = "firmware") -> list[str]:
        text = sources.decode(self.path(file, code).read_bytes())
        return text.replace("\r\n", "\n").removesuffix("\n").split("\n")

    @cached_property
    def _by_name(self) -> dict[str, list[str]]:
        found = defaultdict(list)
        for file in sources.files(self.index()) if self.has("firmware") else ():
            found[file.rsplit("/", 1)[-1].lower()].append(file)
        return found

    def locate(self, built: str) -> str | None:
        """The source file for a path of the build PC: the one with the longest path ending in common."""
        wanted, scores = PurePosixPath(built.replace("\\", "/").lower()).parts[::-1], defaultdict(list)
        for file in self._by_name.get(wanted[0], ()) if wanted else ():
            own, n = PurePosixPath(file.lower()).parts[::-1], 0
            while n < min(len(own), len(wanted)) and own[n] == wanted[n]:
                n += 1
            scores[n].append(file)
        best = scores[max(scores)] if scores else []
        return best[0] if len(best) == 1 else None

    @cached_property
    def relations(self) -> Relations:
        return Relations(self.index(), self._rules)

    # Coverage

    @cached_property
    def _keys(self) -> dict[str, dict[int, list[tuple]]]:
        """Coverage keys by source file and line."""
        found = defaultdict(lambda: defaultdict(list))
        for key in self._merged.lines if self._merged else ():
            if file := self.locate(key[3]):
                found[file][key[4]].append(key)
        return found

    @cached_property
    def _entries(self) -> dict[int, list[tuple[str, list[tuple]]]]:
        found = defaultdict(list)
        for functions in self._merged.modules.values() if self._merged else ():
            for (name, entry), keys in functions.items():
                found[entry & ~1].append((sources.base_name(name), keys))
        return found

    def keys(self, name: str) -> list[tuple]:
        """Coverage keys of every function with this name, as in the export or without class and arguments."""
        return [
            key
            for functions in (self._merged.modules.values() if self._merged else ())
            for (function, _), keys in functions.items()
            if name in (function, sources.base_name(function))
            for key in keys
        ]

    def _state(self, keys: list[tuple]) -> str:
        """ran as soon as one line did."""
        if not self._merged:
            return NO_COVERAGE
        states = {self._merged.state[key] for key in keys}
        if not states:
            return NOT_BUILT
        return "ran" if states & {"hit", "partial"} else "unknown" if "unknown" in states else "missed"

    def _line_state(self, file: str, line: int) -> str:
        """A line can be in several functions. The best result counts."""
        keys = self._keys.get(file, {}).get(line, ()) if self._merged else ()
        return min((self._merged.state[key] for key in keys), key=list(MARKS).index) if keys else ""

    def recordings(self, keys: list[tuple]) -> list[dict]:
        """Which recordings reached one of these lines."""
        ran = {run for key in keys for run in self._merged.reached[key]} if self._merged else ()
        return [
            {k: r[k] for k in ("id", "name", "core", "complete")}
            for r in (self._merged.runs if ran else ())
            if r["id"] in ran
        ]

    # Exact access

    def span(self, file: str, first: int, last: int, code: str = "firmware") -> str:
        text = self.lines(file, code)
        name = self.path(file, code).relative_to(Path(self._roots[code]).resolve()).as_posix()
        return "\n".join(
            f"{n:>6} {MARKS.get(self._line_state(name, n) if code == 'firmware' else '', ''):<7} {text[n - 1]}"
            for n in range(first, min(last, len(text)) + 1)
        )

    def read(self, file: str, first: int, last: int, code: str = "firmware") -> dict:
        self.path(file, code)
        if not 1 <= first <= last:
            raise CodeError("first must be at least 1 and not after last")
        end = min(last, first + MAX_SPAN - 1)
        text = self.span(file, first, end, code)
        if not text:
            raise CodeError(f"{file} has only {len(self.lines(file, code))} lines")
        return {"file": file, "source": text, "cut": end < last}

    def search(self, text: str, code: str = "firmware") -> dict:
        hits = []
        for hit in sources.search(self.index(code), text, 6):
            lines = hit["text"].split("\n")
            hits.append(hit | {"text": "\n".join(lines[:MAX_HIT_LINES]), "cut": len(lines) > MAX_HIT_LINES})
        return {"results": hits}

    def grep(self, pattern: str, path: str = "", ignore_case: bool = False, code: str = "firmware") -> dict:
        try:
            return sources.grep(self.index(code), pattern, path, ignore_case)
        except ValueError as e:
            raise CodeError(str(e)) from None

    # The map of the AXF

    def _ask(self, sql: str, *args, image: str = "") -> list[dict]:
        path = self._maps.get(image or self.image)
        return sources.rows(path, sql, args) if path else []

    def _built(self, image: str) -> dict[str, list[str]]:
        """What the AXF of an image calls each source file."""
        found = defaultdict(list)
        for row in self._ask("SELECT DISTINCT file FROM line", image=image):
            if file := self.locate(row["file"]):
                found[file].append(row["file"])
        return found

    def _holders(self, file: str, first: int, last: int, image: str = "") -> set[int]:
        """Functions of the AXF that contain code of these source lines."""
        names = self._built(image or self.image).get(file, [])
        return {
            row["function"]
            for name in names
            for row in self._ask(
                "SELECT DISTINCT function FROM line WHERE file = ? AND line BETWEEN ? AND ?",
                name,
                first,
                last,
                image=image,
            )
        }

    def _function(self, id: int) -> dict:
        return self._ask("SELECT * FROM function WHERE id = ?", id)[0]

    def _own(self, definition: dict, image: str = "") -> set[int]:
        """Functions of the AXF that are this definition. A static one can exist once per compiled file."""
        rows = self._ask(
            "SELECT DISTINCT function.* FROM name JOIN function ON function.id = name.function WHERE base = ?",
            codemap.base(definition["base"]),
            image=image,
        )
        holders = self._holders(definition["file"], definition["first"], definition["last"], image)
        return {r["id"] for r in rows if r["shared"] or r["id"] in holders}

    def _keys_at(self, function: dict) -> list[tuple]:
        """Coverage keys of a function of the AXF. Overlays share addresses, so the name decides then."""
        found = self._entries.get(function["address"], [])
        name = codemap.base(function["name"])
        named = [keys for own, keys in found if own == name]
        return [key for keys in named or ([k for _, k in found] if len(found) == 1 else []) for key in keys]

    def _place(self, file: str, line: int) -> dict:
        """A place of the AXF in the source folder."""
        own = self.locate(file) if file else None
        if not own:
            return {"file": file, "line": line} if line else {}
        text, state = self.lines(own), self._line_state(own, line)
        found = {"file": own, "line": line, "text": text[line - 1].strip() if line <= len(text) else ""}
        return found | ({"line_state": MARKS[state]} if state else {})

    def _named(self, file: str, line: int, ids: set[int]) -> set[int]:
        """Which of these functions the source names where the AXF calls one. A call can span a few lines."""
        own = self.locate(file) if file else None
        names = {id: codemap.base(self._function(id)["name"]) for id in ids}
        for count in (1, 4) if own else ():
            text = "\n".join(self.lines(own)[line - 1 : line - 1 + count])
            if found := {id for id, name in names.items() if re.search(rf"\b{re.escape(name)}\b", text)}:
                return found
        return set()

    def _links(self, column: str, ids: set[int], *kinds: str) -> list[dict]:
        """Links of the AXF. Where overlays leave a choice, the source line decides if it can."""
        rows = [
            row
            for id in sorted(ids)
            for row in self._ask(
                f"SELECT * FROM link WHERE {column} = ? AND kind IN ({','.join('?' * len(kinds))}) ORDER BY line",
                id,
                *kinds,
            )
        ]
        found = []
        for row in rows:
            proof = PROVEN if row["sure"] else LIKELY
            if not row["sure"] and row["line"]:
                others = self._ask(
                    "SELECT target FROM link JOIN function ON function.id = target"
                    " WHERE address = (SELECT address FROM function WHERE id = ?)"
                    " AND source = ? AND kind = ? AND link.file = ? AND link.line = ?",
                    row["target"],
                    row["source"],
                    row["kind"],
                    row["file"],
                    row["line"],
                )
                named = self._named(row["file"], row["line"], {o["target"] for o in others})
                if named and row["target"] not in named:
                    continue
                proof = PROVEN if len(named) == 1 else LIKELY
            found.append(row | {"proof": proof})
        return found

    # Functions

    def _definitions(self, name: str, file: str, line: int = 0) -> list[dict]:
        found = [d for d in sources.definitions(self.index(), name) if d["kind"] == "function"]
        file = file.replace("\\", "/").lower()
        near = [d for d in found if f"/{d['file']}".lower().endswith(f"/{file}")] if file else found
        return [d for d in near if d["first"] <= line <= d["last"]] or near if line else near

    def function(self, name: str, file: str = "", line: int = 0) -> dict:
        """line: of a definition, to choose between several in one file."""
        found = self._definitions(name.strip(), file, line)
        if not found:
            known = self._ask(
                "SELECT DISTINCT function.name, file, line FROM name JOIN function ON function.id = function"
                " WHERE base = ? LIMIT 20",
                codemap.base(name.split("(")[0].strip()),
            )
            if known:
                return {"name": name, "note": "In the AXF, but not found in the source", "in_axf": known}
            raise CodeError(
                f"The source has no function {name}{' in ' + file if file else ''}. Try search or grep"
            )
        if len(found) > 1:
            return {
                "name": name,
                "note": "Several functions have this name. Ask again with the file, and with the line if needed",
                "choose": [
                    {k: d[k] for k in ("name", "file", "first", "last")} | {"images": self._images(d)}
                    for d in found[:30]
                ],
            }
        own = found[0]
        file, first, last = own["file"], own["first"], own["last"]
        ids = self._own(own)
        copies = self._holders(file, first, last) - ids
        lines = self._keys.get(file, {})
        keys = {key for n in range(first, last + 1) for key in lines.get(n, ())}
        keys |= {key for id in ids for key in self._keys_at(self._function(id))}
        answer = {
            "name": own["name"],
            "file": file,
            "first": first,
            "last": last,
            "source": self.span(file, first, min(last, first + MAX_SPAN - 1)),
            "cut": last - first >= MAX_SPAN,
            "built_in": self._images(own),
            "state": self._state(list(keys)),
            "recordings": self.recordings(list(keys)),
        }
        if not self._maps.get(self.image):
            answer["note"] = f"The {self.image} AXF is not read yet, so this only shows what the source says"
        used = self._used_by(own, ids, copies)
        if chosen := self._selected("target", own["base"]):
            answer["selected_by"] = chosen
        return answer | used | self._uses_of(own, ids)

    def _selected(self, by: str, name: str) -> list[dict]:
        """Confirmed rules in which a value selects a function. by: value or target."""
        found = []
        for s in self.relations.selections:
            if s[by] != name:
                continue
            if s["sent_at"] is None:
                sent = "from outside the firmware, such as by the host"
            else:
                sent = s["sent_at"][:MAX_LINKS] or "no place found, but a variable can hold the value"
            found.append(
                {"value": s["value"], "function": s["target"], "rule": s["rule"], "sent": sent}
                | self._source_place(s["file"], s["line"])
            )
        return found[:MAX_LINKS]

    def _images(self, definition: dict) -> dict[str, str]:
        """How each image contains a function."""
        found = {}
        for image in self._maps:
            if self._own(definition, image):
                found[image] = "own code"
            elif self._holders(definition["file"], definition["first"], definition["last"], image):
                found[image] = "only inlined"
            else:
                found[image] = NOT_BUILT
        return found

    def _used_by(self, own: dict, ids: set[int], copies: set[int]) -> dict:
        """Who calls a function, and where its address is kept."""
        callers, referenced = [], []
        for link in self._links("target", ids, "call", "jump"):
            source = self._function(link["source"])
            callers.append(
                {
                    "function": source["name"],
                    "how": "call",
                    "proof": link["proof"],
                    "state": self._state(self._keys_at(source)),
                }
                | self._place(link["file"], link["line"])
            )
        named = {codemap.base(c["function"]) for c in callers}
        inside = set()
        for id in sorted(copies):
            source = self._function(id)
            inside.add(codemap.base(source["name"]))
            callers.append(
                {
                    "function": source["name"],
                    "how": "contains an inlined copy",
                    "proof": PROVEN,
                    "state": self._state(self._keys_at(source)),
                }
                | self._place(source["file"], source["line"])
            )
        found, more = sources.uses(self.index(), own["name"])
        tables = {codemap.base(u["inside"].split()[-1]): u for u in found if u["kind"] == "list"}
        for link in self._links("target", ids, "table"):
            use = tables.pop(codemap.base(link["place"]), None)
            referenced.append(
                {
                    "where": f"table {link['place']}",
                    "proof": PROVEN if use and link["proof"] == PROVEN else LIKELY,
                }
                | ({k: use[k] for k in ("file", "line", "text")} if use else {})
            )
        takers = set()
        for link in self._links("target", ids, "address"):
            source = self._function(link["source"])
            takers.add(codemap.base(source["name"]))
            referenced.append(
                {
                    "where": f"{source['name']} takes its address",
                    "proof": link["proof"],
                    "state": self._state(self._keys_at(source)),
                }
                | self._place(link["file"], link["line"])
            )
        for use in found:
            place = {k: use[k] for k in ("file", "line", "text")}
            name = sources.base_name(use["function"])
            if use["kind"] == "list":
                if codemap.base(use["inside"].split()[-1]) in tables:
                    referenced.append({"where": use["inside"], "proof": WRITTEN} | place)
            elif use["kind"] == "call":
                if name not in named | inside:
                    callers.append(
                        {
                            "function": use["function"] or use["inside"],
                            "how": "call",
                            "proof": WRITTEN,
                        }
                        | self._use_state(use)
                        | place
                    )
            elif name not in takers:
                where = f"named in {use['function'] or use['inside'] or 'a condition'}"
                referenced.append({"where": where, "proof": WRITTEN} | self._use_state(use) | place)
        callers += self._indirect(own["base"], named | inside)
        for rows in (callers, referenced):
            rows.sort(key=lambda r: (ORDER[r["proof"]], r.get("state") != "ran"))
        answer = {"callers": callers[:MAX_LINKS], "referenced_by": referenced[:MAX_LINKS]}
        if more or max(len(callers), len(referenced)) > MAX_LINKS:
            answer["more"] = "There are more. Use grep to see all"
        return answer

    def _indirect(self, target: str, known: set[str]) -> list[dict]:
        """Ways into a function that no direct call shows."""
        found = {}
        for link in self.relations.by_target[target]:
            if sources.base_name(link["function"]) in known and not link["rule"]:
                continue
            found[link["file"], link["line"], link["via"]] = (
                {
                    "function": link["function"] or link["via"],
                    "how": f"through {link['via']}",
                    "proof": RULED if link["rule"] else LIKELY,
                }
                | ({"stored_at": link["stored"]} if link["stored"] else {})
                | (self._use_state(link) if link["function"] else {})
                | self._source_place(link["file"], link["line"])
            )
        return list(found.values())

    def _source_place(self, file: str, line: int) -> dict:
        return {"file": file, "line": line, "text": self.lines(file)[line - 1].strip()}

    def _use_state(self, use: dict) -> dict:
        """state of the function around a use, and line_state of the use itself."""
        own = sources.around(self.index(), use["file"], use["line"], "function")
        if not own:
            return {}
        found = {}
        if state := self._line_state(use["file"], use["line"]):
            found["line_state"] = MARKS[state]
        lines = self._keys.get(own["file"], {})
        keys = [key for n in range(own["first"], own["last"] + 1) for key in lines.get(n, ())]
        if not keys and self._maps.get(self.image) and not self._own(own):
            if not self._holders(own["file"], own["first"], own["last"]):
                return {"state": NOT_BUILT}
        return {"state": self._state(keys)} | found

    def _uses_of(self, own: dict, ids: set[int]) -> dict:
        """What a function calls, and where it calls through a pointer."""
        callees, indirect = {}, {}
        for link in self._links("source", ids, "call", "jump", "address"):
            target = self._function(link["target"])
            key = target["id"], link["kind"] == "address"
            callees.setdefault(
                key,
                {
                    "function": target["name"],
                    "how": "takes its address" if link["kind"] == "address" else "call",
                    "proof": link["proof"],
                    "state": self._state(self._keys_at(target)),
                }
                | self._place(link["file"], link["line"]),
            )
        for link in self.relations.links:  # What it starts by a message, a table or a wrapper.
            inside = link["file"] == own["file"] and own["first"] <= link["line"] <= own["last"]
            if link["rule"] and link["function"] and inside:
                callees[link["target"], link["line"], link["via"]] = {
                    "function": link["target"],
                    "how": f"through {link['via']}",
                    "proof": RULED,
                    "state": self._state_of(link["target"]),
                } | self._source_place(link["file"], link["line"])
        for id in ids:
            for row in self._ask("SELECT DISTINCT file, line FROM line WHERE function = ?", id):
                file = self.locate(row["file"])
                if not file or (file == own["file"] and own["first"] <= row["line"] <= own["last"]):
                    continue
                other = sources.around(self.index(), file, row["line"], "function")
                if other:
                    callees.setdefault(
                        (other["file"], other["first"]),
                        {
                            "function": other["name"],
                            "how": "inlined here",
                            "proof": PROVEN,
                            "file": file,
                            "line": other["first"],
                        },
                    )
            for link in self._ask("SELECT file, line FROM link WHERE source = ? AND kind = 'indirect'", id):
                indirect[link["file"], link["line"]] = self._place(link["file"], link["line"])
        for place in indirect.values():
            place["may_reach"] = self._may_reach(place)
        rows = list(callees.values())
        answer = {"calls": rows[:MAX_LINKS], "calls_through_pointers": list(indirect.values())[:MAX_LINKS]}
        return answer | ({"more_calls": len(rows) - MAX_LINKS} if len(rows) > MAX_LINKS else {})

    def _state_of(self, name: str) -> str:
        """Whether the only function with this name ran."""
        if not self._maps.get(self.image):
            return "unknown" if self._merged else NO_COVERAGE
        found = self._ask("SELECT DISTINCT function FROM name WHERE base = ?", name)
        if len(found) == 1:
            return self._state(self._keys_at(self._function(found[0]["function"])))
        return "several functions have this name" if found else NOT_BUILT

    def _may_reach(self, place: dict) -> list[str]:
        """What a call through a pointer can lead to. The AXF can name another line of the same call."""
        near = [
            link
            for link in self.relations.links
            if link["file"] == place.get("file")
            and link["function"]
            and abs(link["line"] - place["line"]) < 4
        ]
        closest = min((abs(link["line"] - place["line"]) for link in near), default=0)
        return sorted({link["target"] for link in near if abs(link["line"] - place["line"]) == closest})[:20]

    # Everything else that has a name

    def symbol(self, name: str) -> dict:
        name = name.strip()
        found = []
        for d in sources.definitions(self.index(), name)[:20]:
            text = self.lines(d["file"])[d["first"] - 1 : min(d["last"], d["first"] + MAX_HIT_LINES - 1)]
            found.append(
                {k: d[k] for k in ("kind", "name", "file", "first", "last")} | {"text": "\n".join(text)}
            )
        active = [
            {"image": image, "value": row["value"], "compiled_files": row["units"], "example": row["example"]}
            for image in self._maps
            for row in self._ask(
                "SELECT * FROM macro WHERE name = ? OR name LIKE ? ESCAPE '!' ORDER BY units DESC LIMIT 10",
                name,
                re.sub(r"([!%_])", r"!\1", name) + "(%",
                image=image,
            )
        ]
        uses, more = sources.uses(self.index(), name)
        if not found and not active and not uses:
            raise CodeError(f"The source has nothing called {name}. Try search or grep")
        grouped: dict[str, list[dict]] = {}
        for use in uses:
            grouped.setdefault(use["kind"], []).append(
                {
                    "in": use["function"] or use["inside"],
                }
                | self._use_state(use)
                | {k: use[k] for k in ("file", "line", "text")}
            )
        answer: dict = {"name": name, "definitions": found}
        if active:
            answer["active_values"] = active
        elif any(d["kind"] == "macro" for d in found):
            answer["active_values"] = (
                "Not in the AXF. The macro was not defined there, or the AXF lists no macros"
            )
        for kind in ("write", "address", "call", "read", "condition", "list"):
            if rows := grouped.get(kind):
                rows.sort(key=lambda r: r.get("state", NOT_BUILT) == NOT_BUILT)
                answer[kind] = rows[:MAX_USES]
                if len(rows) > MAX_USES:
                    answer[f"more_{kind}"] = len(rows) - MAX_USES
        if chosen := self._selected("value", name):
            answer["selects"] = chosen
        if more:
            answer["more"] = "There are more. Use grep to see all"
        return answer

    def knows(self, name: str) -> bool:
        """Whether something with this name exists in the AXF or the source."""
        index = self._indexes.get("firmware")
        return bool(name and (self.keys(name) or (index and sources.definitions(index, name))))

    def in_axf(self, names: set[str]) -> set[str]:
        """Which of these functions any image contains with code of their own."""
        return {
            name
            for name in names
            for image in self._maps
            if self._ask("SELECT 1 FROM name WHERE base = ? LIMIT 1", codemap.base(name), image=image)
        }

    @property
    def has_maps(self) -> bool:
        return bool(self._maps)

    @property
    def has_map(self) -> bool:
        """Whether the AXF of this image is read."""
        return bool(self._maps.get(self.image))

    @cached_property
    def ways_in(self) -> dict[tuple[str, str, int], Ways]:
        """Of every function with a known way in, by module, name and entry as in the coverage.
        One question for the whole image, because asking for each function takes too long."""
        keys = {row["id"]: self._keys_at(row) for row in self._ask("SELECT * FROM function")}

        @cache
        def named(file: str) -> str:
            return PurePosixPath((file or "").replace("\\", "/")).name.lower()

        # TRACE32 and the AXF can write the same path in different ways.
        lines: dict[tuple, list[tuple]] = defaultdict(list)
        for id, own in keys.items():
            for key in own:
                lines[id, named(key[3]), key[4]].append(key)
        places, open_ = defaultdict(set), set()
        for link in self._ask("SELECT DISTINCT kind, source, target, file, line FROM link"):
            source, target = link["source"], link["target"]
            if link["kind"] == "indirect" or source == target:
                continue
            if link["kind"] == "table" or not keys.get(source):
                open_.add(target)  # Nothing shows whether the table was used, or whether the caller ran.
                continue
            at = lines.get((source, named(link["file"]), link["line"]))
            places[target].update(at or keys[source])
        if self.has("firmware"):
            for row in self._ask("SELECT base, function FROM name"):
                for link in self.relations.by_target.get(row["base"], ()):
                    at = self._keys.get(link["file"], {}).get(link["line"], ()) if link["function"] else ()
                    places[row["function"]].update(at)
                    if link["rule"] and not at:  # Such as a command that the host sends.
                        open_.add(row["function"])
        found: dict[tuple[str, str, int], Ways] = {}
        for id in places.keys() | open_:
            for own in {key[:3] for key in keys.get(id, ())}:
                before = found.get(own, Ways([], False))
                found[own] = Ways([*before.places, *places[id]], before.open or id in open_)
        return found

    # Is the map complete?

    def unexplained(self) -> dict:
        """Functions without a known way in. checked: those that ran, or all when nothing is recorded.
        One that ran is a hole in the map. indirect: only a pointer, a wrapper or a rule explains them."""
        if not self._maps.get(self.image):
            raise CodeError(f"The {self.image} AXF is not read yet")
        linked = {
            row["target"] for row in self._ask("SELECT DISTINCT target FROM link WHERE kind <> 'indirect'")
        }
        checked, indirect, found = 0, 0, []
        for row in self._ask("SELECT * FROM function ORDER BY address"):
            if self._merged and self._state(self._keys_at(row)) != "ran":
                continue
            checked += 1
            if row["id"] in linked:
                continue
            if self.relations.by_target.get(codemap.base(row["name"])):
                indirect += 1
            else:
                found.append(
                    {"function": row["name"], "address": row["address"]}
                    | self._place(row["file"], row["line"])
                )
        return {
            "recorded": bool(self._merged),
            "checked": checked,
            "indirect": indirect,
            "unexplained": found,
        }
