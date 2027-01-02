"""Fixtures of several test files."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

if TYPE_CHECKING:
    from collections.abc import Iterator

    from playwright.sync_api import Browser


@pytest.fixture(scope="module")
def browser() -> Iterator[Browser]:
    """Give a Chromium in which the processor draws, as on the machines of the CI."""
    # Only the tests of the web need it.
    from playwright.sync_api import sync_playwright  # noqa: PLC0415

    with sync_playwright() as playwright:
        chromium = playwright.chromium.launch(args=["--use-angle=swiftshader"])
        yield chromium
        chromium.close()
