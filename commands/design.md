---
description: Architecture and software-design review of a PR, MR, branch, or diff grounded in Punchcard's thirty classic engineering books — read-only, runs before /punchcard in autonomous pipelines
argument-hint: <PR/MR url | branch | range> [--output <path>]
---

Run the Punchcard design review on the given target.

Load the skill before anything else. It is the `punchcard-design` skill of this
plugin (in Claude Code: the Skill tool, `punchcard:punchcard-design`), and its
text is `skills/punchcard-design/SKILL.md`, beside this `commands/` folder. This
command's own text is not the method, and the file is not somewhere to search
the disk for.

Target: $ARGUMENTS — a GitHub PR / GitLab MR URL, a commit range, or a branch
in the current repository, optionally followed by `--output <path>` for File
mode. No argument: uncommitted work (`git diff HEAD`), or the current branch
against the repository's default branch.

Follow `skills/punchcard-design/SKILL.md` completely — including its read-only
discipline (no worktrees, no builds, no tests, no subagents), revision-pinned
acquisition for branches and PR/MR URLs, all five architectural lenses,
full-chapter constitution reads before judging, the five-point design gate,
verified `path:line` snippets, canonical book/principle citations, and verdict
ladder. Render in the conversation (or write to `--output <path>` in File
mode); this command does not post into a PR/MR.

Reply in the language of the user's message around this command, keeping the
verdict headings (`Right shape.`, `Reshape …`, `Wrong shape. Talk before more
code.`) in English. Start directly at the verdict heading (or, in File mode,
write the file and return the path and verdict line only).
