"""Run the code of the pages that a user reads."""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
import textwrap
from pathlib import Path

import pytest

import composeui_cad

ROOT = Path(__file__).resolve().parents[1]
GUIDE = ROOT / "docs/user-guide"
DISPLAY_PAGES = ["qt-widget.md", "clicks-and-colors.md", "labels.md", "composeui-view.md"]
OTHER_PAGES = [
    "README.md",
    "docs/index.md",
    "docs/getting-started.md",
    "docs/api/index.md",
    *(
        path.relative_to(ROOT).as_posix()
        for path in sorted(GUIDE.glob("*.md"))
        if path.name not in DISPLAY_PAGES
    ),
]
# Run an app, whose path is the second argument. Wait until its view draws a model, click on many
# places of it, and close. Then print how many times the app did it.
CLICK_AND_QUIT = """
import os
import runpy
import sys
import time

package_root, page = sys.argv[1:]
sys.argv = [page]
sys.path.insert(0, package_root)

from qtpy.QtCore import QPoint, Qt, QTimer
from qtpy.QtGui import QImage
from qtpy.QtTest import QTest
from qtpy.QtWidgets import QApplication

import composeui_cad

run_application = QApplication.exec
failures = []
runs = []


def find_ready_view():
    for view in QApplication.allWidgets():
        if isinstance(view, composeui_cad.QtCadWidget):
            for error in (view.initialization_error, view.rendering_error, view.viewer_error):
                assert error is None, error
            if view._viewer is not None and view._model is not None:
                return view
    return None


def check_picture(image):
    places = [(x, y) for x in range(0, image.width(), 9) for y in range(0, image.height(), 9)]
    assert len({image.pixel(*place) for place in places}) > 10, "The picture has no model"


def click():
    try:
        deadline = time.monotonic() + 60
        while (view := find_ready_view()) is None:
            assert time.monotonic() < deadline, "No view is ready"
            QTest.qWait(10)
        picks = []
        view.clicked.connect(picks.append)
        for x in range(10, view.width(), 20):
            place = QPoint(x, view.height() // 2)
            QTest.mouseClick(view, Qt.MouseButton.LeftButton, pos=place)
        assert picks
        check_picture(view.grabFramebuffer())  # It draws at once what the clicks changed.
        assert find_ready_view() is view
        runs.append(view)
    except BaseException as error:
        failures.append(error)
    QApplication.exit(0)


def click_and_quit(*_):
    QTimer.singleShot(0, click)
    result = run_application()
    if failures:
        raise failures[0]
    return result


QApplication.exec = QApplication.exec_ = click_and_quit
sys.excepthook = lambda *error: (failures.append(error[1]), sys.__excepthook__(*error))
try:
    runpy.run_path(page, run_name="__main__")
except SystemExit as error:
    assert not error.code, error
assert not failures, failures
if os.path.exists("model.png"):
    check_picture(QImage("model.png"))
print("runs:", len(runs))
"""


def _list_blocks(text: str, language: str) -> list[str]:
    return re.findall(rf"^```{language}\n(.*?)^```$", text, re.MULTILINE | re.DOTALL)


