"""Check that repeated work does not keep memory, as in a server that runs for a long time."""

from __future__ import annotations

import ctypes
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

STEP_FILES = Path(__file__).parent / "data" / "step"
CALLS = 20
# The count of a drawing varies: Qt, the shader compiler, and malloc keep some bytes too.
ALLOWED_PER_DRAWING = 128
# Each script starts with this code. Its first argument is the file of the result.
MEASURE = """
import contextlib
import ctypes
import gc
import json
import sys
from pathlib import Path

import composeui_cad as cad

class MallocInfo(ctypes.Structure):
    _fields_ = [
        (name, ctypes.c_size_t)
        for name in (
            "arena", "ordblks", "smblks", "hblks", "hblkhd",
            "usmblks", "fsmblks", "uordblks", "fordblks", "keepcost",
        )
    ]

mallinfo = ctypes.CDLL(None).mallinfo2
mallinfo.restype = MallocInfo

def count_used_bytes():
    gc.collect()
    info = mallinfo()
    return info.uordblks + info.hblkhd

def measure_round(operation, calls):
    before = count_used_bytes()
    for _ in range(calls):
        operation()
    return (count_used_bytes() - before) / calls

def write_kept_bytes(operations, calls):
    kept = {}
    for name, operation in operations.items():
        for _ in range(5):  # The first calls fill caches that stay.
            operation()
        # A leak is in each round, so one round without any is enough. The threads of OCCT can fill
        # a cache in one. The size of what an operation replaces can go up in several, then down.
        kept[name] = measure_round(operation, calls)
        for _ in range(9):
            if kept[name] <= 0:
                break
            kept[name] = min(kept[name], measure_round(operation, calls))
    # OCCT also prints, so the result has its own file.
    Path(sys.argv[1]).write_text(json.dumps(kept))
"""

pytestmark = pytest.mark.skipif(
    sys.platform != "linux" or not hasattr(ctypes.CDLL(None), "mallinfo2"),
    reason="Requires the memory count of glibc 2.33",
)


