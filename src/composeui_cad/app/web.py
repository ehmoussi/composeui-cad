"""Web renderer of the view. Its scripts, in ``static``, draw in the browser."""

from __future__ import annotations

import functools
import json
import logging
import math
import secrets
from itertools import chain
from pathlib import Path
from typing import TYPE_CHECKING, ClassVar, Optional, Union, cast

from composeui import CameraPreset, CameraSide, MeshCamera, MeshView, OtherCells, T
from composeui.core.chartcolors import series_color
from composeui.webcore.markup import Html
from composeui.webcore.pagefiles import WebFiles
from composeui.webcore.webrenderer import (
    OutdatedDataError,
    UnknownPlaceError,
    UnsupportedEventError,
    WebRenderer,
    is_index,
)
from typing_extensions import override

from composeui_cad import DistanceLabel
from composeui_cad._display_data import encode_groups, encode_model, name_model
from composeui_cad._labels import make_mark
from composeui_cad._up_axis import turn_up
from composeui_cad.app.view import make_pick, write_hover_text

if TYPE_CHECKING:
    from collections.abc import Callable, Collection, Mapping, Sequence

    from markupsafe import Markup

    from composeui_cad import CadModel, Edge, Face, Label, Vertex
    from composeui_cad.app.view import GeometryView

# Of a light and of a dark background, as in the Qt widget
_MODEL_COLORS = ("#3a6ea5", "#5b8fd0")
_OTHER_COLORS = ("#a0a0a0", "#707070")
_OTHER_OPACITIES = {OtherCells.HIDDEN: 0.0, OtherCells.TRANSPARENT: 0.2, OtherCells.SHOWN: 1.0}
_AXIS_COLORS = ("#f87171", "#4ade80", "#60a5fa")
_VIEW_ANGLE = 30.0
# The share of its color that a face keeps when it turns away from the light, and the place of the
# lamp from the camera
_AMBIENT, _LAMP = 0.4, (-0.4, 0.6, 1.0)
_MAX_MOVE_DIGITS = 9
_NO_MODEL_TEXT = T("This browser cannot show the 3D view.")
_FAILURES = {
    "webgl": "The browser cannot draw in 3D: it has no WebGL 2",
    "data": "The browser cannot load the CAD model",
}
_LOGGER = logging.getLogger(__name__)

_Vector = tuple[float, float, float]


