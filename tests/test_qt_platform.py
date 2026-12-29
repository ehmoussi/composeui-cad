"""Check what a user reads when Qt gives no context that the viewer can use."""

from __future__ import annotations

import pytest

from composeui_cad._qt_platform import explain_missing_context


@pytest.mark.parametrize(
    ("platform", "advice", "other_advice"),
    [("windows", "QT_OPENGL", "QT_XCB_GL_INTEGRATION"), ("xcb", "QT_XCB_GL_INTEGRATION", "driver")],
)
def test_advice_is_for_the_platform(
    monkeypatch: pytest.MonkeyPatch, platform: str, advice: str, other_advice: str
) -> None:
    monkeypatch.setenv("QT_XCB_GL_INTEGRATION", "xcb_glx")
    message = explain_missing_context(platform, "did not provide one")
    assert f"Qt's {platform} platform did not provide one" in message
    assert advice in message
    assert other_advice not in message
