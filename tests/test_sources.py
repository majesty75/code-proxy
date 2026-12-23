from harness import sources, syntax

CODE = """#include "x.h"
#define LIMIT 4

namespace ftl {
/* Releases a range. */
template <class T>
bool MapManager::UnmapRegion(T first, int count) {
  if (count > LIMIT) { return false; }
  return true;
}
class Queue {
  int size() const { return m_size; }
  int m_size;
};
}
#if FEATURE_A
static void OnlyA(void) { StartGc(); }
#endif
"""


def pieces(text):
    return sources.chunks(text, list(syntax.outline(syntax.parse(text))))


def test_functions_and_the_rest_cover_every_line_once():
    found = list(pieces(CODE))
    names = [name for kind, name, *_ in found if kind == "function"]
    assert names == ["MapManager::UnmapRegion", "size", "OnlyA"]
    unmap = next(c for c in found if c[1] == "MapManager::UnmapRegion")
    assert unmap[4].startswith("template <class T>")
    lines = [n for _, _, first, last, _ in found for n in range(first, last + 1)]
    assert lines == list(range(1, CODE.count("\n") + 1))


def test_names_after_unknown_macros():
    text = 'FORCE static bool A::Find(void) { }\nATTR("ov1") void $Sub$$Run(int a)\n{ }\nOVERLAY(OV_GC, void, Gc, (int a))\nvoid Next(void) { }\n'
    assert [c[1] for c in pieces(text) if c[0] == "function"] == [
        "A::Find",
        "$Sub$$Run",
        "Next",
    ]


def test_broken_code_is_still_searchable():
    text = "void f() { if (x) {\n#if A\n}\n#else\n} }\nint lost_symbol;\n"
    assert "lost_symbol" in "".join(c[4] for c in pieces(text))


def test_words_splits_names():
    assert sources.words("MTM_UnmapL2pTable").split() == [
        "MTM_UnmapL2pTable",
        "MTM",
        "Unmap",
        "L",
        "2",
        "p",
        "Table",
    ]


def test_search_ranks_the_function_first(tmp_path):
    root = tmp_path / "src"
    root.mkdir()
    (root / "map.cpp").write_text(CODE)
    (root / "gc.c").write_bytes("// 가비지 수집\nvoid StartGc(void) { unmap_count++; }\n".encode("cp949"))
    (root / "notes.txt").write_text("UnmapRegion")
    index = tmp_path / "i.db"
    result = sources.build(root, index, lambda *_: None)
    assert (result["files"], result["functions"]) == (2, 4)
    assert sources.search(index, "unmap region")[0]["name"] == "MapManager::UnmapRegion"
    assert sources.search(index, "StartGc")[0]["file"] == "gc.c"
    assert sources.search(index, "가비지")[0]["file"] == "gc.c"
    assert sources.search(index, '" OR *') == sources.search(index, "or")
    assert sources.search(index, "!!") == []
