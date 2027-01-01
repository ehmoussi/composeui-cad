"""Check preservation and recovery after native viewer failures."""

from __future__ import annotations

import contextlib
import os
import re
import shutil
import signal
import subprocess
import sys
from pathlib import Path

import pytest

import composeui_cad
from composeui_cad import _core
from tests.preload import add_shim

DATA = Path(__file__).parent / "data" / "step"
# Import the installed package, not the editable one that a finder can add.
FIND_PACKAGE = """
import ctypes, sys
from pathlib import Path
sys.path.insert(0, sys.argv[1])
if list((Path(sys.argv[1]) / "composeui_cad").glob("_core*.so")):
    sys.meta_path[:] = [
        finder for finder in sys.meta_path
        if type(finder).__module__ != "_editable_skbc_composeui_cad"
    ]
"""


def _run_with_shim(tmp_path: Path, script: str, *arguments: str, crashes: bool = False) -> None:
    """Run a script in a process where the shim replaces functions of OCCT."""
    compiler = shutil.which("c++")
    assert compiler is not None
    shim = tmp_path / "occt_display_failure.so"
    source = Path(__file__).with_name("occt_display_failure_shim.cpp")
    ldd = shutil.which("ldd")
    assert ldd is not None
    dependencies = subprocess.run(  # noqa: S603  # Inspect the loaded extension.
        [ldd, _core.__file__], capture_output=True, text=True, check=True, timeout=30
    ).stdout
    # This library needs all the others that the shim replaces functions of.
    match = re.search(r"libTKXCAF\.so\S*\s+=>\s+(.+?)\s+\(0x", dependencies)
    assert match is not None, dependencies
    subprocess.run(  # noqa: S603  # Compile the fixed test shim.
        [
            compiler,
            "-std=c++17",
            "-shared",
            "-fPIC",
            f'-DOCCT_LIBRARY="{match.group(1)}"',
            str(source),
            "-ldl",
            "-o",
            str(shim),
        ],
        check=True,
        timeout=30,
    )
    env = os.environ.copy()
    add_shim(env, shim)
    package_root = str(Path(composeui_cad.__file__).absolute().parent.parent)
    result = subprocess.run(  # noqa: S603  # Isolate the native code.
        [sys.executable, "-c", FIND_PACKAGE + script, package_root, *arguments],
        env=env,
        capture_output=True,
        text=True,
        check=False,
        timeout=30,
    )
    assert result.returncode == (-signal.SIGSEGV if crashes else 0), result.stdout + result.stderr
    assert ("Fatal Python error: Segmentation fault" in result.stderr) is crashes, result.stderr


