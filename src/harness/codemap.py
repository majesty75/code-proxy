"""Reads from an AXF which functions refer to each other, and keeps it in a small database.

The source cannot say this reliably: it also holds code that was not built, and it does not show
which handler a table really contains. The binary can, except for calls through a pointer. Those
are only marked. Decoded are direct calls and jumps of Thumb-2, function addresses in constants,
source lines per function, and the macros that were active in each compiled file.
"""

import json
import re
import sqlite3
from array import array
from bisect import bisect_right
from collections import defaultdict
from collections.abc import Iterator
from contextlib import closing
from itertools import pairwise
from pathlib import Path
from typing import NamedTuple

import itanium_demangler
from elftools.common.exceptions import DWARFError, ELFError
from elftools.elf.elffile import ELFFile

from .axf import SHF_ALLOC, SHF_EXECINSTR, AxfError, _line_files, _text

FORMAT = 1  # Raise it when the content changes. The map is then built again.
VENEER = "$Ven$"  # armlink puts small jumps between functions that are far apart.

SCHEMA = """
CREATE TABLE info (text TEXT);
CREATE TABLE function (id INTEGER PRIMARY KEY, name TEXT, region TEXT, address INTEGER, size INTEGER,
  file TEXT, line INTEGER, shared INTEGER);
CREATE TABLE name (base TEXT, symbol TEXT, function INTEGER);
CREATE INDEX name_base ON name (base);
CREATE TABLE link (kind TEXT, source INTEGER, target INTEGER, place TEXT, file TEXT, line INTEGER, sure INTEGER);
CREATE INDEX link_target ON link (target);
CREATE INDEX link_source ON link (source);
CREATE TABLE line (file TEXT, line INTEGER, function INTEGER, PRIMARY KEY (file, line, function)) WITHOUT ROWID;
CREATE INDEX line_function ON line (function);
CREATE TABLE macro (name TEXT, value TEXT, units INTEGER, example TEXT);
CREATE INDEX macro_name ON macro (name);
"""


class Function(NamedTuple):
    id: int
    section: int
    start: int
    end: int


def readable(symbol: str) -> str:
    """_ZN9GcManager7RecoverEi is GcManager::Recover."""
    try:
        found = itanium_demangler.parse(symbol) if symbol.startswith("_Z") else None
    except (NotImplementedError, ValueError, IndexError, TypeError, AssertionError):
        found = None
    if found is None:
        return symbol
    return str(found.name if found.kind == "func" else found)


def base(name: str) -> str:
    """A::Find<int> is Find. A constructor has the name of its class. $Sub$$Run replaces Run."""
    name = re.sub(r"^\$(Sub|Super)\$\$", "", name)
    parts = re.sub(r"<[^<>]*>", "", re.sub(r"<[^<>]*>", "", name)).split("::")
    if parts[-1] in ("{ctor}", "{dtor}") and len(parts) > 1:
        return ("~" if parts[-1] == "{dtor}" else "") + parts[-2]
    return parts[-1]


# Machine code


def _signed(value: int, bits: int) -> int:
    return value - (1 << bits) if value >> (bits - 1) else value


def decode(code: bytes, start: int) -> Iterator[tuple[str, int, int]]:
    """What leads out of Thumb-2 code: kind, address of the instruction, and where it leads.

    call and jump have a fixed target. address: a register is loaded with this constant.
    load: a register is loaded with the word at this address.
    indirect: a call or jump through a register, without a target.
    """
    halves = array("H", code[: len(code) & ~1])
    low: dict[int, int] = {}  # Lower half of a constant, by register.
    i, count = 0, len(halves)
    while i < count:
        at, a = start + 2 * i, halves[i]
        i += 1
        if a >> 11 < 0b11101:  # 16 bits.
            if a & 0xF800 == 0xE000:
                yield "jump", at, at + 4 + _signed((a & 0x7FF) << 1, 12)
            elif a & 0xF000 == 0xD000 and a >> 8 & 0xF < 0xE:
                yield "jump", at, at + 4 + _signed((a & 0xFF) << 1, 9)
            elif a & 0xFF00 == 0x4700 and a & 0xF8 != 0x70:  # BX LR is a return.
                yield "indirect", at, 0
            elif a & 0xF800 == 0x4800:
                yield "load", at, (at + 4 & ~3) + (a & 0xFF) * 4
            continue
        if i == count:
            return
        b = halves[i]
        i += 1
        if a & 0xF800 == 0xF000 and b & 0x8000:
            s, j1, j2 = a >> 10 & 1, b >> 13 & 1, b >> 11 & 1
            if b & 0x1000:
                far = s << 24 | (1 ^ j1 ^ s) << 23 | (1 ^ j2 ^ s) << 22 | (a & 0x3FF) << 12 | (b & 0x7FF) << 1
                yield "call" if b & 0x4000 else "jump", at, at + 4 + _signed(far, 25)
            elif not b & 0x4000 and a >> 6 & 0xF < 0xE:
                near = s << 20 | j2 << 19 | j1 << 18 | (a & 0x3F) << 12 | (b & 0x7FF) << 1
                yield "jump", at, at + 4 + _signed(near, 21)
        elif a & 0xFF7F == 0xF85F:
            yield "load", at, (at + 4 & ~3) + (b & 0xFFF) * (1 if a & 0x80 else -1)
        elif a & 0xFB70 == 0xF240 and not b & 0x8000:  # MOVW, then MOVT with bit 7.
            half = (a & 0xF) << 12 | (a >> 10 & 1) << 11 | (b >> 12 & 7) << 8 | b & 0xFF
            register = b >> 8 & 0xF
            if not a & 0x80:
                low[register] = half
            elif register in low:
                yield "address", at, half << 16 | low.pop(register)