class WebGeometryRenderer(WebRenderer["GeometryView"]):
    """Show a ``GeometryView`` in a browser.

    The page receives the style, the camera, and the names of the data as JSON. Its script asks for
    the data only when their name changes, so a move of the camera does not send the model again.
    """

    _role = "geometry"
    is_labelable = False
    page_files: ClassVar[Optional[WebFiles]] = WebFiles(
        folder=Path(__file__).parent / "static",
        scripts=("labels.js", "geometry.js"),
        stylesheets=("geometry.css",),
    )

    def __init__(self, view: GeometryView) -> None:
        """Draw the fragment again when an attribute of ``view`` that it shows changes."""
        super().__init__(view)
        # The names of the groups and of the labels that the page shows, once it needs them
        self._names: dict[str, str] = {}
        # The page's last move of the camera that the view has, by the page's number
        self._move = 0
        # The model that the page could not show, by its name, and why
        self._failure: tuple[str, str] | None = None
        self._refresh_dispatcher.update(
            {
                "cad_model": self._change_model,
                "groups": self._change_groups,
                "shown_groups": self._change_groups,
                "labels": self._change_labels,
            }
        )
        self._refresh_dispatcher.update(
            dict.fromkeys(
                (
                    "pickable",
                    "other_faces",
                    "file_colors",
                    "up",
                    "camera",
                    "edges",
                    "edge_width",
                    "edge_color",
                    "title",
                    "description",
                    "orientation_axes",
                    "save_image_text",
                    "hover_texts",
                    "height",
                ),
                self._mark_dirty,
            )
        )

    def _change_model(self, view: GeometryView, rendered_object: str, value: object) -> None:
        self._failure = None  # The page tries again, also with the same model.
        self._names.clear()  # The page shows only the items of this model.
        self._mark_dirty(view, rendered_object, value)

    def _change_groups(self, view: GeometryView, rendered_object: str, value: object) -> None:
        self._names.pop("groups", None)
        self._mark_dirty(view, rendered_object, value)

    def _change_labels(self, view: GeometryView, rendered_object: str, value: object) -> None:
        self._names.pop("labels", None)
        self._mark_dirty(view, rendered_object, value)

    def _name_data(self, name: str) -> str | None:
        """Return the name of the groups or of the labels, or nothing if the page needs none."""
        view = self._view
        if view.cad_model is None or not (view.shown_groups if name == "groups" else view.labels):
            return None
        return self._names.setdefault(name, secrets.token_hex(8))

    @override
    def to_html(self, *, oob: bool = False) -> Markup:
        view = self._view
        title = str(view.title)
        return Html(
            '<figure {root} class="flex w-full flex-col gap-2">'
            '<div class="flex w-full items-center gap-2">'
            '<figcaption class="min-w-0 flex-1">{title}</figcaption>'
            '<button type="button" class="btn btn-ghost btn-xs" data-geometry-save{disabled}>'
            "{save_image_text}</button>{enlarge}</div>"
            '<div data-geometry="{spec}" data-widget="{widget}" data-enlarge-body role="region"'
            ' aria-label="{label}" aria-describedby="{widget}-description" tabindex="0"'
            ' class="bg-base-100" style="height: {height}px; position: relative; width: 100%">'
            '</div><p id="{widget}-description" class="sr-only">{description}</p>'
            '<p role="status" data-geometry-failure hidden>{failure}</p></figure>'
        ).format(
            root=self._root_attributes(oob=oob),
            title=title,
            disabled=Html("") if self.is_enabled else Html(" disabled"),
            save_image_text=view.save_image_text,
            enlarge=self._enlarge_html(),
            spec=json.dumps(self._describe(), allow_nan=False, separators=(",", ":")),
            widget=self.widget_id,
            label=title or "CAD",
            height=view.height,
            description=view.description,
            failure=view.tr(_NO_MODEL_TEXT),
        )

    def _describe(self) -> dict[str, object]:
        """Return all that the script needs but the data."""
        view = self._view
        model = view.cad_model
        return {
            "model": None if model is None else name_model(model),
            "groups": self._name_data("groups"),
            "labels": self._name_data("labels"),
            "group_colors": [
                (series_color(place, is_dark=False), series_color(place, is_dark=True))
                for place in range(len(view.shown_groups))
            ],
            "model_colors": _MODEL_COLORS,
            "other_colors": _OTHER_COLORS,
            "other_opacity": _OTHER_OPACITIES[view.other_faces],
            "file_colors": view.file_colors,
            "edges": view.edges,
            "edge_width": view.edge_width,
            "edge_color": view.edge_color,
            "pickable": list(view.pickable),
            "hover_texts": view.hover_texts,
            "title": view.title,
            "angle": _VIEW_ANGLE,
            "ambient": _AMBIENT,
            "lamp": _LAMP,
            "axis_colors": _AXIS_COLORS if view.orientation_axes else None,
            "up": turn_up((0.0, 0.0, 1.0), view.up),
            "back": turn_up((0.0, 1.0, 0.0), view.up),
            "camera": self._describe_camera(),
            "move": self._move,
            "enabled": self.is_enabled,
        }

    def _describe_camera(self) -> dict[str, Sequence[float]]:
        """Return the place of the camera, or the side from which the script fits the model."""
        camera, up = self._view.camera, self._view.up
        if isinstance(camera, MeshCamera):
            return {
                "position": camera.position,
                "focal_point": camera.focal_point,
                "view_up": camera.view_up,
            }
        if isinstance(camera, CameraSide):
            return {"direction": camera.direction, "view_up": camera.view_up}
        side = MeshView.preset_camera(None, camera or CameraPreset.ISO).side()
        return {"direction": turn_up(side.direction, up), "view_up": turn_up(side.view_up, up)}

    @override
    def data_at(self, name: str, version: str) -> Callable[[], bytes] | None:
        view = self._view
        if name == "model":
            return functools.partial(encode_model, self._get_model(version))
        if name not in {"groups", "labels"}:
            return None
        if view.cad_model is None or self._name_data(name) != version:
            raise OutdatedDataError
        if name == "labels":
            return functools.partial(_encode_labels, view.cad_model, tuple(view.labels))
        groups = [tuple(view.groups.get(group, ())) for group in view.shown_groups]
        return functools.partial(encode_groups, view.cad_model, groups)

    def _get_model(self, name: str | None) -> CadModel:
        """Return the model of the view, if it is still the one that the page shows."""
        model = self._view.cad_model
        if model is None or name_model(model) != name:
            raise OutdatedDataError
        return model

    @override
    def text_at(self, query: Mapping[str, str]) -> Callable[[], str]:
        model = self._get_model(query.get("model"))
        item, point = _read_place(model, self._view.pickable, query)
        texts = dict(self._view.hover_texts)

        def write() -> str:
            part = next(iter(item.list_parts()), None)
            name = None if part is None else part.name
            return write_hover_text(texts, (type(item).__name__.lower(), item.index), point, name)

        return write

    @override
    def dispatch(self, event: str, form: Mapping[str, str]) -> None:
        if event == "click":
            self._click(form)
        elif event == "camera":
            self._keep_camera(form)
        elif event == "failed":
            self._report_failure(form)
        else:
            super().dispatch(event, form)

    def _click(self, form: Mapping[str, str]) -> None:
        try:
            model = self._get_model(form.get("model"))
            item, point = _read_place(model, self._view.pickable, form)
        except OutdatedDataError:
            return  # The user clicked a model that the view no longer shows.
        except UnknownPlaceError:
            raise UnsupportedEventError(self, "click") from None
        self._view.clicked.emit(make_pick(self._view, item, point))

    def _keep_camera(self, form: Mapping[str, str]) -> None:
        move = form.get("move", "")
        try:
            camera = MeshCamera(
                position=_read_vector(form, "position"),
                focal_point=_read_vector(form, "focal_point"),
                view_up=_read_vector(form, "view_up"),
            )
        except ValueError:
            raise UnsupportedEventError(self, "camera") from None
        if not is_index(move) or len(move) > _MAX_MOVE_DIGITS:
            raise UnsupportedEventError(self, "camera")
        try:
            self._get_model(form.get("model"))
        except OutdatedDataError:
            return  # The camera of the new model counts, as in the Qt view.
        self._move = int(move)
        with self.stop_refresh():  # The page shows it already.
            self._view.camera = camera
        self._view.camera_changed.emit()

    def _report_failure(self, form: Mapping[str, str]) -> None:
        reason = form.get("reason", "")
        if reason not in _FAILURES:
            raise UnsupportedEventError(self, "failed")
        try:
            self._get_model(form.get("model"))
        except OutdatedDataError:
            return
        failure = (form["model"], reason)
        if failure == self._failure:
            return  # The same page again, or another one of the same session
        self._failure = failure
        _LOGGER.warning("The view cannot show the CAD model: %s", _FAILURES[reason])
        self._view.failed.emit(_FAILURES[reason])


