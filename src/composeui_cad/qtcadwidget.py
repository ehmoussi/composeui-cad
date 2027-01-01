"""Qt widget that displays a CAD model."""

from __future__ import annotations

import math
import weakref
from contextlib import contextmanager
from typing import TYPE_CHECKING, Any, NamedTuple, cast, overload

from qtpy import compat
from qtpy.QtCore import QEvent, QPointF, QSizeF, Qt, QTimer, Signal
from qtpy.QtGui import (
    QCloseEvent,
    QColor,
    QHideEvent,
    QImage,
    QKeyEvent,
    QMouseEvent,
    QOpenGLContext,
    QPainter,
    QPaintEvent,
    QPalette,
    QResizeEvent,
    QSurfaceFormat,
    QWheelEvent,
)
from qtpy.QtOpenGL import QOpenGLFramebufferObject
from qtpy.QtOpenGLWidgets import QOpenGLWidget
from qtpy.QtWidgets import QApplication
from typing_extensions import override

from composeui_cad._label_layer import LabelLayer, Scene, draw_scene
from composeui_cad._labels import Shape, make_mark
from composeui_cad._numbers import ColoredFaces, ColoredMarks
from composeui_cad._orientation_axes import OrientationAxes
from composeui_cad._qt_platform import explain_missing_context, select_egl
from composeui_cad._up_axis import turn_up
from composeui_cad.viewer import (
    Camera,
    ContextRestoreError,
    FaceGroup,
    Pick,
    Viewer,
    ViewerInvalidError,
    context_is_current,
)

if TYPE_CHECKING:
    from collections.abc import Callable, Collection, Generator, Iterable, Sequence

    from qtpy.QtWidgets import QWidget

    from composeui_cad import CadModel, DistanceLabel, Edge, Face, Label, Vertex
    from composeui_cad._labels import Mark
    from composeui_cad._numbers import EdgeNumber, FaceNumber, VertexNumber
    from composeui_cad._up_axis import UpAxis
    from composeui_cad.viewer import Vector


# `False` once Qt destroyed the object. QtPy gives this function no types.
_is_alive: Callable[[object], bool] = cast("Any", compat).isalive

GL_FRAMEBUFFER = 0x8D40
# The model's color on a light and on a dark background: the first color of ComposeUI's meshes
_MODEL_COLORS = {False: "#3a6ea5", True: "#5b8fd0"}
# The same for the faces in none of the groups shown
_OTHER_COLORS = {False: "#a0a0a0", True: "#707070"}
# The lightness of a color past which a background is light
_LIGHT = 128
# The sine of the angle below which two directions are parallel
_PARALLEL = 1e-6
# The buttons that move the camera
_MOVES = (Qt.MouseButton.LeftButton, Qt.MouseButton.MiddleButton)
# How far the pointer goes before a press is a move of the camera, in pixels, as for a mesh of
# ComposeUI
_DRAG_DISTANCE = 3
# How long the pointer rests before the widget says what is there, in milliseconds
_REST_DELAY = 150
# How far from an edge or a vertex a click can be, in pixels
_REACH = 5

select_egl()


def _release_context_viewers(viewers: list[Viewer]) -> None:
    # The Qt wrappers can already be invalid while aboutToBeDestroyed is emitted.
    # Native cleanup uses the still-live native context and its surface, if any, not those wrappers.
    try:
        for viewer in viewers:
            viewer._close_on_context_destruction()  # noqa: SLF001
    except Exception:  # noqa: BLE001, S110  # No live widget can report this; quarantine below.
        pass
    finally:
        for viewer in viewers:
            viewer.invalidate()
        viewers.clear()


class _Edges(NamedTuple):
    is_shown: bool = True
    width: float = 1.0
    color: str = "#404040"


class _Pickable(NamedTuple):
    faces: bool = True
    edges: bool = False
    vertices: bool = False


class _Press(NamedTuple):
    button: Qt.MouseButton
    position: QPointF


class _Side(NamedTuple):
    """A side from which the camera fits the model, at each size of the widget."""

    direction: Vector  # from the model to the camera
    view_up: Vector


# From +x, -y, and +z
_DEFAULT_SIDE = _Side((1.0, -1.0, 1.0), (0.0, 0.0, 1.0))


def _get_side(camera: Camera) -> _Side:
    x, y, z = (eye - center for eye, center in zip(camera.position, camera.focal_point))
    return _Side((x, y, z), camera.view_up)


def _check_directions(sight: Vector, view_up: Vector) -> None:
    (a, b, c), (x, y, z) = sight, view_up
    across = math.hypot(b * z - c * y, c * x - a * z, a * y - b * x)
    # Also false for a number that is not finite
    if not across > _PARALLEL * math.hypot(a, b, c) * math.hypot(x, y, z):
        msg = "The camera needs a direction to look along, and another one across it for up"
        raise ValueError(msg)


class _FoundItem(NamedTuple):
    """What the viewer finds under a pixel, and the point of the model there."""

    item: Face | Edge | Vertex
    point: Vector