@pytest.mark.skipif(sys.platform != "linux", reason="Requires Linux LD_PRELOAD and ldd")
@pytest.mark.parametrize("failure_stage", ["display", "cleanup", "remove", "fit", "control"])
def test_native_failure_preservation_and_recovery(tmp_path: Path, failure_stage: str) -> None:
    script = """
from qtpy.QtCore import QPoint, Qt
from qtpy.QtTest import QTest
from qtpy.QtWidgets import QApplication
from composeui_cad import read_step
from composeui_cad.qtcadwidget import QtCadWidget
from composeui_cad.viewer import ViewerInvalidError

app = QApplication([])

def pick_model(widget):
    picks = []
    widget.clicked.connect(picks.append)
    for x in range(80, 800, 80):
        for y in range(60, 600, 60):
            QTest.mouseClick(widget, Qt.MouseButton.LeftButton, pos=QPoint(x, y))
            if picks:
                widget.clicked.disconnect(picks.append)
                return picks[0]
    raise AssertionError("no click found the model")

def rendered_image(widget):
    image = widget.grabFramebuffer()
    assert not image.isNull()
    return image

widget = QtCadWidget()
widget.resize(800, 600)
original = read_step(sys.argv[2])
replacement = read_step(sys.argv[3])
widget.set_model(original)
widget.show()
assert QTest.qWaitForWindowExposed(widget, 5000)
app.processEvents()
first_pick = pick_model(widget)
before = rendered_image(widget)
native = widget._viewer
assert native.is_valid
shim = ctypes.CDLL(None)
stage = sys.argv[4]
if stage in ("display", "cleanup"):
    shim.inject_occt_display_failure()
if stage == "control":
    shim.inject_occt_fit_failure()
elif stage != "display":
    getattr(shim, "inject_occt_" + stage + "_failure")()
try:
    if stage == "control":
        widget.fit_all()
    else:
        widget.set_model(replacement)
except RuntimeError as error:
    if stage in ("display", "cleanup"):
        assert "injected display failure" in str(error), str(error)
    if stage == "cleanup":
        assert "injected cleanup failure" in str(error), str(error)
    if stage == "remove":
        assert "injected removal failure" in str(error), str(error)
    if stage in ("fit", "control"):
        assert "injected fitting failure" in str(error), str(error)
else:
    raise AssertionError("Expected candidate display to fail")
if stage == "display":
    assert native.is_valid
    assert rendered_image(widget) == before, "rendering changed after failed preparation"
    assert pick_model(widget) == first_pick
else:
    assert not native.is_valid
    assert widget.viewer_error is not None
    for operation in (
        lambda: native.display(replacement),
        native.clear,
        lambda: native.start_rotation(1, 1, (0, 0, 1)),
        lambda: native.rotate(2, 2),
        lambda: native.zoom(2),
        lambda: native.pan(1, 1),
        native.fit_all,
        lambda: native.pick(1, 1),
        native.camera,
        lambda: native.fit((0, 0, 1), (0, 1, 0)),
        lambda: native.set_camera(((0, 0, 1), (0, 0, 0), (0, 1, 0))),
        lambda: native.set_background((1, 1, 1)),
        lambda: native.set_style((1, 1, 1), True, 1, (0, 0, 0), [], 1, True, []),
        native.redraw,
        lambda: native.resize(100, 100),
        lambda: widget.set_model(replacement),
    ):
        try:
            operation()
        except ViewerInvalidError:
            pass
        else:
            raise AssertionError("invalid viewer accepted an operation")
    widget.fit_all()
    widget.retry_initialization()
    app.processEvents()
    assert widget.viewer_error is None
    assert widget._viewer is not native
    assert pick_model(widget) == first_pick
    assert rendered_image(widget) == before, "recovery did not restore the committed model"
widget.set_model(replacement)
assert pick_model(widget) != first_pick
assert rendered_image(widget) != before, "replacement was not rendered after retry"
widget.close()
assert not widget._pending_viewers
assert widget._viewer is None
widget.close()
"""
    _run_with_shim(
        tmp_path, script, str(DATA / "screw.step"), str(DATA / "linkrods.step"), failure_stage
    )


@pytest.mark.skipif(sys.platform != "linux", reason="Requires Linux LD_PRELOAD and ldd")
def test_failed_clear_does_not_bring_the_model_back(tmp_path: Path) -> None:
    script = """
from qtpy.QtTest import QTest
from qtpy.QtWidgets import QApplication
from composeui_cad import read_step
from composeui_cad.qtcadwidget import QtCadWidget
from composeui_cad.viewer import ViewerInvalidError

app = QApplication([])
widget = QtCadWidget()
widget.resize(400, 300)
widget.show()
assert QTest.qWaitForWindowExposed(widget, 5000)
empty = widget.grabFramebuffer()
widget.set_model(read_step(sys.argv[2]))
assert widget.grabFramebuffer() != empty
ctypes.CDLL(None).inject_occt_remove_failure()
try:
    widget.clear_model()
except ViewerInvalidError as error:
    assert "injected removal failure" in str(error), str(error)
else:
    raise AssertionError("Expected the removal to fail")
assert widget.viewer_error is not None
widget.retry_rendering()
assert widget.grabFramebuffer() == empty
assert widget.viewer_error is None

widget.set_model(read_step(sys.argv[2]))
ctypes.CDLL(None).inject_occt_fit_failure()
try:
    widget.fit_all()
except ViewerInvalidError:
    pass
else:
    raise AssertionError("Expected the fitting to fail")
widget.clear_model()  # An invalid viewer is not used, but its replacement must be empty.
assert widget.viewer_error is not None
widget.retry_rendering()
assert widget.grabFramebuffer() == empty
widget.close()
"""
    _run_with_shim(tmp_path, script, str(DATA / "screw.step"))


