---
description: Verify fixes against an earlier Punchcard review — three questions, two rounds at most, then a human
argument-hint: <PR/MR url | number | branch | --review <path>>
---

Run punchcard verify on the given target.

Load the method before anything else. It is `skills/punchcard/VERIFY.md`,
beside this `commands/` folder: the same directory as the `punchcard`
skill's `SKILL.md`, next to its `constitution/` and `scripts/`. Load the
skill first (in Claude Code: the Skill tool, `punchcard:punchcard`), then
read `VERIFY.md` from that directory, whole. Verify uses parts of
`SKILL.md` by name, so both are needed, but the method is `VERIFY.md`, not
the Process in `SKILL.md`. This command's own text is not the method, and
neither file is somewhere to search the disk for.

Target: $ARGUMENTS — a GitHub PR / GitLab MR URL, or a bare number resolved
against the current repository's origin; a branch in the current
repository; or `--review <path>`, a review an earlier run wrote in File
mode. No argument: the current branch.

Verify the fixes exactly as `VERIFY.md` prescribes — where the earlier
review comes from, the round budget, the three questions, the render and
its last line. When the earlier review is posted on the PR/MR, the verify
updates it there, following `SKILL.md`'s "Posting to a PR/MR" section with
its confirmation and its degradation ladder. `VERIFY.md` is the single
source of truth; this command only names the target.
