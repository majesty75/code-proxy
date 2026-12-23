"""How functions reach each other without a direct call: pointers, tables, wrappers and messages.

The binary does not show where a call through a pointer goes. The source often does: it names every
function that is ever stored in a pointer. save() keeps these facts while a file is indexed, and
Relations joins them. What it joins by name alone is only possible, because two structures can have a
field of the same name.

What depends on conventions of the firmware, such as which table receives a message, comes as a Rule.
A rule names the places, and the code here finds every link that follows from it.
"""

import json
import sqlite3
from collections import defaultdict
from collections.abc import Iterator
from contextlib import suppress
from functools import cached_property
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field
from tree_sitter import Node

from .syntax import base_name, function_name, variable_name

SCHEMA = """
CREATE TABLE called (name TEXT, plain INTEGER, args TEXT, file TEXT, line INTEGER, function TEXT);
CREATE INDEX called_name ON called (name);
CREATE TABLE assigned (name TEXT, value TEXT, file TEXT, line INTEGER, function TEXT);
CREATE TABLE cell (variable TEXT, type TEXT, row INTEGER, col INTEGER, field TEXT, key TEXT, value TEXT,
  file TEXT, line INTEGER);
CREATE INDEX cell_variable ON cell (variable);
CREATE TABLE member (type TEXT, col INTEGER, name TEXT);
CREATE TABLE parameter (function TEXT, n INTEGER, name TEXT);
CREATE TABLE choice (function TEXT, key TEXT, name TEXT, file TEXT, line INTEGER);
CREATE TABLE enumerator (type TEXT, name TEXT, value INTEGER);
"""


def _held(node: Node | None) -> str:
    """The name that an expression comes down to: &table[i].start and (Fn)start are both start."""
    while node:
        kind = node.type
        if kind in ("identifier", "field_identifier", "qualified_identifier"):
            return base_name(node.text.decode("utf-8", "replace"))
        if kind == "field_expression":
            node = node.child_by_field_name("field")
        elif kind in ("subscript_expression", "pointer_expression"):
            node = node.child_by_field_name("argument")
        elif kind == "cast_expression":
            node = node.child_by_field_name("value")
        elif kind == "parenthesized_expression":
            node = node.named_children[0] if node.named_children else None
        else:
            return ""
    return ""


def _parts(node: Node) -> list[Node]:
    return [c for c in node.named_children if c.type != "comment"]


def _type_name(node: Node | None) -> str:
    if node and node.type in ("struct_specifier", "class_specifier", "union_specifier", "enum_specifier"):
        node = node.child_by_field_name("name")
    return base_name(node.text.decode("utf-8", "replace")) if node else ""


def _call(node: Node, function: str) -> tuple | None:
    callee, given = node.child_by_field_name("function"), node.child_by_field_name("arguments")
    name = _held(callee)
    args = [_held(a) for a in _parts(given)] if given else []
    plain = callee is not None and callee.type in ("identifier", "qualified_identifier")
    return (name, plain, json.dumps(args), node.start_point[0] + 1, function) if name else None


def _cells(variable: str, kind: str, top: Node) -> Iterator[tuple]:
    """Names in the initial value of a variable. A table has a row per element, a single structure one."""
    rows = []
    for node in _parts(top):
        key, value = "", node
        if node.type == "initializer_pair":
            designator, value = node.child_by_field_name("designator"), node.child_by_field_name("value")
            if designator and designator.type == "subscript_designator" and designator.named_children:
                key = _held(designator.named_children[0])
        rows.append((key, value))
    single = not any(value and value.type == "initializer_list" for _, value in rows)
    if single and any(n.type == "initializer_pair" and _field(n) for n in _parts(top)):
        rows = [("", top)]
    for n, (key, value) in enumerate(rows):
        if value is None:
            continue
        fields = _parts(value) if value.type == "initializer_list" else [value]
        for col, node in enumerate(fields):
            field = _field(node)
            if field:
                node = node.child_by_field_name("value")
            if node and (name := _held(node)):
                yield variable, kind, n, col, field, key, name, node.start_point[0] + 1


def _field(node: Node) -> str:
    designator = node.child_by_field_name("designator") if node.type == "initializer_pair" else None
    if not designator or designator.type != "field_designator":
        return ""
    return designator.text.decode("utf-8", "replace").lstrip(". ")