def _measure_kept_bytes(script: str, directory: Path, *arguments: str) -> dict[str, float]:
    """Run a script in a new process, and return the bytes that a call of each operation keeps."""
    result_file = directory / "kept.json"
    # malloc counts the freed blocks in its own caches as used.
    environment = {
        **os.environ,
        "GLIBC_TUNABLES": "glibc.malloc.tcache_count=0:glibc.malloc.mxfast=0",
    }
    result = subprocess.run(  # noqa: S603  # Fixed script and interpreter; paths are arguments.
        [sys.executable, "-c", MEASURE + script, str(result_file), *arguments],
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
        env=environment,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    kept: dict[str, float] = json.loads(result_file.read_text(encoding="utf-8"))
    return kept


def test_repeated_operations_keep_no_memory(tmp_path: Path) -> None:
    script = """
from concurrent.futures import ThreadPoolExecutor

def fail(operation, *arguments, **options):
    with contextlib.suppress(ValueError, IndexError):
        operation(*arguments, **options)
        raise AssertionError(f"{operation} did not fail")

from composeui_cad._display_data import encode_groups, encode_model, name_model
from composeui_cad._labels import make_mark

step_file, damaged_file, flat_file, directory, calls = sys.argv[2:]
model, other = cad.read_step(step_file), cad.read_step(step_file)
split, flat = cad.split_parts(model), cad.read_step(flat_file)
low = cad.move_parts(model, model.parts[1:3], offset=(0, 0, -4))
last = [cad.read_step(step_file)]
last_of_split = [split]
pool = ThreadPoolExecutor(4)

def use_model(model):
    fused = cad.fuse_parts(model, {"all": model.parts[:3]})
    return cad.measure_volume(fused.parts[0]), [face.list_loops() for face in model.faces]

def move_again():
    moved = last.pop()
    last.append(cad.move_parts(moved, moved.parts, offset=(1, 2, 3)))

# Nothing keeps the first model of `move_again`. Here it stays, so each call joins the links.
def move_again_and_find():
    moved = last_of_split.pop()
    last_of_split.append(cad.move_parts(moved, moved.parts, offset=(1, 2, 3)))
    (found,) = last_of_split[0].find_faces(split.faces[0])
    assert split.find_faces(found) == (split.faces[0],)

operations = {
    "read": lambda: cad.read_step(step_file),
    "read a damaged file": lambda: fail(cad.read_step, damaged_file),
    "fuse": lambda: cad.fuse_parts(model, {"all": model.parts[:3]}),
    "fuse a part of another model": lambda: fail(cad.fuse_parts, model, {"all": other.parts}),
    "split": lambda: cad.split_parts(model),
    "move": lambda: cad.move_parts(model, model.parts, offset=(1, 2, 3)),
    "move the last result": move_again,
    "move the last result of a model that stays": move_again_and_find,
    "turn": lambda: cad.rotate_parts(
        model, model.parts, origin=(0, 0, 0), axis=(0, 0, 1), angle=1
    ),
    "cut": lambda: cad.cut_parts(low, low.parts[:1], tools=low.parts[1:]),
    "refuse a cut": lambda: fail(cad.cut_parts, flat, flat.parts, tools=[]),
    "remove": lambda: cad.remove_parts(model, model.parts[1:]),
    "check": lambda: cad.find_invalid_parts(model),
    "area": lambda: cad.measure_area(model.faces[:2]),
    "volume": lambda: cad.measure_volume(model.parts[0]),
    "distance": lambda: cad.measure_distance(*model.parts[:2]),
    "points of labels": lambda: [
        make_mark(cad.Label("item", at=item))
        for item in (model.parts[0], model.faces[0], model.list_edges()[0])
    ],
    "prepare for a browser": lambda: encode_model(cad.read_step(step_file)),
    "name groups for a browser": lambda: (
        name_model(model),
        encode_groups(model, [model.faces, model.list_edges(), model.list_vertices()]),
    ),
    "list": lambda: [(face, face.color, face.list_parts()) for face in model.faces],
    "edges and vertices": lambda: [
        (edge.key, edge.get_curve(), edge.list_faces(), edge.list_vertices(), edge.list_parts())
        for edge in cad.read_step(step_file).list_edges()
    ],
    "surfaces and outlines": lambda: [
        (face.get_surface(), [loop.list_edges() for loop in face.list_loops()])
        for face in model.faces
    ],
    "find edges and vertices by key": lambda: [
        (split.find_edges(edge.key), split.find_vertices(edge.list_vertices()[0].key))
        for edge in model.list_edges()
    ],
    "keep an edge of a model": lambda: {cad.read_step(step_file).list_edges()[0]: None},
    "length": lambda: cad.measure_length(model.list_edges()),
    "distance of an edge": lambda: cad.measure_distance(model.parts[3], model.list_edges()[0]),
    "find": lambda: (model.faces[3] in model.parts[0].faces, None in model.faces),
    "find by key": lambda: [
        (split.find_faces(face.key), split.find_parts(face.list_parts()[0].key))
        for face in model.faces
    ],
    "find by item": lambda: [
        (split.find_faces(face), split.find_parts(face.list_parts()[0]),
         split.find_edges(face.list_edges()[0]), split.find_vertices(face.list_vertices()[0]))
        for face in model.faces
    ],
    "refuse an item of another model": lambda: fail(model.find_faces, other.faces[0]),
    "assemblies": lambda: [
        (part.sources, part.assembly.parent, split.find_assemblies(part.assembly.key),
         part.assembly.list_all_parts(), list(part.assembly.assemblies))
        for part in split.parts
    ],
    "keep an assembly of a model": lambda: {cad.read_step(step_file).parts[1].assembly: None},
    "keep a face of a model": lambda: {cad.read_step(step_file).parts[1].faces[0]: None},
    "write STEP": lambda: cad.write_step(model, directory + "/model.step"),
    "write BREP": lambda: cad.write_brep(model, directory + "/model.brep"),
    "use one model in several threads": lambda: list(pool.map(use_model, [model] * 4)),
    "read in several threads": lambda: list(pool.map(cad.read_step, [step_file] * 4)),
}
write_kept_bytes(operations, int(calls))
"""
    damaged_file = tmp_path / "damaged.step"
    damaged_file.write_text("ISO-10303-21;\nHEADER;\nFILE_DESCRIPTION((", encoding="utf-8")
    kept = _measure_kept_bytes(
        script,
        tmp_path,
        str(STEP_FILES / "assembly.step"),
        str(damaged_file),
        str(STEP_FILES / "flat_face.step"),
        str(tmp_path),
        str(CALLS),
    )
    assert {name: size for name, size in kept.items() if size > 0} == {}


def test_widget_keeps_no_memory(tmp_path: Path) -> None:
    script = """
import functools
import itertools

from qtpy.QtCore import QCoreApplication, QEvent, QPoint, Qt
from qtpy.QtTest import QTest
from qtpy.QtOpenGLWidgets import QOpenGLWidget
from qtpy.QtWidgets import QApplication

step_file, calls = sys.argv[2:]
app = QApplication([])
model, other = cad.read_step(step_file), cad.read_step(step_file)

def create_widget():
    widget = cad.QtCadWidget()
    widget.set_model(model)
    return widget

def show(widget):
    widget.resize(400, 300)
    widget.show()
    assert QTest.qWaitForWindowExposed(widget, 5000)
    widget.grabFramebuffer()

def show_and_close(widget):
    show(widget)
    widget.close()
    widget.deleteLater()
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    app.processEvents()

widget = create_widget()
show(widget)
widget.set_pickable(edges=True, vertices=True)  # A click also looks for them, then for a face.
picks = []
widget.clicked.connect(picks.append)
sizes = itertools.cycle([(440, 320), (400, 300)])
models = itertools.cycle([other, model])
colors = itertools.cycle(["#ff0000", "#00ff00"])

def resize():
    widget.resize(*next(sizes))
    app.processEvents()
    widget.grabFramebuffer()

def change_model():
    widget.set_model(next(models))
    widget.grabFramebuffer()

def color():
    color = next(colors)
    group = cad.FaceGroup(
        faces=model.faces[:3], edges=model.list_edges()[:3], vertices=model.list_vertices()[:3],
        color=color, dark_color=color,
    )
    before = widget.grabFramebuffer()
    widget.set_groups([group])
    assert widget.grabFramebuffer() != before

def label():
    color = next(colors)
    gap = cad.measure_distance(model.parts[0], model.faces[0])
    before = widget.grab().toImage()
    widget.set_labels([cad.Label("part", at=model.parts[0], color=color), cad.DistanceLabel(gap)])
    assert widget.grab().toImage() != before

def click():
    picks.clear()
    QTest.mouseClick(widget, Qt.MouseButton.LeftButton, pos=widget.rect().center())
    assert len(picks) == 1

def rotate():
    start, end = QPoint(100, 100), QPoint(160, 130)
    QTest.mousePress(widget, Qt.MouseButton.LeftButton, pos=start)
    QTest.mouseMove(widget, end)
    QTest.mouseRelease(widget, Qt.MouseButton.LeftButton, pos=end)
    widget.fit_all()
    widget.grabFramebuffer()

operations = {
    "show and close": lambda: show_and_close(create_widget()),
    "show and close an empty widget of Qt": lambda: show_and_close(QOpenGLWidget()),
    "resize": resize,
    "color": color,  # Before another model, which would ignore the group
    "label": label,
    "change the model": change_model,
    "click": click,
    "rotate and fit": rotate,
}
# The windows of the other tests also send events to this one, which wait in the memory of Qt.
def run_then_read_events(operation):
    operation()
    app.processEvents()

operations = {
    name: functools.partial(run_then_read_events, operation)
    for name, operation in operations.items()
}
write_kept_bytes(operations, int(calls))
"""
    kept = _measure_kept_bytes(script, tmp_path, str(STEP_FILES / "screw.step"), "10")
    # On Wayland with software OpenGL, each OpenGL widget of Qt keeps the memory of one image.
    kept["show and close"] -= kept.pop("show and close an empty widget of Qt")
    assert {name: size for name, size in kept.items() if size > ALLOWED_PER_DRAWING} == {}
