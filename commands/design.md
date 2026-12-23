---
description: Architecture and software-design review of a PR, MR, branch, or diff grounded in Punchcard's thirty classic engineering books — read-only, with bounded delta re-reads (0/2..2/2) ahead of /punchcard and /punchcard:verify
argument-hint: <PR/MR url | branch | range> [--output <path>] [--review <path>] [full]
---

Run the Punchcard design review on the given target.

Load the skill before anything else. It is the `punchcard-design` skill of this
plugin (in Claude Code: the Skill tool, `punchcard:punchcard-design`), and its
text is `skills/punchcard-design/SKILL.md`, beside this `commands/` folder. This
command's own text is not the method, and the file is not somewhere to search
the disk for.

Target: $ARGUMENTS — a GitHub PR / GitLab MR URL, a commit range, or a branch
in the current repository, optionally followed by `--output <path>` (or
`--review <path>`) for File mode and bounded re-reads (`0/2` → `2/2`), and
optionally `full` to force a fresh `0/2` full review over an existing file. No
argument: uncommitted work (`git diff HEAD`), or the current branch against the
repository's default branch.

Follow `skills/punchcard-design/SKILL.md` completely — including its read-only
discipline (no worktrees, no builds, no tests, no subagents), revision-pinned
acquisition for branches and PR/MR URLs, state checks and delta-scoped re-read
rules when an earlier design marker exists, an answer to every question of its
question sheet, the principle behind every candidate read whole before judging,
the five-point design gate,
verified `path:line` snippets, canonical book citations, verdict ladder, and
exact closing `Next:` line. Render in the conversation (or write to
`--output <path>` in File mode); this command does not post into a PR/MR.

Reply in the language of the user's message around this command, keeping the
verdict headings (`Right shape.`, `Reshape …`, `Wrong shape. Talk before more
code.`) and closing `Next:` line in English. Start directly at the verdict
heading (or, in File mode, write the file and return ONLY the written path,
verdict line, and `Next:` line — or the single unchanged-SHA line, or the
two-line `2/2` cap reply when stopped).
