"""Qt renderer of the view. ComposeUI imports this module before the first Qt widget."""

from __future__ import annotations

import logging
from contextlib import suppress
from typing import TYPE_CHECKING

from composeui import CameraPreset, CameraSide, MeshCamera, MeshView, OtherCells
from composeui.core.chartcolors import series_color
from composeui.qtcore.qtrenderer import QtWidgetRenderer
from qtpy.QtWidgets import QFileDialog
from typing_extensions import override

from composeui_cad import Edge, Face, Vertex
from composeui_cad._qt_platform import select_egl
from composeui_cad._up_axis import turn_up
from composeui_cad.app.view import GeometryPick, write_hover_text

if TYPE_CHECKING:
    from collections.abc import Collection, Mapping

    from composeui.qtcore.widgets.qenlarger import QEnlarger

    from composeui_cad import CadModel, DistanceLabel, Label
    from composeui_cad._up_axis import UpAxis
    from composeui_cad.app._qgeometry import QGeometry
    from composeui_cad.app.view import GeometryView
    from composeui_cad.qtcadwidget import QtCadWidget
    from composeui_cad.viewer import Pick

# The opacity of the faces in no shown group, as in ComposeUI's meshes
_OTHER_OPACITIES = {OtherCells.HIDDEN: 0.0, OtherCells.TRANSPARENT: 0.2, OtherCells.SHOWN: 1.0}
_LOGGER = logging.getLogger(__name__)
_MINIMUM_FILLED_HEIGHT = 200

# Before the first OpenGL widget of the application, which can be a mesh of ComposeUI. The renderer
# loads the viewer, and OpenGL with it, only when the view first shows.
select_egl()


