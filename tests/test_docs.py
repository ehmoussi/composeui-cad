"""Run the code of the pages that a newcomer reads first."""

from __future__ import annotations

import re
import shutil
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


@pytest.mark.parametrize(
    ("page", "output_count"), [("README.md", 0), ("docs/getting-started.md", 2)]
)
def test_first_example_works(
    page: str,
    output_count: int,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    text = (ROOT / page).read_text(encoding="utf-8")
    blocks = re.findall(r"^```python\n(.*?)^```$", text, re.MULTILINE | re.DOTALL)
    assert blocks
    (tmp_path / "examples").mkdir()
    shutil.copy(ROOT / "examples/shaft_support.step", tmp_path / "examples")
    monkeypatch.chdir(tmp_path)
    exec("\n".join(blocks), {})  # noqa: S102  # The code of our own page.
    assert (tmp_path / "fused.step").is_file()
    outputs = re.findall(r"^```text\n(.*?)^```$", text, re.MULTILINE | re.DOTALL)
    assert len(outputs) == output_count
    # The page can leave lines out, at "...", but keeps the order of what its code prints.
    printed = iter(capsys.readouterr().out.splitlines())
    for line in "".join(outputs).splitlines():
        assert line == "..." or line in printed