@pytest.mark.skipif(sys.platform != "linux", reason="Requires Linux LD_PRELOAD and ldd")
@pytest.mark.parametrize("failure_stage", ["display", "remove"])
def test_view_reports_a_native_failure_and_shows_the_next_model(
    tmp_path: Path, failure_stage: str
) -> None:
    script = """
import composeui as cui
from qtpy.QtTest import QTest
from qtpy.QtWidgets import QApplication
from composeui_cad import read_step
from composeui_cad.app import GeometryView

app = QApplication([])
view = GeometryView()
view.render(cui.RendererType.QT)
window = view.renderer.qt_object
widget = window.canvas
window.show()
assert QTest.qWaitForWindowExposed(widget, 5000)
empty = widget.grabFramebuffer()
messages = []
view.failed.connect(messages.append)
first, second = read_step(sys.argv[2]), read_step(sys.argv[3])
view.cad_model = first
shown = widget.grabFramebuffer()
assert shown != empty
stage = sys.argv[4]
getattr(ctypes.CDLL(None), "inject_occt_" + stage + "_failure")()
view.cad_model = second
assert messages == []  # Not during the change of the field.
app.processEvents()
assert len(messages) == 1, messages
assert "injected" in messages[0], messages
assert widget.grabFramebuffer() == empty, "the view still shows the previous model"
view.cad_model = first
assert widget.grabFramebuffer() == shown
app.processEvents()
assert len(messages) == 1, messages
getattr(ctypes.CDLL(None), "inject_occt_" + stage + "_failure")()
view.cad_model = second
view.cad_model = first  # The failure of a replaced model is no longer true.
app.processEvents()
assert len(messages) == 1, messages
assert widget.grabFramebuffer() == shown
window.close()
"""
    _run_with_shim(
        tmp_path, script, str(DATA / "screw.step"), str(DATA / "linkrods.step"), failure_stage
    )


@pytest.mark.skipif(sys.platform != "linux", reason="Requires Linux LD_PRELOAD and ldd")
def test_display_reuses_the_triangles_of_read_step(tmp_path: Path) -> None:
    # One face of this model never reaches the requested deflection. OCCT would try again.
    script = """
from qtpy.QtTest import QTest
from qtpy.QtWidgets import QApplication
from composeui_cad import read_step
from composeui_cad.qtcadwidget import QtCadWidget

app = QApplication([])
shim = ctypes.CDLL(None)
model = read_step(sys.argv[2])
assert shim.count_occt_triangulations() == 1
widget = QtCadWidget()
widget.resize(400, 300)
widget.show()
assert QTest.qWaitForWindowExposed(widget, 5000)
empty = widget.grabFramebuffer()
widget.set_model(model)
assert widget.grabFramebuffer() != empty
assert shim.count_occt_triangulations() == 1
widget.close()
"""
    _run_with_shim(tmp_path, script, str(DATA / "screw.step"))


@pytest.mark.skipif(sys.platform != "linux", reason="Requires Linux LD_PRELOAD and ldd")
@pytest.mark.parametrize("crash", ["none", "reading thread", "other thread"])
def test_threads_and_crashes_during_the_end_of_a_read(tmp_path: Path, crash: str) -> None:
    # The shim holds the read in its last step, outside the code where OCCT handles a crash.
    script = """
import faulthandler, time
from concurrent.futures import ThreadPoolExecutor
from composeui_cad import read_step

faulthandler.enable()
shim = ctypes.CDLL(None)
shim.hold_occt_triangulation(True)
with ThreadPoolExecutor(1) as executor:
    future = executor.submit(read_step, sys.argv[2])
    while not shim.count_occt_triangulations():
        time.sleep(0.001)
    assert not future.done()
    if sys.argv[3] == "other thread":
        ctypes.string_at(0)
    if sys.argv[3] == "reading thread":
        shim.inject_occt_triangulation_crash()
    shim.hold_occt_triangulation(False)
    assert future.result().missing_shapes == {}
"""
    _run_with_shim(tmp_path, script, str(DATA / "screw.step"), crash, crashes=crash != "none")


@pytest.mark.skipif(sys.platform != "linux", reason="Requires Linux LD_PRELOAD and ldd")
@pytest.mark.skipif(os.cpu_count() == 1, reason="OCCT has no other thread")
def test_crash_in_a_thread_of_occt_does_not_stop_the_read(tmp_path: Path) -> None:
    script = """
from composeui_cad import read_step

shim = ctypes.CDLL(None)
shim.inject_occt_worker_crash()
model = read_step(sys.argv[2])
assert shim.count_occt_worker_crashes() == 1
assert len(model.parts) == 1
"""
    _run_with_shim(tmp_path, script, str(DATA / "screw.step"))


