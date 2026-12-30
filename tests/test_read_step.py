"""Test STEP file reading."""

from __future__ import annotations

import copy
import gc
import os
import re
import signal
import subprocess
import sys
import weakref
from collections.abc import Sequence
from pathlib import Path

import pytest

from composeui_cad import CadModel, Part, read_step

STEP_FILES = Path(__file__).parent / "data" / "step"
STEP_FILE = STEP_FILES / "screw.step"


SOLID = "#12 = MANIFOLD_SOLID_BREP('',#13);"
FACE = "#14 = ADVANCED_FACE('',(#15),#49,.F.);"
EDGE = "#18 = EDGE_CURVE('',#19,#21,#23,.T.);"
PART = "#11 = ADVANCED_BREP_SHAPE_REPRESENTATION('',(#12),#1236);"
# #9998 and #9999 are not defined in these files.
BROKEN_FACE = {FACE: "#14 = ADVANCED_FACE('',(#15),#9999,.F.);"}
BROKEN_EDGE = {EDGE: "#18 = EDGE_CURVE('',#19,#21,#9999,.T.);"}
SECOND_BROKEN_SOLID = {
    PART: "#11 = ADVANCED_BREP_SHAPE_REPRESENTATION('',(#12,#9001),#1236);\n"
    "#9001 = MANIFOLD_SOLID_BREP('',#9999);"
}
# Without this point of a curve, OCCT dereferences a null pointer.
CRASH = {"#91 = CARTESIAN_POINT('',(1.7084874644,-1.89248391648));\n": ""}
SECOND_SOLID = {
    PART: "#11 = ADVANCED_BREP_SHAPE_REPRESENTATION('',(#12,#9001),#1236);\n"
    "#9001 = MANIFOLD_SOLID_BREP('',#9002);\n"
    "#9002 = CLOSED_SHELL('',(#709));"
}

SAME_SHELL = "CLOSED_SHELL('',(#14,#257,#558,#709,#803,#874,#944,#1052,#1151,#1232))"


def _edited_screw(path: Path, changes: dict[str, str]) -> Path:
    """Write a copy of the screw file in which each text is replaced."""
    content = STEP_FILE.read_text()
    for old, new in changes.items():
        assert content.count(old) == 1
        content = content.replace(old, new)
    path.write_text(content)
    return path


def _color(path: Path, colors: dict[str, str], context: str) -> Path:
    """Give a color, as ``red,green,blue`` from 0 to 1, to entities of a file, in this order."""
    styles: list[str] = []
    items: list[str] = []
    for number, (entity, color) in enumerate(colors.items(), 1):
        first = 9000 + 100 * number
        items.append(f"#{first}")
        styles.append(
            f"#{first} = STYLED_ITEM('',(#{first + 1}),{entity});\n"
            f"#{first + 1} = PRESENTATION_STYLE_ASSIGNMENT((#{first + 2}));\n"
            f"#{first + 2} = SURFACE_STYLE_USAGE(.BOTH.,#{first + 3});\n"
            f"#{first + 3} = SURFACE_SIDE_STYLE('',(#{first + 4}));\n"
            f"#{first + 4} = SURFACE_STYLE_FILL_AREA(#{first + 5});\n"
            f"#{first + 5} = FILL_AREA_STYLE('',(#{first + 6}));\n"
            f"#{first + 6} = FILL_AREA_STYLE_COLOUR('',#{first + 7});\n"
            f"#{first + 7} = COLOUR_RGB('',{color});\n"
        )
    styles.append(
        "#9999 = MECHANICAL_DESIGN_GEOMETRIC_PRESENTATION_REPRESENTATION("
        f"'',({','.join(items)}),{context});\n"
    )
    end = "ENDSEC;\nEND-ISO-10303-21;"
    content = path.read_text(encoding="utf-8")
    assert content.count(end) == 1
    path.write_text(content.replace(end, "".join(styles) + end), encoding="utf-8")
    return path


def _run_child(script: str, *arguments: Path) -> subprocess.CompletedProcess[str]:
    """Run a script that can crash or block the process."""
    return subprocess.run(  # noqa: S603  # Interpreter and script are fixed.
        [sys.executable, "-c", script, *map(str, arguments)],
        capture_output=True,
        text=True,
        check=False,
        timeout=30,
    )


