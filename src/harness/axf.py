"""Statistics from an AXF (ELF) file, and matching its sources to a folder."""

import os
import re
from collections import defaultdict
from pathlib import Path, PurePosixPath

from elftools.common.exceptions import ELFError
from elftools.elf.elffile import ELFFile

SHF_WRITE, SHF_ALLOC, SHF_EXECINSTR = 1, 2, 4


class AxfError(Exception):
    """The file cannot be used. The message is shown to the user."""


def _overlaps(regions: list[dict]) -> list[dict]:
    """Groups of code regions that share addresses."""
    groups: list[dict] = []
    for r in sorted(regions, key=lambda r: r["start"]):
        end = r["start"] + r["size"]
        if groups and r["start"] < groups[-1]["end"]:
            groups[-1]["end"] = max(groups[-1]["end"], end)
            groups[-1]["regions"].append(r["name"])
        else:
            groups.append({"start": r["start"], "end": end, "regions": [r["name"]]})
    return [g for g in groups if len(g["regions"]) > 1]


def _text(value) -> str:
    return value.decode("utf-8", "replace") if isinstance(value, bytes) else str(value)


def _join(*parts: str) -> str:
    """Join path parts from any host into one normalised path with forward slashes."""
    path = ""
    for part in (p.replace("\\", "/") for p in parts if p):
        path = (
            part
            if part.startswith("/") or re.match(r"[A-Za-z]:", part)
            else f"{path}/{part}"
            if path
            else part
        )
    out: list[str] = []
    for piece in path.split("/"):
        if piece == ".." and out and out[-1] not in ("", ".."):
            out.pop()
        elif piece != ".":
            out.append(piece)
    return "/".join(out)


def _line_files(line_program, comp_dir: str) -> dict[int, str]:
    header = line_program.header
    new_style = header["version"] >= 5
    dirs = [_text(d.DW_LNCT_path if new_style else d) for d in header.get("include_directory", [])]
    files = {}
    for i, entry in enumerate(header.get("file_entry", [])):
        name, index = _text(entry.name), entry.dir_index
        if new_style:
            files[i] = _join(comp_dir, dirs[index] if index < len(dirs) else "", name)
        else:
            files[i + 1] = _join(comp_dir, dirs[index - 1] if 0 < index <= len(dirs) else "", name)
    return files


def analyse(path: Path) -> dict:
    """Read sizes, functions, overlays and source lines. Slow for large files."""
    try:
        with path.open("rb") as f:
            return _analyse(ELFFile(f))
    except ELFError as e:
        raise AxfError(f"Not a readable AXF file: {e}") from e


def _analyse(elf: ELFFile) -> dict:
    code, sizes = [], {"code": 0, "read_only": 0, "read_write": 0, "zero_init": 0}
    for s in elf.iter_sections():
        flags, size = s["sh_flags"], s["sh_size"]
        if not flags & SHF_ALLOC or not size:
            continue
        if flags & SHF_EXECINSTR:
            sizes["code"] += size
            code.append({"name": s.name, "start": s["sh_addr"], "size": size})
        elif s["sh_type"] == "SHT_NOBITS":
            sizes["zero_init"] += size
        else:
            sizes["read_write" if flags & SHF_WRITE else "read_only"] += size

    symtab = elf.get_section_by_name(".symtab")
    # Aliases share an address. Overlays do too, so the section is part of the key.
    functions = {
        (sym["st_shndx"], sym["st_value"] & ~1)
        for sym in (symtab.iter_symbols() if symtab else ())
        if sym["st_info"]["type"] == "STT_FUNC" and sym["st_shndx"] != "SHN_UNDEF"
    }

    units, compilers, lines = 0, set(), defaultdict(set)
    if elf.has_dwarf_info():
        dwarf = elf.get_dwarf_info()
        for cu in dwarf.iter_CUs():
            units += 1
            attrs = cu.get_top_DIE().attributes
            if "DW_AT_producer" in attrs:
                compilers.add(_text(attrs["DW_AT_producer"].value))
            comp_dir = _text(attrs["DW_AT_comp_dir"].value) if "DW_AT_comp_dir" in attrs else ""
            program = dwarf.line_program_for_CU(cu)
            if program is None:
                continue
            files = _line_files(program, comp_dir)
            for entry in program.get_entries():
                state = entry.state
                if state and not state.end_sequence and state.line and state.file in files:
                    lines[files[state.file]].add(state.line)

    return {
        "machine": elf.get_machine_arch(),
        "entry": elf["e_entry"],
        "sizes": sizes,
        "code_regions": code,
        "overlays": _overlaps(code),
        "functions": len(functions),
        "compile_units": units,
        "compilers": sorted(compilers),
        "source_lines": sum(map(len, lines.values())),
        "sources": {name: len(found) for name, found in sorted(lines.items())},
    }


def index_sources(root: Path) -> dict[str, list[tuple[str, ...]]]:
    """Every file below root, by lower-case name. Only lists names, opens nothing."""
    index: dict[str, list[tuple[str, ...]]] = defaultdict(list)
    for folder, subfolders, names in os.walk(root):
        subfolders[:] = [d for d in subfolders if d not in (".git", ".svn")]
        parts = tuple(p.lower() for p in Path(folder).relative_to(root).parts)
        for name in names:
            index[name.lower()].append((*parts, name.lower()))
    return index


def match_sources(sources: dict[str, int], index: dict[str, list[tuple[str, ...]]]) -> dict:
    """How many of the AXF's source files exist below the source folder.

    Build paths differ from local ones, so files match on the longest common path
    ending. A tie between two different files is ambiguous, not found.
    """
    found, ambiguous, missing = 0, [], []
    for source in sources:
        wanted = tuple(p.lower() for p in PurePosixPath(source).parts)
        scores = []
        for candidate in index.get(wanted[-1], ()):
            n = 0
            while n < min(len(wanted), len(candidate)) and wanted[-1 - n] == candidate[-1 - n]:
                n += 1
            scores.append(n)
        if not scores:
            missing.append(source)
        elif scores.count(max(scores)) > 1:
            ambiguous.append(source)
        else:
            found += 1
    return {"total": len(sources), "found": found, "ambiguous": ambiguous, "missing": missing}
