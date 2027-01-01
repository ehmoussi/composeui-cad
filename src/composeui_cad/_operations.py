"""Change, check, and write the parts of a model."""

from __future__ import annotations

import math
import shutil
import tempfile
from contextlib import contextmanager
from pathlib import Path
from typing import TYPE_CHECKING

from composeui_cad import _core

if TYPE_CHECKING:
    from collections.abc import Generator, Iterable, Mapping

    from composeui_cad import StrPath
    from composeui_cad._core import CadModel, Part
    from composeui_cad._numbers import PartNumber
    from composeui_cad.viewer import Vector


def list_groups(
    model: CadModel, groups: Mapping[str, Iterable[Part]]
) -> list[tuple[str, list[PartNumber]]]:
    """Return the groups for the native code, which takes numbers and does not check them."""
    group_of: dict[Part, str] = {}
    result: list[tuple[str, list[PartNumber]]] = []
    for name, parts in groups.items():
        members = set(parts)
        for part in members:
            if part.model is not model:
                msg = f"The group {name!r} has a part of another model: {part}"
                raise ValueError(msg)
            if part in group_of:
                msg = f"The part {part.index} is in the groups {group_of[part]!r} and {name!r}"
                raise ValueError(msg)
            group_of[part] = name
        result.append((name, sorted(part.index for part in members)))
    return result


def _list_numbers(model: CadModel, parts: Iterable[Part]) -> list[PartNumber]:
    """Return the numbers of these parts for the native code, which does not check them."""
    members = set(parts)
    for part in members:
        if part.model is not model:
            msg = f"This part is in another model: {part}"
            raise ValueError(msg)
    return sorted(part.index for part in members)


def _check_finite(values: Mapping[str, float]) -> None:
    for name, value in values.items():
        if not math.isfinite(value):
            msg = f"{name} must be a finite number, not {value}"
            raise ValueError(msg)


def fuse_parts(model: CadModel, groups: Mapping[str, Iterable[Part]]) -> CadModel:
    """Return a new model in which the parts of each group that touch each other are one part.

    Two parts touch if they share a surface or overlap. A common edge or point is not enough, nor is
    a gap larger than the tolerance of the shapes.

    The new part has the name of its group, and is in no assembly. ``Part.sources`` gives the keys
    of the parts that it replaces. Its faces keep their colors and their keys, and its edges and
    vertices keep their keys.

    A part that touches no other one of its group does not change, nor does a part that is not one
    solid, such as a surface. What belongs to no part, such as a wire, is not in the new model.

    OCCT can give a wrong shape without an error: check the result with ``find_invalid_parts``. The
    function releases the GIL, so a thread can call it. It waits for the other reads and operations.

    :param model: the model to start from, which does not change
    :param groups: the parts of each group, by its name. A group gives several new parts if it has
        several sets of parts that touch
    :raises ValueError: if a group has a part of another model, or if two groups have the same part
    :raises RuntimeError: if OCCT fails, or if it gives a new part a tolerance above 1 % of its size
        that the parts of the group do not explain
    """
    return _core.fuse_parts(model, list_groups(model, groups))


def split_parts(model: CadModel) -> CadModel:
    """Return a new model in which the parts are cut where they meet.

    Two parts that touch each other then share the same face: it is in the ``faces`` of both, and
    ``Face.list_parts`` gives both. Where parts overlap, their common volume becomes a part. It
    takes the name, the color, and the assembly of the first one, and ``Part.sources`` gives the
    keys of all the parts that it comes from.

    A part that is not one solid, such as a surface, does not change. What belongs to no part, such
    as a wire, is not in the new model.

    The function does not check the tolerance of the new parts: see ``find_invalid_parts``. See
    ``fuse_parts`` for the threads.

    :param model: the model to start from, which does not change
    :raises RuntimeError: if OCCT fails
    """
    return _core.split_parts(model)


def cut_parts(model: CadModel, parts: Iterable[Part], *, tools: Iterable[Part]) -> CadModel:
    """Return a new model in which the volume of the tools is removed from these parts.

    The tools stay in the model and do not change: ``remove_parts`` removes them. A part that no
    tool enters does not change either, even if a tool touches it.

    If the tools cut a part in several pieces, each piece is a part with its name, colors, assembly,
    and key. A part that is entirely in the tools is not in the new model.

    A new face, such as the wall of a hole, has the color of its part. It has the key of the face of
    the tool, so ``CadModel.find_faces`` gives both. The two parts do not share it. If two cut parts
    shared a face that a tool crosses, each one then has its own.

    OCCT can give a wrong shape without an error: check the result with ``find_invalid_parts``. What
    belongs to no part, such as a wire, is not in the new model. See ``fuse_parts`` for the threads.

    :param model: the model to start from, which does not change
    :param parts: the parts to cut
    :param tools: the parts whose volume is removed
    :raises ValueError: for a part of another model, a part that is also a tool, or a part or a tool
        that is not one solid or has a face that is only triangles
    :raises RuntimeError: if OCCT fails
    """
    cut, removed = _list_numbers(model, parts), _list_numbers(model, tools)
    if common := set(cut) & set(removed):
        msg = f"The part {min(common)} cannot be cut and be a tool"
        raise ValueError(msg)
    return _core.cut_parts(model, cut, removed)


