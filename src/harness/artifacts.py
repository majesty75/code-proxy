"""Deletes the files that a run saved."""

from contextlib import suppress
from pathlib import Path


def remove(result: dict) -> None:
    """result: of a run. Only deletes what the run listed, so a file that a person added stays.
    Raises OSError for a file that is in use. Can be repeated then."""
    if not result.get("folder"):
        return
    folder = Path(result["folder"])
    for file in result.get("files", ()):
        if Path(file["name"]).name == file["name"]:
            (folder / file["name"]).unlink(missing_ok=True)
    with suppress(OSError):  # Not empty, or gone already.
        folder.rmdir()
        folder.parent.rmdir()  # The folder of the project, after its last run.
