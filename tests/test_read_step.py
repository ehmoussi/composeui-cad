"""Test STEP file reading."""

from __future__ import annotations

import os
import signal
import subprocess
import sys
from pathlib import Path

import pytest

from composeui_cad import CadModel, read_step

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


def _edited_screw(path: Path, changes: dict[str, str]) -> Path:
    """Write a copy of the screw file in which each text is replaced."""
    content = STEP_FILE.read_text()
    for old, new in changes.items():
        assert content.count(old) == 1
        content = content.replace(old, new)
    path.write_text(content)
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
    assert read_step(path).missing_shapes == {}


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
