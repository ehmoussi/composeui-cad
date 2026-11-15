"""ComposeUI CAD."""

from __future__ import annotations

from pathlib import Path
from typing import Union

from typing_extensions import TypeAlias

from composeui_cad._core import EglContextRestoreError, Model, Viewer, ViewerInvalidError
from composeui_cad._core import check_step_path as _check_step_path

StrPath: TypeAlias = Union[str, Path]


def check_step_path(path: StrPath) -> Model:
    return _check_step_path(str(path))


__all__ = [
    "EglContextRestoreError",
    "Model",
    "Viewer",
    "ViewerInvalidError",
    "check_step_path",
]