@overload
def _get_item(
    items: Sequence[Face], found: tuple[FaceNumber, Vector] | None
) -> _FoundItem | None: ...
@overload
def _get_item(
    items: Sequence[Edge], found: tuple[EdgeNumber, Vector] | None
) -> _FoundItem | None: ...
@overload
def _get_item(
    items: Sequence[Vertex], found: tuple[VertexNumber, Vector] | None
) -> _FoundItem | None: ...
def _get_item(
    items: Sequence[Face | Edge | Vertex], found: tuple[int, Vector] | None
) -> _FoundItem | None:
    """Return the item that the viewer gives by its number, and the point."""
    if found is None:
        return None
    number, point = found
    return _FoundItem(items[number], point)


@overload
def _list_numbers(items: Collection[Face], model: CadModel | None) -> list[FaceNumber]: ...
@overload
def _list_numbers(items: Collection[Edge], model: CadModel | None) -> list[EdgeNumber]: ...
@overload
def _list_numbers(items: Collection[Vertex], model: CadModel | None) -> list[VertexNumber]: ...
def _list_numbers(
    items: Collection[Face] | Collection[Edge] | Collection[Vertex], model: CadModel | None
) -> Sequence[int]:
    return [item.index for item in items if item.model is model]


def _rgb(color: QColor | str) -> tuple[float, float, float]:
    color = QColor(color)
    return color.redF(), color.greenF(), color.blueF()


