"""Check an installed wheel: read, measure, change, and write a model, without a display."""

from __future__ import annotations

import sys
import tempfile
from pathlib import Path

import composeui_cad as cad

# What `docs/getting-started.md` gives for `examples/shaft_support.step`
PART_COUNT = 11
FUSED_COUNT = 8
BASE_VOLUME = 146704


def check(name: str, value: object, expected: object) -> None:
    """Stop with an error if a value is not the expected one."""
    if value != expected:
        msg = f"{name}: {value}, not {expected}"
        raise SystemExit(msg)


def main() -> None:
    """Use the geometry on the example assembly, and look for the files of the web view."""
    static = Path(cad.__file__).parent / "app/static"
    names = sorted(path.name for path in static.iterdir())
    check("Files of the web view", names, ["geometry.css", "geometry.js", "labels.js"])
    model = cad.read_step(sys.argv[1])
    check("Parts", len(model.parts), PART_COUNT)
    check("Missing shapes", model.missing_shapes, {})
    check("Volume of the base", round(cad.measure_volume(model.parts[0]) or 0), BASE_VOLUME)
    fused = cad.fuse_parts(model, {"bearing": model.parts[1:5]})
    check("Parts after the fuse", len(fused.parts), FUSED_COUNT)
    with tempfile.TemporaryDirectory() as directory:
        path = Path(directory) / "fused.step"
        cad.write_step(fused, path)
        check("Parts in the new file", len(cad.read_step(path).parts), FUSED_COUNT)


if __name__ == "__main__":
    main()
