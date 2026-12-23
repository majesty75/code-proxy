"""Finds the source file on this PC for a path of the build PC."""

from collections import defaultdict
from pathlib import Path, PurePosixPath

from .. import axf


def find_source(root: Path, built: str) -> Path | None:
    """The file below root that has the longest path ending in common with the build path."""
    parts = [p for p in PurePosixPath(built).parts if p not in ("/", "..", ".")]
    for i in range(len(parts)):
        path = root.joinpath(*parts[i:]) if ":" not in parts[i] else None
        if path and path.is_file() and path.resolve().is_relative_to(root.resolve()):
            # A bare name at the top says little when folders further down hold the same name.
            if i < len(parts) - 1:
                return path
    wanted = [p.lower() for p in parts]
    scores = defaultdict(list)
    for candidate in axf.index_sources(root).get(wanted[-1], ()) if wanted else ():
        n = 0
        while n < min(len(wanted), len(candidate)) and wanted[-1 - n] == candidate[-1 - n]:
            n += 1
        scores[n].append(candidate)
    best = scores[max(scores)] if scores else []
    return root.joinpath(*best[0]) if len(best) == 1 else None
