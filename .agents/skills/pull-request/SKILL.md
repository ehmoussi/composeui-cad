---
name: pull-request
description: "Use before pushing a composeui-cad branch, opening or updating a pull request, writing its title or body, rebasing it, following its CI, or handling two pull requests that conflict or depend on each other. Holds the checks to run before a push and the rules of a rebase."
---

# Pull Request

"Pull requests" in `AGENTS.md` says what needs the user: opening a pull request, and merging it.

## Before you push

- Handle each finding first, as the `review-findings` skill says.
- Run the tests that the change affects, `make check`, and `make typecheck`. `make check-python` is
  enough when no C or C++ changes. Run `make docs` after a change to `docs/`, `README.md`, or a
  docstring.
- Run `make test-memory-errors` after a change of C++ code that uses pointers, indices, or
  lifetimes.
- Do not run the full suite: the CI of the pull request runs it.
- Report each check that could not run, such as hardware rendering.

## The pull request

- It holds closely related changes, a commit each. It is complete when it opens: its tests,
  documentation, and `CHANGELOG.md` line are there.
- The title is the commit's subject, or one subject that covers the commits. The body says what was
  wrong or missing, what changes, and which tests cover it. Write it for a reviewer who did not see
  the conversation: no "I", "you", or "as asked". It has no AI attribution (see "Commits" in
  `AGENTS.md`).
- After a push, follow the CI until it passes, or until each failure left is one that the branch
  does not cause. Show that `main` fails in the same way before you say so. Fold each fix into the
  commit that it belongs to, check it again, and push with `git push --force-with-lease`.

## Two pull requests that conflict

The one with the smaller number goes first. The other stays a draft until then, rebased on the
branch of the first one. Find a conflict with `git fetch origin pull/N/head` and
`git merge-tree --write-tree --name-only --no-messages FETCH_HEAD HEAD`. When the first one merges,
rebase only your commits: `git rebase --onto origin/main <last commit of the other in your branch>`.