def test_load_valid_step_file() -> None:
    model = read_step(STEP_FILE)
    assert isinstance(model, CadModel)


def _find_own_colors(part: Part) -> dict[int, str | None]:
    """Find the faces that have another color than their part."""
    return {face.index: face.color for face in part.faces if face.color != part.color}


def _describe(part: Part) -> dict[str, object]:
    return {
        "name": part.name,
        "path": part.path,
        "faces": tuple(face.index for face in part.faces),
        "color": part.color,
        "face_colors": _find_own_colors(part),
    }


def test_parts_have_the_names_colors_and_faces_of_the_file() -> None:
    model = read_step(STEP_FILES / "assembly.step")
    bolt: dict[str, object] = {
        "name": "bolt",
        "path": ("machine", "bolts"),
        "color": "#cc3333",
        "face_colors": {},
    }
    assert [_describe(part) for part in model.parts] == [
        {
            "name": "frame",
            "path": ("machine",),
            "faces": (0, 1, 2, 3, 4, 5),
            "color": "#33cc33",
            "face_colors": {5: "#ffff00"},
        },
        {**bolt, "faces": (6, 7, 8, 9, 10, 11)},
        {**bolt, "faces": (12, 13, 14, 15, 16, 17)},
        {
            "name": "pièce",
            "path": ("machine",),
            "faces": (18, 19, 20, 21, 22, 23),
            "color": None,
            "face_colors": {},
        },
    ]
    assert [model.faces[number].list_parts() for number in (0, 6, 17, 23)] == [
        (part,) for part in model.parts
    ]
    assert repr(model.parts[1]) == (
        "Part(name='bolt', path=('machine', 'bolts'), color='#cc3333', 6 faces)"
    )


def test_part_stays_usable_without_its_model() -> None:
    part = read_step(STEP_FILES / "assembly.step").parts[0]
    gc.collect()
    assert copy.deepcopy(part) is copy.copy(part) is part
    assert part.name == "frame"


def test_parts_and_faces_are_values_of_their_model() -> None:
    model = read_step(STEP_FILES / "assembly.step")
    other = read_step(STEP_FILES / "assembly.step")
    face = model.parts[1].faces[0]
    assert face == model.faces[6]
    assert hash(face) == hash(model.faces[6])
    assert face != other.faces[6]
    assert face != model.faces[7]
    # A part and a face can have the same number.
    assert len({model.parts[0], model.faces[0], model.faces[0]}) == 2  # noqa: PLR2004
    assert face.model is model
    assert copy.deepcopy(face) is face


def test_faces_are_a_sequence() -> None:
    model = read_step(STEP_FILES / "assembly.step")
    other = read_step(STEP_FILES / "assembly.step")
    every, bolt = model.faces, model.parts[1].faces
    assert isinstance(bolt, Sequence)
    assert isinstance(model.parts, Sequence)
    assert copy.deepcopy(bolt) is copy.copy(bolt) is bolt
    assert repr(bolt[:2]) == "(Face(index=6), Face(index=7))"
    assert repr(bolt) == repr(tuple(bolt))
    assert (len(every), len(bolt)) == (24, 6)
    assert [face.index for face in bolt] == [6, 7, 8, 9, 10, 11]
    assert [face.index for face in reversed(bolt)] == [11, 10, 9, 8, 7, 6]
    assert [face.index for face in bolt[-1:0:-2]] == [11, 9, 7]
    assert bolt[-1] == every[11]
    assert bolt == model.parts[1].faces
    assert hash(bolt) == hash(model.parts[1].faces)
    assert bolt not in (every, model.parts[2].faces, other.parts[1].faces, tuple(bolt))
    for place in (6, -7):
        with pytest.raises(IndexError):
            bolt[place]
    assert every[8] in bolt
    assert (bolt.index(every[8]), bolt.count(every[8])) == (2, 1)
    for stranger in (every[5], every[12], other.faces[8], model.parts[1], 8, None):
        assert stranger not in bolt
    assert bolt.count(every[12]) == 0
    with pytest.raises(ValueError, match="not here"):
        bolt.index(other.faces[8])


