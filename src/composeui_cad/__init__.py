"""ComposeUI CAD."""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING, Union

from composeui_cad._core import CadModel, Part
from composeui_cad._core import read_step as _read_step

if TYPE_CHECKING:
    from typing_extensions import TypeAlias

StrPath: TypeAlias = Union[str, Path]


def read_step(path: StrPath) -> CadModel:
    """Read a STEP file and return its shapes as one model.

    Raise ``ValueError`` if the file cannot be read or if it gives nothing to display.

    Call it from a thread to keep a window responsive: it releases the GIL. Concurrent calls run
    one after the other. The function also creates the triangles that the viewer displays.

    OCCT can convert some shapes and fail on others, for example in a damaged file. The model then
    omits the shapes that failed, and ``CadModel.missing_shapes`` counts them by type, for example
    ``{"face": 2, "solid": 1}``. A type without a missing shape has no key. The types are:

    - ``"solid"``, ``"surface"`` (a group of faces that belongs to no solid), and ``"face"``;
    - ``"edge"`` and ``"boundary"`` (the outline of a face or of a hole in it). The faces that use
      them stay in the model, but their shape can be wrong.

    An empty dictionary does not prove that the model is correct: other losses can go unreported.
    ``CadModel.undefined_references`` counts the references in the file to an entity that the file
    does not define. Such a file is damaged, even if no shape is missing.

    ``CadModel.parts`` gives the parts of the file, with their names, colors, and faces. A part with
    several solids gives one for each of them, and one for its faces outside the solids. If OCCT
    cannot read the names or the colors, the parts stay without them. If it cannot read the parts,
    one part without a name has all the faces. The function does not read the other files that an
    assembly can name.

    Some damaged files make OCCT crash. On Linux, OCCT can turn an invalid memory access during the
    conversion into missing shapes. The memory that it used for them is not released. Other crashes
    still end the process.
    """
    return _read_step(str(path))


__all__ = ["CadModel", "Part", "read_step"]