class QtCadWidget(QOpenGLWidget):
    """Display a model with an OCCT viewer.

    Qt must provide an EGL context, or a WGL context of the graphics driver on Windows.
    On X11, importing this module selects EGL for the whole
    application, unless ``QT_XCB_GL_INTEGRATION`` already has a value. Import it before the
    application creates its first OpenGL, Qt Quick, or video widget. Otherwise, Qt keeps GLX and
    initialization fails.

    ``initialization_failed`` emits an error message when the viewer cannot start.
    ``initialization_error`` retains that message until a retry, a close, or a success.
    The same error is not emitted again when Qt recreates the context.
    Call ``retry_initialization()`` to retry on the next paint.
    ``rendering_failed`` reports the first error of a paint, an input event, or a change of the
    colors, the groups, or the camera. ``rendering_error`` retains it, and the widget stops drawing
    until ``retry_rendering()``.
    ``viewer_error`` marks an invalid viewer. Retry recreates it from the committed model.
    Cleanup waits for the owning context; permanent context loss retains native resources.

    ``clicked`` emits a ``Pick`` when the user clicks the model without a drag, or presses Enter,
    which picks at the center. ``hovered`` emits a ``Pick`` when the pointer has rested on the
    model, then ``None`` when it is no longer there. Both give faces, unless ``set_pickable`` adds
    the edges and the vertices. ``camera_moved`` tells that the user moved the camera: at the end of
    a drag, at each wheel step, and after a click on an axis.
    """

    clicked = Signal(object)
    hovered = Signal(object)
    camera_moved = Signal()
    initialization_failed = Signal(str)
    rendering_failed = Signal(str)

    def __init__(self, /, parent: QWidget | None = None) -> None:
        """Create a widget without a model. It creates its viewer when Qt initializes OpenGL."""
        super().__init__(parent)
        surface_format = QSurfaceFormat(self.format())
        surface_format.setDepthBufferSize(24)
        surface_format.setStencilBufferSize(8)
        # An application can ask for a core profile, as ComposeUI does for its meshes. OCCT draws
        # all lines one pixel wide there. Qt gives the other profile only with this option.
        surface_format.setProfile(QSurfaceFormat.OpenGLContextProfile.CompatibilityProfile)
        surface_format.setOption(QSurfaceFormat.FormatOption.DeprecatedFunctions)
        self.setFormat(surface_format)
        self._viewer: Viewer | None = None
        self._pending_viewers: list[Viewer] = []
        self._context_viewers: list[Viewer] = []
        self._context_cleanup: Callable[[], None] | None = None
        self.viewer_error: str | None = None
        self._model: CadModel | None = None
        self.initialization_error: str | None = None
        self.rendering_error: str | None = None
        self.viewer_size: tuple[int, int] | None = None
        # The camera that a new viewer takes. During a move, the camera from before it
        self._view: Camera | _Side = _DEFAULT_SIDE
        self._press: _Press | None = None
        self._last_position: QPointF | None = None
        self._is_moving = False
        # Where the pointer rests, and what the widget said is there
        self._pointer: QPointF | None = None
        self._hovered_pick: Pick | None = None
        self._rest_timer = QTimer(self)
        self._rest_timer.setSingleShot(True)
        self._rest_timer.setInterval(_REST_DELAY)
        self._rest_timer.timeout.connect(self._hover)
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self._edges = _Edges()
        self._pickable = _Pickable()
        self._groups: tuple[FaceGroup, ...] = ()
        self._other_opacity = 1.0
        self._has_file_colors = True
        self._marks: tuple[Mark, ...] = ()
        self._label_layer = LabelLayer(self)
        self._axes = OrientationAxes(self)
        self._axes.hide()
        self._up_axis: UpAxis = "z"
        self.setUpdateBehavior(QOpenGLWidget.UpdateBehavior.PartialUpdate)

    def set_model(self, model: CadModel) -> None:
        """Display a model, and fit it from the side that the camera looks from.

        Raise ``ViewerInvalidError`` if the viewer is or becomes invalid, or another
        ``RuntimeError``. After an error, a retry displays the previous model.
        """
        if self.viewer_error is not None:
            raise ViewerInvalidError(self.viewer_error)
        self._cancel_move()  # It turns around the previous model.
        if self._viewer is not None:
            with self._current_context():
                self._viewer.display(model, self._list_groups(model), self._list_marks(model))
        self._model = model
        if isinstance(self._view, Camera):
            self._view = _get_side(self._view)  # The viewer fits a new model.
        self._point_again()
        self._update_picture()

    def clear_model(self) -> None:
        """Remove the model and leave the widget empty.

        The groups and the labels stay, and keep the model of their items in memory: see
        ``set_groups`` and ``set_labels``. A label on a point, or of a distance, still shows.

        A removal that fails invalidates the viewer and raises a ``RuntimeError``, such as
        ``ViewerInvalidError``. A viewer that is already invalid stays invalid, without an error. In
        both cases, a retry recreates the viewer without a model.
        """
        self._cancel_move()
        if self._viewer is not None and self.viewer_error is None:
            try:
                with self._current_context():
                    self._viewer.clear()
            except Exception as error:
                # Neither this viewer nor the next one must draw the model that the caller removed.
                self._model = None
                if self.viewer_error is None:
                    self._invalidate_viewer(error)
                raise
        self._model = None
        self._point_again()
        self._update_picture()

    def set_edges(self, *, is_shown: bool, width: float = 1.0, color: str = "#404040") -> None:
        """Draw the edges of the model or not.

        ``width`` is in pixels of the screen, and ``color`` is written as ``#rrggbb``. A failure
        emits ``rendering_failed``.
        """
        if width <= 0:
            msg = "The width of the edges must be positive"
            raise ValueError(msg)
        self._edges = _Edges(is_shown, width, color)
        self._change_viewer(self._apply_colors)

    def set_groups(self, groups: Iterable[FaceGroup], *, other_opacity: float = 1.0) -> None:
        """Draw groups in their colors, and the faces in no group in gray without edges.

        While the groups have edges or vertices but no face, the faces keep their own colors, and
        ``other_opacity`` has no effect: a program can show the edge that the user clicked and
        change nothing else.

        The widget ignores the items of another model than the one it shows: after ``set_model``,
        set the groups of the new model. Until then, all its faces are other faces, which
        ``other_opacity`` can hide. An item of several groups has the color of the last one.

        ``other_opacity`` goes from 0, which hides the other faces, to 1. The user cannot click
        hidden faces, and a fit ignores them. Without a group, the model has the colors of its file:
        see ``set_file_colors``. A failure emits ``rendering_failed``.
        """
        if not 0 <= other_opacity <= 1:
            msg = "The opacity of the other faces must be between 0 and 1"
            raise ValueError(msg)
        hid_faces = self._hides_faces()
        self._groups, self._other_opacity = tuple(groups), other_opacity
        self._change_viewer(self._apply_groups)
        # Colors keep what is under the pointer: a slot of `hovered` can color it. Hidden faces
        # change it, and so does a mark on one of them, which can be clicked.
        if hid_faces or self._hides_faces():
            self._point_again()

    def set_labels(self, labels: Iterable[Label | DistanceLabel]) -> None:
        """Show texts over the model, each with a line to what it names. They replace the others.

        The widget places the texts around the model, and moves them when the camera moves. A text
        covers another one only when there is no more room. A label also shows when its point is
        behind a part. The mouse goes through the labels.

        The widget ignores a label on an item of another model than the one it shows, as for
        ``set_groups``, but keeps that model in memory until the next call. A label on a point, or
        of a distance, shows with any model.
        """
        marks = (make_mark(label) for label in labels)
        self._marks = tuple(mark for mark in marks if mark is not None)
        self._update_picture()

    def _find_scene(self, viewer: Viewer) -> Scene | None:
        """Find what the labels need from the viewer, or nothing without a label to draw."""
        marks = [mark for mark in self._marks if mark.model is None or mark.model is self._model]
        if not marks:
            return None
        seen = [0 if mark.is_distance else viewer.find_visible_point(mark.points) for mark in marks]
        box = viewer.find_box() if any(mark.is_distance for mark in marks) else None
        return Scene(
            [
                mark if mark.is_distance else mark.show_point(index)
                for mark, index in zip(marks, seen)
            ],
            [index is None for index in seen],
            Camera(*viewer.camera()),
            None if box is None else Shape(*box),
        )

    def _update_picture(self) -> None:
        """Ask for a paint of the model and its labels together: else the labels come later."""
        self.update()
        if self._marks:
            self._label_layer.update()

    def set_file_colors(self, *, is_shown: bool) -> None:
        """Draw the model in the colors of its file, or in one color.

        A new widget uses the colors of the file. A face without a color in the file has the one
        color of the widget. Groups of faces replace these colors: see ``set_groups``. A failure
        emits ``rendering_failed``.
        """
        self._has_file_colors = is_shown
        self._change_viewer(self._apply_colors)

    def set_pickable(
        self, *, faces: bool = True, edges: bool = False, vertices: bool = False
    ) -> None:
        """Choose what ``clicked`` and ``hovered`` give. A new widget gives only the faces.

        A vertex wins over an edge, and an edge over a face, when it is within 5 pixels of the
        pointer. The user cannot pick an edge or a vertex behind a face, nor an edge where the
        surface continues smoothly, such as the line where a cylinder closes, unless a group draws
        it. The other edges can be picked even when ``set_edges`` hides them.
        """
        self._pickable = _Pickable(faces, edges, vertices)
        self._point_again()

    def _apply_groups(self, viewer: Viewer) -> None:
        self._apply_colors(viewer)
        if not self._is_moving and isinstance(self._view, _Side):
            self._place_camera(viewer)  # The faces shown can be others.

    def set_orientation_axes(self, *, is_shown: bool, up: UpAxis = "z") -> None:
        """Show the x, y, and z axes in the top right corner or not.

        A click on the end of an axis looks at the model from that end. ``up`` is the axis of the
        model that points up: ``"x"``, ``"y"``, or ``"z"``. It then points up on the screen, unless
        the user clicked one of its own ends. The user also turns the model around this axis, even
        without the axes in the corner. ``up`` does not move the camera before a click or a drag.
        Each call sets ``up``: without it, z points up again.
        """
        self._up_axis = up
        self._axes.setVisible(is_shown)
        self.update()  # The paint gives the camera to the axes.

    def image(self, scale: int = 1) -> QImage:
        """Draw the model on a white background, at ``scale`` times the size on the screen.

        Raise a ``RuntimeError`` if the widget has no viewer that can draw.
        """
        viewer = self._viewer
        if viewer is None or self.viewer_error is not None:
            msg = "The widget has no viewer that can draw the model"
            raise RuntimeError(msg)
        width, height = (size * scale for size in self._get_pixel_size())
        with self._current_context():
            try:
                buffer = QOpenGLFramebufferObject(
                    width, height, QOpenGLFramebufferObject.Attachment.CombinedDepthStencil
                )
                viewer.resize(width, height)
                self._apply_colors(viewer, QPalette(QColor("white")), scale)
                self._draw(viewer, buffer.handle(), width, height)
                picture = buffer.toImage()
                scene = self._find_scene(viewer)
                if scene is not None:
                    self._draw_labels(picture, scene, scale)
                return picture
            finally:
                viewer.resize(*self._get_pixel_size())
                self._apply_colors(viewer)
                self.update()

    def _draw_labels(self, picture: QImage, scene: Scene, scale: int) -> None:
        painter = QPainter(picture)
        ratio = self.devicePixelRatioF() * scale
        painter.scale(ratio, ratio)
        painter.setFont(self.font())
        draw_scene(painter, scene, QSizeF(self.size()), QPalette(QColor("white")))
        painter.end()

    def fit_all(self) -> None:
        """Show the whole model from the side that the camera looks from.

        The center of gravity of the faces shown is then in the middle of the view. The widget fits
        the model again when its size changes, until the user moves the camera.
        Raise a ``RuntimeError``, such as ``ViewerInvalidError``, if the viewer fails.
        """
        if isinstance(self._view, Camera):
            self._view = _get_side(self._view)
        if self._viewer is not None and self.viewer_error is None:
            with self._current_context():
                self._place_camera(self._viewer)
            self._point_again()
            self._update_picture()

    def set_side(self, direction: Vector, view_up: Vector) -> None:
        """Show the whole model from a side, also when the size of the widget changes.

        ``direction`` goes from the model to the camera, and ``view_up`` points up on the screen.
        The user still turns the model around ``up`` of ``set_orientation_axes``.
        Raise a ``ValueError`` if they are parallel or zero. A failure emits ``rendering_failed``.
        A move that the user has not ended wins: ``camera_moved`` tells when it ends.
        """
        self._set_view(_Side(direction, view_up))

    @property
    def camera(self) -> Camera | None:
        """The camera, or ``None`` while the widget fits the model."""
        return self._view if isinstance(self._view, Camera) else None

    def set_camera(self, position: Vector, focal_point: Vector, view_up: Vector) -> None:
        """Look at the model with a camera, which stays when the size of the widget changes.

        Positions are in millimeters. Raise a ``ValueError`` if the camera looks along ``view_up``
        or has no direction. A failure emits ``rendering_failed``.
        A move that the user has not ended wins: ``camera_moved`` tells when it ends.
        """
        self._set_view(Camera(position, focal_point, view_up))

    def _set_view(self, view: Camera | _Side) -> None:
        _check_directions(*(_get_side(view) if isinstance(view, Camera) else view))
        self._view = view
        if not self._is_moving:
            self._change_viewer(self._place_camera)
        self._point_again()

    def retry_initialization(self) -> None:
        """Retry viewer initialization on the next paint."""
        if self.viewer_error is not None:
            self.retry_rendering()
            return
        if self._viewer is None:
            self.initialization_error = None
            self.update()

    def retry_rendering(self) -> None:
        """Retry rendering on the next paint."""
        if self.viewer_error is not None:
            if not self._cleanup():
                return
            self.viewer_error = None
            self.initialization_error = None
        self.rendering_error = None
        self.update()

    @override
    def initializeGL(self) -> None:
        context = self.context()
        viewers: list[Viewer] = []
        self._context_viewers = viewers
        widget_ref = weakref.ref(self)

        def release_on_context_destroyed() -> None:
            widget = widget_ref()
            if widget is not None and _is_alive(widget):
                widget._context_destroyed()  # noqa: SLF001
            else:
                _release_context_viewers(viewers)
                if widget is not None:
                    widget._viewer = None  # noqa: SLF001
                    widget._pending_viewers.clear()  # noqa: SLF001
                    widget._model = None  # noqa: SLF001
                    # Their faces would keep the model in memory.
                    widget._groups = ()  # noqa: SLF001
                    widget._marks = ()  # noqa: SLF001
                    widget._hovered_pick = None  # noqa: SLF001
                    widget.viewer_size = None
                    widget._forget_press()  # noqa: SLF001
            if widget is not None:
                widget._context_cleanup = None  # noqa: SLF001

        # A bound QObject slot is disconnected before parent-driven destruction reaches
        # the context. This callback owns the viewers, but only weakly references the widget.
        self._context_cleanup = release_on_context_destroyed
        context.aboutToBeDestroyed.connect(release_on_context_destroyed)
        # Keep a previous initialization error, so that the same failure is reported once.
        self.rendering_error = None
        self._initialize_viewer()

    @override
    def paintEvent(self, event: QPaintEvent) -> None:
        super().paintEvent(event)
        # Qt does not call initializeGL() when it cannot create an OpenGL context.
        if not self.isValid():
            self._label_layer.show_scene(None)
            self._report_initialization_error(
                self._explain_missing_context("could not create an OpenGL context")
            )

    @override
    def paintGL(self) -> None:
        self._label_layer.show_scene(self._paint_model())

    def _paint_model(self) -> Scene | None:
        """Draw the model, and return the labels to draw over it: none if this fails."""
        if self.rendering_error is not None:
            return None
        if self._viewer is None and (
            self.initialization_error is not None or not self._initialize_viewer()
        ):
            return None
        viewer = self._viewer
        assert viewer is not None
        try:
            width, height = self._get_pixel_size()
            if width <= 0 or height <= 0:
                return None
            if self.viewer_size != (width, height):
                viewer.resize(width, height)
                self.viewer_size = (width, height)
                if not isinstance(self._view, Camera) and not self._is_moving:
                    self._place_camera(viewer)
            self._draw(viewer, self.defaultFramebufferObject(), width, height)
            if self._axes.isVisible():
                self._axes.show_camera(Camera(*viewer.camera()))
            return self._find_scene(viewer)
        except Exception as error:  # noqa: BLE001  # Do not raise across a Qt callback.
            if isinstance(error, (ViewerInvalidError, ContextRestoreError)):
                self._invalidate_viewer(error)
            else:
                self._report_rendering_error(error)
            return None

    @override
    def changeEvent(self, event: QEvent) -> None:
        super().changeEvent(event)
        if event.type() == QEvent.Type.PaletteChange:
            self._change_viewer(self._apply_colors)
        elif event.type() == QEvent.Type.EnabledChange and not self.isEnabled():
            self._cancel_move()
            self._point(None)

    def _change_viewer(self, change: Callable[[Viewer], None]) -> None:
        """Change the viewer, if any. A later one takes the same state from the widget."""
        if self._viewer is not None and self.viewer_error is None:
            with self._input_operation(), self._current_context():
                change(self._viewer)
            self._update_picture()

    def _draw(self, viewer: Viewer, buffer: int, width: int, height: int) -> None:
        functions = self.context().extraFunctions()
        functions.glBindFramebuffer(GL_FRAMEBUFFER, buffer)
        functions.glViewport(0, 0, width, height)
        viewer.redraw()

    @override
    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        self._label_layer.resize(self.size())
        self._axes.move(self.width() - self._axes.width(), 0)
        self._point_again()  # The model moves under the pointer.

    def _apply_colors(
        self, viewer: Viewer, palette: QPalette | None = None, scale: float = 1
    ) -> None:
        """Draw with the palette's background, and with colors that show on it."""
        background = (palette or self.palette()).base().color()
        is_dark = background.lightness() < _LIGHT
        viewer.set_background(_rgb(background))
        edges = self._edges
        viewer.set_style(
            _rgb((_OTHER_COLORS if self._groups_color_faces() else _MODEL_COLORS)[is_dark]),
            edges.is_shown,
            edges.width * scale,
            _rgb(edges.color),
            self._list_groups(self._model, palette),
            self._other_opacity,
            self._has_file_colors,
            self._list_marks(self._model, palette),
        )

    def _groups_color_faces(self) -> bool:
        """Whether the faces have the colors of the groups. Groups of edges leave them alone."""
        has_faces = any(group.faces for group in self._groups)
        has_others = any(group.edges or group.vertices for group in self._groups)
        return bool(self._groups) and (has_faces or not has_others)

    def _list_groups(
        self, model: CadModel | None, palette: QPalette | None = None
    ) -> list[ColoredFaces]:
        """List the numbers of the faces of this model in each group, with the color of the group.

        The faces of another model are ignored: their numbers would be those of other faces.
        """
        if not self._groups_color_faces():
            return []
        return [
            ColoredFaces(_list_numbers(group.faces, model), self._get_color(group, palette))
            for group in self._groups
        ]

    def _hides_faces(self) -> bool:
        return self._other_opacity == 0 and self._groups_color_faces()

    def _list_marks(
        self, model: CadModel | None, palette: QPalette | None = None
    ) -> list[ColoredMarks]:
        """List the numbers of the edges and the vertices in the same way."""
        marks: list[ColoredMarks] = []
        for group in self._groups:
            edges = _list_numbers(group.edges, model)
            vertices = _list_numbers(group.vertices, model)
            if edges or vertices:
                marks.append(ColoredMarks(edges, vertices, self._get_color(group, palette)))
        return marks

    def _get_color(self, group: FaceGroup, palette: QPalette | None) -> tuple[float, float, float]:
        is_dark = (palette or self.palette()).base().color().lightness() < _LIGHT
        return _rgb(group.dark_color if is_dark else group.color)

    @override
    def mousePressEvent(self, event: QMouseEvent) -> None:
        if self._viewer is None or self.viewer_error is not None:
            return
        self._point(None)
        # Without a model, a move would keep a camera that shows nothing of the next one.
        if self._press is None and event.button() in _MOVES and self._model is not None:
            self._press = _Press(event.button(), event.position())

    @override
    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        if self._press is not None and not event.buttons() & self._press.button:
            self._end_press()  # Another window took the release, such as a dialog.
        press = self._press
        if press is None:
            self._point(event.position())
        if press is None or self._viewer is None or self.viewer_error is not None:
            return
        gap = event.position() - press.position
        if not self._is_moving and math.hypot(gap.x(), gap.y()) < _DRAG_DISTANCE:
            return  # the tremble of a hand
        x, y = self._pixel_position(event.position())
        is_first = not self._is_moving
        self._is_moving = True
        with self._input_operation(), self._current_context():
            if press.button == Qt.MouseButton.LeftButton:
                if is_first:
                    self._start_rotation(self._viewer, press.position)
                self._viewer.rotate(x, y)
            else:
                # The corner of the widget, (0, 0), is false.
                last = press.position if self._last_position is None else self._last_position
                last_x, last_y = self._pixel_position(last)
                self._viewer.pan(x - last_x, last_y - y)
        self._last_position = event.position()
        self._update_picture()

    def _start_rotation(self, viewer: Viewer, position: QPointF) -> None:
        vertical = turn_up((0.0, 0.0, 1.0), self._up_axis)
        viewer.start_rotation(*self._pixel_position(position), vertical)

    @override
    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if self._press is None or event.button() != self._press.button:
            return
        was_moving = self._is_moving
        self._end_press()
        self._point(event.position())
        if not was_moving and event.button() == Qt.MouseButton.LeftButton:
            self._click(event.position())

    def _end_press(self) -> None:
        was_moving = self._is_moving
        self._forget_press()
        if was_moving:
            assert self._viewer is not None  # Its loss ends the move.
            self._keep_camera(self._viewer)

    def _click(self, position: QPointF) -> None:
        viewer = self._viewer
        if viewer is None or self.viewer_error is not None:
            return
        direction = self._axes.get_direction(position) if self._axes.isVisible() else None
        if direction is not None:
            self._look_from(viewer, direction)
            return
        pick = self._pick(position)
        if pick is not None:
            self.clicked.emit(pick)

    def _pick(self, position: QPointF) -> Pick | None:
        viewer = self._viewer
        if viewer is None or self.viewer_error is not None:
            return None
        with self._input_operation(), self._current_context():
            found = self._find_item(viewer, *self._pixel_position(position))
            if found is not None:
                item, point = found
                return Pick(item, point, next(iter(item.list_parts()), None))
        return None  # also after an error, which is reported

    def _find_item(self, viewer: Viewer, x: int, y: int) -> _FoundItem | None:
        model = self._model
        if model is None:
            return None
        place, reach = (x, y), _REACH * self.devicePixelRatioF()
        found: _FoundItem | None = None
        # The model lists its items first: this releases the GIL, and the viewer needs them.
        if self._pickable.vertices:
            found = _get_item(model.list_vertices(), viewer.pick_vertex(place, reach))
        if found is None and self._pickable.edges:
            found = _get_item(model.list_edges(), viewer.pick_edge(place, reach))
        if found is None and self._pickable.faces:
            found = _get_item(model.faces, viewer.pick(x, y))
        return found

    @override
    def keyPressEvent(self, event: QKeyEvent) -> None:
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            self._click(QPointF(self.width() / 2, self.height() / 2))
        else:
            super().keyPressEvent(event)

    @override
    def leaveEvent(self, event: QEvent) -> None:
        self._point(None)
        super().leaveEvent(event)

    def _point(self, position: QPointF | None) -> None:
        """Take the place of the pointer, or ``None`` where it cannot rest on the model."""
        if position is not None and self._pointer is not None:
            gap = position - self._pointer
            if math.hypot(gap.x(), gap.y()) < _DRAG_DISTANCE:
                return
        self._pointer = position
        self._point_again()

    def _point_again(self) -> None:
        """Forget what was under the pointer, and look again once it has rested."""
        if self._hovered_pick is not None:
            self._hovered_pick = None
            self.hovered.emit(None)
        if self._pointer is None:
            self._rest_timer.stop()
        else:
            self._rest_timer.start()

    def _hover(self) -> None:
        pick = None if self._pointer is None else self._pick(self._pointer)
        if pick is not None:
            self._hovered_pick = pick
            self.hovered.emit(pick)

    @property
    def pointer(self) -> QPointF | None:
        """The last place of the pointer in the widget, or ``None``."""
        return self._pointer

    @property
    def hovered_pick(self) -> Pick | None:
        """What ``hovered`` gave last, or ``None``."""
        return self._hovered_pick

    def _look_from(self, viewer: Viewer, direction: Vector) -> None:
        """Look from the end of an axis, at the same distance, as a move by the user."""
        with self._input_operation(), self._current_context():
            position, focal_point, _view_up = viewer.camera()
            distance = math.dist(position, focal_point)
            x, y, z = (at + distance * part for at, part in zip(focal_point, direction))
            # As the sides of ComposeUI's meshes, turned for the axis up. With z up, z is up on the
            # screen, or y when the camera looks along z.
            view_up = turn_up((0.0, 0.0, 1.0), self._up_axis)
            if any(part != 0 and other != 0 for part, other in zip(direction, view_up)):
                view_up = turn_up((0.0, 1.0, 0.0), self._up_axis)
            viewer.set_camera(((x, y, z), focal_point, view_up))
            self._keep_camera(viewer)
        self._update_picture()

    @override
    def wheelEvent(self, event: QWheelEvent) -> None:
        if self._viewer is None or self.viewer_error is not None:
            return
        steps = event.angleDelta().y() / 120
        if steps == 0 or self._model is None:
            return
        with self._input_operation(), self._current_context():
            self._viewer.zoom(1.1**steps)
            if not self._is_moving:  # else the end of the move keeps the camera
                self._keep_camera(self._viewer)
            elif self._last_position is not None:
                # The viewer turns from the camera at the start of the rotation, without the zoom.
                self._start_rotation(self._viewer, self._last_position)
        self._point_again()
        self._update_picture()

    @override
    def hideEvent(self, event: QHideEvent) -> None:
        self._cancel_move()
        self._point(None)
        super().hideEvent(event)

    def _keep_camera(self, viewer: Viewer) -> None:
        """Keep the camera at the end of a move by the user."""
        with self._input_operation(), self._current_context():
            self._view = Camera(*viewer.camera())
            self.camera_moved.emit()

    def _cancel_move(self) -> None:
        """Forget a move whose end the widget will not see, and put the camera back."""
        was_moving = self._is_moving
        self._forget_press()
        if was_moving:
            self._change_viewer(self._place_camera)

    def _forget_input(self) -> None:
        self._forget_press()
        self._point(None)

    def _forget_press(self) -> None:
        self._press = None
        self._last_position = None
        self._is_moving = False

    def _place_camera(self, viewer: Viewer) -> None:
        if isinstance(self._view, Camera):
            viewer.set_camera(self._view)
        else:
            viewer.fit(*self._view)

    @override
    def closeEvent(self, event: QCloseEvent) -> None:
        self._close_viewer()
        super().closeEvent(event)

    @override
    def close(self) -> bool:
        # Qt does not send another close event once the widget is already hidden.
        if not self.isVisible():
            self._close_viewer()
        return super().close()

    def _close_viewer(self) -> None:
        if self._cleanup():
            self.viewer_error = None
            self.initialization_error = None
            self.rendering_error = None

    def _initialize_viewer(self) -> bool:
        try:
            self._create_viewer()
        except Exception as error:  # noqa: BLE001  # Report failures across the Qt callback boundary.
            self._report_initialization_error(str(error) or type(error).__name__)
            return False
        self.initialization_error = None
        return True

    def _report_initialization_error(self, message: str) -> None:
        if self.initialization_error != message:
            self.initialization_error = message
            self.initialization_failed.emit(message)

    def _create_viewer(self) -> None:
        assert not self._pending_viewers
        # Check the native state: Qt can ignore the requested integration.
        if not context_is_current():
            raise RuntimeError(self._explain_missing_context("did not provide one"))
        width, height = self._get_pixel_size()
        width, height = max(1, width), max(1, height)
        self._viewer = Viewer(width, height)
        self._context_viewers.append(self._viewer)
        try:
            self._apply_colors(self._viewer)
            if self._model is not None:
                self._viewer.display(
                    self._model, self._list_groups(self._model), self._list_marks(self._model)
                )
            self._place_camera(self._viewer)
        except BaseException:
            self._cleanup()
            raise
        self.viewer_size = (width, height)

    @staticmethod
    def _explain_missing_context(problem: str) -> str:
        return explain_missing_context(QApplication.platformName(), problem)

    def _report_rendering_error(self, error: Exception) -> None:
        if self.rendering_error is None:
            self.rendering_error = str(error) or type(error).__name__
            self.rendering_failed.emit(self.rendering_error)

    def _invalidate_viewer(self, error: Exception) -> None:
        message = str(error) or type(error).__name__
        if self._viewer is not None:
            self._viewer.invalidate()
        self.viewer_error = message
        report = self.rendering_error is None
        if report:
            self.rendering_error = message
        self._forget_input()
        if report:
            self.rendering_failed.emit(message)

    def _cleanup(self) -> bool:
        if self._viewer is not None:
            self._viewer.invalidate()
            self._pending_viewers.append(self._viewer)
            self._viewer = None
        self.viewer_size = None
        self._forget_input()
        if not self._pending_viewers:
            return True
        try:
            with self._acquire_context():
                while self._pending_viewers:
                    self._pending_viewers[0].close()
                    self._context_viewers.remove(self._pending_viewers[0])
                    del self._pending_viewers[0]
        except Exception as error:  # noqa: BLE001  # Retain ownership until cleanup is safe.
            self._invalidate_viewer(error)
            return False
        return True

    def _context_destroyed(self) -> None:
        self._cleanup()
        # Native destructors quarantine resources if the owning context cannot be acquired.
        # Never carry a viewer from a destroyed context into a replacement Qt context.
        self._pending_viewers.clear()
        self._context_viewers.clear()
        self.viewer_error = None

    def _pixel_position(self, position: QPointF) -> tuple[int, int]:
        scale = self.devicePixelRatioF()
        return (int(position.x() * scale), int(position.y() * scale))

    def _get_pixel_size(self) -> tuple[int, int]:
        scale = self.devicePixelRatioF()
        return round(self.width() * scale), round(self.height() * scale)

    @contextmanager
    def _input_operation(self) -> Generator[None]:
        try:
            yield
        except Exception as error:  # noqa: BLE001  # Do not raise across a Qt input callback.
            self._report_rendering_error(error)

    @contextmanager
    def _current_context(self) -> Generator[None]:
        try:
            with self._acquire_context():
                yield
        except (ViewerInvalidError, ContextRestoreError) as error:
            self._invalidate_viewer(error)
            raise

    @contextmanager
    def _acquire_context(self) -> Generator[None]:
        # PySide does not tell that Qt can give `None` here.
        context = cast("QOpenGLContext | None", self.context())
        if context is None:
            msg = "The widget does not have an OpenGL context"
            raise RuntimeError(msg)
        previous = cast("QOpenGLContext | None", QOpenGLContext.currentContext())
        if previous == context:
            # Qt's bookkeeping can still name this context after native restoration failed.
            self.makeCurrent()
            if QOpenGLContext.currentContext() != context or not self._has_owning_context():
                msg = "Could not make the widget's OpenGL context current"
                raise RuntimeError(msg)
            yield
            return
        previous_surface = previous.surface() if previous is not None else None
        if previous is not None and previous_surface is None:
            msg = "The current OpenGL context has no surface"
            raise RuntimeError(msg)
        self.makeCurrent()
        if QOpenGLContext.currentContext() != context or not self._has_owning_context():
            if (
                previous is not None
                and previous_surface is not None
                and not previous.makeCurrent(previous_surface)
            ):
                msg = "Could not restore the previous OpenGL context"
                raise ContextRestoreError(msg)
            if previous is None and QOpenGLContext.currentContext() == context:
                self.doneCurrent()
            msg = "Could not make the widget's OpenGL context current"
            raise RuntimeError(msg)
        try:
            yield
        finally:
            self.doneCurrent()
            if (
                previous is not None
                and previous_surface is not None
                and not previous.makeCurrent(previous_surface)
            ):
                msg = "Could not restore the previous OpenGL context"
                raise ContextRestoreError(msg)

    def _has_owning_context(self) -> bool:
        viewer = self._viewer
        if viewer is None and self._pending_viewers:
            viewer = self._pending_viewers[0]
        return viewer is None or viewer._owner_context_is_current()  # noqa: SLF001
