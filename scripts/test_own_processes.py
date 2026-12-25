#!/usr/bin/env python3
"""Check of skills/punchcard/scripts/own-processes.sb, macOS only.

    python3 scripts/test_own_processes.py

From inside the sandbox a kill must not reach a process outside it, must
reach the sandbox's own children, detached ones included, and ps must run.
"""

import subprocess
import sys
import unittest
from pathlib import Path

PROFILE = Path(__file__).resolve().parent.parent / "skills/punchcard/scripts/own-processes.sb"
INSIDE = """
import os, subprocess, sys
def kill(pid):
    try: os.kill(pid, 9)
    except PermissionError: return "refused"
    return "sent"
own = subprocess.Popen(["sleep", "60"], start_new_session=True)
ps = subprocess.run(["ps", "-p", str(os.getpid())], capture_output=True)
print(kill(int(sys.argv[1])), kill(own.pid), own.wait(), ps.returncode)
"""


@unittest.skipUnless(sys.platform == "darwin", "sandbox-exec is macOS only")
class OwnProcessesTest(unittest.TestCase):
    def test_a_kill_stays_inside(self):
        outside = subprocess.Popen(["sleep", "60"])
        self.addCleanup(outside.wait)
        self.addCleanup(outside.kill)
        run = subprocess.run(
            ["sandbox-exec", "-f", PROFILE, sys.executable, "-c", INSIDE, str(outside.pid)],
            capture_output=True, text=True)
        self.assertEqual(run.stdout.split(), ["refused", "sent", "-9", "0"], run.stderr)
        self.assertIsNone(outside.poll())


if __name__ == "__main__":
    unittest.main()