def _words(data: bytes, start: int) -> Iterator[tuple[int, int]]:
    """Address and value of every aligned word."""
    skip = -start % 4
    data = data[skip : skip + (len(data) - skip) // 4 * 4] if len(data) > skip else b""
    return zip(range(start + skip, start + skip + len(data), 4), memoryview(data).cast("I"), strict=True)


# Macros


def _macros(data: bytes, units: dict[int, str]) -> Iterator[tuple[str, str, str]]:
    """Name with parameters, value and compiled file of every #define in .debug_macinfo."""

    def number(at: int) -> int:
        while data[at] & 0x80:
            at += 1
        return at + 1

    at, unit = 0, units.get(0, "")
    while at < len(data):
        kind, at = data[at], at + 1
        if kind == 0:  # The end of one compiled file.
            unit = units.get(at, unit)
        elif kind in (1, 2, 255):  # define, undef, vendor
            at = number(at)
            end = data.index(0, at)
            if kind == 1:
                text = data[at:end].decode("utf-8", "replace")
                found = re.match(r"([^\s(]+(?:\([^)]*\))?)\s*(.*)", text, re.S)
                if found:
                    yield found[1], found[2], unit
            at = end + 1
        elif kind == 3:  # start of an included file
            at = number(number(at))
        elif kind != 4:
            raise ValueError(f"unknown entry {kind}")


class _Reader:
    """Collects everything in memory. One AXF has some thousand functions."""

    def __init__(self, elf: ELFFile):
        self.elf = elf
        self.functions: list[tuple] = []
        self.names: list[tuple] = []
        self.links: set[tuple] = set()
        self.lines: set[tuple] = set()
        self.macros: dict[tuple[str, str], list] = {}
        self.missing: list[str] = []
        self.by_section: dict[int, list[Function]] = defaultdict(list)
        self.at: dict[int, list[Function]] = defaultdict(list)  # Overlays share addresses.
        self.objects: dict[int, list[tuple[int, int, str]]] = defaultdict(list)
        self.marks: dict[int, list[tuple[int, bool]]] = defaultdict(list)  # Address, and whether code starts.
        self.veneers: dict[int, str] = {}
        self.symbols: dict[str, list[Function]] = defaultdict(list)
        self.region: dict[int, str] = {}
        self._rows: list[tuple[int, int, str, int]] = []  # Start, end, file, line.
        self._starts: list[int] = []
        self._units: dict[int, str] = {}  # Compiled file, by the start of its macros.
        self.shared: set[int] = set()  # Functions at addresses that another section uses too.
        self._loaded: set[int] = set()  # Constants that an instruction was seen to load.

    def read(self) -> None:
        self._read_symbols()
        self._read_lines()
        self._read_code()
        self._read_macros()

    def _read_symbols(self) -> None:
        table, found = self.elf.get_section_by_name(".symtab"), defaultdict(list)
        for s in table.iter_symbols() if table else ():
            section, value, kind = s["st_shndx"], s["st_value"], s["st_info"]["type"]
            if not isinstance(section, int):
                continue
            if s.name[:2] in ("$t", "$d", "$a") and s.name[2:3] in ("", "."):
                self.marks[section].append((value, s.name[1] != "d"))
            elif s.name.startswith(VENEER) and "$$" in s.name:
                self.veneers[value & ~1] = s.name.split("$$", 1)[1]
            elif kind == "STT_FUNC":
                found[section, value & ~1].append((s["st_info"]["bind"] == "STB_LOCAL", s.name, s["st_size"]))
            elif kind == "STT_OBJECT" and s["st_size"]:
                self.objects[section].append((value, value + s["st_size"], readable(s.name)))
        if not found:
            raise AxfError("The AXF has no function symbols")
        places = sorted(found)
        for id, ((section, start), after) in enumerate(zip(places, [*places[1:], (None, 0)], strict=True), 1):
            header = self.elf.get_section(section)
            self.region[section] = header.name
            size = max(size for *_, size in found[section, start])
            if not size:  # Assembler code often has none.
                size = (after[1] if after[0] == section else header["sh_addr"] + header["sh_size"]) - start
            function = Function(id, section, start, start + size)
            self.by_section[section].append(function)
            self.at[start].append(function)
            # Several names can share one address. A global one says most.
            for _, symbol, _ in sorted(found[section, start]):
                self.names.append((base(readable(symbol)), symbol, id))
                self.symbols[symbol].append(function)
        for marks in (*self.marks.values(), *self.objects.values()):
            marks.sort()
        ends: list[Function] = []
        for f in sorted(
            (f for functions in self.by_section.values() for f in functions), key=lambda f: f.start
        ):
            ends = [other for other in ends if other.end > f.start]
            for other in ends:
                if other.section != f.section:
                    self.shared |= {f.id, other.id}
            ends.append(f)

    def _read_lines(self) -> None:
        if not self.elf.has_dwarf_info():
            self.missing.append("Source lines: the AXF has no debug information")
            return
        dwarf = self.elf.get_dwarf_info()
        for cu in dwarf.iter_CUs():
            attrs = cu.get_top_DIE().attributes
            if "DW_AT_macro_info" in attrs:
                self._units[attrs["DW_AT_macro_info"].value] = _text(attrs["DW_AT_name"].value)
            program = dwarf.line_program_for_CU(cu)
            if program is None:
                continue
            files = _line_files(
                program, _text(attrs["DW_AT_comp_dir"].value) if "DW_AT_comp_dir" in attrs else ""
            )
            before, dead = None, False
            for entry in program.get_entries():
                state = entry.state
                if not state:
                    continue
                if before is None:  # The linker moves the lines of removed functions to 0.
                    dead = state.address == 0 and 0 not in self.at
                elif before[0] < state.address and before[2] and not dead:
                    self._rows.append((before[0], state.address, *before[1:]))
                before = (
                    None if state.end_sequence else (state.address, files.get(state.file, ""), state.line)
                )
        self._rows.sort()
        starts = [row[0] for row in self._rows]
        for functions in self.by_section.values():
            for f in functions:
                if f.id not in self.shared:
                    for _, _, file, line in self._rows[
                        bisect_right(starts, f.start - 1) : bisect_right(starts, f.end - 1)
                    ]:
                        self.lines.add((file, line, f.id))
        self._starts = starts

    def _place(self, f: Function, address: int) -> tuple[str, int]:
        """Source line of an instruction. Unknown in overlays, because the line table does not name the overlay."""
        i = bisect_right(self._starts, address) - 1 if self._rows else -1
        if i < 0 or self._rows[i][1] <= address or f.id in self.shared:
            return "", 0
        return self._rows[i][2:]

    def _targets(self, address: int, section: int) -> list[Function]:
        """More than one when overlays share the address and the caller is in none of them."""
        if address in self.veneers:
            return self.symbols.get(self.veneers[address], [])
        found = self.at.get(address, [])
        return [f for f in found if f.section == section] or found

    def _add(
        self, kind: str, source: Function | None, targets: list[Function], place: str = "", at: int = 0
    ) -> None:
        file, line = self._place(source, at) if source else ("", 0)
        for target in targets:
            if target != source:
                sure = len(targets) == 1
                self.links.add((kind, source and source.id, target.id, place, file, line, sure))

    def _read_code(self) -> None:
        for index, section in enumerate(self.elf.iter_sections()):
            if (
                not section["sh_flags"] & SHF_ALLOC
                or section["sh_type"] == "SHT_NOBITS"
                or not section["sh_size"]
            ):
                continue
            start, content = section["sh_addr"], section.data()
            functions, starts = self.by_section.get(index, []), []
            if section["sh_flags"] & SHF_EXECINSTR:
                starts = [f.start for f in functions]
                for f in functions:
                    self._read_function(f, content, start)
            for first, last in self._data(index, start, start + len(content), bool(starts)):
                for at, word in _words(content[first - start : last - start], first):
                    if word & 1 and (targets := self._targets(word - 1, index)):
                        i = bisect_right(starts, at) - 1
                        if i >= 0 and at < functions[i].end:
                            # The loading instruction gives a better line, so this is for what it missed.
                            if at not in self._loaded:
                                self._add("address", functions[i], targets, "", at)
                        else:
                            objects = self.objects.get(index, [])
                            n = bisect_right(objects, at, key=lambda o: o[0]) - 1
                            named = n >= 0 and at < objects[n][1]
                            self._add("table", None, targets, objects[n][2] if named else section.name)

    def _data(self, index: int, start: int, end: int, has_code: bool) -> list[tuple[int, int]]:
        if not has_code:
            return [(start, end)]
        marks = [*self.marks.get(index, []), (end, True)]
        found = [(a[0], b[0]) for a, b in pairwise(marks) if not a[1] and a[0] < b[0]]
        marked = [first for first, _ in found]
        for first, last, _ in self.objects.get(index, []):
            i = bisect_right(marked, first) - 1
            if i < 0 or first >= found[i][1]:
                found.append((first, last))
        return found

    def _read_function(self, f: Function, content: bytes, start: int) -> None:
        marks = self.marks.get(f.section, [])
        at, i = f.start, bisect_right(marks, (f.start, True)) - 1
        code = marks[i][1] if i >= 0 else True
        while at < f.end:
            i += 1
            until = min(f.end, marks[i][0]) if i < len(marks) else f.end
            if code:
                for kind, place, target in decode(content[at - start : until - start], at):
                    if kind == "indirect":
                        self.links.add((kind, f.id, None, "", *self._place(f, place), True))
                    elif kind in ("address", "load"):
                        if kind == "load":
                            self._loaded.add(target)
                            word = content[target - start : target - start + 4] if target >= start else b""
                            target = int.from_bytes(word, "little")
                        if target & 1:
                            self._add("address", f, self._targets(target - 1, f.section), "", place)
                    elif not f.start <= target < f.end or kind == "call":
                        self._add(kind, f, self._targets(target, f.section), "", place)
            if i < len(marks):
                code = marks[i][1]
            at = until

    def _read_macros(self) -> None:
        section = self.elf.get_section_by_name(".debug_macinfo")
        try:
            for name, value, unit in _macros(section.data(), self._units) if section else ():
                self.macros.setdefault((name, value), [0, unit])[0] += 1
        except (ValueError, IndexError) as e:
            self.missing.append(f"Active macros after the first {len(self.macros):,}: {e}")
        if not section:
            self.missing.append("Active macros: the AXF does not list them")

    def rows(self) -> Iterator[tuple]:
        first = {}
        for _, symbol, id in self.names:
            first.setdefault(id, readable(symbol))
        for section, functions in self.by_section.items():
            for f in functions:
                place = self._place(f, f.start)
                region = self.region[section]
                yield f.id, first[f.id], region, f.start, f.end - f.start, *place, f.id in self.shared


def info(target: Path) -> dict:
    """The figures that build returned."""
    with closing(sqlite3.connect(f"{target.resolve().as_uri()}?mode=ro", uri=True)) as db:
        return json.loads(db.execute("SELECT text FROM info").fetchone()[0])


def build(axf: Path, target: Path) -> dict:
    """Writes the map of an AXF to target and returns its figures. Slow for large files."""
    try:
        with axf.open("rb") as f:
            reader = _Reader(ELFFile(f))
            reader.read()
            functions = list(reader.rows())
    except (ELFError, DWARFError) as e:
        raise AxfError(f"Not a readable AXF file: {e}") from e
    kinds = defaultdict(int)
    for kind, *_ in reader.links:
        kinds[kind] += 1
    shared = sum(f[-1] for f in functions)
    if shared:
        reader.missing.append(f"Source lines of {shared:,} functions, because overlays share their addresses")
    figures = {
        "functions": len(functions),
        "calls": kinds["call"] + kinds["jump"],
        "indirect": kinds["indirect"],
        "addresses": kinds["address"] + kinds["table"],
        "macros": len(reader.macros),
        "missing": reader.missing,
    }
    target.parent.mkdir(parents=True, exist_ok=True)
    part = target.with_suffix(".part")
    part.unlink(missing_ok=True)
    db = sqlite3.connect(part)
    try:
        db.executescript("PRAGMA journal_mode=OFF; PRAGMA synchronous=OFF;" + SCHEMA)
        db.executemany("INSERT INTO function VALUES (?,?,?,?,?,?,?,?)", functions)
        db.executemany("INSERT INTO name VALUES (?,?,?)", reader.names)
        db.executemany("INSERT INTO link VALUES (?,?,?,?,?,?,?)", reader.links)
        db.executemany("INSERT INTO line VALUES (?,?,?)", reader.lines)
        db.executemany(
            "INSERT INTO macro VALUES (?,?,?,?)", ((*key, *value) for key, value in reader.macros.items())
        )
        db.execute("INSERT INTO info VALUES (?)", (json.dumps(figures),))
        db.commit()
    finally:
        db.close()
    part.replace(target)
    return figures
