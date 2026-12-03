#!/usr/bin/env python3
"""Kill-test for skills/punchcard/scripts/scratch.sh.

    python3 scripts/test_scratch_cleanup.py

Builds a throwaway git repository in a temp directory, points the helper's
TMPDIR there so no real scratch directory is ever looked at, and deletes it
all afterwards. Standard library only.
"""

import os
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

HELPER = Path(__file__).resolve().parent.parent / "skills/punchcard/scripts/scratch.sh"
HOUR = 3600


class ScratchTest(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp(prefix="scratch-test-")).resolve()
        self.addCleanup(shutil.rmtree, self.root, True)
        self.tmp = self.root / "tmp"      # the helper's TMPDIR
        self.out = self.root / "out"      # where review.md goes, outside any scratch
        self.tmp.mkdir()
        self.out.mkdir()
        self.env = dict(os.environ, TMPDIR=str(self.tmp), GIT_CONFIG_NOSYSTEM="1",
                        GIT_CONFIG_GLOBAL=os.devnull, GIT_AUTHOR_NAME="t",
                        GIT_AUTHOR_EMAIL="t@example.com", GIT_COMMITTER_NAME="t",
                        GIT_COMMITTER_EMAIL="t@example.com")

        self.repo = self.root / "repo"
        self.repo.mkdir()
        self.git("init", "-q")
        (self.repo / "app.py").write_text("x = 1\n")
        self.git("add", ".")
        self.git("commit", "-qm", "base")
        self.base = self.git("rev-parse", "HEAD")
        (self.repo / "app.py").write_text("x = 2\n")
        self.git("commit", "-qam", "head")
        self.head = self.git("rev-parse", "HEAD")

        # The user's own worktrees: one live, one whose directory is gone.
        # `git worktree prune` would drop the second; the helper must not.
        self.user_wt = self.root / "user-wt"
        self.git("worktree", "add", "-q", "--detach", str(self.user_wt), self.base)
        stale = self.root / "user-stale"
        self.git("worktree", "add", "-q", "--detach", str(stale), self.base)
        shutil.rmtree(stale)
        self.user_entries = {str(self.user_wt), str(stale)}

        # The user's build output, which seeding may read and never write.
        self.user_target = self.repo / "target"
        (self.user_target / "debug").mkdir(parents=True)
        (self.user_target / "debug" / "app").write_text("user build\n")

    # helpers

    def git(self, *args, cwd=None):
        return subprocess.run(["git", "-C", str(cwd or self.repo), *args], env=self.env,
                              check=True, capture_output=True, text=True).stdout.strip()

    def helper(self, *args):
        r = subprocess.run(["bash", str(HELPER), *map(str, args)], env=self.env,
                           capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        return r.stdout.strip()

    def worktrees(self):
        out = self.git("worktree", "list", "--porcelain")
        return {line[len("worktree "):] for line in out.splitlines() if line.startswith("worktree ")}

    def registered_under(self, d):
        return {w for w in self.worktrees() if w.startswith(str(d) + "/")}

    def live_owner(self):
        p = subprocess.Popen(["sleep", "600"])
        self.addCleanup(lambda: (p.poll() is None and p.kill(), p.wait()))
        return p

    def snapshot(self, d):
        return {str(p.relative_to(d)): p.read_bytes() for p in sorted(Path(d).rglob("*")) if p.is_file()}

    def age(self, d, hours):
        t = time.time() - hours * HOUR
        os.utime(d, (t, t))

    def markerless(self, name, hours):
        d = self.tmp / name
        d.mkdir()
        self.git("worktree", "add", "-q", "--detach", str(d / "head"), self.head)
        self.age(d, hours)
        return d

    def assert_gone(self, d):
        self.assertFalse(d.exists(), f"{d} still on disk")
        self.assertEqual(self.registered_under(d), set(), f"{d} still registered")

    def assert_user_untouched(self):
        self.assertTrue(self.user_entries <= self.worktrees(), "user's worktree entries dropped")
        self.assertTrue((self.user_wt / "app.py").exists())
        self.assertEqual(self.snapshot(self.user_target), {"debug/app": b"user build\n"})

    # 1. the kill-test

    def test_sweep_removes_dead_owner_and_spares_live_one(self):
        owner_a, owner_b = self.live_owner(), self.live_owner()

        a = Path(self.helper("init", self.repo, self.base, self.head,
                             "--pid", owner_a.pid, "--target", self.user_target))
        self.git("worktree", "add", "-q", "--detach", str(a / "exp-1"), self.base)
        review_a = self.out / "review-a.md"
        review_a.write_text("## 🟢 Ship it.\n")          # rendered and posted

        b = Path(self.helper("init", self.repo, self.base, self.head, "--pid", owner_b.pid))
        b_before = self.snapshot(b)
        self.assertTrue(a.exists(), "init of B swept A while A's owner was alive")

        for d in (a, b):
            self.assertTrue(d.name.startswith("punchcard-"))
            self.assertEqual(d.parent, self.tmp)
        self.assertEqual(self.registered_under(a), {f"{a}/base", f"{a}/head", f"{a}/exp-1"})
        self.assertEqual(self.registered_under(b), {f"{b}/base", f"{b}/head"})
        marker = dict(l.split("=", 1) for l in (a / ".punchcard-owner").read_text().splitlines())
        self.assertEqual(marker["pid"], str(owner_a.pid))
        self.assertEqual(Path(marker["repo"]), (self.repo / ".git").resolve())
        self.assertLessEqual(abs(int(marker["started"]) - time.time()), 60)

        owner_a.send_signal(signal.SIGKILL)               # A dies before its cleanup
        owner_a.wait()                                    # reap: a zombie still answers kill -0

        self.helper("sweep", self.repo)                   # review C starts

        self.assert_gone(a)
        self.assertEqual(review_a.read_text(), "## 🟢 Ship it.\n")
        self.assertEqual(self.registered_under(b), {f"{b}/base", f"{b}/head"})
        self.assertEqual(self.snapshot(b), b_before)
        self.assert_user_untouched()

    # 2. no marker, or no usable pid: 24 hours, never 4

    def test_age_fallback_is_24_hours(self):
        old = self.markerless("punchcard-old000", hours=25)
        slept = self.markerless("punchcard-slept0", hours=5)     # coordinator slept 4h+
        garbled = self.markerless("punchcard-garb00", hours=25)
        (garbled / ".punchcard-owner").write_text("pid=not-a-pid\n")
        self.age(garbled, 25)
        foreign = self.tmp / "punchcard-other0"                  # no worktree of this repo
        foreign.mkdir()
        self.age(foreign, 48)

        self.helper("sweep", self.repo)

        self.assert_gone(old)
        self.assert_gone(garbled)
        self.assertEqual(self.registered_under(slept), {f"{slept}/head"})
        self.assertTrue((slept / "head" / "app.py").exists())
        self.assertTrue(foreign.exists())
        self.assert_user_untouched()

    def test_sweep_leaves_other_repositories_alone(self):
        other = self.root / "other"
        other.mkdir()
        self.git("init", "-q", cwd=other)
        (other / "f").write_text("1\n")
        self.git("add", ".", cwd=other)
        self.git("commit", "-qm", "one", cwd=other)
        sha = self.git("rev-parse", "HEAD", cwd=other)
        owner = self.live_owner()
        d = Path(self.helper("init", other, sha, sha, "--pid", owner.pid))
        owner.kill()
        owner.wait()

        self.helper("sweep", self.repo)                   # dead owner, but not this repo's

        self.assertTrue((d / "head" / "f").exists())
        self.helper("sweep", other)
        self.assertFalse(d.exists())

    # 3. the seed is a copy, never a window into the user's target/

    def test_seed_target_is_independent(self):
        dest = self.tmp / "punchcard-seed00" / "head" / "target"
        mode = self.helper("seed-target", self.user_target, dest)
        print(f"\n  seed-target took the '{mode}' path", file=sys.stderr)
        self.assertIn(mode, {"cloned", "empty"})
        self.assertFalse(dest.is_symlink())
        if mode == "cloned":
            self.assertEqual(self.snapshot(dest), {"debug/app": b"user build\n"})
            (dest / "debug" / "app").write_text("scratch build\n")
            (dest / "debug" / "new").write_text("only in scratch\n")
        else:
            self.assertEqual(list(dest.iterdir()), [])
        self.assert_user_untouched()

        r = subprocess.run(["bash", str(HELPER), "seed-target", self.user_target, dest],
                           env=self.env, capture_output=True, text=True)
        self.assertNotEqual(r.returncode, 0, "seeding over an existing target must refuse")

    def test_seed_target_off_volume_is_empty(self):
        # macOS: /usr/share sits on the sealed system volume, scratch on the data
        # volume. cp -c would silently copy byte for byte; the helper must not.
        src = Path("/usr/share/man")
        mounts = {subprocess.run(["df", "-P", str(p)], capture_output=True, text=True)
                  .stdout.splitlines()[-1].split()[-1] for p in (src, self.tmp)}
        if sys.platform != "darwin" or len(mounts) < 2:
            self.skipTest("needs a source on another volume")
        dest = self.tmp / "punchcard-seed01" / "head" / "target"
        self.assertEqual(self.helper("seed-target", src, dest), "empty")
        self.assertEqual(list(dest.iterdir()), [])

    # 4. end order: review.md outside scratch outlives the cleanup

    def test_cleanup_keeps_review_outside_scratch(self):
        d = Path(self.helper("init", self.repo, self.base, self.head, "--pid", os.getpid()))
        self.git("worktree", "add", "-q", "--detach", str(d / "exp-1"), self.head)
        review = self.out / "review.md"
        review.write_text("## 🟡 Ship with care.\n")

        self.helper("cleanup", self.repo, d)

        self.assert_gone(d)
        self.assertEqual(review.read_text(), "## 🟡 Ship with care.\n")
        self.assert_user_untouched()


if __name__ == "__main__":
    unittest.main(verbosity=2)
