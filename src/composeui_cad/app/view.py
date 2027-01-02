"""View of a CAD model for ComposeUI, without a toolkit."""

from __future__ import annotations

from collections.abc import Collection
from typing import TYPE_CHECKING, Literal, Optional, Union

import attrs
from composeui import (
    OMIT,
    UI_TEXT,
    CameraPreset,
    CameraSide,
    EnlargeMixin,
    MeshCamera,
    OtherCells,
    Signal,
    T,
    View,
    define_view,
)
from composeui.core.signal import SignalNoArgs

from composeui_cad import CadModel, DistanceLabel, Edge, Face, Label, Part, Vertex
from composeui_cad._up_axis import UpAxis

if TYPE_CHECKING:
    from collections.abc import Mapping

HOVER_TEXTS: Mapping[str, str] = {
    "part": "Part: {name}",
    "face": "Face: {number}",
    "edge": "Edge: {number}",
    "vertex": "Vertex: {number}",
    "point": "Point: {x}, {y}, {z}",
}


@attrs.frozen
class GeometryPick:
    """What of a model the user clicked, which ``GeometryView.clicked`` emits.

    It keeps the model in memory.
    """

    #: what the user clicked
    item: Union[Face, Edge, Vertex]
    #: the point of the model there: x, y, and z, in millimeters. ``read_step`` converts
    #: the lengths of the file
    point: tuple[float, float, float]
    #: the shown group whose color it has, or ``None``
    group: Optional[str] = None
    #: all the groups that have it, in the order of ``GeometryView.groups``
    groups: tuple[str, ...] = ()
    #: the part that has it, or the first one if several parts share it. ``None`` if no part has it
    part: Optional[Part] = None


def make_pick(
    view: GeometryView, item: Face | Edge | Vertex, point: tuple[float, float, float]
) -> GeometryPick:
    """Find the groups and the part of an item that the user clicked."""
    groups = tuple(name for name, items in view.groups.items() if item in items)
    group = next((name for name in reversed(view.shown_groups) if name in groups), None)
    return GeometryPick(item, point, group, groups, next(iter(item.list_parts()), None))


def write_hover_text(
    texts: Mapping[str, str],
    item: tuple[str, int],
    point: tuple[float, float, float],
    part_name: str | None,
) -> str:
    """Return the text of the place where the mouse rests. A part without a name has no line.

    ``item`` is the name of a line, such as "face", and a number.
    """
    name, number = item
    x, y, z = (f"{coordinate:.6g}" for coordinate in point)
    values: dict[str, dict[str, object]] = {
        name: {"number": number},
        "point": {"x": x, "y": y, "z": z},
    }
    if part_name is not None:
        values["part"] = {"name": part_name}
    return "\n".join(
        texts[name].format(**values[name])
        for name in HOVER_TEXTS
        if name in texts and name in values
    )


def _check_hover_texts(
    _view: GeometryView, _attribute: attrs.Attribute[dict[str, str]], texts: Mapping[str, str]
) -> None:
    unknown = texts.keys() - HOVER_TEXTS.keys()
    if unknown:
        msg = f"A geometry view has no text {sorted(unknown)} at the mouse"
        raise ValueError(msg)
    try:
        for name in ("face", "edge", "vertex"):
            write_hover_text(texts, (name, 0), (0.0, 0.0, 0.0), "")
    except (ValueError, LookupError, AttributeError) as error:
        msg = f"Cannot write a text at the mouse: see {dict(HOVER_TEXTS)}"
        raise ValueError(msg) from error


