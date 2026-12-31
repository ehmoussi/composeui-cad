---
name: review-findings
description: "Use before reporting a change of composeui-cad as done, to have the whole diff of the branch reviewed by subagents, and each time you or a subagent find a defect, a limitation, or a slowness, also one that has nothing to do with the work: says whether to fix it now or propose an issue, and how to write the issue."
---

# Review and Findings

## Have the diff reviewed by subagents

Before you report the work done, start subagents to review the whole diff of the branch
(`git diff $(git merge-base origin/main HEAD)`, after `git add -N` of the new files), not only the
last step. Give each subagent the diff and its task, not your conclusions, so that it does not only
confirm them. They read the code and do not run the tests: run those that a finding needs yourself.

- **One subagent for each skill that applies,** except `documentation-style`, `review-findings`, and
  `pull-request`. A skill applies when the diff changes what its description names. The one for
  `performance` also looks for ways to make the changed code faster or use less memory, and not only
  for what became slower.
- **One subagent for the documentation,** also when the diff changes no document. It searches
  `README.md`, `ROADMAP.md`, `docs/`, the docstrings, the `.pyi` files, `CHANGELOG.md`, `AGENTS.md`,
  and `.agents/skills/` for text that no longer matches the code. It applies the
  `documentation-style` skill to the text that it reads.
- **One subagent for the checks.** It looks for a check that the diff makes less strict: a mode or a
  rule of mypy, Pyright, Pyrefly, Ruff, clang-format, or clang-tidy, a file that a check no longer
  reads, a coverage threshold, or a new `noqa`, `type: ignore`, or `NOLINT`. Report each check made
  less strict to the user, unless they already agreed to it.

Check each finding in the code before you act on it: a subagent can be wrong. Reject one only when
it is false, or when it is a matter of taste that breaks no written rule. Then handle it as "Handle
a finding" says. Put each fix in the commit that it belongs to.

**Review at most twice.** The first review reads the whole diff. Start the second one only when a
fix changes behavior or adds code. It reads those fixes only, with the subagents whose skill they
concern. After it, check your fixes yourself. Start a subagent again only for the fix of a finding
that is severe or not rare.

Report which subagents ran, what you fixed, which findings you rejected, with the reason, and which
ones you propose as an issue.

## Handle a finding

A finding is a defect, a limitation, or a slowness that you or a subagent found, also when your work
has nothing to do with it.

- **Fix it** when the fix is small: a few lines, in a file that the change already touches, without
  a change of the public API. Fix it too when your change made the problem or made it worse, unless
  the problem is both rare and not severe. The fix of a problem that was there before gets a commit
  of its own.
- **Ask the user first** only when the fix has a tradeoff, such as a change of the API, a behavior
  lost, or something else made slower, when something prevents it, or when a rule says to ask: a
  check made less strict, a `NOLINT`, or a patch of OCCT.
- **Else propose an issue,** with your advice. The user decides. Do not propose again a limitation
  that the approved plan states.
- **Rare** means that real use needs several coincidences to meet it, or that you found no real use
  that meets it. One credible situation, such as a damaged file, a large model, or a context that Qt
  creates again, is not rare. Nor is a memory leak, a broken rule of `AGENTS.md` or of a skill, a
  text that no longer matches the code, or a test that fails by chance. When you hesitate, it is not
  rare.
- **Severe** means a wrong geometry or measurement that nothing signals, lost data, a crash, a
  deadlock, a memory leak, or a security hole.
- **Only suspected:** check it. When the check is long and the problem is not in your change,
  propose an issue that says what to check. Do not change code before the check.
- **Ask at once when the answer can change the design.** Keep the other questions, and the issues to
  open, for one list, after the last review and before you ask to open the pull request. Say for
  each one what a user does to meet it. Open the issues once the user agrees.
- **Never open an issue for a security hole:** issues are public. Tell the user only.

An issue holds what a user does to meet the problem, how often and how severely it affects them, its
cause in the code, and what a fix needs. Search the open issues and `ROADMAP.md` first. When the
problem is already there, propose what to add, and open nothing. Label it `bug`, `enhancement`, or
`documentation`.