@pytest.mark.parametrize("keep", ["part", "face", "faces", "faces of a part", "nothing"])
def test_model_lives_as_long_as_what_comes_from_it(keep: str) -> None:
    model = read_step(STEP_FILES / "assembly.step")
    reference = weakref.ref(model)
    items = {
        "part": model.parts[1],
        "face": model.faces[6],
        "faces": model.faces,
        "faces of a part": model.parts[1].faces,
        "nothing": None,
    }
    kept = items[keep]
    del items, model
    gc.collect()
    assert (reference() is None) == (kept is None)
    del kept
    gc.collect()
    assert reference() is None


def test_each_solid_of_a_part_is_a_part(tmp_path: Path) -> None:
    second = {PART: SECOND_SOLID[PART].replace("CLOSED_SHELL('',(#709))", SAME_SHELL)}
    parts = read_step(_edited_screw(tmp_path / "two_solids.step", second)).parts
    assert [part.name for part in parts] == ["the product name"] * 2
    assert [[face.index for face in part.faces] for part in parts] == [
        list(range(10)),
        list(range(10, 20)),
    ]


def test_part_has_the_color_of_most_of_its_faces(tmp_path: Path) -> None:
    red, blue = "1.,0.,0.", "0.,0.,1."
    faces = {"#14": blue, **dict.fromkeys(("#257", "#558", "#709", "#803", "#874"), red)}
    path = _color(_edited_screw(tmp_path / "faces.step", {}), faces, "#1236")
    (part,) = read_step(path).parts
    assert part.color == "#ff0000"
    # The four last faces have no color in the file.
    assert _find_own_colors(part) == {0: "#0000ff", 6: None, 7: None, 8: None, 9: None}


def test_color_of_a_face_replaces_the_one_of_its_solid(tmp_path: Path) -> None:
    second = {PART: SECOND_SOLID[PART].replace("CLOSED_SHELL('',(#709))", SAME_SHELL)}
    path = _edited_screw(tmp_path / "solids.step", second)
    _color(path, {"#257": "1.,1.,0.", "#12": "0.,1.,0.", "#9001": "0.,0.,1."}, "#1236")
    first, last = read_step(path).parts
    assert first.color == "#00ff00"
    assert last.color == "#0000ff"
    assert "#ffff00" in [face.color for face in first.model.faces]


def test_each_use_of_a_part_has_the_color_of_its_face(tmp_path: Path) -> None:
    path = tmp_path / "bolts.step"
    path.write_bytes((STEP_FILES / "assembly.step").read_bytes())
    left, right = read_step(_color(path, {"#740": "0.,0.,1."}, "#747")).parts[1:3]
    ((face, color),) = _find_own_colors(left).items()
    assert color == "#0000ff"
    assert _find_own_colors(right) == {face + 6: "#0000ff"}


# The program that wrote the file did not name the use of the part.
@pytest.mark.parametrize("use", ["Next assembly relationship", " ", "7"])
def test_use_without_a_real_name_has_the_name_of_its_assembly(tmp_path: Path, use: str) -> None:
    content = (STEP_FILES / "assembly.step").read_text(encoding="utf-8")
    assert content.count("'bolts'") == 1
    path = tmp_path / "use.step"
    path.write_text(content.replace("'bolts'", f"'{use}'"), encoding="utf-8")
    assert read_step(path).parts[1].path == ("machine", "pair")


def test_missing_step_file_raises(tmp_path: Path) -> None:
    missing_file = tmp_path / "missing.step"
    with pytest.raises(ValueError, match="Failed to read"):
        read_step(missing_file)


def test_invalid_step_file_raises(tmp_path: Path) -> None:
    invalid_file = tmp_path / "invalid.step"
    invalid_file.write_text("Not a step file.")
    with pytest.raises(ValueError, match="Failed to read"):
        read_step(invalid_file)


# The NIST file has two construction planes, which OCCT skips on purpose.
@pytest.mark.parametrize("name", ["screw.step", "linkrods.step", "nist_ctc_04_asme1_rd.stp"])
def test_complete_model_has_no_missing_shape(name: str) -> None:
    assert read_step(STEP_FILES / name).missing_shapes == {}


