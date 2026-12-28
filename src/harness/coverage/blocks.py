"""What an export says about the code, and how the results of several recordings are joined."""

import sys
import zlib
from array import array
from typing import NamedTuple

NEVER, PARTIAL, FULL = 0, 1, 2
NO_STATE = 3  # TRACE32 lists the code, but does not say whether it ran.


class CoverageError(Exception):
    """The message is shown to the user."""


class Block(NamedTuple):
    start: int
    end: int
    overlay: str
    file: str
    line: int
    module: str
    function: str
    entry: int  # Address of the function.
    bytes: int
    branches: int


class Result(NamedTuple):
    """What one recording, or several together, did with a block."""

    state: int = NEVER
    bytes_ok: int = 0
    both: int = 0  # Conditional branches that went both ways,
    taken: int = 0  # only one way,
    not_taken: int = 0  # or only the other.

    @property
    def ran(self) -> bool:
        return self.state in (PARTIAL, FULL)

    @property
    def ways(self) -> int:
        return 2 * self.both + self.taken + self.not_taken


def join(a: Result, b: Result, branches: int) -> Result:
    if not b.ran or a == b:
        return b if a.state == NEVER else a
    if not a.ran:
        return b
    if branches == 1:
        taken, not_taken = (
            a.both or a.taken or b.both or b.taken,
            a.both or a.not_taken or b.both or b.not_taken,
        )
        both = int(bool(taken and not_taken))
        ways = (both, int(bool(taken)) - both, int(bool(not_taken)) - both)
    else:  # The export does not say which branch went which way, so this is the least that is certain.
        ways = max(a, b, key=lambda r: r.ways)[2:]
    return Result(max(a.state, b.state), max(a.bytes_ok, b.bytes_ok), *ways)


def pack(results: list[Result]) -> bytes:
    flat = array("I", (n for r in results for n in r))
    if sys.byteorder == "big":
        flat.byteswap()
    return zlib.compress(flat.tobytes(), 1)


def unpack(data: bytes) -> list[Result]:
    flat = array("I", zlib.decompress(data))
    if sys.byteorder == "big":
        flat.byteswap()
    n = len(Result._fields)
    return list(map(Result._make, zip(*(flat[i::n] for i in range(n)), strict=True)))
