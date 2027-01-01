"""Make the images of the documentation (`make screenshots`).

The example app gives its own images. The others show what the code of the user guide finds in the
example assembly, with the names of the items beside them.
"""

from __future__ import annotations

import contextlib
import math
import os
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Any, NamedTuple, cast
from unittest.mock import patch

import composeui as cui
from qtpy.QtCore import QPoint, QPointF, QRectF, Qt, QTimer
from qtpy.QtGui import QBitmap, QColor, QFontMetricsF, QImage, QPainter, QPen, QRegion, QVector3D
from qtpy.QtTest import QTest
from qtpy.QtWidgets import QApplication

import composeui_cad as cad
from examples import composeui_app

if TYPE_CHECKING:
    from collections.abc import Callable, Generator, Iterable, Mapping, Sequence

    from qtpy.QtGui import QPixmap
    from qtpy.QtWidgets import QWidget

IMAGES = Path(__file__).parent / "images"
MODEL = Path(composeui_app.__file__).with_name("shaft_support.step")
SIZE = (1200, 720)
WAIT_MS = 10
MAX_WAITS = 3000
#: The assembly that the app shows as chosen
CHOSEN = "left bearing"
#: Three cubes, of which two overlap
BLOCKS = Path(__file__).parents[1] / "tests/data/step/blocks.step"
BLUE, ORANGE, GREEN, RED = "#2f6fb5", "#d97f12", "#2e9d6a", "#c84b3c"
PURPLE, LIGHT_BLUE, PALE, DARK = "#8457b3", "#a9c8ea", "#c3cad1", "#20262c"
FONT_SIZE = 19
MARGIN = 16
#: What the viewer sees from the bottom to the top, as in `viewer_camera.cpp`
VIEW_ANGLE = math.radians(30)
WHOLE_MODEL = cad.Camera((232, -331, 240), (0, 0, 32), (0, 0, 1))
LEFT_BEARING = cad.Camera((-250, -190, 145), (-52, -4, 32), (0, 0, 1))
BASE_PLATE = cad.Camera((105, -215, 265), (0, 0, 0), (0, 0, 1))
FAR = cad.Camera((290, -414, 300), (0, 0, 36), (0, 0, 1))
#: The top of the base
TOP_FACE = 7
#: This face in the file
TOP_FACE_NUMBER = "#782"
CUBES = cad.Camera((40, -55, 45), (12, 8, 4), (0, 0, 1))


def wait_until(condition: Callable[[], bool]) -> None:
    """Let the app work until the condition holds."""
    for _ in range(MAX_WAITS):
        if condition():
            return
        QTest.qWait(WAIT_MS)
    msg = "The app did not reach the state of the image"
    raise TimeoutError(msg)


def find_name(view: composeui_app.AppView, node: cui.TreePath) -> str | None:
    """Give the name of the assembly of a node."""
    model = view.geometry.cad_model
    return None if model is None else model.find_assemblies(node[-1])[0].name


def take_app(view: composeui_app.AppView) -> dict[str, QPixmap]:
    """Give the example app as it shows a file, then with an assembly chosen and measured."""
    failures: list[str] = []
    view.geometry.failed.connect(failures.append)
    window: QWidget = cast("Any", view.renderer).qt_object.window()
    window.resize(*SIZE)
    # The files of the repository, without those that a developer downloaded
    names = [path.stem for path in composeui_app.STEP_FILES if "vendors" not in path.parts]
    view.sidebar.files.nodes = [cui.TreeNode(name) for name in names]
    view.sidebar.files.selected = (MODEL.stem,)
    view.load_file((MODEL.stem,))
    wait_until(lambda: view.geometry.cad_model is not None and not view.loader.is_running)
    QTest.qWait(500)
    images = {"composeui-app.png": window.grab()}
    node = next(node for node in view.parts.expanded if find_name(view, node) == CHOSEN)
    view.parts.selected = node
    view.show_parts(node)
    wait_until(lambda: "Volume" in view.status.text)
    QTest.qWait(500)
    images["composeui-app-measure.png"] = window.grab()
    images["geometry-view.png"] = take_view(view.geometry)
    if failures:
        raise RuntimeError(failures[0])
    return images


