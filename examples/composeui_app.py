"""Display STEP files in a ComposeUI application, without freezing the window.

`make download-step-examples` adds more files to the list, including assemblies.
"""

from __future__ import annotations

import tempfile
from collections import defaultdict
from pathlib import Path
from typing import TYPE_CHECKING

import attrs
import composeui as cui
from typing_extensions import override

import composeui_cad as cad

if TYPE_CHECKING:
    from collections.abc import Sequence

AS_READ, FUSED, SPLIT = "read", "fused", "split"

ROOT = Path(__file__).resolve().parents[1]
STEP_FILES = [
    ROOT / "examples/shaft_support.step",
    ROOT / "tests/data/step/screw.step",
    ROOT / "tests/data/step/linkrods.step",
    *sorted((ROOT / "vendors/step-examples").glob("*.stp")),
]


@attrs.frozen
class Result:
    """The model of the file, and the one to show, with its wrong parts and how it was made."""

    read: cad.CadModel
    shown: cad.CadModel
    invalid_parts: Sequence[cad.Part]
    change: str


def fuse_by_color(model: cad.CadModel) -> cad.CadModel:
    """Make one part of the parts that touch each other and have the same color."""
    groups: defaultdict[str, list[cad.Part]] = defaultdict(list)
    for part in model.parts:
        groups[part.color or "no color"].append(part)
    return cad.fuse_parts(model, groups)


def make_model(job: cui.Job[Result], source: Path | cad.CadModel, change: str) -> Result:
    """Read the file or change its model, on the thread of the job."""
    read = cad.read_step(source) if isinstance(source, Path) else source
    if change == AS_READ:
        return Result(read, read, [], change)
    shown = fuse_by_color(read) if change == FUSED else cad.split_parts(read)
    job.raise_if_canceled()  # A new choice does not wait for the check of this one.
    return Result(read, shown, cad.find_invalid_parts(shown), change)


def measure_parts(job: cui.Job[str], parts: Sequence[cad.Part]) -> str:
    """Describe the area and the volume of the parts, on the thread of the job.

    A measure waits for the current operation, so it would block the window on its thread.
    """
    area = 0.0
    volumes: list[float | None] = []
    measured: set[cad.Face] = set()  # Two parts can share a face.
    for part in parts:
        job.raise_if_canceled()
        faces = set(part.faces) - measured
        measured |= faces
        area += cad.measure_area(faces)
        volumes.append(cad.measure_volume(part))
    text = f"Area: {area:,.1f} mm²"
    if None not in volumes:
        text += f". Volume: {sum(filter(None, volumes)):,.1f} mm³"
    return text


def make_step_file(cad_model: cad.CadModel) -> bytes:
    """Return the content of the STEP file of a model, on the thread of the job."""
    with tempfile.TemporaryDirectory() as directory:
        path = Path(directory) / "model.step"
        cad.write_step(cad_model, path)
        return path.read_bytes()


def make_nodes(assemblies: Sequence[cad.Assembly], parts: Sequence[cad.Part]) -> list[cui.TreeNode]:
    """Return the tree of these assemblies and parts. The key of a node finds its object again."""
    nodes: list[cui.TreeNode] = []
    for assembly in assemblies:
        children = make_nodes(assembly.assemblies, assembly.parts)
        if children:  # A fusion can leave an assembly empty.
            name = assembly.name or "Assembly without a name"
            nodes.append(cui.TreeNode(name, children, key=assembly.key))
    # Several parts can have the same key after a change, so a part gives its number.
    nodes += [
        cui.TreeNode(f"{part.index}: {part.name or 'Part without a name'}", key=str(part.index))
        for part in parts
    ]
    return nodes


def list_assembly_paths(
    nodes: Sequence[cui.TreeNode], above: cui.TreePath = ()
) -> list[cui.TreePath]:
    """Return the places in the tree of the nodes that contain others."""
    paths: list[cui.TreePath] = []
    for node in nodes:
        if node.children:
            path = (*above, node.key)
            paths += [path, *list_assembly_paths(node.children, path)]
    return paths


def find_node(part: cad.Part) -> cui.TreePath:
    """Return the place of a part in the tree."""
    path = [str(part.index)]
    assembly = part.assembly
    while assembly is not None:
        path.insert(0, assembly.key)
        assembly = assembly.parent
    return tuple(path)


def find_parts(model: cad.CadModel, node: cui.TreePath) -> Sequence[cad.Part]:
    """Return the parts of a node: one part, or all those of an assembly."""
    for assembly in model.find_assemblies(node[-1]):
        return assembly.list_all_parts()
    return [model.parts[int(node[-1])]]


@cui.define_view
class FilesView(cui.SidebarView):
    """The files, on the left of the window."""

    title: str = "Files"

    files: cui.TreeView = cui.child(
        cui.TreeView, nodes=[cui.TreeNode(path.stem) for path in STEP_FILES], has_search=True
    )


