"""Qt widget that displays a CAD model."""

from __future__ import annotations

import os
import weakref
from contextlib import contextmanager
from typing import TYPE_CHECKING, NamedTuple

from qtpy.compat import isalive
from qtpy.QtCore import QEvent, Qt, Signal
from qtpy.QtGui import (
    QCloseEvent,
    QColor,
    QMouseEvent,
    QOpenGLContext,
    QPaintEvent,
    QSurfaceFormat,
    QWheelEvent,
)
from qtpy.QtOpenGLWidgets import QOpenGLWidget
from qtpy.QtWidgets import QApplication
from typing_extensions import override

from composeui_cad._qt_platform import select_egl
from composeui_cad._viewer import _egl_context_is_current
from composeui_cad.viewer import EglContextRestoreError, Viewer, ViewerInvalidError

if TYPE_CHECKING:
    from collections.abc import Callable, Generator

    from qtpy.QtWidgets import QWidget

    from composeui_cad import CadModel


GL_FRAMEBUFFER = 0x8D40
# The model's color on a light and on a dark background: the first color of ComposeUI's meshes
_MODEL_COLORS = {False: "#3a6ea5", True: "#5b8fd0"}
# The lightness of a color past which a background is light
_LIGHT = 128

select_egl()


def _release_context_viewers(viewers: list[Viewer]) -> None:
    # The Qt wrappers can already be invalid while aboutToBeDestroyed is emitted.
    # Native cleanup uses the still-live EGL context and surface, not those wrappers.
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


def _rgb(color: QColor | str) -> tuple[float, float, float]:
    color = QColor(color)
    return color.redF(), color.greenF(), color.blueF()