def take_view(geometry: cad.GeometryView) -> QPixmap:
    """Give the view with a title, its axes, two groups, and the text under the mouse."""
    model = geometry.cad_model
    assert model is not None
    geometry.title = "Left bearing"
    geometry.orientation_axes = True
    geometry.groups = {"housing": model.parts[1].faces, "bushing": model.parts[2].faces}
    geometry.shown_groups = ["housing", "bushing"]
    QTest.qWait(500)
    widget: QWidget = cast("Any", geometry.renderer).qt_object
    canvas = widget.findChild(cad.QtCadWidget)
    assert canvas is not None
    place = QPoint(round(canvas.width() * 0.27), round(canvas.height() * 0.46))
    QTest.mouseMove(canvas, place)
    wait_until(lambda: canvas.hovered_pick is not None)
    QTest.qWait(100)
    return widget.grab()


class Label(NamedTuple):
    """A text beside a model, with a line to one of its points."""

    text: str
    point: cad.Vector
    #: from the point to the middle of the text, in pixels
    shift: tuple[int, int]
    color: str = DARK


@dataclass(frozen=True)
class Scene:
    """What a picture shows."""

    model: cad.CadModel
    camera: cad.Camera
    groups: Sequence[cad.FaceGroup] = ()
    other_opacity: float = 1
    labels: Sequence[Label] = ()
    distance: cad.Distance | None = None
    size: tuple[int, int] = (1100, 560)


class Studio:
    """A widget that takes pictures, one after the other."""

    def __init__(self) -> None:
        """Show an empty widget."""
        self._failures: list[str] = []
        self._widget = cad.QtCadWidget()
        self._widget.initialization_failed.connect(self._failures.append)
        self._widget.rendering_failed.connect(self._failures.append)
        self._widget.show()

    def close(self) -> None:
        """Release the viewer."""
        self._widget.close()

    def take(self, scene: Scene) -> QImage:
        """Give the picture of a scene, on a white background."""
        self._widget.resize(*scene.size)
        self._widget.set_model(scene.model)
        self._widget.set_edges(is_shown=True, width=1.5)
        self._widget.set_groups(scene.groups, other_opacity=scene.other_opacity)
        self._widget.set_camera(*scene.camera)
        QTest.qWait(100)
        if self._failures:
            raise RuntimeError(self._failures[0])
        image = self._widget.image().convertToFormat(QImage.Format.Format_RGB32)
        if scene.distance is not None:
            draw_distance(image, scene.camera, scene.distance)
        draw_labels(image, scene.camera, scene.labels)
        return trim(image)


def trim(image: QImage) -> QImage:
    """Cut the white borders of a picture, except a margin."""
    mask = image.createMaskFromColor(QColor("white").rgba(), Qt.MaskMode.MaskInColor)
    shown = QRegion(QBitmap.fromImage(mask)).boundingRect()
    if shown.isEmpty():
        msg = "A picture is empty"
        raise RuntimeError(msg)
    return image.copy(shown.adjusted(-MARGIN, -MARGIN, MARGIN, MARGIN) & image.rect())


def find_pixel(image: QImage, camera: cad.Camera, point: cad.Vector) -> QPointF:
    """Give the place of a point of the model on a picture."""
    eye = QVector3D(*camera.position)
    forward = (QVector3D(*camera.focal_point) - eye).normalized()
    right = QVector3D.crossProduct(forward, QVector3D(*camera.view_up)).normalized()
    offset = QVector3D(*point) - eye
    x = QVector3D.dotProduct(offset, right)
    y = QVector3D.dotProduct(offset, QVector3D.crossProduct(right, forward))
    depth = QVector3D.dotProduct(offset, forward)
    scale = image.height() / 2 / math.tan(VIEW_ANGLE / 2) / depth
    return QPointF(image.width() / 2 + x * scale, image.height() / 2 - y * scale)


