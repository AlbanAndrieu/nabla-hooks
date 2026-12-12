"""Tests hermétiques de agent-pass-triage pour nabla-hooks ; jamais de GitHub réel."""

from __future__ import annotations

import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import time
import unittest

SCRIPT = Path(__file__).resolve().parents[1] / "scripts/agent-pass-triage.py"
ROADMAP = Path(__file__).resolve().parents[1] / "docs/roadmap.md"


class TriageTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.work = Path(self.temp.name)
        self.origin = self.work / "origin.git"
        self.clone = self.work / "nabla-hooks"
        self.bin = self.work / "bin"
        self.bin.mkdir()
        self.counter = self.work / "count.txt"
        empty = self.work / "empty.gitconfig"
        empty.write_text("")
        self.env = {
            **os.environ,
            "PATH": f"{self.bin}:{os.environ['PATH']}",
            "GIT_CONFIG_GLOBAL": str(empty),
            "GIT_CONFIG_NOSYSTEM": "1",
            "AGENT_PASS_WAIT": "0.06",
            "AGENT_PASS_GATE_TIMEOUT": "7",
            "FAKE_GH_PRS": "[]",
            "FAKE_GH_RUNS": "[]",
            "FAKE_COUNTER": str(self.counter),
            "FAKE_UV_RC": "0",
        }
        self.cmd(["git", "init", "--bare", "--initial-branch=master", str(self.origin)], self.work)
        self.cmd(["git", "clone", "-q", str(self.origin), str(self.clone)], self.work)
        self.cmd(["git", "config", "user.name", "Triage Test"])
        self.cmd(["git", "config", "user.email", "triage@example.invalid"])
        (self.clone / "scripts").mkdir()
        shutil.copyfile(SCRIPT, self.clone / "scripts/agent-pass-triage.py")
        (self.clone / "AGENTS.md").write_text("# autorité\n")
        (self.clone / "docs").mkdir()
        # La vraie roadmap du dépôt : le test casse si son format dérive.
        shutil.copyfile(ROADMAP, self.clone / "docs/roadmap.md")
        self.cmd(["git", "add", "."])
        self.cmd(["git", "commit", "-qm", "initial"])
        self.cmd(["git", "push", "-q", "origin", "master"])
        self.cmd(["git", "switch", "-qc", "feat/triage-work"])
        self.fake("gh", "import os,sys\nprint(os.environ['FAKE_GH_PRS'] if sys.argv[1:3]==['pr','list'] else os.environ['FAKE_GH_RUNS'])\n")
        self.fake(
            "uv",
            "import os,sys\nwith open(os.environ['FAKE_COUNTER'],'a') as f: f.write(' '.join(sys.argv[1:3])+'\\n')\nsys.exit(int(os.environ['FAKE_UV_RC']))\n",
        )

    def fake(self, name, body):
        p = self.bin / name
        p.write_text("#!" + sys.executable + "\n" + body)
        p.chmod(0o755)

    def cmd(self, argv, cwd=None):
        return subprocess.run(argv, cwd=cwd or self.clone, env=self.env, capture_output=True, text=True, timeout=15, check=True).stdout

    def triage(self, action, run_id="run-1"):
        return subprocess.run(
            [sys.executable, str(SCRIPT), action, "--repo-root", str(self.clone), "--run-id", run_id],
            cwd=self.work,
            env=self.env,
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
        )

    def finished(self, action="start"):
        for _ in range(50):
            v = self.triage(action)
            if "EN_COURS" not in v.stdout:
                return v
            time.sleep(0.04)
        self.fail("le worker n'a pas rendu de résultat borné")
        return None

    def test_gate_runs_uv_sync_then_pytest_and_picks_first_open_item(self):
        v = self.finished()
        self.assertEqual(v.returncode, 0, v.stderr)
        self.assertIn("Porte : PASS", v.stdout)
        self.assertIn("ITEM : ROADMAP_H01", v.stdout)
        self.assertEqual(self.counter.read_text().splitlines(), ["sync --frozen", "run --frozen"])

    def test_red_gate_is_the_item(self):
        self.env["FAKE_UV_RC"] = "1"
        v = self.finished()
        self.assertIn("ITEM : GATE_FAIL", v.stdout)
        self.assertNotIn("ICONE : ✅", self.triage("report").stdout)

    def test_accepted_item_is_skipped(self):
        path = self.clone / "docs/roadmap.md"
        # Prettier aligne les colonnes : ne remplacer que le statut de la ligne H01.
        path.write_text(re.sub(r"^(\| H01 \|[^|]*\|)\s*TESTED\s*\|", r"\1 ACCEPTED |", path.read_text(), flags=re.M))
        self.cmd(["git", "commit", "-qam", "docs: H01 accepted"])
        self.assertIn("ITEM : ROADMAP_H02", self.finished().stdout)

    def test_master_is_refused(self):
        self.cmd(["git", "switch", "-q", "master"])
        v = self.triage("start")
        self.assertEqual(v.returncode, 2)
        self.assertIn("PROTECTED_BRANCH", v.stdout)
        self.assertFalse(self.counter.exists())

    def test_pr_conflict_outranks_roadmap(self):
        self.env["FAKE_GH_PRS"] = json.dumps([{"number": 449, "headRefName": "x", "mergeable": "CONFLICTING", "statusCheckRollup": []}])
        self.assertIn("ITEM : PR_CONFLICT_#449", self.finished().stdout)


if __name__ == "__main__":
    unittest.main()