def _encode_labels(model: CadModel, labels: Sequence[Label | DistanceLabel]) -> bytes:
    """Return the texts with their points, without those on an item of another model."""
    marks = [
        mark
        for label in labels
        if isinstance(label, DistanceLabel)
        or isinstance(label.at, tuple)
        or label.at.model is model
        if (mark := make_mark(label)) is not None
    ]
    return json.dumps(
        [
            {
                "text": mark.text,
                "points": mark.points,
                "color": mark.color,
                "isDistance": mark.is_distance,
            }
            for mark in marks
            # JSON has no number for the others, which no camera sees.
            if all(map(math.isfinite, chain.from_iterable(mark.points)))
        ]
    ).encode()


def _read_vector(form: Mapping[str, str], name: str) -> _Vector:
    numbers = [float(number) for number in form.get(name, "").split(",")]
    if len(numbers) != 3 or not all(map(math.isfinite, numbers)):  # noqa: PLR2004  # x, y, and z
        msg = f"{name} is not a vector"
        raise ValueError(msg)
    return cast("_Vector", tuple(numbers))


def _read_place(
    model: CadModel, pickable: Collection[str], form: Mapping[str, str]
) -> tuple[Union[Face, Edge, Vertex], _Vector]:
    """Return the item that the page names, and the point. The page can send anything."""
    lists: dict[str, tuple[str, Callable[[], Sequence[Union[Face, Edge, Vertex]]]]] = {
        "face": ("faces", lambda: model.faces),
        "edge": ("edges", model.list_edges),
        "vertex": ("vertices", model.list_vertices),
    }
    kind, number = form.get("kind", ""), form.get("number", "")
    try:
        name, list_items = lists[kind]
        if name not in pickable or not is_index(number):
            raise UnknownPlaceError(number)
        return list_items()[int(number)], _read_vector(form, "point")
    except (LookupError, ValueError):
        raise UnknownPlaceError(number) from None


RENDERERS = {"composeui_cad.geometry": WebGeometryRenderer}
