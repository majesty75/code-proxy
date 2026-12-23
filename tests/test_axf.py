from pathlib import Path

import pytest

from harness import axf

FIXTURES = Path(__file__).parent / "fixtures"


def test_stats_of_a_real_arm_file():
    stats = axf.analyse(FIXTURES / "sample_FCore.axf")
    assert stats["machine"] == "ARM"
    assert stats["sizes"] == {"code": 34 + 16 + 36, "read_only": 0, "read_write": 0, "zero_init": 4}
    assert stats["functions"] == 3  # The two overlay functions share an address.
    assert stats["overlays"] == [
        {"start": 0x23000, "end": 0x23000 + 36, "regions": ["ER_OVERLAY_0", "ER_OVERLAY_1"]}
    ]
    assert list(stats["sources"]) == ["C:/build/fw/main.cpp"]
    source = (FIXTURES / "src/main.cpp").read_text().splitlines()
    assert 0 < stats["source_lines"] <= len(source)


def test_other_files_are_refused(tmp_path):
    bad = tmp_path / "x.axf"
    bad.write_bytes(b"not an elf")
    with pytest.raises(axf.AxfError):
        axf.analyse(bad)


@pytest.mark.parametrize(
    "parts,path",
    [
        ((r"C:\fw\build", r"..\src", "a.cpp"), "C:/fw/src/a.cpp"),
        ((r"C:\fw", "", r"D:\x\a.h"), "D:/x/a.h"),
        (("/fw", "inc/./sub", "a.h"), "/fw/inc/sub/a.h"),
    ],
)
def test_paths_from_another_machine(parts, path):
    assert axf._join(*parts) == path


def test_adjacent_regions_do_not_overlap():
    regions = [{"name": "a", "start": 0, "size": 16}, {"name": "b", "start": 16, "size": 16}]
    assert axf._overlaps(regions) == []


def test_sources_match_on_the_path_ending(tmp_path):
    for name in ("h/main.cpp", "f/main.cpp", "f/only.cpp"):
        (tmp_path / name).parent.mkdir(exist_ok=True)
        (tmp_path / name).touch()
    sources = dict.fromkeys(
        ["C:/old/F/main.cpp", "C:/old/x/main.cpp", "C:/old/z/Only.cpp", "C:/old/gone.cpp"], 1
    )
    result = axf.match_sources(sources, axf.index_sources(tmp_path))
    assert result == {
        "total": 4,
        "found": 2,
        "ambiguous": ["C:/old/x/main.cpp"],
        "missing": ["C:/old/gone.cpp"],
    }
