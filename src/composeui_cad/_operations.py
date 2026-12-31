"""Fuse, split, check, and write the parts of a model."""

from __future__ import annotations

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


def fuse_parts(model: CadModel, groups: Mapping[str, Iterable[Part]]) -> CadModel:
    """Return a new model in which the parts of each group that touch each other are one part.

    ``groups`` gives the parts of ``model`` by the name of the group. The new part has this name,
    and is in no assembly. A group gives several new parts if it has several sets of parts that
    touch. Their faces keep their colors and their keys, their edges and vertices keep their keys,
    and ``Part.sources`` gives the keys of the parts that they replace.

    Two parts touch if they share a surface or overlap. A common edge or point is not enough, nor is
    a gap larger than the tolerance of the shapes. A part that touches no other one of its group
    does not change, nor does a part that is not one solid, such as a surface. What belongs to no
    part, such as a wire, is not in the new model.

    Raise ``ValueError`` if a group has a part of another model, or if two groups have the same
    part. Raise ``RuntimeError`` if OCCT fails, or if it gives a new part a tolerance above 1 % of
    its size that the parts of the group do not explain. OCCT can also give a wrong shape without an
    error: see ``find_invalid_parts``. ``model`` does not change.

    It releases the GIL, so a thread can call it. It waits for the other reads and operations.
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

    Raise ``RuntimeError`` if OCCT fails. The function does not check the tolerance of the new
    parts: see ``find_invalid_parts``. See ``fuse_parts`` for the threads.
    """
    return _core.split_parts(model)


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

    ``Part.path`` gives the assemblies of each part. Two assemblies with the same path become one.
    ``groups`` gives parts by the name of a group: these parts are then in an assembly with this
    name, instead of their own ones. What belongs to no part, such as a wire, is not in the file.

    The lengths are in millimeters. Parts that share a face, after ``split_parts``, have their own
    copy of it in the file: use ``write_brep`` to keep it shared. The new file has its own keys:
    those of ``model`` do not work with it.

    Raise ``ValueError`` for wrong groups, as ``fuse_parts``, ``OSError`` if the directory cannot
    receive the file, and ``RuntimeError`` if OCCT cannot write it. An existing file is replaced
    only by a complete one. The function releases the GIL and waits as ``fuse_parts``.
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
