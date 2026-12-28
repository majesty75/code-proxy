"""The coverage store: reads TRACE32 exports and merges them per AXF file.

A block is one <line> entry of the export: an address range that belongs to one source line.
TRACE32 lists every block of the program, also those that never ran, so the first export of
an AXF defines what there is to cover.

Lines are counted per function, as TRACE32 does: a header line that is compiled into two
functions counts in both. So lines add up to functions, functions to modules, modules to the
total. Every line has exactly one state: hit, partial, missed or unknown. "missed" needs proof:
a complete recording on every core in view. Without it the line is unknown.
"""

from .blocks import FULL, NEVER, NO_STATE, PARTIAL, Block, CoverageError, Result, join, pack, unpack
from .export import only_data, read_export
from .locate import find_source, moved
from .merge import Merged
from .service import Coverage

__all__ = [
    "FULL",
    "NEVER",
    "NO_STATE",
    "PARTIAL",
    "Block",
    "Coverage",
    "CoverageError",
    "Merged",
    "Result",
    "find_source",
    "join",
    "moved",
    "only_data",
    "pack",
    "read_export",
    "unpack",
]