@contextlib.contextmanager
def paint_on(image: QImage) -> Generator[QPainter]:
    """Give a painter with the font of the texts."""
    painter = QPainter(image)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    font = painter.font()
    font.setPixelSize(FONT_SIZE)
    font.setBold(True)
    painter.setFont(font)
    painter.setPen(QColor(DARK))
    try:
        yield painter
    finally:
        painter.end()


def draw_labels(image: QImage, camera: cad.Camera, labels: Iterable[Label]) -> None:
    """Write each text on a picture, with a line to its point."""
    with paint_on(image) as painter:
        for label in labels:
            start = find_pixel(image, camera, label.point)
            end = start + QPointF(*label.shift)
            painter.setPen(QPen(QColor(label.color), 2))
            painter.drawLine(start, end)
            painter.setBrush(QColor(label.color))
            painter.drawEllipse(start, 4, 4)
            frame = QFontMetricsF(painter.font()).boundingRect(label.text)
            frame.adjust(-9, -4, 9, 4)
            frame.moveCenter(end)
            painter.setBrush(QColor("white"))
            painter.drawRoundedRect(frame, 5, 5)
            painter.drawText(frame, Qt.AlignmentFlag.AlignCenter, label.text)


def draw_distance(image: QImage, camera: cad.Camera, gap: cad.Distance) -> None:
    """Draw the line of a distance on a picture, with its value."""
    (x, y, z), (other_x, other_y, other_z) = gap.points
    with paint_on(image) as painter:
        painter.setPen(QPen(QColor(RED), 4))
        painter.drawLine(*(find_pixel(image, camera, point) for point in gap.points))
    labels = [
        Label(
            f"{gap.value:.1f} mm",
            ((x + other_x) / 2, (y + other_y) / 2, (z + other_z) / 2),
            (0, 50),
            RED,
        ),
    ]
    draw_labels(image, camera, labels)


