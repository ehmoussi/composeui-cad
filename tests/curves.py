"""STEP files with a curve beside a solid."""

from __future__ import annotations

from pathlib import Path

import composeui_cad as cad

STEP_FILES = Path(__file__).parent / "data" / "step"
# A line that goes up, without an end
INFINITE_LINE = """#9002 = LINE('',#9003,#9004);
#9003 = CARTESIAN_POINT('',(1.,2.,30.));
#9004 = VECTOR('',#9005,1.);
#9005 = DIRECTION('',(0.,0.,1.));
"""


def add_curve(tmp_path: Path, entities: str) -> cad.CadModel:
    """Add a curve, whose entity is ``#9002``, beside the large cube of a file."""
    content = (STEP_FILES / "nested.step").read_text(encoding="utf-8")
    end = "ENDSEC;\nEND-ISO"
    assert (content.count("(#11,#37)"), content.count(end)) == (1, 1)
    content = content.replace("(#11,#37)", "(#11,#37,#9001)")
    entities = "#9001 = GEOMETRIC_CURVE_SET('',(#9002));\n" + entities
    path = tmp_path / "curve.step"
    path.write_text(content.replace(end, entities + end), encoding="utf-8")
    return cad.read_step(path)
