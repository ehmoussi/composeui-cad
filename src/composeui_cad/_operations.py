"""Fuse, split, and check the parts of a model."""

from __future__ import annotations

from typing import TYPE_CHECKING

from composeui_cad import _core

if TYPE_CHECKING:
    from collections.abc import Iterable, Mapping

    from composeui_cad._core import CadModel


def list_groups(
    model: CadModel, groups: Mapping[str, Iterable[int]]
) -> list[tuple[str, list[int]]]:
    """Return the groups for the native code, which does not check them."""
    count = len(model.parts)
    group_of: dict[int, str] = {}
    result = []
    for name, numbers in groups.items():
        members = sorted(set(numbers))
        for number in members:
            if not 0 <= number < count:
                msg = f"The group {name!r} has the part {number}, but the model has {count} parts"
                raise ValueError(msg)
            if number in group_of:
                msg = f"The part {number} is in the groups {group_of[number]!r} and {name!r}"
                raise ValueError(msg)
            group_of[number] = name
        result.append((name, members))
    return result


def fuse_parts(model: CadModel, groups: Mapping[str, Iterable[int]]) -> CadModel:
    """Return a new model in which the parts of each group that touch each other are one part.

    ``groups`` gives the numbers of the parts by the name of the group. The new part has this name,
    and is in no assembly. A group gives several new parts if it has several sets of parts that
    touch. Their faces keep their colors, and ``Part.sources`` gives the numbers of the parts that
    they replace.

    Two parts touch if they share a surface or overlap. A common edge or point is not enough, nor is
    a gap larger than the tolerance of the shapes. A part that touches no other one of its group
    does not change, nor does a part that is not one solid, such as a surface. What belongs to no
    part, such as a wire, is not in the new model.

    Raise ``ValueError`` if a group has a number that the model does not have, or if two groups
    have the same part. Raise ``RuntimeError`` if OCCT fails. OCCT can also give a wrong shape: see
    ``find_invalid_parts``. ``model`` does not change.

    It releases the GIL, so a thread can call it. It waits for the other reads and operations.
    """
    return _core.fuse_parts(model, list_groups(model, groups))


def split_parts(model: CadModel) -> CadModel:
    """Return a new model in which the parts are cut where they meet.

    Two parts that touch each other then share the same face, with one number: it is in the
    ``faces`` of both. ``CadModel.part_of_face`` gives the first of them. Where parts overlap,
    their common volume becomes a part. It takes the name and the color of the first one, and
    ``Part.sources`` gives all the parts that it comes from.

    A part that is not one solid, such as a surface, does not change. What belongs to no part, such
    as a wire, is not in the new model. See ``fuse_parts`` for the errors and the threads.
    """
    return _core.split_parts(model)


def find_invalid_parts(model: CadModel) -> list[int]:
    """Return the numbers of the parts whose shape is wrong for OCCT.

    For example, an edge of a face is not on its surface, or two outlines cross. An empty list does
    not prove that a shape is the one that you expect. The function does not compare the parts, and
    does not report a surface that is open. See ``fuse_parts`` for the threads.
    """
    return _core.find_invalid_parts(model)
