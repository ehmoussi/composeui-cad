"""View of a CAD model for ComposeUI, without a toolkit."""

from __future__ import annotations

from typing import Optional, Union

import attrs
from composeui import (
    OMIT,
    UI_TEXT,
    CameraPreset,
    CameraSide,
    EnlargeMixin,
    MeshCamera,
    Signal,
    T,
    View,
    define_view,
)
from composeui.core.signal import SignalNoArgs

from composeui_cad import CadModel


@define_view(renderer_key="composeui_cad.geometry")
class GeometryView(EnlargeMixin, View):
    """An interactive 3D view of a CAD model.

    Only the Qt backend shows it, with the ``pyside6`` extra. The user rotates the model with the
    left button, moves it with the middle button, zooms with the wheel, and selects the whole model
    with the right button. A saved study does not contain the model.

    The viewer needs an EGL context from Qt, so the view works on Linux only, on Wayland and on
    X11. ``failed`` tells when the view cannot show the model.
    """

    can_fill = True

    title: str = attrs.field(default="", metadata={UI_TEXT: True})
    #: what the model shows, for a screen reader
    description: str = attrs.field(default="", metadata={UI_TEXT: True})
    #: the model shown; ``None`` leaves the view empty
    cad_model: Optional[CadModel] = attrs.field(default=None, metadata={OMIT: True})
    #: whether the user selected the model; a new model is not selected. Read it only: a value set
    #: by code does not change the view
    is_selected: bool = attrs.field(
        default=False, metadata={OMIT: True}, on_setattr=attrs.setters.NO_OP
    )
    #: ``None`` fits the model, from +x, -y, and +z; a preset or a ``CameraSide`` fits it from its
    #: side; a ``MeshCamera`` stays where it is, also for a new model
    camera: Union[MeshCamera, CameraPreset, CameraSide, None] = attrs.field(default=None)
    #: ``True`` draws the edges of the faces, except between two that continue each other smoothly
    edges: bool = attrs.field(default=True, metadata={OMIT: True})
    #: the width of the edges on the screen, in pixels
    edge_width: float = attrs.field(
        default=1.0, converter=float, validator=attrs.validators.gt(0), metadata={OMIT: True}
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
    #: the height in pixels, unless the view fills its column
    height: int = attrs.field(default=400, validator=attrs.validators.ge(1), metadata={OMIT: True})
    #: the user moved the camera; ``camera`` already holds the new one
    camera_changed: SignalNoArgs = attrs.Factory(SignalNoArgs)
    #: the model on the screen became selected or not; not emitted when code changes ``cad_model``
    selection_changed: Signal[bool] = attrs.Factory(Signal[bool])
    #: the view cannot show the model; it emits the reason. A new ``cad_model`` tries again.
    #: It does not emit for a model that is already replaced
    failed: Signal[str] = attrs.Factory(Signal[str])

    def fit_camera(self) -> None:
        """Fit the model again, from the side that the user's camera looks from.

        Call it after a new model to show all of it. Without a ``MeshCamera``, the view fits the
        model already.
        """
        if isinstance(self.camera, MeshCamera):
            self.camera = self.camera.side()
