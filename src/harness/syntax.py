"""Reads C and C++ with tree-sitter: what a file defines, and what code does with a name."""

import re
from collections.abc import Iterator

import tree_sitter_cpp
from tree_sitter import Language, Node, Parser

CPP = Language(tree_sitter_cpp.language())


def parse(text: str) -> Node:
    return Parser(CPP).parse(text.encode()).root_node


def base_name(function: str) -> str:
    """CEXECom::Handle(int) is Handle."""
    return function.split("(")[0].split("::")[-1].strip()


def function_name(node: Node) -> str:
    """Empty when a macro confused the parser."""
    name = node.child_by_field_name("declarator")
    while name and name.type != "function_declarator":
        name = name.child_by_field_name("declarator") or next(
            (c for c in name.named_children if c.type == "function_declarator"), None
        )
    name = name and name.child_by_field_name("declarator")
    if not name:
        return ""
    text = " ".join(name.text.decode("utf-8", "replace").split())
    # "bool Map::Find" after an unknown macro.
    return text if text.startswith("operator") else re.sub(r"^(?:[\w$]+ )+", "", text)


def variable_name(node: Node | None) -> str:
    """Name in a declarator such as *(*pfStart)(int). Empty for the declaration of a function."""
    while node:
        if node.type in ("identifier", "field_identifier", "type_identifier", "qualified_identifier"):
            return node.text.decode("utf-8", "replace")
        inner = node.child_by_field_name("declarator")
        if node.type == "function_declarator" and inner and inner.type != "parenthesized_declarator":
            return ""
        node = inner or next(
            (c for c in node.named_children if c.type.endswith(("declarator", "identifier"))), None
        )
    return ""


KINDS = {
    "preproc_def": "macro",
    "preproc_function_def": "macro",
    "enumerator": "enumerator",
    "enum_specifier": "type",
    "struct_specifier": "type",
    "union_specifier": "type",
    "class_specifier": "type",
    "type_definition": "type",
    "alias_declaration": "type",
    "declaration": "variable",
    "field_declaration": "field",
}


def outline(root: Node) -> Iterator[tuple[str, str, int, int]]:
    """Kind, name, first and last line of what a file defines. Does not look into functions."""
    stack: list[Node] = [root]
    while stack:
        node = stack.pop()
        first, last = node.start_point[0] + 1, node.end_point[0] + 1
        if node.type == "function_definition" and (name := function_name(node)):
            if node.parent and node.parent.type == "template_declaration":
                first = node.parent.start_point[0] + 1
            yield "function", name, first, last
            continue
        stack.extend(node.named_children)  # Also into a function without a name. It may be a whole class.
        kind = KINDS.get(node.type)
        if kind in ("variable", "field") or node.type == "type_definition":
            outside = any(c.type == "storage_class_specifier" and c.text == b"extern" for c in node.children)
            for declarator in node.children_by_field_name("declarator"):
                if name := variable_name(declarator):
                    declared = outside and declarator.type != "init_declarator"
                    yield "declaration" if declared else kind, name, first, last
        elif kind and (name := node.child_by_field_name("name")):
            if kind != "type" or node.child_by_field_name("body") or node.type == "alias_declaration":
                if node.type.startswith("preproc") and node.end_point[1] == 0:
                    last -= 1  # The end of the line belongs to the macro.
                yield kind, name.text.decode("utf-8", "replace"), first, max(first, last)


def use(node: Node) -> str:
    """What the code does with a name: call, write, address or read. Empty where it is declared."""
    parent, holder = node.parent, False
    while parent:  # a.b[1] = 2 writes a and b, but only reads an index.
        field = next(
            (f for f in ("function", "left", "declarator") if parent.child_by_field_name(f) == node), ""
        )
        if parent.type == "function_declarator" and field:
            return ""
        if parent.type == "call_expression" and field:
            return "read" if holder else "call"  # job in job.start().
        if (parent.type == "assignment_expression" and field) or parent.type == "update_expression":
            return "write"
        if parent.type == "pointer_expression":
            if parent.child_by_field_name("operator").type == "&":
                return "address"
        elif parent.type == "subscript_expression":
            if parent.child_by_field_name("argument") != node:
                break
        elif parent.type == "field_expression":
            holder = holder or parent.child_by_field_name("argument") == node
        elif parent.type not in ("qualified_identifier", "parenthesized_expression"):
            break
        node, parent = parent, parent.parent
    return "read"


def places(text: str, name: str) -> Iterator[tuple[int, str]]:
    """Line and kind of every use in a piece of code. Comments and strings do not count."""
    # An #if is often cut off from its #endif here, which the parser cannot read.
    word = re.compile(rf"(?<![\w~]){re.escape(name)}\b")
    conditions = {
        n
        for n, line in enumerate(text.split("\n"))
        if re.match(r"\s*#\s*(el)?if", line) and word.search(line)
    }
    yield from ((n, "condition") for n in conditions)
    stack = [parse(text)]
    while stack:
        node = stack.pop()
        if node.start_point[0] in conditions and node.end_point[0] == node.start_point[0]:
            continue
        stack.extend(node.children)
        if node.type.endswith("identifier") and not node.children and node.text == name.encode():
            if kind := use(node):
                yield node.start_point[0], kind
        elif node.type == "preproc_arg":  # The parser does not look into the text of a macro.
            body = node.text.decode("utf-8", "replace")
            for m in word.finditer(body):
                yield node.start_point[0] + body.count("\n", 0, m.start()), "read"
