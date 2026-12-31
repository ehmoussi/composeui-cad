"""Check the instructions for coding agents: ``AGENTS.md`` and ``.agents/skills/``.

An agent reads ``AGENTS.md`` whole in each session, and a skill when it loads it. The build of
the documentation checks only the pages of the site.
"""

from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
AGENTS = ROOT / "AGENTS.md"
SKILLS = sorted((ROOT / ".agents" / "skills").glob("*/SKILL.md"))

# in characters
AGENTS_MAX_LENGTH = 19_000
SKILL_MAX_LENGTH = 20_000


def test_agents_md_stays_short() -> None:
    """``AGENTS.md`` holds what most tasks need: each session reads it whole."""
    length = len(AGENTS.read_text(encoding="utf-8"))
    assert length <= AGENTS_MAX_LENGTH, (
        "move a rule that few tasks need to the skill of its subject"
    )


def test_each_skill_stays_short() -> None:
    """A skill holds what each of its tasks needs, and links the rest."""
    lengths = {page.parent.name: len(page.read_text(encoding="utf-8")) for page in SKILLS}
    long = {name: length for name, length in lengths.items() if length > SKILL_MAX_LENGTH}
    assert not long, "move a long table, or a part that few tasks need, to a file beside SKILL.md"


def test_agents_md_says_when_to_load_each_skill() -> None:
    """The table names each skill: one that it leaves out holds rules that nobody may read."""
    text = AGENTS.read_text(encoding="utf-8")
    table = text[text.index("\n## Skills\n") : text.index("\n## Code style\n")]
    named = re.findall(r"^\| \w.* \| `([\w-]+)` \|$", table, re.MULTILINE)
    assert sorted(named) == sorted(page.parent.name for page in SKILLS)


def test_an_agent_can_load_each_skill() -> None:
    """The header of a skill has its folder's name, and says when to use it."""
    for page in SKILLS:
        header = r'---\nname: (.+)\ndescription: "[^"\n]+"\n---\n'
        found = re.match(header, page.read_text(encoding="utf-8"))
        assert found is not None, page.parent.name
        assert found[1] == page.parent.name