class QtCadWidget(QOpenGLWidget):
    """Display a model with an OCCT viewer.

    Qt must provide an EGL context. On X11, importing this module selects EGL for the whole
    application, unless ``QT_XCB_GL_INTEGRATION`` already has a value. Import it before the
    application creates its first OpenGL, Qt Quick, or video widget. Otherwise, Qt keeps GLX and
    initialization fails.

    ``initialization_failed`` emits an error message when the viewer cannot start.
    ``initialization_error`` retains that message until a retry, a close, or a success.
    The same error is not emitted again when Qt recreates the context.
    Call ``retry_initialization()`` to retry on the next paint.
    ``rendering_failed`` reports the first error of a paint, an input event, or a change of the
    colors. ``rendering_error`` retains it, and the widget stops drawing until
    ``retry_rendering()``.
    ``viewer_error`` marks an invalid viewer. Retry recreates it from the committed model.
    Cleanup waits for the owning context; permanent context loss retains native resources.
    """

    selection_changed = Signal(object)
    initialization_failed = Signal(str)
    rendering_failed = Signal(str)

    def __init__(self, /, parent: QWidget | None = None) -> None:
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
        self.selected_model: CadModel | None = None
        self.initialization_error: str | None = None
        self.rendering_error: str | None = None
        self.viewer_size: tuple[int, int] | None = None
        self._pan_position: tuple[int, int] | None = None
        self._edges = _Edges()
        self.setUpdateBehavior(QOpenGLWidget.UpdateBehavior.PartialUpdate)

    def set_model(self, model: CadModel) -> None:
        if self.viewer_error is not None:
            raise ViewerInvalidError(self.viewer_error)
        if self._viewer is not None:
            with self._current_context():
                self._viewer.display(model)
        self._model = model
        if self.selected_model is not None:
            self.selected_model = None
            self.selection_changed.emit(None)
        self.update()

    def clear_model(self) -> None:
        """Remove the model and leave the widget empty.

        A removal that fails invalidates the viewer and raises a ``RuntimeError``, such as
        ``ViewerInvalidError``. A viewer that is already invalid stays invalid, without an error. In
        both cases, a retry recreates the viewer without a model.
        """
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
        if self.selected_model is not None:
            self.selected_model = None
            self.selection_changed.emit(None)
        self.update()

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

    def fit_all(self) -> None:
        if self._viewer is not None and self.viewer_error is None:
            with self._current_context():
                self._viewer.fit_all()
            self.update()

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
            if widget is not None and isalive(widget):
                widget._context_destroyed()  # noqa: SLF001
            else:
                _release_context_viewers(viewers)
                if widget is not None:
                    widget._viewer = None  # noqa: SLF001
                    widget._pending_viewers.clear()  # noqa: SLF001
                    widget._model = None  # noqa: SLF001
                    widget.selected_model = None
                    widget.viewer_size = None
                    widget._pan_position = None  # noqa: SLF001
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
            self._report_initialization_error(
                self._context_error_message("could not create an OpenGL context")
            )

    @override
    def paintGL(self) -> None:
        if self.rendering_error is not None:
            return
        if self._viewer is None and (
            self.initialization_error is not None or not self._initialize_viewer()
        ):
            return
        viewer = self._viewer
        assert viewer is not None
        try:
            width, height = self._get_pixel_size()
            if width <= 0 or height <= 0:
                return
            if self.viewer_size != (width, height):
                viewer.resize(width, height)
                self.viewer_size = (width, height)
            functions = self.context().extraFunctions()
            functions.glBindFramebuffer(GL_FRAMEBUFFER, self.defaultFramebufferObject())
            functions.glViewport(0, 0, width, height)
            viewer.redraw()
        except Exception as error:  # noqa: BLE001  # Do not raise across a Qt callback.
            if isinstance(error, (ViewerInvalidError, EglContextRestoreError)):
                self._invalidate_viewer(error)
            else:
                self._report_rendering_error(error)

    @override
    def changeEvent(self, event: QEvent) -> None:
        super().changeEvent(event)
        if event.type() == QEvent.Type.PaletteChange:
            self._change_viewer(self._apply_colors)

    def _change_viewer(self, change: Callable[[Viewer], None]) -> None:
        """Change the viewer, if any. A later one takes the same state from the widget."""
        if self._viewer is not None and self.viewer_error is None:
            with self._input_operation(), self._current_context():
                change(self._viewer)
            self.update()

    def _apply_colors(self, viewer: Viewer) -> None:
        """Draw with the palette's background, and with colors that show on it."""
        background = self.palette().base().color()
        is_dark = background.lightness() < _LIGHT
        viewer.set_background(_rgb(background))
        edges = self._edges
        viewer.set_style(
            _rgb(_MODEL_COLORS[is_dark]), edges.is_shown, edges.width, _rgb(edges.color)
        )

    @override
    def mousePressEvent(self, event: QMouseEvent) -> None:
        if self._viewer is None or self.viewer_error is not None:
            return
        x, y = self._current_pixel_coordinates(event)
        if event.button() == Qt.MouseButton.LeftButton:
            with self._input_operation(), self._current_context():
                self._viewer.start_rotation(x, y)
        elif event.button() == Qt.MouseButton.MiddleButton:
            self._pan_position = (x, y)
        elif event.button() == Qt.MouseButton.RightButton:
            with self._input_operation(), self._current_context():
                selected = self._viewer.select_at(x, y)
                selected_model = self._model if selected else None
                if self.selected_model is not selected_model:
                    self.selected_model = selected_model
                    self.selection_changed.emit(selected_model)
                self.update()

    @override
    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        if self._viewer is None or self.viewer_error is not None:
            return
        x, y = self._current_pixel_coordinates(event)
        if event.buttons() & Qt.MouseButton.LeftButton:
            with self._input_operation(), self._current_context():
                self._viewer.rotate(x, y)
            self.update()
        elif event.buttons() & Qt.MouseButton.MiddleButton and self._pan_position is not None:
            previous_x, previous_y = self._pan_position
            self._pan_position = (x, y)
            with self._input_operation(), self._current_context():
                self._viewer.pan(x - previous_x, previous_y - y)
            self.update()

    @override
    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.MiddleButton:
            self._pan_position = None

    @override
    def wheelEvent(self, event: QWheelEvent) -> None:
        if self._viewer is None or self.viewer_error is not None:
            return
        steps = event.angleDelta().y() / 120
        if steps == 0:
            return
        with self._input_operation(), self._current_context():
            self._viewer.zoom(1.1**steps)
        self.update()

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
        if not _egl_context_is_current():
            raise RuntimeError(self._context_error_message("did not provide one"))
        width, height = self._get_pixel_size()
        width, height = max(1, width), max(1, height)
        self._viewer = Viewer(width, height)
        self._context_viewers.append(self._viewer)
        try:
            self._apply_colors(self._viewer)
            if self._model is not None:
                self._viewer.display(self._model)
        except BaseException:
            self._cleanup()
            raise
        self.viewer_size = (width, height)

    @staticmethod
    def _context_error_message(problem: str) -> str:
        platform = QApplication.platformName()
        message = f"QtCadWidget requires an EGL context, but Qt's {platform} platform {problem}"
        if platform == "xcb":
            integration = os.environ.get("QT_XCB_GL_INTEGRATION")
            if integration == "xcb_egl":
                message += (
                    ". Import composeui_cad.qtcadwidget before the first OpenGL, Qt Quick, or "
                    "video widget. If it is already imported first, Qt could not start EGL on "
                    "this display"
                )
            else:
                message += (
                    f". QT_XCB_GL_INTEGRATION is {integration!r}: remove it or set it to 'xcb_egl'"
                )
        return message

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
        self._clear_selection()
        if report:
            self.rendering_failed.emit(message)

    def _cleanup(self) -> bool:
        if self._viewer is not None:
            self._viewer.invalidate()
            self._pending_viewers.append(self._viewer)
            self._viewer = None
        self.viewer_size = None
        self._clear_selection()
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

    def _clear_selection(self) -> None:
        had_selection = self.selected_model is not None
        self.selected_model = None
        self._pan_position = None
        if had_selection:
            self.selection_changed.emit(None)

    def _current_pixel_coordinates(self, event: QMouseEvent) -> tuple[int, int]:
        position = event.position()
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
        except (ViewerInvalidError, EglContextRestoreError) as error:
            self._invalidate_viewer(error)
            raise

    @contextmanager
    def _acquire_context(self) -> Generator[None]:
        context = self.context()
        if context is None:
            msg = "The widget does not have an OpenGL context"
            raise RuntimeError(msg)
        previous = QOpenGLContext.currentContext()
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
                raise EglContextRestoreError(msg)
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
                raise EglContextRestoreError(msg)

    def _has_owning_context(self) -> bool:
        viewer = self._viewer
        if viewer is None and self._pending_viewers:
            viewer = self._pending_viewers[0]
        return viewer is None or viewer._egl_owner_context_is_current()  # noqa: SLF001