@cui.define_view
class ToolsView(cui.HorizontalView):
    """The side of the camera, the axis that points up, and the buttons that act on the model."""

    vertical_align = cui.Align.CENTER

    side: cui.RadioGroupView[cui.CameraPreset] = attrs.field(
        default=cui.child(
            cui.RadioGroupView[cui.CameraPreset],
            values={
                "Iso": cui.CameraPreset.ISO,
                "Front": cui.CameraPreset.FRONT,
                "Top": cui.CameraPreset.TOP,
            },
            value=cui.CameraPreset.ISO,
        ),
        metadata={cui.STRETCH: 0},
    )
    # Files do not say which axis points up: moon_buggy_asm, for example, has y up.
    up: cui.RadioGroupView[str] = attrs.field(
        default=cui.child(cui.RadioGroupView[str], values={"Z up": "z", "Y up": "y"}, value="z"),
        metadata={cui.STRETCH: 0},
    )
    # Each of these three starts from the parts of the file.
    fuse: cui.ButtonView = cui.child(
        cui.ButtonView,
        text="Fuse by color",
        tooltip="Make one part of the parts that touch and have the same color",
        variant=cui.ButtonVariant.SECONDARY,
        is_enabled=False,
    )
    split: cui.ButtonView = cui.child(
        cui.ButtonView,
        text="Split",
        tooltip="Cut the parts where they meet",
        variant=cui.ButtonVariant.SECONDARY,
        is_enabled=False,
    )
    reset: cui.ButtonView = cui.child(
        cui.ButtonView,
        text="Reset",
        tooltip="Show the parts of the file again",
        variant=cui.ButtonVariant.SECONDARY,
        is_enabled=False,
    )
    save: cui.DownloadView = cui.child(
        cui.DownloadView,
        text="Save as STEP",
        filename="model.step",
        media_type="model/step",
        content=make_step_file,
        in_job=True,
    )


@cui.define_view
class ModelView(cui.SplitterView):
    """The CAD model, and its parts on the right."""

    geometry: cad.GeometryView = attrs.field(
        default=cui.child(cad.GeometryView, orientation_axes=True, can_enlarge=True),
        metadata={cui.FILL: True, cui.STRETCH: 3},
    )
    parts: cui.TreeView = attrs.field(
        default=cui.child(cui.TreeView, has_search=True), metadata={cui.STRETCH: 1}
    )


