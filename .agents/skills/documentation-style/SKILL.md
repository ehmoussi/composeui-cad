---
name: documentation-style
description: "Use before creating, editing, moving, or reviewing composeui-cad documentation, including README.md, Python and C++ docstrings, AGENTS.md, and repository skills, also when the documentation changes as part of a coding task. Apply clear technical English and verify claims against the current code and build configuration."
---

# Documentation Style

Use ASD-STE100 principles to make documentation easier to read. These are writing
principles, not a claim of formal compliance. For a wording-only edit, preserve meaning;
for a feature change, update the technical contract to match the verified behavior.

Code comments are out of scope. `AGENTS.md` ("Code style") covers them: they explain why.

## Choose the location

| Document | Audience | Owns |
| --- | --- | --- |
| `README.md` | Users of the package | Scope, what exists, installation and build requirements, running the examples, importing the package, loading a STEP file, changing, measuring, and writing parts, showing a model in a ComposeUI application, and viewer errors and recovery |
| Docstrings and `.pyi` files | Callers of the Python API | The contract at its point of use |
| `AGENTS.md` | Coding agents | Setup, commands, architecture, and project rules |
| `.agents/skills/*/SKILL.md` | Coding agents | One focused workflow |

- Add other documentation only when the task calls for it. There is no documentation site,
  changelog, or documentation build.
- `README.md` is also the package's long description (`readme` in `pyproject.toml`). Write it for
  a reader who has not seen the code.
- Keep one authoritative explanation per audience, and link to it. Setup and test commands are
  in both `README.md` and `AGENTS.md`: change both.
- Put agent rules in `AGENTS.md` or a skill, not in `README.md`.
- Put a section where a reader who follows the document in order needs it, not always at the end.

## Write a docstring

- Start a class docstring with what the object is or does. Start a function docstring with an
  imperative verb. Ruff checks the configured docstring rules.
- Make the first sentence clear without the code. Keep the docstring brief.
- State what a caller cannot guess: errors, signals, the required context, ownership, and what
  happens after a failure. `QtCadWidget` is an example.
- Use reStructuredText double backticks for names, as the current docstrings do.
- Leave out plans and internal design. Put them in a code comment or in the plan.
- Read the docstring again when the code changes.

## Write clearly

- Write short sentences with one main idea. Aim for at most 20 words in an instruction and 25 in
  a description. Do not shorten an exact name or remove a qualification to meet this limit.
- Prefer active voice and name the actor: the widget, the native viewer, Qt, OCCT, or the caller.
- Use direct verbs in instructions, numbered lists for ordered steps, and bullets for
  options. Put conditions before instructions when that makes the order clear.
- Use consistent terms: Python package, native extension, binding, widget, viewer, model, and
  OCCT.
- Keep Wayland and EGL apart: EGL also works on X11. Explain specialized terms when the reader
  needs it.
- Avoid ambiguous pronouns, chains of nouns, and unexplained slash combinations.
- Put paths, commands, API names, versions, and configuration values in backticks.
- Wrap Markdown prose at 100 characters, without breaking links, code, or table rows.

## Preserve the contract

Keep exact commands, names, versions, units, prerequisites, limitations, and qualifications
when changing only wording. Do not turn "can" into "does", or an optional action into a
requirement. Keep the scope of words such as "all", "only", and "never".

Keep these distinctions:

- Existing support and a plan. Keep "experimental" until the checks that remove it pass.
- Reading the source and running a command.
- Software OpenGL and hardware rendering; X11 with EGL and native Wayland.
- Downloading OCCT, installing it, linking it, and including it in a wheel.

For substantive edits, check `src/composeui_cad/`, `src/core.cpp`, `src/viewer.cpp`,
`CMakeLists.txt`, `pyproject.toml`, and `Makefile` as relevant. Verify an inherited
Makefile target before you suggest it; `AGENTS.md` records the current limitations. If a claim looks
wrong, check the code and say that you corrected a fact.

## Workflow

1. Read the affected text, related code, and working-tree status. Preserve unrelated work.
2. Choose the right location and make the requested change. Avoid unrelated restructuring.
3. Search the other documents for each name or behavior that changes.
4. Compare claims, examples, links, and qualifications with the source. Run changed examples
   with `uv run` and check documented commands when practical.
5. Run `git diff --check` for tracked changes; check new files for whitespace as well.
6. Report checks performed and any that could not run. A documentation-only change does not need
   `make test`. Commit only when the user asks.
