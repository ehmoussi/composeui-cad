"""Read, display, query, measure, change, and write CAD models.

Import it as ``cad``: ``import composeui_cad as cad``, then ``cad.read_step``, ``cad.QtCadWidget``,
or ``cad.GeometryView``. The names that need Qt, OpenGL, or ComposeUI load them on their first use:
the import does not need them.
"""

from __future__ import annotations

import importlib
from collections.abc import Sequence
from pathlib import Path
from typing import TYPE_CHECKING, Union, cast

from composeui_cad._core import (
    Assembly,
    AssemblySequence,
    CadModel,
    Edge,
    EdgeSequence,
    Face,
    FaceSequence,
    Loop,
    Part,
    PartSequence,
    Vertex,
    VertexSequence,
)
from composeui_cad._core import read_step as _read_step
from composeui_cad._geometry import (
    Circle,
    Cone,
    Curve,
    Cylinder,
    Ellipse,
    Line,
    OtherCurve,
    OtherSurface,
    Plane,
    Sphere,
    Surface,
    Torus,
)
from composeui_cad._labels import DistanceLabel, Label
from composeui_cad._measures import (
    Distance,
    measure_area,
    measure_distance,
    measure_length,
    measure_volume,
)
from composeui_cad._operations import (
    cut_parts,
    find_invalid_parts,
    fuse_parts,
    move_parts,
    remove_parts,
    rotate_parts,
    split_parts,
    write_brep,
    write_step,
)

if TYPE_CHECKING:
    from abc import ABCMeta

    from typing_extensions import TypeAlias

    from composeui_cad.app.view import GeometryPick, GeometryView
    from composeui_cad.qtcadwidget import QtCadWidget
    from composeui_cad.viewer import (
        Camera,
        ContextRestoreError,
        FaceGroup,
        Pick,
        Vector,
        Viewer,
        ViewerInvalidError,
    )

StrPath: TypeAlias = Union[str, Path]

# Pyright and Pyrefly do not find `register` on `Sequence`, whose metaclass is `ABCMeta`.
_SEQUENCE = cast("ABCMeta", Sequence)
_SEQUENCE.register(PartSequence)
_SEQUENCE.register(FaceSequence)
_SEQUENCE.register(EdgeSequence)
_SEQUENCE.register(VertexSequence)
_SEQUENCE.register(AssemblySequence)


def read_step(path: StrPath) -> CadModel:
    """Read a STEP file and return its shapes as one model.

    A damaged file can give an incomplete model without an error: check
    ``CadModel.missing_shapes``. The guide explains it in "Damaged files".

    The function releases the GIL, so a thread can call it. It waits for the other reads,
    operations, measures, and writes. It also creates the triangles that a 3D view displays.

    Some damaged files make OCCT crash. On Linux, OCCT can turn an invalid memory access during the
    conversion into missing shapes. Other crashes still end the process.

    :param path: the STEP file. The function does not read the other files that it can name
    :raises ValueError: if the file cannot be read or if it gives nothing to display
    """
    return _read_step(str(path))


__all__ = [
    "Assembly",
    "CadModel",
    "Camera",
    "Circle",
    "Cone",
    "ContextRestoreError",
    "Curve",
    "Cylinder",
    "Distance",
    "DistanceLabel",
    "Edge",
    "Ellipse",
    "Face",
    "FaceGroup",
    "GeometryPick",
    "GeometryView",
    "Label",
    "Line",
    "Loop",
    "OtherCurve",
    "OtherSurface",
    "Part",
    "Pick",
    "Plane",
    "QtCadWidget",
    "Sphere",
    "Surface",
    "Torus",
    "Vector",
    "Vertex",
    "Viewer",
    "ViewerInvalidError",
    "cut_parts",
    "find_invalid_parts",
    "fuse_parts",
    "measure_area",
    "measure_distance",
    "measure_length",
    "measure_volume",
    "move_parts",
    "read_step",
    "remove_parts",
    "rotate_parts",
    "split_parts",
    "write_brep",
    "write_step",
]

# The names that need an optional package or the display libraries, by module
_LAZY_NAMES = {
    "composeui_cad.app.view": ("GeometryPick", "GeometryView"),
    "composeui_cad.qtcadwidget": ("QtCadWidget",),
    "composeui_cad.viewer": (
        "Camera",
        "ContextRestoreError",
        "FaceGroup",
        "Pick",
        "Vector",
        "Viewer",
        "ViewerInvalidError",
    ),
}
_MODULES = {name: module for module, names in _LAZY_NAMES.items() for name in names}
# The extra that installs each optional package
_EXTRAS = {"composeui": "ui", "qtpy": "qt"}


# A type checker reads the imports above. With this function, it would accept any wrong name.
if not TYPE_CHECKING:

    def __getattr__(name: str) -> object:
        """Import a public name from its module on its first use."""
        if name not in _MODULES:
            msg = f"module 'composeui_cad' has no attribute {name!r}"
            raise AttributeError(msg)
        try:
            value = getattr(importlib.import_module(_MODULES[name]), name)
        except ModuleNotFoundError as error:
            extra = _EXTRAS.get(error.name or "")
            if extra is None:
                raise
            others = "`pyside6` or `web`" if extra == "ui" else "`pyside6`"
            msg = f"{name} needs the `{extra}` extra of composeui-cad, or the {others} one"
            raise ImportError(msg) from error
        globals()[name] = value
        return value


def __dir__() -> list[str]:
    """List the public names, also those that are not loaded yet."""
    return sorted({*globals(), *__all__})
