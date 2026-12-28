"""Display STEP files in a ComposeUI application, without freezing the window.

`make download-step-examples` adds more files to the list, including assemblies.
"""

from __future__ import annotations

from pathlib import Path

import attrs
import composeui as cui

from composeui_cad import CadModel, read_step
from composeui_cad.app import GeometryPick, GeometryView

ROOT = Path(__file__).resolve().parents[1]
STEP_FILES = [
    ROOT / "tests/data/step/screw.step",
    ROOT / "tests/data/step/linkrods.step",
    *sorted((ROOT / "vendors/step-examples").glob("*.stp")),
]


def load(_job: cui.Job[CadModel], path: Path) -> CadModel:
    """Read the file on the thread of the job."""
    return read_step(path)


@cui.define_view
class AppView(cui.MainView):
    """The list of the files, the CAD model, and a status."""

    app_title = "CAD viewer"
    has_file_menu = False  # The application has nothing to save.

    file: cui.ComboBoxView[str] = cui.child(
        cui.ComboBoxView[str], values={path.stem: path.name for path in STEP_FILES}
    )
    side: cui.ComboBoxView[cui.CameraPreset] = cui.child(
        cui.ComboBoxView[cui.CameraPreset],
        values={
            "Iso": cui.CameraPreset.ISO,
            "Front": cui.CameraPreset.FRONT,
            "Top": cui.CameraPreset.TOP,
        },
        value=cui.CameraPreset.ISO,
    )
    # Files do not say which axis points up: moon_buggy_asm, for example, has y up.
    up: cui.ComboBoxView[str] = cui.child(
        cui.ComboBoxView[str], values={"Z up": "z", "Y up": "y"}, value="z"
    )
    geometry: GeometryView = attrs.field(
        default=cui.child(GeometryView, orientation_axes=True, can_enlarge=True),
        metadata={cui.FILL: True},
    )
    # The parts of the model, by number: several can have the same name.
    part: cui.ComboBoxView[int] = cui.child(cui.ComboBoxView[int], values={})
    status: cui.LabelView = cui.child(cui.LabelView, text="Choose a file")

    def __attrs_post_init__(self) -> None:
        """Connect the views."""
        super().__attrs_post_init__()
        self.loader = self.build_task(load)
        self.loader.finished.connect(self.show_model)
        self.loader.failed.connect(self.show_error)
        self.file.value_changed.connect(self.load_file)
        self.side.value_changed.connect(self.look_from)
        self.up.value_changed.connect(self.turn_up)
        self.part.value_changed.connect(self.show_part)
        self.geometry.clicked.connect(self.show_face)
        self.geometry.failed.connect(self.show_message)

    def load_file(self, name: str | None) -> None:
        """Read the chosen file. A new choice drops the result of the current read."""
        for path in STEP_FILES:
            if path.name == name:
                self.show_message(f"Loading {name}...")
                self.loader.start_latest(path)

    def show_model(self, cad_model: CadModel) -> None:
        """Display the model that the task read."""
        self.show_message("Click a face to color it")
        if cad_model.missing_shapes:
            missing = ", ".join(f"{kind} ({n})" for kind, n in cad_model.missing_shapes.items())
            self.show_message(f"The model is incomplete. Missing shapes: {missing}")
        self.show_parts(cad_model)
        self.geometry.shown_groups = []
        self.geometry.fit_camera()  # The camera of the user stays for a new model.
        self.geometry.cad_model = cad_model
        self.geometry.title = str(self.file.value)

    def show_error(self, error: Exception) -> None:
        """Show why the file cannot be read, and let the user choose it again."""
        self.file.value = None
        self.geometry.cad_model = None
        self.part.values = {}
        self.show_message(str(error))

    def show_message(self, message: str) -> None:
        """Show a message under the model."""
        self.status.text = message

    def look_from(self, preset: cui.CameraPreset | None) -> None:
        """Fit the model from the chosen side."""
        self.geometry.camera = preset

    def turn_up(self, axis: str | None) -> None:
        """Fit the model with another axis up, also after the user moved the camera."""
        self.geometry.up = "y" if axis == "y" else "z"
        self.geometry.camera = self.side.value

    def show_parts(self, cad_model: CadModel) -> None:
        """List the parts of the model."""
        self.part.value = None
        self.part.values = {
            f"{number}: {part.name or 'without a name'}": number
            for number, part in enumerate(cad_model.parts)
        }

    def show_part(self, number: int | None) -> None:
        """Color the chosen part, and see through the others."""
        cad_model = self.geometry.cad_model
        if number is None or cad_model is None:
            return
        part = cad_model.parts[number]
        self.geometry.groups = {"part": list(part.faces)}
        self.geometry.shown_groups = ["part"]
        self.show_message(" / ".join([*part.path, part.name or "Part without a name"]))

    def show_face(self, pick: GeometryPick) -> None:
        """Color the face that the user clicked."""
        self.part.value = None  # The list no longer says what has a color.
        self.geometry.groups = {"clicked": [pick.face]}
        self.geometry.shown_groups = ["clicked"]
        self.show_message(f"Face {pick.face} of part {pick.part}")


if __name__ == "__main__":
    cui.run(build_main_view=AppView, default_backend=cui.RendererType.QT)
