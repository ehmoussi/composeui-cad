---
name: documentation-style
description: "Use before creating, editing, moving, or reviewing composeui-cad documentation, including README.md, Python and C++ docstrings, AGENTS.md, and repository skills. Apply clear technical English and verify claims against the current code and build configuration."
---

# Documentation Style

Use ASD-STE100 principles to make documentation easier to read. These are writing
principles, not a claim of formal compliance. For a wording-only edit, preserve meaning;
for a feature change, update the technical contract to match the verified behavior.

## Choose the location

- `README.md` is the package description and the entry point for users. Explain what
  exists, installation and build requirements, and a small working example when applicable.
  It is currently empty.
- `AGENTS.md` holds contributor-agent setup, commands, architecture, and project rules.
- `.agents/skills/*/SKILL.md` holds focused agent workflows.
- Python and native binding docstrings describe the public API at its point of use. Keep
  Python type stubs consistent with native exports.
- Add other documentation only when the task calls for it. Do not assume a documentation
  site, changelog, example collection, or documentation build already exists.

Prefer one authoritative explanation per audience and link to it where useful. Do not
claim that downloading OCCT makes it available to the extension: check `CMakeLists.txt`
and the actual packaging configuration first.

## Write clearly

- Write short sentences and paragraphs. Prefer active voice and name the actor.
- Use direct verbs in instructions, numbered lists for ordered steps, and bullets for
  options. Put conditions before instructions when that makes the order clear.
- Use consistent terms: Python package, native extension, binding, and OCCT. Explain
  specialized terms when the intended reader needs it.
- Put paths, commands, API names, versions, and configuration values in backticks.
- Keep docstrings brief. Follow the configured Ruff docstring rules for Python.
- Wrap Markdown prose near 100 characters where practical, without breaking links or code.

## Preserve the contract

Keep exact commands, names, versions, units, prerequisites, limitations, and qualifications
when changing only wording. Distinguish source inspection from a command that was run, and
existing support from a plan. For substantive edits, check `src/composeui_cad/`,
`src/main.cpp`, `CMakeLists.txt`, `pyproject.toml`, and `Makefile` as relevant.

Do not document nonexistent commands or features. In particular, verify inherited Makefile
targets before suggesting them; `AGENTS.md` records current limitations.

## Workflow

1. Read the affected text, related code, and working-tree status. Preserve unrelated work.
2. Choose the right location and make the requested change.
3. Compare claims, examples, links, and qualifications with the source. When practical, run
   changed examples with `uv run` and check documented commands.
4. Run `git diff --check` for tracked changes; check new files for whitespace as well.
5. Report checks performed and any that could not run. There is no configured docs build
   at present; do not claim one passed. Commit only when the user asks.