def _cases(switch: Node, function: str) -> Iterator[tuple]:
    """Which functions each case of a switch calls. An empty case falls through to the next one."""
    body, keys = switch.child_by_field_name("body"), []
    for case in _parts(body) if body else ():
        if case.type != "case_statement":
            continue
        value = case.child_by_field_name("value")
        if key := _held(value):
            keys.append(key)
        inside = [c for c in _parts(case) if c != value]
        if not inside:
            continue
        stack = list(inside)
        while stack:
            node = stack.pop()
            if node.type == "switch_statement":
                continue
            stack.extend(node.named_children)
            if node.type == "call_expression" and (name := _held(node.child_by_field_name("function"))):
                for key in keys:
                    yield function, key, name, node.start_point[0] + 1
        keys = []


def _members(node: Node, name: str) -> Iterator[tuple]:
    body, col = node.child_by_field_name("body"), 0
    for part in _parts(body) if body else ():
        if part.type == "field_declaration":
            for declarator in part.children_by_field_name("declarator"):
                if field := variable_name(declarator):
                    yield name, col, field
                    col += 1


def _enumerators(node: Node, name: str) -> Iterator[tuple]:
    body, value = node.child_by_field_name("body"), -1
    for part in _parts(body) if body else ():
        if part.type != "enumerator":
            continue
        given = part.child_by_field_name("value")
        if given:
            try:
                value = int(given.text.decode().rstrip("uUlL"), 0)
            except ValueError:
                value = None  # An expression. What follows is not known either.
        elif value is not None:
            value += 1
        yield name, part.child_by_field_name("name").text.decode("utf-8", "replace"), value


def save(db: sqlite3.Connection, file: str, root: Node) -> None:
    called, assigned, cells, members, parameters, choices, enumerators = ([] for _ in range(7))
    stack: list[tuple[Node, str]] = [(root, "")]
    while stack:
        node, function = stack.pop()
        kind, line = node.type, node.start_point[0] + 1
        if kind == "function_definition" and (name := function_name(node)):
            function = name
            head = node.child_by_field_name("declarator")
            while head and head.type != "function_declarator":
                head = head.child_by_field_name("declarator")
            given = head and head.child_by_field_name("parameters")
            for n, part in enumerate(_parts(given) if given else ()):
                if own := variable_name(part.child_by_field_name("declarator")):
                    parameters.append((base_name(function), n, own))
        elif kind == "call_expression":
            if found := _call(node, function):
                called.append((*found[:3], file, *found[3:]))
        elif kind == "assignment_expression":
            name, value = _held(node.child_by_field_name("left")), _held(node.child_by_field_name("right"))
            if name and value:
                assigned.append((name, value, file, line, function))
        elif kind == "init_declarator":
            name, value = variable_name(node), node.child_by_field_name("value")
            if name and value and value.type == "initializer_list":
                of = _type_name(node.parent.child_by_field_name("type")) if node.parent else ""
                cells += [(*c[:7], file, c[7]) for c in _cells(base_name(name), of, value)]
            elif name and (held := _held(value)):
                assigned.append((base_name(name), held, file, line, function))
        elif kind == "switch_statement" and function:
            choices += [(*c[:3], file, c[3]) for c in _cases(node, function)]
        elif kind in ("struct_specifier", "class_specifier", "union_specifier", "enum_specifier"):
            names = {_type_name(node)}
            if node.parent and node.parent.type == "type_definition":
                names.add(variable_name(node.parent.child_by_field_name("declarator")))
            for name in names - {""} if node.child_by_field_name("body") else ():
                if kind == "enum_specifier":
                    enumerators += _enumerators(node, name)
                else:
                    members += _members(node, name)
        stack.extend((c, function) for c in node.named_children)
    for table, rows, count in (
        ("called", called, 6),
        ("assigned", assigned, 5),
        ("cell", cells, 9),
        ("member", members, 3),
        ("parameter", parameters, 3),
        ("choice", choices, 5),
        ("enumerator", enumerators, 3),
    ):
        db.executemany(f"INSERT INTO {table} VALUES ({','.join('?' * count)})", rows)


