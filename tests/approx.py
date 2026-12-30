"""``pytest.approx`` with a type: pytest does not type most of its arguments."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, cast

import pytest

if TYPE_CHECKING:
    from collections.abc import Callable

approx: Callable[..., object] = cast("Any", pytest).approx
