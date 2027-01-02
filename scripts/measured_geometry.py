"""Operations on models to measure, which need no display."""

from __future__ import annotations

import re
import tempfile
from pathlib import Path
from typing import TYPE_CHECKING

import composeui_cad as cad
from composeui_cad._display_data import encode_model
from scripts.measured_operations import Operation, main

if TYPE_CHECKING:
    from collections.abc import Callable

STEP_FILES = Path(__file__).resolve().parents[1] / "tests/data/step"
LIST_EDGES = "list the edges"
LIST_EDGES_OF_TWICE = "list the edges, twice the parts"
COPIES = 4


def copy_parts(text: str, copies: int) -> str:
    """Return the text of a STEP file whose parts are there several times."""
    start = text.index("DATA;") + len("DATA;")
    end = text.index("ENDSEC;", start)
    data = text[start:end]
    step = 1 + max(int(number) for number in re.findall(r"#(\d+)", data))

    def shift(copy: int) -> str:
        return re.sub(r"#(\d+)", lambda found: f"#{int(found[1]) + copy * step}", data)

    parts = "".join(shift(copy) for copy in range(copies))
    return text[:start] + parts + text[end:]


def prepare_display() -> Callable[[], object]:
    """Return an operation that prepares a model with curved faces for a browser."""
    # A model keeps its bytes, so each call needs a new model.
    model = cad.read_step(STEP_FILES / "screw.step")
    model.list_edges()
    return lambda: encode_model(model)


def list_operations(directory: Path) -> dict[str, Operation]:
    """Return the operations, with their files in a directory."""
    pairs = (STEP_FILES / "pairs.step").read_text(encoding="utf-8")
    parts, twice = directory / "parts.step", directory / "twice.step"
    parts.write_text(copy_parts(pairs, COPIES), encoding="utf-8")
    twice.write_text(copy_parts(pairs, 2 * COPIES), encoding="utf-8")
    curved = STEP_FILES / "screw.step"

    def read_file() -> Callable[[], object]:
        return lambda: cad.read_step(curved)

    # A model finds its edges once, so each call needs a new model.
    def list_edges() -> Callable[[], object]:
        return cad.read_step(parts).list_edges

    def list_edges_of_twice() -> Callable[[], object]:
        return cad.read_step(twice).list_edges

    def fuse_parts() -> Callable[[], object]:
        model = cad.read_step(STEP_FILES / "assembly.step")
        return lambda: cad.fuse_parts(model, {"all": model.parts})

    def cut_parts() -> Callable[[], object]:
        model = cad.read_step(STEP_FILES / "assembly.step")
        low = cad.move_parts(model, model.parts[1:3], offset=(0, 0, -4))
        return lambda: cad.cut_parts(low, low.parts[:1], tools=low.parts[1:3])

    def move_parts() -> Callable[[], object]:
        model = cad.read_step(curved)
        return lambda: cad.move_parts(model, model.parts, offset=(1, 2, 3))

    # The model between the first and the last one is gone, so the operation joins two steps.
    def move_parts_again() -> Callable[[], object]:
        first = cad.read_step(curved)
        last = first
        for _ in range(2):
            last = cad.move_parts(last, last.parts, offset=(1, 2, 3))
        return lambda: (cad.move_parts(last, last.parts, offset=(1, 2, 3)), first)

    def measure() -> Callable[[], object]:
        model = cad.read_step(curved)
        return lambda: (cad.measure_area(model.faces), cad.measure_volume(model.parts[0]))

    return {
        "read a file": Operation(read_file, calls=2),
        LIST_EDGES: Operation(list_edges, calls=4),
        LIST_EDGES_OF_TWICE: Operation(list_edges_of_twice, calls=4),
        "fuse parts": Operation(fuse_parts, calls=2),
        "cut parts": Operation(cut_parts, calls=2),
        "move parts": Operation(move_parts, calls=4),
        "move parts again": Operation(move_parts_again, calls=4),
        "prepare for a browser": Operation(prepare_display, calls=4),
        "measure an area and a volume": Operation(measure, calls=2),
    }


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as temporary:
        main(lambda: list_operations(Path(temporary)))
