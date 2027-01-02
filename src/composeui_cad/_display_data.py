"""What a browser needs to draw a model, in bytes. It needs no display library."""

from __future__ import annotations

import struct
from threading import Lock
from typing import TYPE_CHECKING, Optional
from weakref import WeakKeyDictionary

from composeui_cad import _core

if TYPE_CHECKING:
    from composeui_cad._core import CadModel

# The middle of the model, then the numbers of points, triangles, faces, points of the edges, edges,
# and vertices
_HEADER = struct.Struct("<3d6I")


class _Encoded:
    """The bytes of one model, which the first thread that needs them makes."""

    def __init__(self) -> None:
        self.lock = Lock()
        self.content: Optional[bytes] = None


# Several users of a server can show the same model. Each one is encoded once, until its end.
_encoded_models: WeakKeyDictionary[CadModel, _Encoded] = WeakKeyDictionary()
_models_lock = Lock()


def encode_model(model: CadModel) -> bytes:
    """Return the triangles, the edges, the vertices, and the file colors of a model.

    After the header, the lists follow each other without a gap, in the order of ``_join``: those of
    4 bytes for each number come first, then those of 2, then those of 1, as a browser reads a
    number only at a multiple of its size. The numbers are little-endian. ``_core.DisplayData``
    describes each list.
    """
    with _models_lock:
        encoded = _encoded_models.setdefault(model, _Encoded())
    with encoded.lock:
        if encoded.content is None:
            encoded.content = _join(_core.make_display_data(model))
        return encoded.content


def _join(data: _core.DisplayData) -> bytes:
    header = _HEADER.pack(
        *data.middle,
        len(data.points),
        len(data.triangles),
        len(data.face_colors),
        len(data.edge_points),
        len(data.smooth_edges),
        len(data.vertices),
    )
    return b"".join(
        (
            header,
            data.points,
            data.triangles,
            data.face_starts,
            data.edge_points,
            data.edge_starts,
            data.vertices,
            data.normals,
            data.face_colors,
            data.smooth_edges,
        )
    )
