"""The tools for reading code, which several agents share."""

from typing import Literal

from pydantic import BaseModel, Field

from .agents import Tool, ToolError
from .codebase import Codebase, CodeError


class Code(BaseModel):
    code: Literal["firmware", "tester"] = "firmware"


class Span(Code):
    file: str
    first: int
    last: int


class Words(Code):
    text: str


class Pattern(Code):
    pattern: str = Field(description="Regular expression, matched line by line")
    path: str = Field("", description="Part of a file path, or a pattern with *. Empty for all files")
    ignore_case: bool = False


class FunctionName(BaseModel):
    name: str = Field(description="With or without its class")
    file: str = Field("", description="Only needed when several functions have this name")
    line: int = Field(0, description="Only needed when one file has several of them")


class SymbolName(BaseModel):
    name: str


CODE_TOOLS = (
    Tool(
        "function",
        "Everything about one function: source, which images contain it, whether it ran and in which "
        "recordings, who calls it, which tables or functions hold its address, and what it calls. "
        "Every relation says its proof: binary, rule, possible, or source only.",
        FunctionName,
    ),
    Tool(
        "symbol",
        "Everything about a variable, field, macro, enumerator or type: its definition, the values a macro "
        "had in the build, and every place that writes, reads or tests it, with whether that place ran.",
        SymbolName,
    ),
    Tool(
        "search",
        "Ranked functions and declarations. Matches names, parts of names and words in comments. "
        "Use it when you do not know the exact name.",
        Words,
    ),
    Tool("grep", "Lines that match a regular expression, with file, line and function.", Pattern),
    Tool(
        "read",
        "Source with line numbers, up to 200 lines. Each line of code says ran, partly, missed or unknown.",
        Span,
    ),
)
# What the page shows while an agent uses one of them.
DOING = {
    "function": lambda a: f"Looking at {a.get('name', '')}",
    "symbol": lambda a: f"Looking for uses of {a.get('name', '')}",
    "search": lambda a: f"Searching for {a.get('text', '')}",
    "grep": lambda a: f"Searching for {a.get('pattern', '')}",
    "read": lambda a: f"Reading {str(a.get('file', '')).rsplit('/', 1)[-1]}",
}


class CodeTools:
    """Answers CODE_TOOLS."""

    def __init__(self, code: Codebase):
        self._code = code

    def _ask(self, tool: str, **arguments) -> dict:
        try:
            return getattr(self._code, tool)(**arguments)
        except CodeError as e:
            raise ToolError(str(e)) from None

    def function(self, name: str, file: str, line: int) -> dict:
        return self._ask("function", name=name, file=file, line=line)

    def symbol(self, name: str) -> dict:
        return self._ask("symbol", name=name)

    def search(self, text: str, code: str) -> dict:
        return self._ask("search", text=text, code=code)

    def grep(self, pattern: str, path: str, ignore_case: bool, code: str) -> dict:
        return self._ask("grep", pattern=pattern, path=path, ignore_case=ignore_case, code=code)

    def read(self, file: str, first: int, last: int, code: str) -> dict:
        return self._ask("read", file=file, first=first, last=last, code=code)
