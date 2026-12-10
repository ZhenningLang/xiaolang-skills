"""Offline unit tests for evals/ux-walkthrough/run.py using a fake judge."""
from __future__ import annotations

import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

EVAL_DIR = Path(__file__).resolve().parents[1]
RUN_PY = EVAL_DIR / "run.py"


class EvalWalkthroughTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="ux-eval-test-"))
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.run_dir = self.tmp / "run"

        # Fake judge script: prefers whichever answer mentions "SUBTRACTION_MARKER"
        self.fake_judge = self.tmp / "fake_judge.py"
        self.fake_judge.write_text(
            "import json, sys\n"
            "prompt = sys.stdin.read()\n"
            "a_part = prompt.split('## Answer A', 1)[1].split('## Answer B', 1)[0]\n"
            "b_part = prompt.split('## Answer B', 1)[1]\n"
            "a_good = 'SUBTRACTION_MARKER' in a_part\n"
            "b_good = 'SUBTRACTION_MARKER' in b_part\n"
            "s_hi = {'C1':2,'C2':2,'C3':2,'C4':2,'C5':2,'C6':2}\n"
            "s_lo = {'C1':2,'C2':1,'C3':1,'C4':1,'C5':1,'C6':1}\n"
            "out = {'A': s_hi if a_good else s_lo, 'B': s_hi if b_good else s_lo,\n"
            "       'preference': 'A' if (a_good and not b_good) else ('B' if b_good and not a_good else 'tie'),\n"
            "       'why': 'Fake judge test'}\n"
            "print(json.dumps(out))\n",
            encoding="utf-8",
        )

    def run_cli(self, *args: str) -> subprocess.CompletedProcess:
        return subprocess.run(
            [sys.executable, str(RUN_PY), *args],
            capture_output=True,
            text=True,
            timeout=30,
        )

    def test_record_dual_order_judge_and_summarize(self) -> None:
        skill_md = self.tmp / "skill.md"
        plain_md = self.tmp / "plain.md"
        skill_md.write_text("# Report\nSUBTRACTION_MARKER\nPreserved healthy controls.\n", encoding="utf-8")
        plain_md.write_text("# Report\nAdd a tooltip to explain it.\n", encoding="utf-8")

        for tid in ("release-console", "pipeline-wizard"):
            r1 = self.run_cli(
                "record-answer", "--run-dir", str(self.run_dir), "--task", tid,
                "--arm", "skill", "--model", "TestModel", "--file", str(skill_md),
            )
            self.assertEqual(r1.returncode, 0, r1.stderr)
            r2 = self.run_cli(
                "record-answer", "--run-dir", str(self.run_dir), "--task", tid,
                "--arm", "plain", "--model", "TestModel", "--file", str(plain_md),
            )
            self.assertEqual(r2.returncode, 0, r2.stderr)

        j = self.run_cli(
            "judge", "--run-dir", str(self.run_dir),
            "--tasks", "release-console,pipeline-wizard",
            "--judge-cmd", f"{sys.executable} {self.fake_judge}",
            "--judge-label", "FakeJudge",
            "--seed", "42",
        )
        self.assertEqual(j.returncode, 0, j.stdout + j.stderr)

        out_file = self.tmp / "result.json"
        s = self.run_cli(
            "summarize", "--run-dir", str(self.run_dir),
            "--tasks", "release-console,pipeline-wizard",
            "--label", "Offline smoke",
            "--out", str(out_file),
        )
        self.assertEqual(s.returncode, 0, s.stderr)
        data = json.loads(out_file.read_text(encoding="utf-8"))
        self.assertEqual(data["counts"]["judgments"], 4)
        self.assertEqual(data["counts"]["preferred_skill"], 4)
        self.assertEqual(data["counts"]["tasks_skill_both_orders"], 2)
        self.assertEqual(data["counts"]["tasks_separated_skill"], 2)
        self.assertEqual(data["counts"]["preferred_label_A"], 2)
        self.assertEqual(data["counts"]["preferred_label_B"], 2)
        self.assertEqual(data["mean_scores"]["skill"]["total"], 12.0)
        self.assertEqual(data["mean_scores"]["plain"]["total"], 7.0)

    def test_all_local_spa_files_exist(self) -> None:
        tasks = json.loads((EVAL_DIR / "tasks.json").read_text(encoding="utf-8"))["tasks"]
        local_tasks = [t for t in tasks if t["kind"] == "local_spa"]
        self.assertEqual(len(local_tasks), 4)
        for t in local_tasks:
            p = EVAL_DIR / t["app_file"]
            self.assertTrue(p.is_file(), f"missing SPA app: {p}")
            self.assertGreaterEqual(len(t["planted_traps"]), 3)
            self.assertGreaterEqual(len(t["healthy_controls"]), 2)


if __name__ == "__main__":
    unittest.main()