class Rule(BaseModel):
    """A convention of the firmware."""

    kind: Literal["register", "wrapper", "dispatch"] = Field(
        description="register: a function stores a function it is given, and the pointer is called later. "
        "wrapper: a function or macro calls a function it is given. "
        "dispatch: a value selects the function, from a table or in a switch."
    )
    title: str = Field(description="What this is in the firmware, such as IPC message to the F core")
    function: str = Field("", description="register, wrapper: the function or macro that is given a function")
    argument: int = Field(0, ge=0, description="Which argument of function or sender, counted from 0")
    pointer: str = Field("", description="register: field or variable through which it is called later")
    sender: str = Field("", description="dispatch: function that is given the value")
    field: str = Field("", description="dispatch: field that the value is written to, if there is no sender")
    table: str = Field("", description="dispatch: variable with one row per value")
    enum: str = Field(
        "", description="dispatch: type of the values, if the table is only indexed by them and names none"
    )
    receiver: str = Field("", description="dispatch: function with the switch, if there is no table")


class RuleError(ValueError):
    """Why a rule cannot be right. The message goes to the agent."""


class Relations:
    """All links that the source of one index gives, with some rules."""

    def __init__(self, index: Path, rules: list[dict] = ()):
        """rules: with their id."""
        self._db_path, self._rules = index, rules

    def _ask(self, sql: str, *args) -> list[tuple]:
        db = sqlite3.connect(f"{self._db_path.resolve().as_uri()}?mode=ro", uri=True)
        try:
            return db.execute(sql, args).fetchall()
        finally:
            db.close()

    @cached_property
    def functions(self) -> set[str]:
        return {name for (name,) in self._ask("SELECT DISTINCT base FROM definition WHERE kind = 'function'")}

    @cached_property
    def _parameters(self) -> dict[tuple[str, str], int]:
        return {(f, name): n for f, n, name in self._ask("SELECT function, n, name FROM parameter")}

    def _given(self, function: str, argument: int) -> Iterator[tuple[str, str, int, str]]:
        """What the calls of a function are given: value, file, line, caller."""
        for args, *place in self._ask(
            "SELECT args, file, line, function FROM called WHERE name = ?", function
        ):
            args = json.loads(args)
            if argument < len(args) and args[argument]:
                yield args[argument], *place

    @cached_property
    def _stores(self) -> dict[str, dict[str, tuple[str, int]]]:
        """Which functions are ever stored in a field or variable, and where."""
        found: dict[str, dict[str, tuple[str, int]]] = defaultdict(dict)
        registers = []
        for name, value, file, line, function in self._ask("SELECT * FROM assigned"):
            if value in self.functions and (base_name(function), value) not in self._parameters:
                found[name].setdefault(value, (file, line))
            elif (n := self._parameters.get((base_name(function), value))) is not None:
                registers.append((base_name(function), n, name))
        members = {(t, col): name for t, col, name in self._ask("SELECT type, col, name FROM member")}
        for variable, kind, col, field, value, file, line in self._ask(
            "SELECT variable, type, col, field, value, file, line FROM cell"
        ):
            if value in self.functions:
                found[field or members.get((kind, col), variable)].setdefault(value, (file, line))
        for function, n, name in dict.fromkeys(registers):
            for value, file, line, _ in self._given(function, n):
                if value in self.functions:
                    found[name].setdefault(value, (file, line))
        return found

    @cached_property
    def _aliases(self) -> dict[tuple[str, str], set[str]]:
        """What a name stands for inside a function, after start = table[i]."""
        found = defaultdict(set)
        for name, value, function in self._ask("SELECT name, value, function FROM assigned"):
            if function and value not in self.functions:
                found[function, name].add(value)
        return found

    @cached_property
    def pointer_calls(self) -> list[dict]:
        """Every call that is not of a function by its name, with what the pointer can hold."""
        macros = {name for (name,) in self._ask("SELECT DISTINCT base FROM definition WHERE kind = 'macro'")}
        found = []
        for name, plain, file, line, function in self._ask(
            "SELECT name, plain, file, line, function FROM called ORDER BY file, line"
        ):
            if name in self.functions or name in macros:
                continue
            names = {name} | self._aliases.get((function, name), set())
            parameter = (base_name(function), name) in self._parameters
            if plain and not parameter and len(names) == 1 and name not in self._stores:
                continue  # A function of a library.
            targets = {}
            for held in sorted(names):
                for target, place in self._stores.get(held, {}).items():
                    targets.setdefault(target, (held, *place))
            found.append(
                {
                    "name": name,
                    "file": file,
                    "line": line,
                    "function": function,
                    "parameter": parameter,
                    "targets": targets,
                }
            )
        return found

    @cached_property
    def links(self) -> list[dict]:
        """target can be reached from function at file:line. rule is 0 when it follows from the code alone."""
        found = [
            _link(target, call["function"], call["file"], call["line"], f"pointer {held}", f"{file}:{line}")
            for call in self.pointer_calls
            for target, (held, file, line) in call["targets"].items()
        ]
        for call in {(c["function"], c["name"]): c for c in self.pointer_calls if c["parameter"]}.values():
            wrapper = base_name(call["function"])
            found += self._wrapped(
                wrapper, self._parameters[wrapper, call["name"]], f"parameter of {wrapper}"
            )
        for rule in self._rules:
            with suppress(RuleError):  # The source has changed, and the rule no longer fits.
                found += [link | {"rule": rule["id"]} for link in self.apply(Rule(**rule["rule"]))]
        return found

    @cached_property
    def by_target(self) -> dict[str, list[dict]]:
        found = defaultdict(list)
        for link in self.links:
            found[link["target"]].append(link)
        return found

    @cached_property
    def selections(self) -> list[dict]:
        """Which value selects which function, by the rules. sent_at: where the source sends the value,
        and None when it comes from outside, such as a command of the host."""
        found = []
        for item in self._rules:
            rule = Rule(**item["rule"])
            if rule.kind != "dispatch":
                continue
            try:
                sent, targets = self._sent(rule), self._targets(rule)
            except RuleError:  # The source has changed, and the rule no longer fits.
                continue
            places = defaultdict(list)
            for value, file, line, _ in sent or ():
                places[value].append(f"{file}:{line}")
            found += [
                {
                    "value": value,
                    "target": target,
                    "rule": rule.title,
                    "file": file,
                    "line": line,
                    "sent_at": None if sent is None else places[value],
                }
                for value, rows in targets.items()
                for target, file, line in rows
            ]
        return found

    def _wrapped(self, function: str, argument: int, via: str) -> list[dict]:
        return [
            _link(value, caller, file, line, via, "")
            for value, file, line, caller in self._given(function, argument)
            if value in self.functions
        ]

    # Rules

    def apply(self, rule: Rule) -> list[dict]:
        """The links that follow from a rule. Raises RuleError when it names something that is not there."""
        if rule.kind == "wrapper":
            self._called(rule.function, "function")
            return self._wrapped(base_name(rule.function), rule.argument, rule.title)
        if rule.kind == "register":
            self._called(rule.function, "function")
            pointer = base_name(rule.pointer)
            calls = [
                c
                for c in self.pointer_calls
                if pointer == c["name"] or pointer in self._aliases.get((c["function"], c["name"]), ())
            ]
            if not calls:
                raise RuleError(f"pointer: nothing is called through {rule.pointer or 'an empty name'}")
            return [
                _link(value, c["function"], c["file"], c["line"], rule.title, f"{file}:{line}")
                for value, file, line, _ in self._given(base_name(rule.function), rule.argument)
                if value in self.functions
                for c in calls
            ]
        targets, sent = self._targets(rule), self._sent(rule)
        if sent is None:
            return [
                _link(target, "", file, line, f"{rule.title} {key}", f"{file}:{line}")
                for key, found in targets.items()
                for target, file, line in found
            ]
        return [
            _link(target, caller, file, line, f"{rule.title} {key}", f"{at}:{row}")
            for key, file, line, caller in sent
            for target, at, row in targets.get(key, ())
        ]

    def _targets(self, rule: Rule) -> dict[str, list[tuple[str, str, int]]]:
        return self._table(rule) if rule.table else self._switch(rule)

    def _sent(self, rule: Rule) -> list[tuple[str, str, int, str]] | None:
        """Every value that is sent, with file, line and function. None when it comes from outside."""
        if rule.sender:
            self._called(rule.sender, "sender")
            return list(self._given(base_name(rule.sender), rule.argument))
        if not rule.field:
            return None
        sent = self._ask("SELECT value, file, line, function FROM assigned WHERE name = ?", rule.field)
        if not sent:
            raise RuleError(f"field: nothing is written to {rule.field}")
        return sent

    def _called(self, name: str, what: str) -> None:
        if not name or not self._ask("SELECT 1 FROM called WHERE name = ? LIMIT 1", base_name(name)):
            raise RuleError(f"{what}: nothing calls {name or 'an empty name'}")

    def _table(self, rule: Rule) -> dict[str, list[tuple[str, str, int]]]:
        """Functions by the value that selects them."""
        rows = defaultdict(list)
        for row, key, value, file, line in self._ask(
            "SELECT row, key, value, file, line FROM cell WHERE variable = ?", base_name(rule.table)
        ):
            rows[file, row].append((key, value, line))
        if not rows:
            raise RuleError(f"table: {rule.table} has no initial value with names in it")
        names = {}
        if rule.enum:
            names = dict(
                self._ask("SELECT value, name FROM enumerator WHERE type = ? AND value NOT NULL", rule.enum)
            )
            if not names:
                raise RuleError(f"enum: {rule.enum} has no known values")
        found = defaultdict(list)
        for (file, row), cells in rows.items():
            keys = {k for k, _, _ in cells if k} or {v for _, v, _ in cells if v not in self.functions}
            if rule.enum:
                keys = {names[row]} if row in names else set()
            for key in keys:
                found[key] += [(v, file, line) for _, v, line in cells if v in self.functions]
        if not any(found.values()):
            raise RuleError(
                f"table: no row of {rule.table} names both a value and a function. If the values are only "
                "the index, name their type in enum"
            )
        return found

    def _switch(self, rule: Rule) -> dict[str, list[tuple[str, str, int]]]:
        found = defaultdict(list)
        for function, key, name, file, line in self._ask("SELECT * FROM choice"):
            if base_name(function) == base_name(rule.receiver) and name in self.functions:
                found[key].append((name, file, line))
        if not found:
            raise RuleError(
                f"receiver: {rule.receiver or 'an empty name'} has no switch with named cases that call functions"
            )
        return found

    # For the agent that looks for rules

    def open_ends(self) -> dict:
        """Where the code alone does not tell what is called."""
        unknown = defaultdict(list)
        for call in self.pointer_calls:
            if not call["targets"] and not call["parameter"]:
                unknown[call["name"]].append({k: call[k] for k in ("function", "file", "line")})
        tables = self._ask(
            "SELECT variable, max(type), count(DISTINCT row), min(file), min(line) FROM cell"
            " WHERE value IN (SELECT base FROM definition WHERE kind = 'function')"
            " GROUP BY variable ORDER BY 3 DESC LIMIT 60"
        )
        switches = self._ask(
            "SELECT function, count(DISTINCT key), min(file), min(line) FROM choice"
            " WHERE name IN (SELECT base FROM definition WHERE kind = 'function')"
            " GROUP BY function HAVING count(DISTINCT key) > 2 ORDER BY 2 DESC LIMIT 60"
        )
        order = sorted(unknown.items(), key=lambda item: -len(item[1]))
        return {
            "calls_without_target": [
                {"pointer": name, "count": len(places), "examples": places[:3]} for name, places in order[:80]
            ],
            "tables_of_functions": [
                dict(zip(("table", "type", "rows", "file", "line"), row, strict=True)) for row in tables
            ],
            "switches_that_call": [
                dict(zip(("function", "cases", "file", "line"), row, strict=True)) for row in switches
            ],
        }

    def figures(self) -> dict:
        calls = self.pointer_calls
        return {
            "pointer_calls": len(calls),
            "with_target": sum(bool(c["targets"]) or c["parameter"] for c in calls),
        }


def _link(target: str, function: str, file: str, line: int, via: str, stored: str) -> dict:
    return {
        "target": target,
        "function": function,
        "file": file,
        "line": line,
        "via": via,
        "stored": stored,
        "rule": 0,
    }
