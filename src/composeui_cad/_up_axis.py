"""The axis of a model that points up, and the sides of the model that follow from it."""

from __future__ import annotations

from typing import TYPE_CHECKING, Literal

if TYPE_CHECKING:
    from composeui_cad.viewer import Vector

UpAxis = Literal["x", "y", "z"]


def turn_up(vector: Vector, up: UpAxis) -> Vector:
    """Turn a direction given for a model with z up, as if the model had another axis up."""
    x, y, z = vector
    turned: dict[UpAxis, Vector] = {"x": (z, x, y), "y": (x, z, -y), "z": vector}
    return turned[up]