def put_in_row(pictures: Mapping[str, QImage]) -> QImage:
    """Put pictures side by side, each one above its title."""
    title_height = 2 * FONT_SIZE
    height = max(picture.height() for picture in pictures.values())
    with paint_on(QImage(1, 1, QImage.Format.Format_RGB32)) as painter:
        texts = QFontMetricsF(painter.font())
    widths = [
        max(picture.width(), math.ceil(texts.horizontalAdvance(title)) + 2 * MARGIN)
        for title, picture in pictures.items()
    ]
    row = QImage(sum(widths), height + title_height, QImage.Format.Format_RGB32)
    row.fill(QColor("white"))
    left = 0
    with paint_on(row) as painter:
        for (title, picture), width in zip(pictures.items(), widths):
            corner = QPoint(left + (width - picture.width()) // 2, (height - picture.height()) // 2)
            painter.drawImage(corner, picture)
            place = QRectF(left, height, width, title_height)
            painter.drawText(place, Qt.AlignmentFlag.AlignCenter, title)
            left += width
    return row


def color_faces(faces: Iterable[cad.Face], color: str) -> cad.FaceGroup:
    """Give faces a color."""
    return cad.FaceGroup(list(faces), color, color)


def color_edges(edges: Iterable[cad.Edge], color: str) -> cad.FaceGroup:
    """Give edges a color."""
    return cad.FaceGroup([], color, color, edges=list(edges))


def color_parts(parts: Sequence[cad.Part], colors: Sequence[str]) -> list[cad.FaceGroup]:
    """Give each part its color."""
    if len(parts) != len(colors):
        msg = f"{len(parts)} parts, but {len(colors)} colors"
        raise ValueError(msg)
    return [color_faces(part.faces, color) for part, color in zip(parts, colors)]


def take_reading(studio: Studio, model: cad.CadModel) -> dict[str, QImage]:
    """Show the parts and the assemblies of a file, and a damaged file."""
    bearing = Scene(
        model,
        LEFT_BEARING,
        color_parts(model.parts[1:5], (BLUE, ORANGE, GREEN, GREEN)),
        other_opacity=0.12,
        labels=[
            Label("1  housing", (-64, 8, 38), (-210, -20), BLUE),
            Label("2  bushing", (-64, 11, 62), (-190, -60), ORANGE),
            Label("3  bolt", (-55, -25, 29), (120, 70), GREEN),
            Label("4  bolt", (-60, 29, 27), (-130, 20), GREEN),
        ],
    )
    left, right, rotor = model.assemblies[0].assemblies
    groups = [
        color_faces((face for part in assembly.list_all_parts() for face in part.faces), color)
        for assembly, color in ((left, BLUE), (right, GREEN), (rotor, ORANGE))
    ]
    assemblies = Scene(
        model,
        WHOLE_MODEL,
        groups,
        labels=[
            Label("left bearing", (-57, -15, 50), (-130, 40), BLUE),
            Label("right bearing", (70, 0, 50), (150, -60), GREEN),
            Label("rotor", (8, 0, 97), (150, -20), ORANGE),
        ],
    )
    with tempfile.TemporaryDirectory() as directory:
        path = Path(directory) / "damaged.step"
        text = MODEL.read_text(encoding="utf-8")
        # The solid then has a face that the file does not define.
        damaged = text.replace(f"\n{TOP_FACE_NUMBER} = ADVANCED_FACE", "\n#99999 = ADVANCED_FACE")
        path.write_text(damaged, encoding="utf-8")
        incomplete = cad.read_step(path)
    if incomplete.missing_shapes != {"face": 1}:
        msg = f"The damaged file misses {incomplete.missing_shapes}"
        raise RuntimeError(msg)
    return {
        "parts.png": studio.take(bearing),
        "assemblies.png": studio.take(assemblies),
        "missing-face.png": studio.take(
            Scene(
                incomplete, WHOLE_MODEL, labels=[Label("Missing face", (0, -25, 1), (-60, 90), RED)]
            )
        ),
    }


def goes_all_around(face: cad.Face) -> bool:
    """Tell whether a face ends at a whole circle, which has a single vertex."""
    return any(len(edge.list_vertices()) == 1 for edge in face.list_edges())


def take_faces(studio: Studio, model: cad.CadModel) -> dict[str, QImage]:
    """Show what a face gives: its edges, its vertices, its outlines, and its surface."""
    base = model.parts[0]
    top = base.faces[TOP_FACE]
    outer, *inner = top.list_loops()
    pale = color_faces(base.faces, PALE)
    face_items = Scene(
        model,
        BASE_PLATE,
        [
            pale,
            color_faces([top], LIGHT_BLUE),
            color_edges(outer.list_edges(), ORANGE),
            cad.FaceGroup([], RED, RED, vertices=top.list_vertices()),
        ],
        other_opacity=0,
        labels=[
            Label("Face", (0, 0, 12), (0, -45), BLUE),
            Label("Edge", (-20, -33, 12), (-60, 80), ORANGE),
            Label("Vertex", (-88, -25, 12), (-70, 60), RED),
        ],
    )
    loops = Scene(
        model,
        BASE_PLATE,
        [
            pale,
            color_edges(outer.list_edges(), BLUE),
            color_edges((edge for loop in inner for edge in loop.list_edges()), ORANGE),
        ],
        other_opacity=0,
        labels=[
            Label("Outer loop", (-20, -33, 12), (-60, 80), BLUE),
            Label("Loop of a hole", (-55, 20.5, 12), (110, 20), ORANGE),
        ],
    )
    surfaces = {face: face.get_surface() for face in model.faces}
    holes = [
        face
        for face in base.faces
        if isinstance(surfaces[face], cad.Cylinder) and goes_all_around(face)
    ]
    (diameter,) = {
        2 * hole.radius for hole in map(surfaces.get, holes) if isinstance(hole, cad.Cylinder)
    }
    found = Scene(
        model,
        BASE_PLATE,
        [pale, color_faces(holes, ORANGE)],
        other_opacity=0,
        labels=[Label(f"Diameter: {diameter:g} mm", (55, -20.5, 11), (90, 110), ORANGE)],
    )
    colors = {cad.Plane: BLUE, cad.Cylinder: ORANGE, cad.Cone: GREEN, cad.Torus: PURPLE}
    kinds = Scene(
        model,
        WHOLE_MODEL,
        [
            color_faces((face for face in model.faces if isinstance(surfaces[face], kind)), color)
            for kind, color in colors.items()
        ],
        labels=[
            Label("Plane", (0, -28, 12), (-110, 60), BLUE),
            Label("Cylinder", (35, 0, 72), (110, -60), ORANGE),
            Label("Cone", (99, -6, 62), (80, -50), GREEN),
            Label("Torus", (86, -31, 11.5), (90, 30), PURPLE),
        ],
    )
    return {
        "face-items.png": studio.take(face_items),
        "loops.png": studio.take(loops),
        "holes.png": studio.take(found),
        "surfaces.png": studio.take(kinds),
    }


def take_operations(studio: Studio, model: cad.CadModel) -> dict[str, QImage]:
    """Show a distance, and what each operation changes."""
    housings = color_parts([model.parts[1], model.parts[5]], (BLUE, BLUE))
    distance = Scene(
        model,
        WHOLE_MODEL,
        housings,
        other_opacity=0.15,
        distance=cad.measure_distance(model.parts[1], model.parts[5]),
    )
    half = (500, 500)
    fused = cad.fuse_parts(model, {"left bearing": model.parts[1:5]})
    bearing = [part for part in fused.parts if part.name == "left bearing"]
    colors = (BLUE, ORANGE, GREEN, GREEN)
    fusion = {
        "Before: 4 parts": Scene(
            model, LEFT_BEARING, color_parts(model.parts[1:5], colors), 0, size=half
        ),
        "After: 1 part": Scene(fused, LEFT_BEARING, color_parts(bearing, [BLUE]), 0, size=half),
    }
    blocks = cad.read_step(BLOCKS)
    pieces = cad.split_parts(blocks)
    pieces_of_two = [part for part in pieces.parts if part.name != "corner"]
    division = {
        "First part": Scene(blocks, CUBES, color_parts(blocks.parts[:1], [RED]), 0, size=half),
        "Second part": Scene(blocks, CUBES, color_parts(blocks.parts[1:2], [BLUE]), 0, size=half),
        "After the split: 3 parts": Scene(
            pieces, CUBES, color_parts(pieces_of_two, (RED, PURPLE, BLUE)), 0, size=half
        ),
    }
    surface = model.parts[9].faces[0].get_surface()
    assert isinstance(surface, cad.Cylinder)
    raised = cad.move_parts(model, model.parts[1:5], offset=(0, 0, 40))
    turned = cad.rotate_parts(
        model, model.parts[1:5], origin=surface.origin, axis=surface.axis, angle=math.radians(90)
    )
    movement = {
        title: Scene(moved, FAR, color_parts(moved.parts[1:5], colors), 0.2, size=half)
        for title, moved in {"Moved by 40 mm": raised, "Turned by 90 degrees": turned}.items()
    }
    low = cad.move_parts(model, model.parts[10:], offset=(0, 0, -15))
    cut = cad.cut_parts(low, low.parts[:1], tools=low.parts[10:])
    groove = {
        "Before": Scene(
            low, BASE_PLATE, color_parts([low.parts[0], low.parts[10]], (BLUE, RED)), 0, size=half
        ),
        "After the cut": Scene(cut, BASE_PLATE, color_parts(cut.parts[:1], [BLUE]), 0, size=half),
    }
    top = model.parts[0].faces[TOP_FACE]
    split = cad.split_parts(model)
    top_pieces, piece_colors = split.find_faces(top.key), (ORANGE, BLUE, GREEN, RED, PURPLE)
    if len(top_pieces) != len(piece_colors):
        msg = f"The saved face has {len(top_pieces)} pieces"
        raise ValueError(msg)
    key = {
        "The saved face": Scene(
            model,
            BASE_PLATE,
            [color_faces(model.parts[0].faces, PALE), color_faces([top], ORANGE)],
            0,
            size=half,
        ),
        "Its pieces after a split": Scene(
            split,
            BASE_PLATE,
            [
                color_faces(split.parts[0].faces, PALE),
                *(color_faces([face], color) for face, color in zip(top_pieces, piece_colors)),
            ],
            0,
            size=half,
        ),
    }
    rows = {
        "fuse.png": fusion,
        "split.png": division,
        "move.png": movement,
        "cut.png": groove,
        "keys.png": key,
    }
    return {
        "distance.png": studio.take(distance),
        **{
            name: put_in_row({title: studio.take(scene) for title, scene in row.items()})
            for name, row in rows.items()
        },
    }


def take_display(studio: Studio, model: cad.CadModel) -> dict[str, QImage]:
    """Show the colors of the groups, and the sides of the camera."""
    third = (500, 500)
    bearing = color_parts(model.parts[1:3], (BLUE, ORANGE))
    opacities = {
        f"other_opacity={opacity:g}": Scene(model, FAR, bearing, opacity, size=third)
        for opacity in (1, 0.2, 0)
    }
    center = (0, 0, 40)
    sides = {
        "Front": Scene(model, cad.Camera((0, -470, 40), center, (0, 0, 1)), size=third),
        "Top": Scene(model, cad.Camera((0, 0, 510), center, (0, 1, 0)), size=third),
        "Isometric": Scene(model, FAR, size=third),
    }
    edges = model.parts[0].faces[TOP_FACE].list_loops()[0].list_edges()
    edge = max(
        edges, key=lambda edge: (cad.measure_length(edge), -edge.list_vertices()[0].get_point()[1])
    )
    clicked = Scene(
        model,
        WHOLE_MODEL,
        [color_edges([edge], RED)],
        labels=[Label(f"{cad.measure_length(edge):.0f} mm", (0, -33, 12), (-90, 70), RED)],
    )
    return {
        "other-faces.png": put_in_row({t: studio.take(scene) for t, scene in opacities.items()}),
        "sides.png": put_in_row({t: studio.take(scene) for t, scene in sides.items()}),
        "clicked-edge.png": studio.take(clicked),
        "shaft-support.png": studio.take(Scene(model, WHOLE_MODEL, size=(1200, 860))),
    }


def take_guide() -> dict[str, QImage]:
    """Give the pictures of the user guide."""
    model = cad.read_step(MODEL)
    studio = Studio()
    try:
        return {
            **take_reading(studio, model),
            **take_faces(studio, model),
            **take_operations(studio, model),
            **take_display(studio, model),
        }
    finally:
        studio.close()


def main() -> None:
    """Run the example app, take the images, and write them once all of them are right."""
    views: list[composeui_app.AppView] = []
    images: dict[str, QImage | QPixmap] = {}
    errors: list[BaseException] = []

    def take() -> None:
        try:
            images.update(take_app(views[-1]))
            images.update(take_guide())
        except BaseException as error:  # noqa: BLE001  # Do not raise across a Qt callback.
            errors.append(error)
        QApplication.exit(0)

    def build() -> composeui_app.AppView:
        views.append(composeui_app.AppView())
        return views[-1]

    run_application = QApplication.exec

    def run_and_take(*_args: object) -> int:
        QTimer.singleShot(1000, take)  # Qt drops a timer that starts before the application
        return run_application()

    with (
        patch.dict(os.environ, {"COMPOSEUI_BACKEND": "qt"}),
        patch.object(sys, "argv", sys.argv[:1]),
        patch.object(QApplication, "exec", run_and_take),
        patch.object(QApplication, "exec_", run_and_take, create=True),
        contextlib.suppress(SystemExit),
    ):
        cui.run(build_main_view=build, default_backend=cui.RendererType.QT)
    if errors:
        raise errors[0]
    if not images:
        msg = "The app ended before its images"
        raise RuntimeError(msg)
    IMAGES.mkdir(exist_ok=True)
    for name, image in images.items():
        if not image.save(str(IMAGES / name)):
            msg = f"Cannot write {name}"
            raise OSError(msg)


if __name__ == "__main__":
    main()