@cui.define_view
class AppView(cui.MainView):
    """The files, the CAD model with its parts, and a status."""

    app_title = "CAD viewer"
    has_file_menu = False  # The application has no study to save.

    sidebar: FilesView = cui.child(FilesView)
    tools: ToolsView = cui.child(ToolsView)
    model: ModelView = attrs.field(default=cui.child(ModelView), metadata={cui.FILL: True})
    status: cui.LabelView = cui.child(cui.LabelView, text="Choose a file")

    @override
    def __attrs_post_init__(self) -> None:
        """Connect the views."""
        super().__attrs_post_init__()
        self.geometry = self.model.geometry
        self.parts = self.model.parts
        # The model of the file, which each change of the parts starts from
        self.read_model: cad.CadModel | None = None
        self.shown_change = AS_READ
        # One task, so that a new choice of file or parts drops the result of the last one.
        # The delay before a run is for a value that changes quickly, such as a slider.
        self.loader = self.build_task(make_model, debounce=0)
        self.loader.finished.connect(self.show_result)
        self.loader.failed.connect(self.show_error)
        self.measurer = self.build_task(measure_parts, debounce=0)
        self.measured_text = ""
        self.measurer.finished.connect(self.show_measure)
        self.measurer.failed.connect(self.show_measure_error)
        self.sidebar.files.selection_changed.connect(self.load_file)
        self.tools.side.value_changed.connect(self.look_from)
        self.tools.up.value_changed.connect(self.turn_up)
        self.tools.save.prepare = self.get_model_to_save
        self.tools.save.enabled_if = lambda: (
            self.geometry.cad_model is not None and not self.loader.is_running
        )
        self.tools.fuse.clicked.connect(self.fuse_parts)
        self.tools.split.clicked.connect(self.split_parts)
        self.tools.reset.clicked.connect(self.reset_parts)
        self.parts.selection_changed.connect(self.show_parts)
        self.geometry.clicked.connect(self.show_face)
        self.geometry.failed.connect(self.show_message)

    def load_file(self, node: cui.TreePath) -> None:
        """Read the chosen file. A new choice drops the result of the current read."""
        for path in STEP_FILES:
            if path.stem == node[-1]:
                self.read_model = None
                self.enable_changes(is_enabled=False)
                self.show_message(f"Loading {path.name}...")
                self.measurer.cancel()  # The file would wait for it.
                self.loader.start_latest(path, AS_READ)

    def fuse_parts(self) -> None:
        """Fuse the parts of the file that have the same color."""
        self.change_parts(FUSED)

    def split_parts(self) -> None:
        """Cut the parts of the file where they meet."""
        self.change_parts(SPLIT)

    def reset_parts(self) -> None:
        """Show the parts as they are in the file."""
        self.change_parts(AS_READ)

    def change_parts(self, change: str) -> None:
        """Make the parts from those of the file, in the task."""
        if self.read_model is not None:
            self.enable_changes(is_enabled=False)
            self.show_message("Changing the parts...")
            self.measurer.cancel()
            self.loader.start_latest(self.read_model, change)

    def enable_changes(self, *, is_enabled: bool) -> None:
        """Enable the buttons, except the one that gave the parts on the screen."""
        self.tools.fuse.is_enabled = is_enabled and self.shown_change != FUSED
        self.tools.split.is_enabled = is_enabled and self.shown_change != SPLIT
        self.tools.reset.is_enabled = is_enabled and self.shown_change != AS_READ

    def show_result(self, result: Result) -> None:
        """Display the model that the task made."""
        is_new_file = result.read is not self.read_model
        self.read_model = result.read
        self.shown_change = result.change
        self.enable_changes(is_enabled=True)
        cad_model = result.shown
        self.show_message(f"Parts: {len(cad_model.parts)}. Click a face or a part to color it")
        if cad_model is not result.read:
            message = f"{len(result.read.parts)} parts became {len(cad_model.parts)}"
            if result.invalid_parts:
                numbers = ", ".join(str(part.index) for part in result.invalid_parts)
                message += f". Parts with a wrong shape: {numbers}"
            self.show_message(message)
        elif cad_model.missing_shapes:
            missing = ", ".join(f"{kind} ({n})" for kind, n in cad_model.missing_shapes.items())
            self.show_message(f"The model is incomplete. Missing shapes: {missing}")
        self.parts.nodes = make_nodes(
            cad_model.assemblies, [part for part in cad_model.parts if part.assembly is None]
        )
        self.parts.selected = None
        self.parts.expanded = list_assembly_paths(self.parts.nodes)
        self.geometry.shown_groups = []
        self.geometry.groups = {}  # Their faces would keep the last model in memory.
        if is_new_file:
            self.geometry.fit_camera()  # The camera of the user stays for a new model.
        self.geometry.cad_model = cad_model

    def show_error(self, error: Exception) -> None:
        """Show why the file cannot be read or changed, and let the user choose again."""
        self.show_message(str(error))
        if self.read_model is not None:
            self.enable_changes(is_enabled=True)  # The last model stays, with its parts.
            return
        self.sidebar.files.selected = None
        self.geometry.cad_model = None
        self.parts.nodes = []

    def get_model_to_save(self) -> tuple[cad.CadModel]:
        """Give the model on the screen to the task that writes it."""
        if self.geometry.cad_model is None:
            msg = "Choose a file first"
            raise ValueError(msg)
        return (self.geometry.cad_model,)

    def show_message(self, message: str) -> None:
        """Show a message under the model."""
        self.status.text = message

    def look_from(self, preset: cui.CameraPreset | None) -> None:
        """Fit the model from the chosen side."""
        self.geometry.camera = preset

    def turn_up(self, axis: str | None) -> None:
        """Fit the model with another axis up, also after the user moved the camera."""
        self.geometry.up = "y" if axis == "y" else "z"
        self.geometry.camera = self.tools.side.value

    def show_parts(self, node: cui.TreePath) -> None:
        """Color the chosen part, or the parts of the chosen assembly."""
        cad_model = self.geometry.cad_model
        if cad_model is None:
            return
        parts = find_parts(cad_model, node)
        faces = [face for part in parts for face in part.faces]
        self.geometry.groups = {"parts": faces}
        self.geometry.shown_groups = ["parts"]
        self.measured_text = f"Parts: {len(parts)}. Faces: {len(faces)}"
        self.show_message(self.measured_text)
        self.measurer.start_latest(parts)

    def show_measure(self, measure: str) -> None:
        """Add the area and the volume, unless another message replaced the one of the parts."""
        if self.status.text == self.measured_text:
            self.show_message(f"{self.measured_text}. {measure}")

    def show_measure_error(self, error: Exception) -> None:
        """Say why the parts have no area or volume. A canceled measure also comes here."""
        self.show_measure(str(error))

    def show_face(self, pick: cad.GeometryPick) -> None:
        """Color the face that the user clicked, and choose its part in the tree."""
        message = f"Face {pick.item.index}"
        if pick.part is not None:
            self.parts.selected = find_node(pick.part)
            message += f" of part {pick.part.index}"
        self.geometry.groups = {"clicked": [pick.item]}
        self.geometry.shown_groups = ["clicked"]
        self.show_message(message)


if __name__ == "__main__":
    cui.run(build_main_view=AppView, default_backend=cui.RendererType.QT)
