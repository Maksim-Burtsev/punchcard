#!/usr/bin/env python3
"""Tests for skills/punchcard/scripts/pack.sh.

    python3 scripts/test_pack.py

Builds a throwaway git repository in a temp directory, runs pack.sh (including
under /bin/bash 3.2 when present), and deletes everything afterwards.
Standard library only.
"""

import os
import shutil
import stat
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PACK = ROOT / "skills/punchcard/scripts/pack.sh"
SCRATCH = ROOT / "skills/punchcard/scripts/scratch.sh"
BASH = "/bin/bash" if Path("/bin/bash").exists() else "bash"


class PackTest(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp(prefix="pack-test-")).resolve()
        self.addCleanup(self._cleanup_root)
        self.tmp = self.root / "tmp"
        self.tmp.mkdir()
        self.env = dict(
            os.environ,
            TMPDIR=str(self.tmp),
            GIT_CONFIG_NOSYSTEM="1",
            GIT_CONFIG_GLOBAL=os.devnull,
            GIT_AUTHOR_NAME="t",
            GIT_AUTHOR_EMAIL="t@example.com",
            GIT_COMMITTER_NAME="t",
            GIT_COMMITTER_EMAIL="t@example.com",
        )
        self.repo = self.root / "repo"
        self.repo.mkdir()
        self.git("init", "-q")

    def _cleanup_root(self):
        for p in self.root.rglob("*"):
            try:
                if not p.is_symlink():
                    p.chmod(p.stat().st_mode | stat.S_IWUSR | (stat.S_IXUSR if p.is_dir() else 0))
            except OSError:
                pass
        try:
            self.root.chmod(self.root.stat().st_mode | stat.S_IWUSR | stat.S_IXUSR)
        except OSError:
            pass
        shutil.rmtree(self.root, ignore_errors=True)

    def git(self, *args, cwd=None):
        return subprocess.run(
            ["git", "-C", str(cwd or self.repo), *args],
            env=self.env,
            check=True,
            capture_output=True,
            text=True,
        ).stdout.strip()

    def write(self, rel, data):
        p = self.repo / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        if isinstance(data, bytes):
            p.write_bytes(data)
        else:
            p.write_text(data)
        return p

    def run_pack(self, scratch, base, head, extra_args=(), env_overrides=None, cwd=None):
        env = dict(self.env, **(env_overrides or {}))
        r = subprocess.run(
            [BASH, str(PACK), str(scratch), str(base), str(head), *map(str, extra_args)],
            env=env,
            cwd=str(cwd or self.tmp),
            capture_output=True,
            text=True,
        )
        self.assertEqual(r.returncode, 0, r.stderr)
        out_path = Path(r.stdout.strip())
        self.assertEqual(out_path, Path(scratch) / "pack.md")
        self.assertTrue(out_path.is_file())
        # No leftover .pack-* temp dirs in scratch
        leftovers = [p.name for p in Path(scratch).iterdir() if p.name.startswith(".pack-")]
        self.assertEqual(leftovers, [])
        return out_path.read_text()

    def tree_snapshot(self, d):
        snap = {}
        for p in sorted(Path(d).rglob("*")):
            rel = str(p.relative_to(d))
            if p.is_file() and not p.is_symlink():
                snap[rel] = p.read_bytes()
            elif p.is_dir():
                snap[rel + "/"] = b"<dir>"
        return snap

    # 1. Normal change: commits, +/- counts, whole-function diff, symbol uses (tests apart)

    def test_normal_change_and_symbol_uses(self):
        self.write(
            "src/billing.py",
            "TAX_RATE = 10\n\n"
            "class Invoice:\n"
            "    def untouched_helper(self):\n"
            "        return 1\n\n"
            "    def compute_total(self, subtotal):\n"
            "        header = 'invoice'  # top of function, >3 lines above edit\n"
            "        a = subtotal\n"
            "        b = TAX_RATE\n"
            "        c = a * b\n"
            "        return a + c\n",
        )
        self.write(
            "src/checkout.py",
            "from src.billing import Invoice, TAX_RATE\n\n"
            "def run_checkout(amount):\n"
            "    inv = Invoice()\n"
            "    return inv.compute_total(amount), TAX_RATE\n",
        )
        self.write(
            "tests/test_billing.py",
            "from src.billing import Invoice, TAX_RATE\n\n"
            "def test_total():\n"
            "    assert Invoice().compute_total(100) == 1100\n"
            "    assert TAX_RATE == 10\n",
        )
        self.git("add", ".")
        self.git("commit", "-qm", "initial billing")
        base = self.git("rev-parse", "HEAD")

        self.write(
            "src/billing.py",
            "TAX_RATE = 12\n\n"
            "class Invoice:\n"
            "    def untouched_helper(self):\n"
            "        return 1\n\n"
            "    def compute_total(self, subtotal):\n"
            "        header = 'invoice'  # top of function, >3 lines above edit\n"
            "        a = subtotal\n"
            "        b = TAX_RATE\n"
            "        c = (a * b) // 100\n"
            "        return a + c\n",
        )
        self.git("commit", "-qam", "fix tax division in compute_total")
        head = self.git("rev-parse", "HEAD")

        scratch = Path(
            subprocess.run(
                [BASH, str(SCRATCH), "init", str(self.repo), base, head, "--pid", str(os.getpid())],
                env=self.env,
                check=True,
                capture_output=True,
                text=True,
            ).stdout.strip()
        )
        self.addCleanup(
            subprocess.run,
            [BASH, str(SCRATCH), "cleanup", str(self.repo), str(scratch)],
            env=self.env,
            capture_output=True,
        )

        pack = self.run_pack(scratch, base, head)

        self.assertIn("fix tax division in compute_total", pack)
        self.assertIn("`src/billing.py` (+2 -2)", pack)
        # Whole-function context (-W) keeps the start of compute_total even >3 lines away
        self.assertIn("header = 'invoice'  # top of function, >3 lines above edit", pack)
        # Changed symbols found
        self.assertIn("### `TAX_RATE`", pack)
        self.assertIn("### `compute_total`", pack)
        # Untouched sibling method was NOT grepped as a changed symbol
        self.assertNotIn("### `untouched_helper`", pack)
        # Non-test and test uses separated
        ct_section = pack.split("### `compute_total`", 1)[1]
        non_test, test_part = ct_section.split("Test uses:\n", 1)
        self.assertIn("src/checkout.py:5:", non_test)
        self.assertNotIn("tests/test_billing.py", non_test)
        self.assertIn("tests/test_billing.py:4:", test_part)
        # Definition line itself is excluded from "other uses"
        self.assertNotIn("src/billing.py:7:    def compute_total", non_test)

    # 2. Renamed, deleted and binary files, plus paths with spaces

    def test_renamed_deleted_binary_and_paths_with_spaces(self):
        self.write(
            "dir with space/old calc.py",
            "def price_with_fee(x):\n    return x + 5\n",
        )
        self.write(
            "legacy dir/obsolete.py",
            "def removed_fn(v):\n    return v * 2\n",
        )
        self.write(
            "app dir/main app.py",
            "def run():\n"
            "    a = price_with_fee(10)\n"
            "    b = removed_fn(3)\n"
            "    return a + b\n",
        )
        self.write(
            "tests/space tests/test_calc.py",
            "def test_fee():\n    assert price_with_fee(10) == 15\n",
        )
        self.write("assets/icon file.bin", b"\x00\x01\x02\x03old-binary")
        self.git("add", ".")
        self.git("commit", "-qm", "base with spaces and binary")
        base = self.git("rev-parse", "HEAD")

        self.git("mv", "dir with space/old calc.py", "dir with space/new calc.py")
        self.write(
            "dir with space/new calc.py",
            "def price_with_fee(x):\n    return x + 7\n",
        )
        self.git("rm", "-q", "legacy dir/obsolete.py")
        self.write("assets/icon file.bin", b"\x00\x01\x09\xffnew-binary-payload")
        self.git("add", ".")
        self.git("commit", "-qm", "rename space file, delete obsolete, update binary")
        head = self.git("rev-parse", "HEAD")

        scratch = self.tmp / "manual-scratch"
        pack = self.run_pack(scratch, base, head, cwd=self.repo)

        self.assertIn("`dir with space/old calc.py` -> `dir with space/new calc.py` (+1 -1, renamed)", pack)
        self.assertIn("`legacy dir/obsolete.py` (+0 -2, deleted)", pack)
        self.assertIn("`assets/icon file.bin` (binary)", pack)

        # Renamed function with space path has its non-test and test callers listed apart
        self.assertIn("### `price_with_fee` (`dir with space/new calc.py:1`)", pack)
        fee_sec = pack.split("### `price_with_fee`", 1)[1].split("### ", 1)[0]
        non_test, test_part = fee_sec.split("Test uses:\n", 1)
        self.assertIn("app dir/main app.py:2:", non_test)
        self.assertIn("tests/space tests/test_calc.py:2:", test_part)

        # Deleted function still catches dangling caller in app dir/main app.py!
        self.assertIn("### `removed_fn`", pack)
        rem_sec = pack.split("### `removed_fn`", 1)[1].split("### ", 1)[0]
        self.assertIn("app dir/main app.py:3:", rem_sec)

    # 3. Every cut is announced in the file and names what was cut

    def test_cuts_are_announced_with_names(self):
        self.write("alpha.py", "def alpha_fn():\n    return 0\n")
        self.write("beta.py", "def beta_fn():\n    return 0\n")
        self.write("caller_a.py", "x = alpha_fn()\n")
        self.write("caller_b.py", "y = alpha_fn()\n")
        self.write("tests/test_alpha.py", "def test_a():\n    assert alpha_fn() == 1\n    assert alpha_fn() == 1\n")
        self.git("add", ".")
        self.git("commit", "-qm", "base")
        base = self.git("rev-parse", "HEAD")

        # Trigger real default per-file diff cap (>500 lines) on alpha.py without env overrides,
        # plus add a second file gamma_omitted.py to test total diff / file / commit / symbol / hit cuts.
        big_body = "\n".join(f"    step_{i} = {i}" for i in range(530))
        self.write("alpha.py", f"def alpha_fn():\n{big_body}\n    return step_529\n")
        self.git("commit", "-qam", "commit one: grow alpha_fn past default 500-line per-file cap")
        first_commit = self.git("rev-parse", "--short", "HEAD")

        self.write("beta.py", "def beta_fn():\n    return 2\n")
        self.write("gamma_cut.py", "def gamma_fn():\n    return 3\n")
        self.git("add", ".")
        self.git("commit", "-qm", "commit two: touch beta and gamma")
        head = self.git("rev-parse", "HEAD")

        # 3a. Default caps: alpha.py (>500 lines) cut is announced and names alpha.py, while beta.py still appears!
        pack_default = self.run_pack(self.tmp / "sc-default", base, head, cwd=self.repo)
        self.assertIn("[TRUNCATED diff for alpha.py:", pack_default)
        self.assertIn("alpha.py", pack_default)
        self.assertIn("diff --git a/beta.py b/beta.py", pack_default)

        # 3b. Tight caps across all parts: every cut names the omitted commit, file, symbol, or caller file
        pack_capped = self.run_pack(
            self.tmp / "sc-tight",
            base,
            head,
            cwd=self.repo,
            env_overrides={
                "PACK_MAX_COMMITS": "1",
                "PACK_MAX_FILES": "2",
                "PACK_MAX_DIFF_LINES": "20",
                "PACK_MAX_SYMBOLS": "2",
                "PACK_MAX_REPO_HITS": "1",
                "PACK_MAX_TEST_HITS": "1",
            },
        )
        self.assertIn(f"[TRUNCATED commits: omitted 1 older commits: {first_commit}]", pack_capped)
        self.assertIn("[TRUNCATED changed files: omitted 1 files: gamma_cut.py]", pack_capped)
        self.assertIn("[TRUNCATED diff: cap reached", pack_capped)
        self.assertIn("beta.py", pack_capped.split("[TRUNCATED diff:", 1)[1])
        self.assertIn("gamma_cut.py", pack_capped.split("[TRUNCATED diff:", 1)[1])
        self.assertIn("[TRUNCATED symbols: omitted 1 changed symbols: gamma_fn]", pack_capped)
        self.assertIn("[TRUNCATED non-test uses of alpha_fn: omitted 1 hits in caller_b.py]", pack_capped)
        self.assertIn("[TRUNCATED test uses of alpha_fn: omitted 1 hits in tests/test_alpha.py]", pack_capped)

    # 4. Strictly read-only for the user's repo (byte snapshot + chmod a-w)

    def test_no_write_to_user_repo(self):
        self.write("lib.rs", "pub fn compute(v: i32) -> i32 {\n    v + 1\n}\n")
        self.write("main.rs", "fn main() {\n    println!(\"{}\", lib::compute(2));\n}\n")
        self.git("add", ".")
        self.git("commit", "-qm", "base")
        base = self.git("rev-parse", "HEAD")

        self.write("lib.rs", "pub fn compute(v: i32) -> i32 {\n    v * 3\n}\n")
        self.git("commit", "-qam", "head")
        head = self.git("rev-parse", "HEAD")

        scratch = Path(
            subprocess.run(
                [BASH, str(SCRATCH), "init", str(self.repo), base, head, "--pid", str(os.getpid())],
                env=self.env,
                check=True,
                capture_output=True,
                text=True,
            ).stdout.strip()
        )
        self.addCleanup(
            subprocess.run,
            [BASH, str(SCRATCH), "cleanup", str(self.repo), str(scratch)],
            env=self.env,
            capture_output=True,
        )

        # Dirty working tree + untracked file in user's repo
        self.write("lib.rs", "pub fn compute(v: i32) -> i32 {\n    v - 999 // dirty user edit\n}\n")
        self.write("untracked_notes.txt", "user WIP\n")

        before = self.tree_snapshot(self.repo)

        # Make the entire user repo (including .git/) non-writable on disk
        all_paths = sorted(self.repo.rglob("*"), key=lambda p: len(p.parts), reverse=True)
        for p in all_paths:
            if not p.is_symlink():
                p.chmod(p.stat().st_mode & ~(stat.S_IWUSR | stat.S_IWGRP | stat.S_IWOTH))
        self.repo.chmod(self.repo.stat().st_mode & ~(stat.S_IWUSR | stat.S_IWGRP | stat.S_IWOTH))

        try:
            pack = self.run_pack(scratch, base, head)
            # Also test running directly against --repo self.repo while self.repo is read-only
            pack_direct = self.run_pack(self.tmp / "ro-direct", base, head, extra_args=("--repo", self.repo))
        finally:
            self.repo.chmod(self.repo.stat().st_mode | stat.S_IWUSR | stat.S_IXUSR)
            for p in reversed(all_paths):
                if not p.is_symlink():
                    p.chmod(p.stat().st_mode | stat.S_IWUSR | (stat.S_IXUSR if p.is_dir() else 0))

        after = self.tree_snapshot(self.repo)
        self.assertEqual(before, after, "pack.sh mutated the user's repository")
        self.assertIn("v * 3", pack)
        self.assertNotIn("dirty user edit", pack)
        self.assertEqual(pack, pack_direct)

    # 5. Multi-language declarations (Rust, Go, TypeScript) and clean failure on bad SHA

    def test_rust_go_ts_symbols_and_bad_sha_failure(self):
        self.write(
            "src/adapter.rs",
            "pub const DEFAULT_SCALE: u32 = 1;\n\n"
            "pub struct CocoaAdapter<T> { pub inner: T }\n\n"
            "impl<T: Into<Vec<u8>>> Runner for CocoaAdapter<T> {\n"
            "    pub fn new(inner: T) -> Self { Self { inner } }\n"
            "    pub(crate) fn pump_events(&mut self) -> bool {\n"
            "        true\n"
            "    }\n"
            "}\n",
        )
        self.write(
            "pkg/server.go",
            "package pkg\n\nconst (\n\tModeFast = 1\n)\n\n"
            "type Handler struct{}\n\n"
            "func (h *Handler) ServeBatch(n int) int {\n\treturn n\n}\n",
        )
        self.write(
            "web/client.ts",
            "export interface RequestOpts { timeoutMs: number }\n"
            "export const buildUrl = (p: string) => `/api/${p}`;\n",
        )
        self.write(
            "src/caller.rs",
            "fn run() {\n    let mut a = CocoaAdapter::new(vec![]);\n    a.pump_events();\n    let _ = DEFAULT_SCALE;\n}\n",
        )
        self.write("pkg/server_test.go", "package pkg\nfunc TestS() { var h Handler; _ = h.ServeBatch(ModeFast) }\n")
        self.git("add", ".")
        self.git("commit", "-qm", "base polyglot")
        base = self.git("rev-parse", "HEAD")

        self.write(
            "src/adapter.rs",
            "pub const DEFAULT_SCALE: u32 = 2;\n\n"
            "pub struct CocoaAdapter<T> { pub inner: T }\n\n"
            "impl<T: Into<Vec<u8>>> Runner for CocoaAdapter<T> {\n"
            "    pub fn new(inner: T, flag: bool) -> Self { let _ = flag; Self { inner } }\n"
            "    pub(crate) fn pump_events(&mut self) -> bool {\n"
            "        false\n"
            "    }\n"
            "}\n",
        )
        self.write(
            "pkg/server.go",
            "package pkg\n\nconst (\n\tModeFast = 2\n)\n\n"
            "type Handler struct{}\n\n"
            "func (h *Handler) ServeBatch(n int) int {\n\treturn n + 1\n}\n",
        )
        self.write(
            "web/client.ts",
            "export interface RequestOpts { timeoutMs: number; retries?: number }\n"
            "export const buildUrl = (p: string) => `/v2/${p}`;\n",
        )
        self.git("commit", "-qam", "head polyglot")
        head = self.git("rev-parse", "HEAD")

        pack = self.run_pack(self.tmp / "poly", base, head, cwd=self.repo)
        for sym in ("DEFAULT_SCALE", "CocoaAdapter", "pump_events", "ModeFast", "ServeBatch", "RequestOpts", "buildUrl"):
            self.assertIn(f"### `{sym}`", pack)
        self.assertIn("src/caller.rs:3:    a.pump_events();", pack)
        self.assertIn("pkg/server_test.go:2:", pack)

        # Bad SHA exits non-zero and leaves no pack.md or .pack-* behind
        bad_scratch = self.tmp / "bad-scratch"
        r = subprocess.run(
            [BASH, str(PACK), str(bad_scratch), base, "deadbeefdeadbeef"],
            env=self.env,
            cwd=str(self.repo),
            capture_output=True,
            text=True,
        )
        self.assertNotEqual(r.returncode, 0)
        self.assertFalse((bad_scratch / "pack.md").exists())


if __name__ == "__main__":
    unittest.main(verbosity=2)