@pytest.fixture
def repository(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Work in a folder with the files that the pages read."""
    (tmp_path / "examples").mkdir()
    shutil.copy(ROOT / "examples/shaft_support.step", tmp_path / "examples")
    shutil.copytree(ROOT / "tests/data/step", tmp_path / "tests/data/step")
    monkeypatch.chdir(tmp_path)
    return tmp_path


@pytest.mark.parametrize("page", OTHER_PAGES)
@pytest.mark.usefixtures("repository")
def test_page_prints_what_it_says(page: str, capsys: pytest.CaptureFixture[str]) -> None:
    text = (ROOT / page).read_text(encoding="utf-8")
    blocks = _list_blocks(text, "python")
    assert blocks
    exec("\n".join(blocks), {})  # noqa: S102  # The code of our own page.
    printed = capsys.readouterr().out
    if page == "README.md":
        assert printed  # It has no place for the results.
        return
    # The page can leave lines out, at "...".
    lines = "".join(_list_blocks(text, "text")).splitlines()
    pattern = "".join(r"(?:.*\n)+?" if line == "..." else re.escape(f"{line}\n") for line in lines)
    assert re.fullmatch(pattern, printed), printed


@pytest.mark.parametrize("page", ["README.md", "docs/getting-started.md"])
def test_first_example_writes_its_file(page: str, repository: Path) -> None:
    blocks = _list_blocks((ROOT / page).read_text(encoding="utf-8"), "python")
    exec("\n".join(blocks), {})  # noqa: S102  # The code of our own page.
    assert (repository / "fused.step").is_file()


def _run_with_display(code: str, folder: Path) -> str:
    """Run an app in a process, as Qt selects its OpenGL once, and return what it prints."""
    page = folder / "page.py"
    page.write_text(code, encoding="utf-8")
    env = {key: value for key, value in os.environ.items() if key != "QT_XCB_GL_INTEGRATION"}
    package_root = str(Path(composeui_cad.__file__).absolute().parent.parent)
    result = subprocess.run(  # noqa: S603  # The code of our own page.
        [sys.executable, "-c", CLICK_AND_QUIT, package_root, str(page)],
        cwd=folder,
        env=env,
        capture_output=True,
        text=True,
        timeout=100,
        check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert "leaked" not in result.stderr, result.stderr
    return result.stdout


def _put_lines(app: str, lines: str, *, instead_of: str = "app.exec()\n") -> str:
    """Put lines before the one that waits for the user, or in place of others, as a page says."""
    assert app.count(instead_of) == 1
    kept = instead_of if instead_of == "app.exec()\n" else ""
    return app.replace(instead_of, f"{lines}\n{kept}")


def test_qt_window_page_works(repository: Path) -> None:
    text = (GUIDE / "qt-widget.md").read_text(encoding="utf-8")
    first_app, sides, drawing, picture, loader, app_with_class = _list_blocks(text, "python")
    app = _put_lines(first_app, sides + drawing + picture)
    assert _run_with_display(app, repository) == "runs: 1\n"
    assert (repository / "model.png").is_file()
    set_model = 'widget.set_model(cad.read_step("examples/shaft_support.step"))\n'
    app = _put_lines(first_app, loader, instead_of=set_model) + "loader.wait()\n"
    assert _run_with_display(app, repository) == "runs: 1\n"

    # PySide6 keeps the global variables only after Qt calls the method of the class.
    press_key = "    view.show()\n    QTest.keyClick(view, Qt.Key.Key_F)"
    app = _put_lines(app_with_class, press_key, instead_of="    view.show()\n")
    app = app.replace("self.fit_all()", "self.fit_all(); print('fit')")
    app = f"from qtpy.QtCore import Qt\nfrom qtpy.QtTest import QTest\n{app}"
    assert _run_with_display(app, repository) == "fit\nruns: 1\n"


def test_click_page_works(repository: Path) -> None:
    text = (GUIDE / "clicks-and-colors.md").read_text(encoding="utf-8")
    first_app, groups, edges = _list_blocks(text, "python")
    output = _run_with_display(_put_lines(first_app, groups), repository)
    assert re.search(r"^pulley at \(", output, re.MULTILINE), output
    assert output.endswith("runs: 1\n")
    show_part = first_app[first_app.index("def show_part") : first_app.index("widget.resize")]
    output = _run_with_display(_put_lines(first_app, edges, instead_of=show_part), repository)
    assert re.fullmatch(r"(\d+\.\d+ mm\n)+runs: 1\n", output), output


def test_labels_page_works(repository: Path) -> None:
    text = (GUIDE / "labels.md").read_text(encoding="utf-8")
    first_app, names, distance = _list_blocks(text, "python")
    app = _put_lines(first_app, names + distance)
    assert _run_with_display(app, repository) == "runs: 1\n"


def test_composeui_page_works(repository: Path) -> None:
    text = (GUIDE / "composeui-view.md").read_text(encoding="utf-8")
    first_app, width, groups, click, labels, side, filled_view, last_app = _list_blocks(
        text, "python"
    )
    # As the page says, these lines go at the end of the first method, after the model.
    method, run = first_app.split("\n\n\ncui.run(")
    lines = textwrap.indent(f"{groups}\n{click}\n{labels}\n{side}", " " * 8)
    output = _run_with_display(f"{method}\n{lines}\n\n\ncui.run({run}", repository)
    assert re.search(r"^pulley at \(", output, re.MULTILINE), output
    assert output.endswith("runs: 1\n")

    method = method[method.index("    def ") :]
    filled_view = f"{filled_view}\n{textwrap.indent(width, ' ' * 4)}"
    filled_app = f"{first_app.split('@cui')[0]}{filled_view}\n{method}\n\n\ncui.run({run}"
    assert _run_with_display(filled_app, repository) == "runs: 1\n"
    assert _run_with_display(last_app, repository) == "runs: 1\n"