@define_view(renderer_key="composeui_cad.geometry")
class GeometryView(EnlargeMixin, View):
    """An interactive 3D view of a CAD model.

    The Qt backend shows it, with the ``pyside6`` extra, and the web backend, with the ``web``
    extra. The user rotates the model with the left button, moves it with the middle button, and
    zooms with the wheel. ``clicked`` emits the face that the user clicks, or the edge or the vertex
    if ``pickable`` has them. A saved study contains ``camera``, ``shown_groups``, and
    ``other_faces``, not the model, ``groups``, nor ``labels``.

    With Qt, the view works on Linux, on Wayland and on X11, and on Windows with the driver of the
    graphics card. On the web, the browser draws the model, and needs WebGL 2. ``failed`` tells when
    the view cannot show the model.
    """

    can_fill = True

    title: str = attrs.field(default="", metadata={UI_TEXT: True})
    #: what the model shows, for a screen reader
    description: str = attrs.field(default="", metadata={UI_TEXT: True})
    #: the model shown; ``None`` leaves the view empty
    cad_model: Optional[CadModel] = attrs.field(default=None, metadata={OMIT: True})
    #: the faces, edges, and vertices of each group, by its name, for example ``Part.faces``. Those
    #: of another model than ``cad_model`` are ignored, but keep their model in memory: set the
    #: groups again with a new model
    groups: dict[str, Collection[Union[Face, Edge, Vertex]]] = attrs.field(
        factory=dict[str, Collection[Union[Face, Edge, Vertex]]], metadata={OMIT: True}
    )
    #: the names of the groups shown, each in its color; empty: the whole model, in the colors
    #: that ``file_colors`` gives. A name that ``groups`` does not have shows nothing. An item of
    #: several has the last one's color. While they have edges or vertices but no face, the faces
    #: keep their colors
    shown_groups: list[str] = attrs.field(factory=list[str])
    #: how the faces in none of the shown groups are drawn. It has no effect while no group is
    #: shown, or while the shown groups have edges or vertices but no face
    other_faces: OtherCells = attrs.field(default=OtherCells.TRANSPARENT)
    #: texts over the model, each with a line to what it names, and the lines of distances. A label
    #: on an item of another model than ``cad_model`` is ignored, but keeps its model in memory: set
    #: the labels again with a new model. The web backend does not show them yet
    labels: list[Union[Label, DistanceLabel]] = attrs.field(
        factory=list[Union[Label, DistanceLabel]], metadata={OMIT: True}
    )
    #: what the user can click: "faces", "edges", and "vertices". A vertex wins over an edge, and an
    #: edge over a face, when it is within 5 pixels of the mouse. What a face hides cannot be
    #: clicked, nor an edge where the surface continues smoothly, such as the line where a cylinder
    #: closes
    pickable: Collection[Literal["faces", "edges", "vertices"]] = attrs.field(
        default=("faces",),
        validator=attrs.validators.deep_iterable(
            attrs.validators.in_(("faces", "edges", "vertices"))
        ),
        metadata={OMIT: True},
    )
    #: ``True`` draws the model in the colors of its file, while no shown group colors the faces. A
    #: face without a color in the file, or ``False``, has the color of the view
    file_colors: bool = attrs.field(default=True, metadata={OMIT: True})
    #: the axis of the model that points up: "x", "y", or "z". It applies when ``camera`` is
    #: ``None`` or a preset, and to a click on an axis. The user always turns the model around it.
    #: It does not change the model or its points
    up: UpAxis = attrs.field(
        default="z", validator=attrs.validators.in_(("x", "y", "z")), metadata={OMIT: True}
    )
    #: ``None`` fits the model from the right, the front, and the top. These are +x, -y, and +z with
    #: z up, +x, +z, and +y with y up, and +y, -z, and +x with x up. A preset or a ``CameraSide``
    #: fits it from its side; a ``MeshCamera`` stays where it is, also for a new model
    camera: Union[MeshCamera, CameraPreset, CameraSide, None] = attrs.field(default=None)
    #: ``True`` draws the edges of the faces, except between two that continue each other smoothly
    edges: bool = attrs.field(default=True, metadata={OMIT: True})
    #: the width of the edges on the screen, in pixels
    edge_width: float = attrs.field(
        default=1.0, converter=float, validator=attrs.validators.gt(0.0), metadata={OMIT: True}
    )
    #: the color of the edges, as #rrggbb, in both themes
    edge_color: str = attrs.field(
        default="#404040",
        validator=attrs.validators.matches_re(r"#[0-9a-fA-F]{6}"),
        metadata={OMIT: True},
    )
    #: ``True`` shows the axes in the top right corner. A click on an end of one looks from it
    orientation_axes: bool = attrs.field(default=False, metadata={OMIT: True})
    #: the text of the button that saves the view's image
    save_image_text: str = attrs.field(default=T("Save Image"), metadata={UI_TEXT: True})
    #: the text that shows where the mouse rests, by line: "part", with ``{name}``, "face", "edge",
    #: and "vertex", with ``{number}``, and "point", with ``{x}``, ``{y}``, and ``{z}``. The line of
    #: a part without a name does not show. A line left out does not show, and an empty dict shows
    #: nothing. Another line or placeholder raises a ``ValueError``
    hover_texts: dict[str, str] = attrs.field(
        factory=lambda: dict(HOVER_TEXTS),
        validator=_check_hover_texts,
        metadata={UI_TEXT: True},
    )
    #: the height in pixels, unless the view fills its column
    height: int = attrs.field(default=400, validator=attrs.validators.ge(1), metadata={OMIT: True})
    #: the user moved the camera; ``camera`` already holds the new one
    camera_changed: SignalNoArgs = attrs.Factory(SignalNoArgs)
    #: the user clicked an item of ``pickable`` without a drag, or pressed Enter, which picks at the
    #: center
    clicked: Signal[GeometryPick] = attrs.Factory(Signal[GeometryPick])
    #: the view cannot show the model; it emits the reason. With Qt, the view is then empty. In a
    #: browser, it shows a message and ``description``. A new ``cad_model`` tries again.
    #: It does not emit for a model that is already replaced
    failed: Signal[str] = attrs.Factory(Signal[str])

    def fit_camera(self) -> None:
        """Fit the model again, from the side that the user's camera looks from.

        Call it after a new model to show all of it. Without a ``MeshCamera``, the view fits the
        model already.
        """
        if isinstance(self.camera, MeshCamera):
            self.camera = self.camera.side()