@pytest.mark.parametrize(
    "unused",
    [
        pytest.param("#9001 = MANIFOLD_SOLID_BREP('',#13);", id="solid alone"),
        pytest.param(
            "#9001 = MANIFOLD_SOLID_BREP('',#13);\n"
            "#9002 = ADVANCED_BREP_SHAPE_REPRESENTATION('',(#9001),#1236);",
            id="solid in an unused representation",
        ),
    ],
)
def test_solid_that_no_part_uses_is_not_missing(tmp_path: Path, unused: str) -> None:
    path = _edited_screw(tmp_path / "unused.step", {SOLID: f"{SOLID}\n{unused}"})
    assert read_step(path).missing_shapes == {}


@pytest.mark.parametrize(
    ("changes", "missing"),
    [
        pytest.param(BROKEN_FACE, {"face": 1}, id="face without its surface"),
        pytest.param(BROKEN_EDGE, {"edge": 1}, id="edge without its curve"),
        pytest.param(
            {FACE: "#14 = ADVANCED_FACE('',(),#49,.F.);"},
            {"boundary": 1},
            id="face without boundary",
        ),
        pytest.param(
            {"#15 = FACE_BOUND('',#16,": "#15 = FACE_BOUND('',#9999,"},
            {"boundary": 1},
            id="boundary without its loop",
        ),
        pytest.param(
            {"#16 = EDGE_LOOP('',(#17,": "#16 = EDGE_LOOP('',(#9999,"},
            {"boundary": 1},
            id="loop without one of its edges",
        ),
        pytest.param(
            {"#16 = EDGE_LOOP('',(#17,#136,#186,#214));": "#16 = EDGE_LOOP('',());"},
            {"boundary": 1},
            id="loop without edges",
        ),
        pytest.param(
            {FACE: "#14 = ADVANCED_FACE('',(#15,#9998,#9999),#49,.F.);"},
            {"boundary": 2},
            id="face with one good boundary",
        ),
        pytest.param(
            {"CLOSED_SHELL('',(#14,#257,": "CLOSED_SHELL('',(#9998,#9999,"},
            {"face": 2},
            id="shell with undefined faces",
        ),
        pytest.param(
            {
                PART: "#11 = ADVANCED_BREP_SHAPE_REPRESENTATION('',(#12,#9001,#9002),#1236);\n"
                "#9001 = SHELL_BASED_SURFACE_MODEL('',(#9999));\n"
                "#9002 = FACE_BASED_SURFACE_MODEL('',(#9999));"
            },
            {"surface": 2},
            id="surfaces without their faces",
        ),
        pytest.param(SECOND_BROKEN_SOLID, {"solid": 1}, id="second solid without its shell"),
        pytest.param(
            {
                PART: f"{SECOND_BROKEN_SOLID[PART]}\n"
                "#9002 = ADVANCED_BREP_SHAPE_REPRESENTATION('',(#9001),#1236);\n"
                "#9003 = SHAPE_DEFINITION_REPRESENTATION(#7,#9002);"
            },
            {"solid": 1},
            id="missing solid in two representations",
        ),
        pytest.param(
            {
                **BROKEN_FACE,
                "#257 = ADVANCED_FACE('',(#258),#272,.F.);": (
                    "#257 = ADVANCED_FACE('',(#258),#9999,.F.);"
                ),
                PART: "#11 = ADVANCED_BREP_SHAPE_REPRESENTATION('',(#12,#9001,#9002),#1236);\n"
                "#9001 = MANIFOLD_SOLID_BREP('',#9999);\n"
                "#9002 = MANIFOLD_SOLID_BREP('',#9999);",
            },
            {"face": 2, "solid": 2},
            id="several shapes",
        ),
    ],
)
def test_missing_shapes_are_counted_by_type(
    tmp_path: Path, changes: dict[str, str], missing: dict[str, int]
) -> None:
    path = _edited_screw(tmp_path / "damaged.step", changes)
    assert read_step(path).missing_shapes == missing


