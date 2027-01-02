"""What a browser needs to draw a model, in bytes. It needs no display library."""

from __future__ import annotations

import secrets
import struct
from array import array
from io import BytesIO
from threading import Lock
from typing import TYPE_CHECKING, Optional
from weakref import WeakKeyDictionary

from composeui_cad import _core
from composeui_cad._core import Edge, Face, Vertex

if TYPE_CHECKING:
    from collections.abc import Collection, Sequence

    from composeui_cad._core import CadModel

# The middle of the model, then the numbers of points, triangles, faces, points of the edges, edges,
# and vertices, and how many faces the edges and the vertices have
_HEADER = struct.Struct("<3d8I")


class _Encoded:
    """The bytes of one model, which the first thread that needs them makes."""

    def __init__(self) -> None:
        self.lock = Lock()
        self.content: Optional[bytes] = None
        # A browser keeps the bytes at an address that has this name: no other model ever has it.
        self.name = secrets.token_hex(8)


# Several users of a server can show the same model. Each one is encoded once, until its end.
_encoded_models: WeakKeyDictionary[CadModel, _Encoded] = WeakKeyDictionary()
_models_lock = Lock()


def _get_encoded(model: CadModel) -> _Encoded:
    with _models_lock:
        return _encoded_models.setdefault(model, _Encoded())


def name_model(model: CadModel) -> str:
    """Return a name that no other model has, also after the server starts again."""
    return _get_encoded(model).name


def encode_model(model: CadModel) -> bytes:
    """Return the triangles, the edges, the vertices, and the file colors of a model.

    After the header, the lists follow each other without a gap, in the order of ``_join``. Those of
    more than one byte for each number have the form of ``_core.pack_rows``: gzip, which the server
    uses for each answer, then makes those of a large model much smaller. ``_core.DisplayData``
    describes each list.
    """
    encoded = _get_encoded(model)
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
        len(data.edge_faces),
        len(data.vertex_faces),
    )
    rows = (
        data.points,
        data.triangles,
        data.face_starts,
        data.edge_points,
        data.edge_starts,
        data.edge_faces,
        data.edge_face_starts,
        data.vertices,
        data.vertex_faces,
        data.vertex_face_starts,
        data.normals,
    )
    # Each packed list goes as soon as it is written: together, they are as large as the result.
    content = BytesIO()
    content.write(header)
    for numbers in rows:
        content.write(_core.pack_rows(numbers))
    content.write(data.face_colors)
    content.write(data.smooth_edges)
    return content.getvalue()


def encode_groups(model: CadModel, groups: Sequence[Collection[Face | Edge | Vertex]]) -> bytes:
    """Return the group whose color each face, edge, and vertex has.

    The bytes are 32-bit integers, little-endian: 1 if the groups color the faces, else 0, then the
    numbers of faces, edges, and vertices that follow. Each of these three lists has the numbers of
    its items, then the place of the group of each one. An item of several groups has the last one.

    Groups that have only edges and vertices do not color the faces. An item of another model is
    left out.
    """
    lists: dict[type, dict[int, int]] = {Face: {}, Edge: {}, Vertex: {}}
    kinds: set[type] = set()
    for place, items in enumerate(groups):
        for item in items:
            kinds.add(type(item))
            if item.model is model:
                lists[type(item)][item.index] = place
    colors_faces = bool(groups) and (Face in kinds or not kinds)
    numbers = array("I", [colors_faces, *map(len, lists.values())])
    for groups_of_items in lists.values():
        numbers.extend(groups_of_items.keys())
        numbers.extend(groups_of_items.values())
    return numbers.tobytes()
