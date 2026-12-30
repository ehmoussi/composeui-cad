"""View of a CAD model for ComposeUI, without a toolkit."""

from __future__ import annotations

from collections.abc import Collection
from typing import TYPE_CHECKING, Optional, Union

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

from composeui_cad import CadModel, Face, Part
from composeui_cad._up_axis import UpAxis

if TYPE_CHECKING:
    from collections.abc import Mapping

HOVER_TEXTS: Mapping[str, str] = {
    "part": "Part: {name}",
    "face": "Face: {number}",
    "point": "Point: {x}, {y}, {z}",
}


@attrs.frozen
class GeometryPick:
    """What of a model the user clicked, which ``GeometryView.clicked`` emits.

    It keeps the model in memory.
    """

    #: what the user clicked
    item: Face
    #: the point of the model there: x, y, and z, in millimeters. ``read_step`` converts
    #: the lengths of the file
    point: tuple[float, float, float]
    #: the shown group whose color the face has, or ``None``
    group: Optional[str] = None
    #: all the groups that have the face, in the order of ``GeometryView.groups``
    groups: tuple[str, ...] = ()
    #: the part that has it, or the first one if several parts share it. ``None`` if no part has it
    part: Optional[Part] = None


def write_hover_text(
    texts: Mapping[str, str],
    face_number: int,
    point: tuple[float, float, float],
    part_name: str | None,
) -> str:
    """Return the text of the place where the mouse rests. A part without a name has no line."""
    x, y, z = (f"{coordinate:.6g}" for coordinate in point)
    values: dict[str, dict[str, object]] = {
        "face": {"number": face_number},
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
        write_hover_text(texts, 0, (0.0, 0.0, 0.0), "")
    except (ValueError, LookupError, AttributeError) as error:
        msg = f"Cannot write a text at the mouse: see {dict(HOVER_TEXTS)}"
        raise ValueError(msg) from error


@define_view(renderer_key="composeui_cad.geometry")
class GeometryView(EnlargeMixin, View):
    """An interactive 3D view of a CAD model.

    Only the Qt backend shows it, with the ``pyside6`` extra. The user rotates the model with the
    left button, moves it with the middle button, and zooms with the wheel. ``clicked`` emits the
    face that the user clicks. A saved study contains ``camera``,
    ``shown_groups``, and ``other_faces``, not the model nor ``groups``.

    The view works on Linux, on Wayland and on X11, and on Windows with the driver of the graphics
    card. ``failed`` tells when the view cannot show the model.
    """

    can_fill = True

    title: str = attrs.field(default="", metadata={UI_TEXT: True})
    #: what the model shows, for a screen reader
    description: str = attrs.field(default="", metadata={UI_TEXT: True})
    #: the model shown; ``None`` leaves the view empty
    cad_model: Optional[CadModel] = attrs.field(default=None, metadata={OMIT: True})
    #: the faces of each group, by its name, for example ``Part.faces``. Those of another model than
    #: ``cad_model`` are ignored, but keep their model in memory: set the groups again with a new
    #: model
    groups: dict[str, Collection[Face]] = attrs.field(
        factory=dict[str, Collection[Face]], metadata={OMIT: True}
    )
    #: the names of the groups shown, each in its color; empty: the whole model, in the colors
    #: that ``file_colors`` gives. A name that ``groups`` does not have shows nothing. A face of
    #: several has the last one's color
    shown_groups: list[str] = attrs.field(factory=list[str])
    #: how the faces in none of the shown groups are drawn, while groups are shown
    other_faces: OtherCells = attrs.field(default=OtherCells.TRANSPARENT)
    #: ``True`` draws the model in the colors of its file, while no group is shown. A face without a
    #: color in the file, or ``False``, has the color of the view
    file_colors: bool = attrs.field(default=True, metadata={OMIT: True})
    #: the axis of the model that points up: "x", "y", or "z". It applies when ``camera`` is
    #: ``None`` or a preset, and to a click on an axis. It does not change the model or its points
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
    #: the text that shows where the mouse rests, by line: "part", with ``{name}``, "face", with
    #: ``{number}``, and "point", with ``{x}``, ``{y}``, and ``{z}``. The line of a part without a
    #: name does not show. A line left out does not show, and an empty dict shows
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
    #: the user clicked a face without a drag, or pressed Enter, which picks at the center
    clicked: Signal[GeometryPick] = attrs.Factory(Signal[GeometryPick])
    #: the view cannot show the model; it emits the reason. The view is then empty. A new
    #: ``cad_model`` tries again.
    #: It does not emit for a model that is already replaced
    failed: Signal[str] = attrs.Factory(Signal[str])

    def fit_camera(self) -> None:
        """Fit the model again, from the side that the user's camera looks from.

        Call it after a new model to show all of it. Without a ``MeshCamera``, the view fits the
        model already.
        """
        if isinstance(self.camera, MeshCamera):
            self.camera = self.camera.side()
