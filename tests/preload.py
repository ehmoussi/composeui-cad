"""Preload a shim in a child process."""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from pathlib import Path


def add_shim(env: dict[str, str], shim: Path) -> None:
    """Preload a shim, after the libraries that the environment already preloads.

    Those of ``make test-memory-errors`` must stay the first.
    """
    env["LD_PRELOAD"] = f"{env.get('LD_PRELOAD', '')} {shim}".strip()
