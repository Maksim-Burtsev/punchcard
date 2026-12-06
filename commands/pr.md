---
description: Review a GitHub PR or GitLab MR with Punchcard and post the review into it
argument-hint: <PR/MR url | number> [full]
---

Run the punchcard skill on the given target and post the result.

Load the skill before anything else. It is the `punchcard` skill of this
plugin (in Claude Code: the Skill tool, `punchcard:punchcard`), and its
text is `skills/punchcard/SKILL.md`, beside this `commands/` folder. This
command's own text is not the method, and the file is not somewhere to
search the disk for.

Target: $ARGUMENTS — a GitHub PR / GitLab MR URL, or a bare number
resolved against the current repository's origin. No argument and no
inferable PR for the current branch: say so and stop.

Before reviewing, look for the earlier Punchcard review on that PR/MR, the
way the skill's "Posting to a PR/MR" section does. When it carries a verify
marker (`<!-- punchcard verify <k>/2 sha=<sha> base=<base> -->`), this run
verifies the fixes instead of reviewing again: follow
`skills/punchcard/VERIFY.md`, next to `SKILL.md`, start to finish — it
stops in one line when nothing has moved since `<sha>`, and it says how to
post. `full` after the target skips the verify and runs the full review,
which starts the verify budget over at 0/2.

Otherwise, perform the full punchcard review of that PR/MR exactly as the
skill prescribes, then post it following the skill's "Posting to a PR/MR"
section — including its interactive confirmation, its permalink and credit-line
formatting, and its degradation ladder when posting is not possible. The skill
is the single source of truth; this command only names the target and the
intent to post.
