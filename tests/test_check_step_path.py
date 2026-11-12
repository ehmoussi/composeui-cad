"""Test check_step_path."""

import pytest

from composeui_cad import check_step_path


def test_check_step_path() -> None:
    """Check check_step_path."""
    assert check_step_path("tests/data/step/screw.step") is not None
    with pytest.raises(ValueError, match="Failed to read"):
        check_step_path("tests/data/step/not_existing_file.step")
