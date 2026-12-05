"""Tests of install.sh. Each test copies install.sh into a throwaway repository with one
demo skill and runs it under a throwaway HOME, so the real home directory is never touched."""

import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

REPO = Path(__file__).resolve().parents[1]
KIMI_WORK = Path("Library/Application Support/kimi-desktop/daimon-share/daimon/skills")
KIMI_CLAW = Path(".kimi_openclaw/openclaw.json")
MARKER = ".installed-from-xiaolang-skills"


class InstallTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="xiaolang-install-"))
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.repo = self.tmp / "repo"
        self.home = self.tmp / "home"
        (self.repo / "skills" / "demo").mkdir(parents=True)
        (self.repo / "tools").mkdir()
        self.home.mkdir()
        shutil.copy2(REPO / "install.sh", self.repo / "install.sh")
        (self.repo / "skills" / "demo" / "SKILL.md").write_text("---\nname: demo\n---\nv1\n")

    def run_install(self, *args):
        env = {"HOME": str(self.home), "PATH": os.environ["PATH"]}
        return subprocess.run(["bash", str(self.repo / "install.sh"), *args], env=env,
                              capture_output=True, text=True, timeout=60)

    def make_kimi(self):
        (self.home / KIMI_WORK).mkdir(parents=True)
        return self.home / KIMI_WORK

    def test_kimi_work_gets_a_real_copy_not_a_symlink(self):
        kimi = self.make_kimi()
        result = self.run_install("--target", "kimi-work")
        self.assertEqual(result.returncode, 0, result.stderr)
        installed = kimi / "demo"
        self.assertTrue(installed.is_dir())
        self.assertFalse(installed.is_symlink())
        self.assertEqual((installed / "SKILL.md").read_text(), "---\nname: demo\n---\nv1\n")

    def test_rerun_refreshes_the_kimi_work_copy(self):
        kimi = self.make_kimi()
        self.run_install("--target", "kimi-work")
        (self.repo / "skills" / "demo" / "SKILL.md").write_text("---\nname: demo\n---\nv2\n")
        result = self.run_install("--target", "kimi-work")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual((kimi / "demo" / "SKILL.md").read_text(), "---\nname: demo\n---\nv2\n")

    def test_kimi_built_in_skill_of_the_same_name_is_left_to_kimi(self):
        kimi = self.make_kimi()
        # Kimi lists its built-ins here and lays them out again at start-up, even if the folder is gone.
        (kimi / ".daimon-managed-builtin-skills.json").write_text(
            json.dumps({"schemaVersion": 1, "lastSync": {"unchanged": ["demo", "canvas"]}}))
        result = self.run_install("--target", "kimi-work")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("Kimi built-in", result.stderr)
        self.assertFalse((kimi / "demo").exists())

    def write_claw_config(self, text):
        config = self.home / KIMI_CLAW
        config.parent.mkdir(parents=True, exist_ok=True)
        config.write_text(text)
        config.chmod(0o640)  # not 0o600: a fresh temp file has 0o600 already
        return config

    def test_kimi_claw_scans_this_repository_and_keeps_the_rest_of_its_config(self):
        config = self.write_claw_config(json.dumps({
            "models": {"providers": {"p": {"apiKey": "secret"}}},
            "skills": {"load": {"extraDirs": ["/elsewhere/skills"]}, "entries": {"x": {"enabled": False}}},
        }, indent=2))
        for _ in range(2):  # a second run changes nothing
            result = self.run_install("--target", "kimi-claw")
            self.assertEqual(result.returncode, 0, result.stderr)
        data = json.loads(config.read_text())
        self.assertEqual(data["skills"]["load"]["extraDirs"], ["/elsewhere/skills", str(self.repo / "skills")])
        self.assertEqual(data["skills"]["entries"], {"x": {"enabled": False}})
        self.assertEqual(data["models"], {"providers": {"p": {"apiKey": "secret"}}})
        self.assertEqual(config.stat().st_mode & 0o777, 0o640)

    def test_uninstall_takes_back_only_what_install_added(self):
        kimi = self.make_kimi()
        (kimi / "canvas").mkdir()
        config = self.write_claw_config(json.dumps({"skills": {"load": {"extraDirs": ["/elsewhere/skills"]}}}))
        self.run_install("--target", "kimi-work")
        self.run_install("--target", "kimi-claw")
        result = self.run_install("--uninstall")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertFalse((kimi / "demo").exists())
        self.assertTrue((kimi / "canvas").is_dir())
        self.assertEqual(json.loads(config.read_text())["skills"]["load"]["extraDirs"], ["/elsewhere/skills"])

    def test_kimi_claw_config_that_is_not_plain_json_is_left_alone(self):
        text = "{ // JSON5 comment\n  skills: {},\n}\n"
        config = self.write_claw_config(text)
        result = self.run_install("--target", "kimi-claw")
        self.assertEqual(result.returncode, 1)
        self.assertIn("by hand", result.stderr)
        self.assertEqual(config.read_text(), text)

    def test_installing_only_a_tool_leaves_kimi_claw_alone(self):
        (self.repo / "tools" / "demo-tool" / "scripts").mkdir(parents=True)
        (self.repo / "tools" / "demo-tool" / "scripts" / "demo_tool.py").write_text("print('hi')\n")
        text = json.dumps({"skills": {}})
        config = self.write_claw_config(text)
        result = self.run_install("demo-tool")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(config.read_text(), text)

    def test_a_skills_folder_that_is_a_symlink_is_not_written_through(self):
        # e.g. ~/.agents/skills linked as a whole to another skills repository
        other_repo = self.tmp / "other-repo-skills"
        other_repo.mkdir()
        (self.home / ".agents").mkdir()
        (self.home / ".agents/skills").symlink_to(other_repo)
        result = self.run_install("--target", "agents")
        self.assertEqual(result.returncode, 1)
        self.assertIn("is a symlink", result.stderr)
        self.assertEqual(list(other_repo.iterdir()), [])
        self.assertTrue((self.home / ".agents/skills").is_symlink())

    def test_missing_kimi_fails_only_when_named(self):
        named = self.run_install("--target", "kimi-work")
        self.assertEqual(named.returncode, 1)
        self.assertIn("skip kimi-work: not found", named.stderr)
        everything = self.run_install()
        self.assertEqual(everything.returncode, 0, everything.stderr)
        self.assertFalse((self.home / KIMI_WORK).exists())
        self.assertTrue((self.home / ".claude/skills/demo").is_symlink())


if __name__ == "__main__":
    unittest.main()
