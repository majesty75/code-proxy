"""Request contracts shared by the desktop and browser clients."""

from typing import Literal

from pydantic import BaseModel, Field

from ..configuration import Category, Identifier


class Inputs(BaseModel):
    """What the user picks for a run. The ids are files of the project."""

    command: str = ""
    core: Identifier = "F"
    driver: int | None = None
    tester: int | None = None
    device: str = ""
    proposal: int | None = None  # The approved proposal of the test writer that this run tries.


class Label(BaseModel):
    label: str


class Project(BaseModel):
    empty_cores: bool = False
    name: str
    source_root: str
    tester_root: str = ""  # Source of the tester, optional.


class Chosen(BaseModel):
    """What a person says about a gap."""

    category: Category
    note: str = ""


class Explain(BaseModel):
    """Which gaps the triage agent explains. With a file, module or function a person chose the place.
    Otherwise the harness takes the first viable ones, of all recordings or next to one run."""

    limit: int = Field(20, ge=1, le=200)
    run: int | None = None
    file: str | None = None
    module: str | None = None
    function: str | None = None
    entry: int | None = None

    @property
    def place(self) -> dict:
        found = {key: getattr(self, key) for key in ("file", "module", "function", "entry")}
        return {key: value for key, value in found.items() if value is not None}


class Review(BaseModel):
    accept: bool


class Propose(BaseModel):
    """The gap that the test writer works on."""

    view: Identifier
    gap: str


class Loop(Propose):
    """core: which one the loop records. The rest is what the project used last."""

    core: Identifier


class Decide(BaseModel):
    """proposed: takes back an earlier decision. command: only for approved."""

    state: Literal["approved", "rejected", "proposed"]
    command: str = ""


class PickRequest(BaseModel):
    kind: Literal["cmm", "folder"]