@pytest.mark.parametrize(
    "geometry",
    [
        pytest.param("POLYLINE('',(#9002,#9003))", id="line"),
        pytest.param("CARTESIAN_POINT('',(0.,0.,0.))", id="point"),
    ],
)
def test_model_without_face_is_accepted(tmp_path: Path, geometry: str) -> None:
    path = _edited_screw(
        tmp_path / "wireframe.step",
        {
            SOLID: f"#12 = GEOMETRIC_SET('',(#9001));\n#9001 = {geometry};\n"
            "#9002 = CARTESIAN_POINT('',(0.,0.,0.));\n"
            "#9003 = CARTESIAN_POINT('',(1.,0.,0.));"
        },
    )
    model = read_step(path)
    assert model.missing_shapes == {}
    assert list(model.parts) == []
    assert list(model.faces) == []


def test_file_whose_only_solid_is_lost_raises(tmp_path: Path) -> None:
    path = _edited_screw(tmp_path / "empty.step", {SOLID: "#12 = MANIFOLD_SOLID_BREP('',#9999);"})
    with pytest.raises(ValueError, match="nothing to display"):
        read_step(path)


def test_file_without_shape_raises(tmp_path: Path) -> None:
    header = STEP_FILE.read_text().partition("DATA;")[0]
    path = tmp_path / "no_shape.step"
    path.write_text(f"{header}DATA;\n#1 = APPLICATION_CONTEXT('');\nENDSEC;\nEND-ISO-10303-21;\n")
    with pytest.raises(ValueError, match="Failed to transfer"):
        read_step(path)


@pytest.mark.parametrize(
    ("changes", "count"),
    [
        pytest.param({}, 0, id="complete file"),
        pytest.param(BROKEN_EDGE, 1, id="one reference"),
        pytest.param(
            {FACE: "#14 = ADVANCED_FACE('',(#15,#9998,#9999),#49,.F.);"}, 2, id="two references"
        ),
        pytest.param(
            {FACE: "#14 = ADVANCED_FACE('',(#15,#9999,#9999),#49,.F.);"}, 2, id="same entity twice"
        ),
        # OCCT keeps this syntax error in the same list as the undefined references.
        pytest.param({SOLID: f"{SOLID}\n;"}, 0, id="syntax error"),
    ],
)
def test_undefined_references_are_counted(
    tmp_path: Path, changes: dict[str, str], count: int
) -> None:
    path = _edited_screw(tmp_path / "references.step", changes)
    assert read_step(path).undefined_references == count


def test_complete_model_can_have_an_undefined_reference(tmp_path: Path) -> None:
    unused = f"{SOLID}\n#9001 = VERTEX_POINT('',#9999);"
    model = read_step(_edited_screw(tmp_path / "unused.step", {SOLID: unused}))
    assert model.undefined_references == 1
    assert model.missing_shapes == {}


@pytest.mark.skipif(sys.platform != "linux", reason="The crash handler is checked on Linux only")
def test_occt_crash_raises_and_the_next_read_works(tmp_path: Path) -> None:
    script = """
import sys
from composeui_cad import read_step

for _ in range(2):
    try:
        read_step(sys.argv[1])
    except ValueError as error:
        assert "nothing to display" in str(error), error
    else:
        raise AssertionError("the damaged file gave a model")
    assert read_step(sys.argv[2]).missing_shapes == {}
"""
    result = _run_child(script, _edited_screw(tmp_path / "crash.step", CRASH), STEP_FILE)
    assert result.returncode == 0, result.stderr


@pytest.mark.skipif(sys.platform != "linux", reason="The crash handler is checked on Linux only")
def test_occt_crash_keeps_the_other_solid(tmp_path: Path) -> None:
    script = """
import sys
from composeui_cad import read_step

assert read_step(sys.argv[1]).missing_shapes == {}
assert read_step(sys.argv[2]).missing_shapes == {"solid": 1}
"""
    result = _run_child(
        script,
        _edited_screw(tmp_path / "two_solids.step", SECOND_SOLID),
        _edited_screw(tmp_path / "one_crash.step", {**SECOND_SOLID, **CRASH}),
    )
    assert result.returncode == 0, result.stderr