@pytest.mark.skipif(sys.platform != "linux", reason="Requires the Linux limit of threads")
@pytest.mark.skipif(os.cpu_count() == 1, reason="OCCT has no other thread")
def test_read_works_when_the_system_refuses_a_thread() -> None:
    script = """
import resource, threading
from composeui_cad import read_step

resource.setrlimit(resource.RLIMIT_NPROC, (1, 1))
try:
    threading.Thread(target=int).start()
except RuntimeError:
    assert len(read_step(sys.argv[2]).parts) == 1
else:
    print("no limit")
"""
    package_root = str(Path(composeui_cad.__file__).absolute().parent.parent)
    # OCCT would wait forever for the thread.
    result = subprocess.run(  # noqa: S603  # Isolate the native code.
        [sys.executable, "-c", FIND_PACKAGE + script, package_root, str(DATA / "screw.step")],
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    if "no limit" in result.stdout:
        pytest.skip("The system does not limit the threads of this user")


@pytest.mark.skipif(not hasattr(os, "fork"), reason="Requires fork")
def test_child_process_can_use_occt_after_its_parent() -> None:
    script = """
import os
import composeui_cad as cad

model = cad.read_step(sys.argv[2])

def use_occt():
    fused = len(cad.fuse_parts(model, {"all": model.parts[:2]}).parts)
    split = len(cad.split_parts(model).parts)
    distance = cad.measure_distance(*model.parts[:2]).value
    invalid = len(cad.find_invalid_parts(model))
    return fused, split, distance, invalid, len(cad.read_step(sys.argv[2]).parts)

expected = use_occt()
child = os.fork()
if child == 0:
    sys.exit(use_occt() != expected)
assert os.waitpid(child, 0)[1] == 0
"""
    package_root = str(Path(composeui_cad.__file__).absolute().parent.parent)
    # OCCT would wait forever for the threads of the parent.
    process = subprocess.Popen(  # noqa: S603  # Isolate the native code.
        [sys.executable, "-c", FIND_PACKAGE + script, package_root, str(DATA / "blocks.step")],
        start_new_session=True,
    )
    try:
        assert process.wait(timeout=30) == 0
    finally:
        # A child that waits forever stays after its parent.
        with contextlib.suppress(ProcessLookupError):
            os.killpg(process.pid, signal.SIGKILL)


@pytest.mark.skipif(sys.platform != "linux", reason="Requires Linux LD_PRELOAD and ldd")
def test_operation_that_loses_the_precision_is_not_silent(tmp_path: Path) -> None:
    script = """
import composeui_cad as cad

shim = ctypes.CDLL(None)
model = cad.read_step(sys.argv[2])
shim.inject_occt_precision_loss()
try:
    cad.fuse_parts(model, {"beam": model.parts[:2]})
except RuntimeError as error:
    assert "'beam': its result has a tolerance of 1.34e+154 mm" in str(error), error
else:
    raise AssertionError("no error")
assert len(cad.fuse_parts(model, {"beam": model.parts[:2]}).parts) == 2
shim.inject_occt_precision_loss()
split = cad.split_parts(model)
# The green cube, the last part, does not change.
wrong = cad.find_invalid_parts(split)
assert wrong and split.parts[-1] not in wrong, wrong
"""
    _run_with_shim(tmp_path, script, str(DATA / "blocks.step"))


@pytest.mark.skipif(sys.platform != "linux", reason="Requires Linux LD_PRELOAD and ldd")
def test_crash_between_two_parts_gives_one_part_with_all_the_faces(tmp_path: Path) -> None:
    script = """
from composeui_cad import read_step

shim = ctypes.CDLL(None)
complete = read_step(sys.argv[2])
assert len(complete.parts) == 4
shim.inject_occt_parts_crash()
model = read_step(sys.argv[2])
(part,) = model.parts
assert (part.name, part.path, part.assembly) == (None, (), None)
assert (list(part.faces), len(model.faces)) == (list(model.faces), len(complete.faces))
# Nothing stays of the parts that OCCT read before the crash.
assert list(model.assemblies) == []
assert model.find_parts(complete.parts[0].key) == ()
assert part.key == "~"
assert model.find_parts("~") == (part,)
# The two bolts have the same faces in the file.
assert [part.faces[number].key for number in (6, 12)] == ["~/#419", "~/#419~2"]
for face in model.faces:
    assert model.find_faces(face.key) == (face,)
assert [part.key for part in read_step(sys.argv[2]).parts] == [
    part.key for part in complete.parts
]
"""
    _run_with_shim(tmp_path, script, str(DATA / "assembly.step"))
