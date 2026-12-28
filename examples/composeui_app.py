"""Display a STEP file in a ComposeUI application, without freezing the window."""

from __future__ import annotations

from pathlib import Path

import attrs
import composeui as cui

from composeui_cad import CadModel, read_step
from composeui_cad.app import GeometryView

STEP_FILES = Path(__file__).resolve().parents[1] / "tests/data/step"


def load(_job: cui.Job[CadModel], path: Path) -> CadModel:
    """Read the file on the thread of the job."""
    return read_step(path)


@cui.define_view
class AppView(cui.MainView):
    """The buttons that load a file, the CAD model, and a status."""

    app_title = "CAD viewer"

    screw: cui.ButtonView = cui.child(cui.ButtonView, text="Screw")
    linkrods: cui.ButtonView = cui.child(cui.ButtonView, text="Linkrods")
    geometry: GeometryView = attrs.field(default=cui.child(GeometryView), metadata={cui.FILL: True})
    status: cui.LabelView = cui.child(cui.LabelView, text="Click a button to load a file")

    def __attrs_post_init__(self) -> None:
        """Connect the views."""
        super().__attrs_post_init__()
        self.loader = self.build_task(load)
        self.loader.finished.connect(self.show_model)
        self.loader.failed.connect(self.show_error)
        self.screw.clicked.connect(lambda: self.loader.start_latest(STEP_FILES / "screw.step"))
        self.linkrods.clicked.connect(
            lambda: self.loader.start_latest(STEP_FILES / "linkrods.step")
        )
        self.geometry.selection_changed.connect(self.show_selection)
        self.geometry.failed.connect(self.show_message)

    def show_model(self, cad_model: CadModel) -> None:
        """Display the model that the task read."""
        self.geometry.cad_model = cad_model
        self.status.text = "Right-click the model to select it"

    def show_error(self, error: Exception) -> None:
        """Show why the file cannot be read."""
        self.show_message(str(error))

    def show_message(self, message: str) -> None:
        """Show a message under the model."""
        self.status.text = message

    def show_selection(self, is_selected: bool) -> None:
        """Say whether the user selected the model."""
        self.status.text = "Selected" if is_selected else "Not selected"


if __name__ == "__main__":
    cui.run(build_main_view=AppView, default_backend=cui.RendererType.QT)