@pytest.mark.skipif(sys.platform != "linux", reason="The crash handler is checked on Linux only")
def test_damaged_color_keeps_the_names_and_the_shapes(tmp_path: Path) -> None:
    # Without this style, OCCT dereferences a null pointer.
    content, count = re.subn(
        r"(FILL_AREA_STYLE\(''),\(#\d+\)",
        r"\1,(#99999)",
        (STEP_FILES / "assembly.step").read_text(encoding="utf-8"),
    )
    assert count > 0
    path = tmp_path / "color.step"
    path.write_text(content, encoding="utf-8")
    script = """
import sys
from composeui_cad import read_step

for _ in range(2):
    parts = read_step(sys.argv[1]).parts
    assert [part.name for part in parts[:3]] == ["frame", "bolt", "bolt"], parts
    assert [part.color for part in parts] == [None] * 4
    assert [len(part.faces) for part in parts] == [6, 6, 6, 6]
"""
    result = _run_child(script, path)
    assert result.returncode == 0, result.stderr


@pytest.mark.skipif(sys.platform != "linux", reason="The crash handler is checked on Linux only")
def test_concurrent_reads_restore_the_crash_handler(tmp_path: Path) -> None:
    script = """
import ctypes, faulthandler, sys
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from composeui_cad import read_step

faulthandler.enable()
barrier = Barrier(4)

def read(path):
    barrier.wait()
    try:
        return read_step(path).missing_shapes
    except ValueError:
        return "error"

with ThreadPoolExecutor(4) as executor:
    for _ in range(5):
        assert list(executor.map(read, sys.argv[1:] * 2)) == ["error", {}] * 2
print("read", flush=True)
ctypes.string_at(0)
"""
    result = _run_child(script, _edited_screw(tmp_path / "crash.step", CRASH), STEP_FILE)
    assert result.stdout.splitlines()[-1:] == ["read"], result.stderr
    assert result.returncode == -signal.SIGSEGV
    assert "Fatal Python error: Segmentation fault" in result.stderr


@pytest.mark.skipif(not hasattr(os, "mkfifo"), reason="Requires a named pipe")
def test_other_threads_run_during_a_read(tmp_path: Path) -> None:
    # The read waits for the content of the pipe, which only the main thread can give.
    script = """
import os, sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from composeui_cad import read_step

os.mkfifo(sys.argv[2])
with ThreadPoolExecutor(1) as executor:
    future = executor.submit(read_step, sys.argv[2])
    Path(sys.argv[2]).write_bytes(Path(sys.argv[1]).read_bytes())
    assert future.result().missing_shapes == {}
"""
    result = _run_child(script, STEP_FILE, tmp_path / "pipe.step")
    assert result.returncode == 0, result.stderr


@pytest.mark.skipif(sys.platform != "linux", reason="Reads the libraries of the process in /proc")
def test_read_loads_no_display_library() -> None:
    # A server without a display can have no EGL, OpenGL, or X11 library, and no Qt.
    script = """
import sys
from pathlib import Path
from composeui_cad import read_step

read_step(sys.argv[1])
loaded = {Path(line.split()[-1]).name for line in Path("/proc/self/maps").open()}
assert any(name.startswith("libTKDESTEP") for name in loaded), loaded
display = ("libEGL", "libGL", "libOpenGL", "libX11", "libTKOpenGl", "_viewer")
unexpected = {name for name in loaded if name.startswith(display)}
unexpected |= {"composeui_cad._viewer", "qtpy", "PySide6", "composeui"} & set(sys.modules)
assert not unexpected, unexpected
"""
    result = _run_child(script, STEP_FILE)
    assert result.returncode == 0, result.stderr


@pytest.mark.skipif(sys.platform != "linux", reason="Linux dynamic loader behavior")
def test_load_without_ld_library_path() -> None:
    env = os.environ.copy()
    env.pop("LD_LIBRARY_PATH", None)
    result = subprocess.run(  # noqa: S603  # Interpreter and script are fixed.
        [
            sys.executable,
            "-c",
            (
                "import sys; from composeui_cad import CadModel, read_step; "
                "assert isinstance(read_step(sys.argv[1]), CadModel)"
            ),
            str(STEP_FILE.resolve()),
        ],
        capture_output=True,
        text=True,
        env=env,
        check=False,
        timeout=30,
    )
    assert result.returncode == 0, result.stderr
