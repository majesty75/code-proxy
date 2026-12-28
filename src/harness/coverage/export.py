"""Reads TRACE32 COVerage.EXPORT.ListLine files and matches them to an AXF file."""

import re
import xml.etree.ElementTree as ET
from bisect import bisect_right
from collections import defaultdict
from collections.abc import Iterable
from pathlib import Path

from elftools.elf.elffile import ELFFile

from .blocks import FULL, NEVER, NO_STATE, PARTIAL, Block, CoverageError, Result, join

# Tags of an address range with the object code metric, from app_code_coverage.pdf. The "exec" tags
# mean that every instruction ran, and that a conditional branch went only one way.
TAGS = {
    "never": NEVER,
    "partial": PARTIAL,
    "ok": FULL,
    "condexec": FULL,
    "onlyexec": FULL,
    "notexec": FULL,
    "taken": FULL,
    "nottaken": FULL,
}
MIN_MATCH = 0.9  # Share of functions in an export that must start where the AXF has one.


def _address(text: str) -> tuple[str, int]:
    """Overlay ID and address of P:0:10230 or P:10230."""
    m = re.fullmatch(r"[A-Z]+:(?:(?:0x)?(\w+):)?(?:0x)?([0-9A-Fa-f]+)", text)
    if not m:
        raise CoverageError(f"Unknown address in the export: {text}")
    return m[1] or "0", int(m[2], 16)


def read_export(path: Path) -> dict:
    """Programs in a COVerage.EXPORT.ListLine file, each with its functions and blocks."""
    programs: dict[str, dict] = {}
    info, waiting, skipped = None, [], 0
    parents: list[ET.Element] = []
    try:
        for event, node in ET.iterparse(path, events=("start", "end")):
            if event == "start":
                parents.append(node)
                if node.tag.startswith("COVerage.EXPORT."):
                    info = dict(node.attrib)
                    if node.tag != "COVerage.EXPORT.ListLine":
                        raise CoverageError(f"This is a {node.tag} file. Use COVerage.EXPORT.ListLine")
                    if info.get("metric") != "object":
                        raise CoverageError(
                            f"This export uses the metric {info.get('metric')}. Use COVerage.Option.SourceMetric ObjectCode"
                        )
                continue
            parents.pop()
            if node.tag == "line":
                text = {c.tag: (c.text or "").strip() for c in node}
                span = re.search(r"\\(\d+)(?:--(\d+))?$", text.get("tree", ""))
                if not span or not text.get("srcpath"):
                    skipped += 1
                elif not text.get("cov") and not int(text.get("bytes") or 0):
                    # Without a single byte of code there is nothing to run, so TRACE32 gives no state.
                    skipped += 1
                else:
                    tag = re.sub(r"[\s_-]", "", text.get("cov", "")).lower()
                    if tag and tag not in TAGS:
                        raise CoverageError(
                            f"Unknown coverage state in the export: {text['cov']}, for {text['tree']} at {text['addrFrom']}"
                        )
                    overlay, start = _address(text["addrFrom"])
                    # A range such as 1--339 also takes in the lines without code before 339.
                    waiting.append(
                        (
                            start,
                            _address(text["addrTo"])[1],
                            overlay,
                            text["srcpath"].replace("\\", "/"),
                            int(span[2] or span[1]),
                            Result(
                                TAGS[tag] if tag else NO_STATE,
                                *(int(text.get(k) or 0) for k in ("bytesok", "ok", "taken", "nottaken")),
                            ),
                            int(text.get("bytes") or 0),
                            int(text.get("never") or 0),
                        )
                    )
                node.clear()
            elif node.tag in ("function", "module"):
                names = (node.findtext("tree") or "").strip().lstrip("\\").split("\\", 2)
                program = programs.setdefault(names[0], {"starts": set(), "blocks": {}})
                function, entry = names[2] if len(names) > 2 else "", 0
                if node.tag == "function" and waiting:
                    entry = _address(node.findtext("addrFrom").strip())[1]
                    program["starts"].add(entry)
                for start, end, overlay, file, line, result, size, never in waiting:
                    branches = result.both + result.taken + result.not_taken + never
                    block = Block(
                        start,
                        end,
                        overlay,
                        file,
                        line,
                        names[1] if len(names) > 1 else "",
                        function,
                        entry,
                        size,
                        branches,
                    )
                    program["blocks"][block] = join(program["blocks"].get(block, Result()), result, branches)
                waiting = []
                # Finished children would otherwise keep the whole file in memory.
                node.clear()
                if parents:
                    parents[-1].remove(node)
    except ET.ParseError as e:
        raise CoverageError(f"The export is incomplete or not XML: {e}") from e
    except (KeyError, AttributeError, ValueError) as e:
        raise CoverageError("The export has an entry without an address, or with an unreadable number") from e
    if info is None:
        raise CoverageError("This is not a TRACE32 coverage export")
    programs = {name: p for name, p in programs.items() if p["blocks"]}
    if not programs:
        raise CoverageError("The export lists no source lines. Were the symbols loaded in TRACE32?")
    return {"info": info, "programs": programs, "skipped": skipped}


def function_starts(path: Path) -> set[int]:
    with path.open("rb") as f:
        symbols = ELFFile(f).get_section_by_name(".symtab")
        return {
            s["st_value"] & ~1
            for s in (symbols.iter_symbols() if symbols else ())
            if s["st_info"]["type"] == "STT_FUNC"
        }


def only_data(blocks: Iterable[Block], axf_path: Path) -> set[Block]:
    """Blocks without an instruction, such as the jump table of a switch. The AXF marks where data and code start."""
    marks: dict[int, list[tuple[int, bool]]] = defaultdict(
        list
    )  # Per section: address, and whether data starts.
    entries: dict[int, set[int]] = defaultdict(
        set
    )  # Sections with a function at an address. Overlays share it.
    with axf_path.open("rb") as f:
        symbols = ELFFile(f).get_section_by_name(".symtab")
        for s in symbols.iter_symbols() if symbols else ():
            if s.name[:2] in ("$t", "$d", "$a") and s.name[2:3] in ("", "."):
                marks[s["st_shndx"]].append((s["st_value"], s.name[1] == "d"))
            elif s["st_info"]["type"] == "STT_FUNC":
                entries[s["st_value"] & ~1].add(s["st_shndx"])
    for found in marks.values():
        found.sort()

    def is_data(section: int, block: Block) -> bool:
        found = marks[section]
        first = bisect_right(found, (block.start, True)) - 1
        last = bisect_right(found, (block.end, True))
        return first >= 0 and all(data for _, data in found[first:last])

    return {b for b in blocks if entries[b.entry] and all(is_data(s, b) for s in entries[b.entry])}


def choose_program(programs: dict[str, dict], axf_path: Path) -> str:
    """The program in the export that was built into this AXF. TRACE32 can have several loaded."""
    known = function_starts(axf_path)
    match = {name: len(p["starts"] & known) / (len(p["starts"]) or 1) for name, p in programs.items()}
    # Two cores can use the same addresses, so the name decides between equal matches.
    best = max(
        match,
        key=lambda name: (
            (name.lower() == axf_path.stem.lower(), match[name])
            if match[name] >= MIN_MATCH
            else (False, match[name])
        ),
    )
    if match[best] < MIN_MATCH:
        raise CoverageError(
            f"This export does not belong to {axf_path.name}: only {match[best]:.0%} of the functions in {best} start where the AXF has one"
        )
    return best
