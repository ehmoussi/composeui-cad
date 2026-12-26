"""ComposeUI CAD."""

from __future__ import annotations

from pathlib import Path
from typing import Union

from typing_extensions import TypeAlias

from composeui_cad._core import EglContextRestoreError, Model, Viewer, ViewerInvalidError
from composeui_cad._core import read_step as _read_step

StrPath: TypeAlias = Union[str, Path]


def read_step(path: StrPath) -> Model:
    """Read a STEP file and return its shapes as one model.

    Raise ``ValueError`` if the file cannot be read or if OCCT gets no shape from it. If OCCT can
    convert only some of the shapes, the model omits the others without an error.
    """
    return _read_step(str(path))


__all__ = [
    "EglContextRestoreError",
    "Model",
    "Viewer",
    "ViewerInvalidError",
    "read_step",
]
