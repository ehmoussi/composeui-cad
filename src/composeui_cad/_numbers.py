"""The numbers of the items that the native code receives, each with its type."""

from __future__ import annotations

from typing import NewType

PartNumber = NewType("PartNumber", int)
FaceNumber = NewType("FaceNumber", int)
EdgeNumber = NewType("EdgeNumber", int)
VertexNumber = NewType("VertexNumber", int)
