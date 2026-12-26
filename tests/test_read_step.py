"""Test STEP file reading."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

from composeui_cad import Model, read_step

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


def _edited_screw(path: Path, changes: dict[str, str]) -> Path:
    """Write a copy of the screw file in which each text is replaced."""
    content = STEP_FILE.read_text()
    for old, new in changes.items():
        assert content.count(old) == 1
        content = content.replace(old, new)
    path.write_text(content)
    return path


def test_load_valid_step_file() -> None:
    model = read_step(STEP_FILE)
    assert isinstance(model, Model)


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


@pytest.mark.skipif(sys.platform != "linux", reason="Linux dynamic loader behavior")
def test_load_without_ld_library_path() -> None:
    env = os.environ.copy()
    env.pop("LD_LIBRARY_PATH", None)
    result = subprocess.run(  # noqa: S603  # Interpreter and script are fixed.
        [
            sys.executable,
            "-c",
            (
                "import sys; from composeui_cad import Model, read_step; "
                "assert isinstance(read_step(sys.argv[1]), Model)"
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