class QtGeometryRenderer(QtWidgetRenderer["GeometryView", "QGeometry"]):
    """Show a ``GeometryView`` in a ``QtCadWidget``."""

    #: ComposeUI prepares the window for OpenGL before it shows
    needs_opengl = True

    def __init__(self, view: GeometryView) -> None:
        """Tell which function shows each attribute of ``view``."""
        super().__init__(view)
        self._is_enlarged = False
        self._model_changes = 0
        # the widget's error that the view reported
        self._reported_error: str | None = None
        self._refresh_dispatcher.update(
            {
                "cad_model": self._refresh_cad_model,
                "groups": self._refresh_groups,
                "labels": self._refresh_labels,
                "pickable": self._refresh_pickable,
                "shown_groups": self._refresh_shown_groups,
                "other_faces": self._refresh_other_faces,
                "file_colors": self._refresh_file_colors,
                "up": self._refresh_up,
                "camera": self._refresh_camera,
                "edges": self._refresh_edges,
                "edge_width": self._refresh_edge_width,
                "edge_color": self._refresh_edge_color,
                "title": self._refresh_title,
                "description": self._refresh_description,
                "orientation_axes": self._refresh_orientation_axes,
                "save_image_text": self._refresh_save_image_text,
                "hover_texts": self._refresh_hover_texts,
                "height": self._refresh_height,
            }
        )

    @override
    def render(self) -> None:
        if self._rendered_object is None:
            from composeui_cad.app._qgeometry import QGeometry  # noqa: PLC0415  # Loads OpenGL.

            widget = self._rendered_object = QGeometry()
            self._connect(widget.save_image_button.clicked, self._save_image)
            self._connect(widget.camera_moved, self._keep_camera)
            self._connect(widget.clicked, self._click)
            self._connect(widget.hovered, self._hover)
            self._connect(widget.initialization_failed, self._report_failure)
            self._connect(widget.rendering_failed, self._report_failure)
            self.refresh()

    @override
    def fill(self, minimum_height: int | None = None) -> None:
        assert self._rendered_object is not None
        super().fill(minimum_height)
        # With a minimum height, the whole widget keeps it, not the canvas.
        self._rendered_object.fill(_MINIMUM_FILLED_HEIGHT if minimum_height is None else 0)

    @override
    def _place_enlarge_button(self, _enlarger: QEnlarger) -> None:
        assert self._rendered_object is not None
        _enlarger.place_button(self._rendered_object.header.addWidget)

    @override
    def _grow(self, *, grows: bool) -> None:
        widget = self._rendered_object
        assert widget is not None
        self._is_enlarged = grows
        if self.fills:
            return  # The canvas already takes the height that the others leave.
        if grows:
            widget.fill(widget.canvas.height())
        else:
            widget.set_canvas_height(self._view.height)

    @override
    def refresh_attribute(self, attr_name: str, value: object) -> None:
        widget = self._rendered_object
        super().refresh_attribute(attr_name, value)
        # Qt can initialize and paint the widget at once when it shows or grows. ComposeUI blocks
        # the widget's signals here, and the widget reports an error only once.
        assert widget is not None
        error = _get_error(widget.canvas)
        if error is not None and error != self._reported_error:
            self._report_failure(error)

    def _refresh_camera(
        self,
        view: GeometryView,
        widget: QGeometry,
        value: MeshCamera | CameraPreset | CameraSide | None,
    ) -> None:
        if isinstance(value, MeshCamera):
            widget.canvas.set_camera(value.position, value.focal_point, value.view_up)
        elif isinstance(value, CameraSide):
            widget.canvas.set_side(value.direction, value.view_up)
        else:
            self._show_preset(widget, value, view.up)

    def _refresh_up(self, view: GeometryView, widget: QGeometry, value: UpAxis) -> None:
        widget.canvas.set_orientation_axes(is_shown=view.orientation_axes, up=value)
        if not isinstance(view.camera, (MeshCamera, CameraSide)):
            self._show_preset(widget, view.camera, value)

    @staticmethod
    def _show_preset(widget: QGeometry, preset: CameraPreset | None, up: UpAxis) -> None:
        # The sides of ComposeUI's meshes, which have z up
        side = MeshView.preset_camera(None, preset or CameraPreset.ISO).side()
        widget.canvas.set_side(turn_up(side.direction, up), turn_up(side.view_up, up))

    def _keep_camera(self) -> None:
        assert self._rendered_object is not None
        camera = self._rendered_object.canvas.camera
        assert camera is not None  # The user moved it.
        with self.stop_refresh():
            self._view.camera = MeshCamera(
                position=camera.position, focal_point=camera.focal_point, view_up=camera.view_up
            )
        self._view.camera_changed.emit()

    def _refresh_groups(
        self,
        view: GeometryView,
        widget: QGeometry,
        value: dict[str, Collection[Face | Edge | Vertex]],
    ) -> None:
        self._show_groups(widget, value, view.shown_groups, view.other_faces)

    def _refresh_shown_groups(
        self, view: GeometryView, widget: QGeometry, value: list[str]
    ) -> None:
        self._show_groups(widget, view.groups, value, view.other_faces)

    def _refresh_other_faces(
        self, view: GeometryView, widget: QGeometry, value: OtherCells
    ) -> None:
        self._show_groups(widget, view.groups, view.shown_groups, value)

    @staticmethod
    def _refresh_labels(
        _view: GeometryView, widget: QGeometry, value: list[Label | DistanceLabel]
    ) -> None:
        widget.canvas.set_labels(value)

    @staticmethod
    def _refresh_pickable(_view: GeometryView, widget: QGeometry, value: Collection[str]) -> None:
        widget.canvas.set_pickable(
            faces="faces" in value, edges="edges" in value, vertices="vertices" in value
        )

    @staticmethod
    def _refresh_file_colors(
        _view: GeometryView,
        widget: QGeometry,
        value: bool,  # noqa: FBT001  # ComposeUI gives it by position.
    ) -> None:
        widget.canvas.set_file_colors(is_shown=value)

    @staticmethod
    def _show_groups(
        widget: QGeometry,
        groups: dict[str, Collection[Face | Edge | Vertex]],
        names: list[str],
        others: OtherCells,
    ) -> None:
        from composeui_cad.viewer import FaceGroup  # noqa: PLC0415  # Loads OpenGL.

        shown: list[FaceGroup] = []
        for index, name in enumerate(names):
            items = groups.get(name, ())
            shown.append(
                FaceGroup(
                    faces=[item for item in items if isinstance(item, Face)],
                    edges=[item for item in items if isinstance(item, Edge)],
                    vertices=[item for item in items if isinstance(item, Vertex)],
                    color=series_color(index, is_dark=False),
                    dark_color=series_color(index, is_dark=True),
                )
            )
        widget.canvas.set_groups(shown, other_opacity=_OTHER_OPACITIES[others])

    @staticmethod
    def _refresh_edges(
        view: GeometryView,
        widget: QGeometry,
        value: bool,  # noqa: FBT001  # ComposeUI gives it by position.
    ) -> None:
        widget.canvas.set_edges(is_shown=value, width=view.edge_width, color=view.edge_color)

    @staticmethod
    def _refresh_edge_width(view: GeometryView, widget: QGeometry, value: float) -> None:
        widget.canvas.set_edges(is_shown=view.edges, width=value, color=view.edge_color)

    @staticmethod
    def _refresh_edge_color(view: GeometryView, widget: QGeometry, value: str) -> None:
        widget.canvas.set_edges(is_shown=view.edges, width=view.edge_width, color=value)

    @staticmethod
    def _refresh_title(_view: GeometryView, widget: QGeometry, value: str) -> None:
        widget.title.setText(value)
        widget.canvas.setAccessibleName(value)

    @staticmethod
    def _refresh_description(_view: GeometryView, widget: QGeometry, value: str) -> None:
        widget.canvas.setAccessibleDescription(value)

    @staticmethod
    def _refresh_orientation_axes(
        view: GeometryView,
        widget: QGeometry,
        value: bool,  # noqa: FBT001  # ComposeUI gives it by position.
    ) -> None:
        widget.canvas.set_orientation_axes(is_shown=value, up=view.up)

    @staticmethod
    def _refresh_save_image_text(_view: GeometryView, widget: QGeometry, value: str) -> None:
        widget.save_image_button.setText(value)

    def _save_image(self) -> None:
        """Ask where to save the image of the view, as a PNG file, and save it."""
        widget, view = self._rendered_object, self._view
        assert widget is not None
        path, _chosen = QFileDialog.getSaveFileName(
            widget, view.save_image_text, _get_image_name(view.title), "PNG (*.png)"
        )
        if path == "":
            return
        if not path.lower().endswith(".png"):
            path += ".png"
        try:
            is_saved = widget.image().save(path)
        except RuntimeError as error:
            _LOGGER.warning("Cannot draw the image of the CAD model: %s", error)
            return
        if not is_saved:
            _LOGGER.warning("Cannot save the image of the CAD model to %s", path)

    def _refresh_height(self, _view: GeometryView, widget: QGeometry, value: int) -> None:
        if not self.fills and not self._is_enlarged:  # else the end of the enlarging takes it
            widget.set_canvas_height(value)

    def _refresh_cad_model(
        self, view: GeometryView, widget: QGeometry, value: CadModel | None
    ) -> None:
        self._model_changes += 1
        message = None
        canvas = widget.canvas
        try:
            if canvas.initialization_error is not None:
                canvas.retry_initialization()
            if canvas.rendering_error is not None:
                canvas.retry_rendering()
            if value is None:
                canvas.clear_model()
            else:
                canvas.set_model(value)
                self._refresh_camera(view, widget, view.camera)
        except RuntimeError as error:
            message = str(error)
            # The widget can keep the previous model, which is no longer the model of the view.
            with suppress(RuntimeError):
                canvas.clear_model()
        if canvas.viewer_error is not None:
            # An invalid viewer does not draw: the image of the previous model would stay.
            canvas.retry_rendering()
            message = message or canvas.viewer_error
        if message is not None:
            self._report_failure(message)
        self._reported_error = _get_error(widget.canvas)

    def _click(self, pick: Pick) -> None:
        view = self._view
        groups = tuple(name for name, faces in view.groups.items() if pick.item in faces)
        group = next((name for name in reversed(view.shown_groups) if name in groups), None)
        view.clicked.emit(GeometryPick(pick.item, pick.point, group, groups, pick.part))

    def _hover(self, pick: Pick | None) -> None:
        if pick is not None:  # else the widget hides the text
            assert self._rendered_object is not None
            self._refresh_hover_texts(self._view, self._rendered_object, self._view.hover_texts)

    @staticmethod
    def _refresh_hover_texts(
        _view: GeometryView, widget: QGeometry, value: Mapping[str, str]
    ) -> None:
        pick = widget.canvas.hovered_pick
        if pick is not None:
            name = None if pick.part is None else pick.part.name
            item = (type(pick.item).__name__.lower(), pick.item.index)
            text = write_hover_text(value, item, pick.point, name)
            widget.show_hover_text(text)

    def _report_failure(self, message: str) -> None:
        _LOGGER.warning("The view cannot show the CAD model: %s", message)
        self._reported_error = message
        model_changes = self._model_changes

        def emit() -> None:
            if self._model_changes == model_changes:
                self._view.failed.emit(message)

        # Later: a callback can set another model, and this can be a paint or the change of a field.
        self.call_on_main_thread(emit)


def _get_image_name(title: str) -> str:
    """Return a file name that any file system can hold."""
    letters = (letter if letter.isalnum() or letter in " -_" else "_" for letter in title)
    return f"{''.join(letters).strip() or 'model'}.png"


def _get_error(widget: QtCadWidget) -> str | None:
    return widget.initialization_error or widget.rendering_error


RENDERERS = {"composeui_cad.geometry": QtGeometryRenderer}