def move_parts(model: CadModel, parts: Iterable[Part], *, offset: Vector) -> CadModel:
    """Return a new model in which these parts are moved by ``offset``.

    The parts keep their shape, name, colors, assembly, and keys. If a moved part shared a face with
    a part that stays, each one then has its own.

    What belongs to no part, such as a wire, is not in the new model. See ``fuse_parts`` for the
    threads.

    :param model: the model to start from, which does not change
    :param parts: the parts to move. For an assembly, use ``Assembly.list_all_parts``
    :param offset: the distances along x, y, and z, in millimeters
    :raises ValueError: for a part of another model, or a distance that is not finite
    """
    x, y, z = offset
    _check_finite({"x": x, "y": y, "z": z})
    return _core.move_parts(model, _list_numbers(model, parts), (x, y, z))


def rotate_parts(
    model: CadModel, parts: Iterable[Part], *, origin: Vector, axis: Vector, angle: float
) -> CadModel:
    """Return a new model in which these parts are turned around an axis.

    The ``origin`` and ``axis`` of a ``Cylinder`` are those of a round hole. See ``move_parts`` for
    what the parts keep.

    :param model: the model to start from, which does not change
    :param parts: the parts to turn, all around the same axis
    :param origin: a point of the axis
    :param axis: the direction of the axis. Its length has no effect
    :param angle: the angle in radians. The parts turn counterclockwise when the axis points to you
    :raises ValueError: for a part of another model, an axis without a length, or a number that is
        not finite
    """
    x, y, z = origin
    length = math.hypot(*axis)
    _check_finite({"x": x, "y": y, "z": z, "angle": angle, "The length of the axis": length})
    if length == 0:
        msg = "The axis needs a direction"
        raise ValueError(msg)
    dx, dy, dz = axis
    line = (x, y, z), (dx / length, dy / length, dz / length)
    return _core.rotate_parts(model, _list_numbers(model, parts), line, angle)


def remove_parts(model: CadModel, parts: Iterable[Part]) -> CadModel:
    """Return a new model without these parts.

    The other parts do not change, and the assemblies stay, also if they have no part left. What
    belongs to no part, such as a wire, is not in the new model. See ``fuse_parts`` for the threads.

    :param model: the model to start from, which does not change
    :param parts: the parts to remove
    :raises ValueError: for a part of another model
    """
    return _core.remove_parts(model, _list_numbers(model, parts))


def find_invalid_parts(model: CadModel) -> tuple[Part, ...]:
    """Return the parts whose shape is wrong for OCCT.

    For example, an edge of a face is not on its surface, or two outlines cross. A part is also
    wrong if its tolerance is above 1 % of its size, the diagonal of its box. The tolerance is the
    largest gap that OCCT accepts between its edges and its surfaces. OCCT can then combine or show
    the part badly.

    An empty result does not prove that a shape is the one that you expect. The function does not
    compare the parts, and does not report a surface that is open. See ``fuse_parts`` for the
    threads.
    """
    parts = model.parts
    return tuple(parts[number] for number in _core.find_invalid_parts(model))


@contextmanager
def _replace_when_written(path: StrPath) -> Generator[str]:
    """Give a temporary path. Its file replaces ``path`` only once it is complete."""
    target = Path(path).resolve()
    with tempfile.TemporaryDirectory(prefix=".composeui-cad-", dir=target.parent) as directory:
        temporary = Path(directory) / "model"
        yield str(temporary)
        if target.exists():
            shutil.copymode(target, temporary)
        temporary.replace(target)


def write_step(
    model: CadModel, path: StrPath, groups: Mapping[str, Iterable[Part]] | None = None
) -> None:
    """Write the parts of the model in a STEP file, with their names, colors, and assemblies.

    The lengths are in millimeters. Two assemblies with the same ``Part.path`` become one. What
    belongs to no part, such as a wire, is not in the file. Parts that share a face, after
    ``split_parts``, have their own copy of it: use ``write_brep`` to keep it shared. The new file
    has its own keys: those of ``model`` do not work with it.

    See ``fuse_parts`` for the threads.

    :param model: the model to write
    :param path: the file to write. An existing one is replaced only by a complete one
    :param groups: parts by the name of a group. They are then in an assembly with this name,
        instead of their own ones
    :raises ValueError: for a part of another model, or in two groups
    :raises OSError: if the directory cannot receive the file
    :raises RuntimeError: if OCCT cannot write the file
    """
    paths = [list(part.path) for part in model.parts]
    for name, numbers in list_groups(model, groups or {}):
        for number in numbers:
            paths[number] = [name]
    with _replace_when_written(path) as temporary:
        _core.write_step(model, temporary, paths)


def write_brep(model: CadModel, path: StrPath) -> None:
    """Write the shapes of the model in a BREP file, the format of OCCT.

    Parts that share a face still share it in the file, which also has what belongs to no part. It
    has no name and no color. See ``write_step`` for the errors.
    """
    with _replace_when_written(path) as temporary:
        _core.write_brep(model, temporary)
