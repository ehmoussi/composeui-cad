"""Qt renderer of the view. ComposeUI imports this module before the first Qt widget."""

from __future__ import annotations

import logging
from contextlib import suppress
from typing import TYPE_CHECKING

from composeui import CameraPreset, CameraSide, MeshCamera, MeshView
from composeui.qtcore.qtrenderer import QtWidgetRenderer
from qtpy.QtWidgets import QSizePolicy
from typing_extensions import override

from composeui_cad._qt_platform import select_egl

if TYPE_CHECKING:
    from composeui_cad import CadModel
    from composeui_cad.app.view import GeometryView
    from composeui_cad.qtcadwidget import QtCadWidget

_LOGGER = logging.getLogger(__name__)
_MINIMUM_WIDTH = 200
_MINIMUM_FILLED_HEIGHT = 200
# Qt's own limit, which PySide does not export
_QWIDGETSIZE_MAX = 16777215

# Before the first OpenGL widget of the application, which can be a mesh of ComposeUI. The renderer
# loads the viewer, and OpenGL with it, only when the view first shows.
select_egl()


class QtGeometryRenderer(QtWidgetRenderer["GeometryView", "QtCadWidget"]):
    """Show a ``GeometryView`` in a ``QtCadWidget``."""

    #: ComposeUI prepares the window for OpenGL before it shows
    needs_opengl = True

    def __init__(self, view: GeometryView) -> None:
        super().__init__(view)
        self._model_changes = 0
        # the widget's error that the view reported
        self._reported_error: str | None = None
        self._refresh_dispatcher.update(
            {
                "cad_model": self._refresh_cad_model,
                "camera": self._refresh_camera,
                "edges": self._refresh_edges,
                "edge_width": self._refresh_edge_width,
                "edge_color": self._refresh_edge_color,
                "height": self._refresh_height,
            }
        )

    @override
    def render(self) -> None:
        if self._rendered_object is None:
            from composeui_cad.qtcadwidget import QtCadWidget  # noqa: PLC0415  # Loads OpenGL.

            widget = self._rendered_object = QtCadWidget()
            widget.setMinimumWidth(_MINIMUM_WIDTH)
            widget.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
            self._connect(widget.camera_moved, self._keep_camera)
            self._connect(widget.selection_changed, self._change_selection)
            self._connect(widget.initialization_failed, self._report_failure)
            self._connect(widget.rendering_failed, self._report_failure)
            self.refresh()

    @override
    def fill(self, minimum_height: int | None = None) -> None:
        assert self._rendered_object is not None
        self._rendered_object.setMinimumHeight(_MINIMUM_FILLED_HEIGHT)
        self._rendered_object.setMaximumHeight(_QWIDGETSIZE_MAX)
        super().fill(minimum_height)

    @override
    def refresh_attribute(self, attr_name: str, value: object) -> None:
        widget = self._rendered_object
        was_selected = widget is not None and widget.selected_model is not None
        super().refresh_attribute(attr_name, value)
        # Qt can initialize and paint the widget at once when it shows or grows. ComposeUI blocks
        # the widget's signals here, and the widget reports an error only once.
        assert widget is not None
        error = _get_error(widget)
        if error is not None and error != self._reported_error:
            self._report_failure(error)
        if was_selected and widget.selected_model is None and self._view.is_selected:
            self._view.is_selected = False
            self.call_on_main_thread(lambda: self._view.selection_changed.emit(False))  # noqa: FBT003  # The signal's value.

    @staticmethod
    def _refresh_camera(
        _view: GeometryView,
        widget: QtCadWidget,
        value: MeshCamera | CameraPreset | CameraSide | None,
    ) -> None:
        if isinstance(value, MeshCamera):
            widget.set_camera(value.position, value.focal_point, value.view_up)
            return
        if not isinstance(value, CameraSide):
            # The sides of ComposeUI's meshes
            value = MeshView.preset_camera(None, value or CameraPreset.ISO).side()
        widget.set_side(value.direction, value.view_up)

    def _keep_camera(self) -> None:
        assert self._rendered_object is not None
        camera = self._rendered_object.camera
        assert camera is not None  # The user moved it.
        with self.stop_refresh():
            self._view.camera = MeshCamera(
                position=camera.position, focal_point=camera.focal_point, view_up=camera.view_up
            )
        self._view.camera_changed.emit()

    @staticmethod
    def _refresh_edges(view: GeometryView, widget: QtCadWidget, value: bool) -> None:
        widget.set_edges(is_shown=value, width=view.edge_width, color=view.edge_color)

    @staticmethod
    def _refresh_edge_width(view: GeometryView, widget: QtCadWidget, value: float) -> None:
        widget.set_edges(is_shown=view.edges, width=value, color=view.edge_color)

    @staticmethod
    def _refresh_edge_color(view: GeometryView, widget: QtCadWidget, value: str) -> None:
        widget.set_edges(is_shown=view.edges, width=view.edge_width, color=value)

    def _refresh_height(self, _view: GeometryView, widget: QtCadWidget, value: int) -> None:
        if not self.fills:
            widget.setFixedHeight(value)

    def _refresh_cad_model(
        self, view: GeometryView, widget: QtCadWidget, value: CadModel | None
    ) -> None:
        self._model_changes += 1
        message = None
        try:
            if widget.initialization_error is not None:
                widget.retry_initialization()
            if widget.rendering_error is not None:
                widget.retry_rendering()
            if value is None:
                widget.clear_model()
            else:
                widget.set_model(value)
                self._refresh_camera(view, widget, view.camera)
        except RuntimeError as error:
            message = str(error)
            # The widget can keep the previous model, which is no longer the model of the view.
            with suppress(RuntimeError):
                widget.clear_model()
        if widget.viewer_error is not None:
            # An invalid viewer does not draw: the image of the previous model would stay.
            widget.retry_rendering()
            message = message or widget.viewer_error
        if message is not None:
            self._report_failure(message)
        self._reported_error = _get_error(widget)
        view.is_selected = False

    # Not `model`: ComposeUI does not pass a widget's argument to a parameter of this name.
    def _change_selection(self, selected: CadModel | None) -> None:
        self._view.is_selected = selected is not None
        self._view.selection_changed.emit(self._view.is_selected)

    def _report_failure(self, message: str) -> None:
        _LOGGER.warning("The view cannot show the CAD model: %s", message)
        self._reported_error = message
        model_changes = self._model_changes

        def emit() -> None:
            if self._model_changes == model_changes:
                self._view.failed.emit(message)

        # Later: a callback can set another model, and this can be a paint or the change of a field.
        self.call_on_main_thread(emit)


def _get_error(widget: QtCadWidget) -> str | None:
    return widget.initialization_error or widget.rendering_error


RENDERERS = {"composeui_cad.geometry": QtGeometryRenderer}
