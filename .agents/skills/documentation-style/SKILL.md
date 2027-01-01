---
name: documentation-style
description: "Use before creating, editing, moving, or reviewing composeui-cad documentation, including README.md, the site in docs/, Python and C++ docstrings, AGENTS.md, and repository skills, also when the documentation changes as part of a coding task. Apply clear technical English and verify claims against the current code and build configuration."
---

# Documentation Style

Use ASD-STE100 principles to make documentation easier to read. These are writing
principles, not a claim of formal compliance. For a wording-only edit, preserve meaning;
for a feature change, update the technical contract to match the verified behavior.

Code comments are out of scope. `AGENTS.md` ("Code style") covers them: they explain why.

## Choose the location

| Document | Audience | Owns |
| --- | --- | --- |
| `README.md` | Newcomers | What the package does, a picture, a first example, the installation, and links |
| `docs/getting-started.md`, `docs/user-guide/`, `docs/examples-guide.md` | Users of the package | What a user wants to do, with an example, then its limits and errors |
| `docs/technical-guide/` | Contributors | The build, the tests, the architecture, and the native viewer |
| `CHANGELOG.md`, `ROADMAP.md` | Users of the package | What changed in each version, and what comes next |
| Docstrings and `.pyi` files | Callers of the Python API | The contract at its point of use |
| `AGENTS.md` | Coding agents | The commands, and the rules that most tasks need. Each session reads it whole: a test limits its length |
| `.agents/skills/*/SKILL.md` | Coding agents | One focused workflow |

- The site of `docs/` is built with Sphinx (`make docs`). Its API reference comes from the
  docstrings. A new page needs a line in the `toctree` of the page above it.
- Keep `README.md` short and attractive. Put the details in `docs/`, and link to them.
- Start a page of `docs/user-guide/` with what the reader wants to do, code that runs on
  `examples/shaft_support.step`, and what it prints. Put the rare cases at the end, in "Good to
  know". `tests/test_docs.py` runs the code of each page and compares what it prints with the `text`
  blocks.
- Show what the reader would see: this package is visual. `docs/screenshots.py` makes each image,
  with the same API as the page. Describe the image in its alternative text.
- Keep the full list of the attributes and arguments in the docstrings. A page names only the ones
  that it uses.
- Run `make screenshots` after a change that shows in the images of `docs/images/`.
- `README.md` is also the package's long description (`readme` in `pyproject.toml`). Write it for
  a reader who has not seen the code.
- Keep one authoritative explanation, and link to it. `AGENTS.md` lists the commands, and
  `docs/technical-guide/development.md` explains them: a new command goes in both.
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

For substantive edits, check `src/composeui_cad/`, `cpp/`, `CMakeLists.txt`, `pyproject.toml`, and
`Makefile` as relevant. Verify an inherited Makefile target before you suggest it;
`docs/technical-guide/development.md` records the current limitations. If a claim looks wrong, check
the code and say that you corrected a fact.

## Workflow

1. Read the affected text, related code, and working-tree status. Preserve unrelated work.
2. Choose the right location and make the requested change. Avoid unrelated restructuring.
3. Search the other documents for each name or behavior that changes.
4. Compare claims, examples, links, and qualifications with the source. Run changed examples
   with `uv run` and check documented commands when practical.
5. Run `git diff --check` for tracked changes; check new files for whitespace as well.
6. Report checks performed and any that could not run. A documentation-only change needs `make
   docs`, and `make test PYTEST_ARGS="-k test_docs"` if it changes the code of a page,
   or `-k test_agent_instructions` if it changes `AGENTS.md` or a skill.
   It does not need the full `make test`.
