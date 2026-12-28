"""Request contracts shared by the desktop and browser clients."""

from typing import Literal

from pydantic import BaseModel, Field

from ..configuration import Identifier
from ..gaps import CHOSEN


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

    category: Literal[*CHOSEN]
    note: str = ""


class Explain(BaseModel):
    """Which gaps the triage agent explains: the first ones, or those of one function."""

    limit: int = Field(20, ge=1, le=200)
    module: str = ""
    function: str = ""
    entry: int | None = None


class Review(BaseModel):
    accept: bool


class Propose(BaseModel):
    """The gap that the test writer works on."""

    view: Identifier
    gap: str


class Decide(BaseModel):
    """proposed: takes back an earlier decision. command: only for approved."""

    state: Literal["approved", "rejected", "proposed"]
    command: str = ""


class PickRequest(BaseModel):
    kind: Literal["cmm", "folder"]
