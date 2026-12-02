#!/usr/bin/env python3
"""Deterministic self-check for skills/punchcard/scripts/leads.py across all 5 lead classes."""
from __future__ import annotations

import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "skills" / "punchcard" / "scripts"))
import leads  # noqa: E402


def git(repo: Path, *args: str) -> str:
    return subprocess.check_output(["git", "-C", str(repo), *args], text=True).strip()


def commit_files(repo: Path, files: dict[str, str], msg: str) -> str:
    for rel, content in files.items():
        p = repo / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(content, encoding="utf-8")
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", msg)
    return git(repo, "rev-parse", "HEAD")


class LeadsTest(unittest.TestCase):
    def test_all_five_leads_and_non_crossing_strings(self) -> None:
        with tempfile.TemporaryDirectory(prefix="punchcard-leads-test-") as tmp:
            repo = Path(tmp) / "fixture"
            repo.mkdir()
            git(repo, "init", "-q")
            git(repo, "config", "user.email", "test@example.com")
            git(repo, "config", "user.name", "Test")

            commit_files(
                repo,
                {
                    "app/schema.py": "FIELDS = ['id']\n",
                    "app/serializer.py": "def dump(x): return x['id']\n",
                    "app/legacy_parser.py": "HEADER_RE = r'^X-Custom-Token:[A-F0-9]+$'\n",
                    "app/domain.py": "def calc(x): return x + 1\n",
                    "docs/guide.mdx": "Mention of '^X-Custom-Token:[A-F0-9]+$'\n",
                },
                "Initial commit",
            )

            # 4 co-change commits (3 fixes)
            for i in range(1, 5):
                kind = "fix: " if i <= 3 else "feat: "
                commit_files(
                    repo,
                    {
                        "app/schema.py": f"FIELDS = ['id', 'v{i}']\n",
                        "app/serializer.py": f"def dump(x): return (x['id'], x.get('v{i}'))\n",
                    },
                    f"{kind}update schema and serializer v{i}",
                )

            base = git(repo, "rev-parse", "HEAD")

            # PR commit triggers all 5 leads + verifies non-crossing quote scan
            head = commit_files(
                repo,
                {
                    "app/schema.py": "FIELDS = ['id', 'v4', 'currency']\n",
                    "app/domain.py": (
                        "import sqlite3\n\n"
                        "TOKEN_PATTERN = r'^X-Custom-Token:[A-F0-9]+$'\n"
                        "PART = 'a'.partition('b')\n\n"
                        "class OneOffAdapter:\n"
                        "    def run(self, x):\n"
                        "        return x + 1\n\n"
                        "def calc(x): return x + 1\n"
                    ),
                    "tests/test_domain.py": (
                        "from app.domain import OneOffAdapter\n"
                        "def test_adapter(): assert OneOffAdapter().run(1) == 2\n"
                    ),
                },
                "PR: add currency field and OneOffAdapter",
            )

            out = leads.generate_leads(repo, base, head)
            self.assertIn("app/serializer.py", out)
            self.assertIn("3 fix commits", out)
            self.assertIn("app/schema.py", out)
            self.assertIn("^X-Custom-Token:[A-F0-9]+$", out)
            self.assertIn("app/legacy_parser.py", out)
            self.assertNotIn("docs/guide.mdx", out)
            self.assertNotIn(".partition(", out)
            self.assertIn("`app/domain.py` -> `sqlite3`", out)
            self.assertIn("new class `OneOffAdapter`", out)
            self.assertIn("0 prod ref(s)", out)
            self.assertIn("single/zero prod consumer", out)

    def test_cli_invocation(self) -> None:
        with tempfile.TemporaryDirectory(prefix="punchcard-leads-cli-") as tmp:
            repo = Path(tmp) / "repo"
            repo.mkdir()
            git(repo, "init", "-q")
            git(repo, "config", "user.email", "test@example.com")
            git(repo, "config", "user.name", "Test")
            base = commit_files(repo, {"a.py": "x = 1\n"}, "init")
            head = commit_files(repo, {"a.py": "x = 2\n"}, "change")
            out = subprocess.check_output(
                [sys.executable, str(ROOT / "skills/punchcard/scripts/leads.py"), str(repo), base, head],
                text=True,
            )
            self.assertIn("## Deterministic Leads", out)
            self.assertIn("None triggered", out)


if __name__ == "__main__":
    unittest.main(verbosity=2)
