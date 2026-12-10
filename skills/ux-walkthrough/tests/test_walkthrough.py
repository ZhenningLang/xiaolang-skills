"""Offline unit tests for ux-walkthrough scripts/walkthrough.py."""
from __future__ import annotations

import base64
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SKILL_DIR = Path(__file__).resolve().parents[1]
SCRIPT = SKILL_DIR / "scripts" / "walkthrough.py"

# Minimal valid 1x1 transparent PNG (67 bytes)
TINY_PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR4nGNgYGBgAAAABQABJzQnCgAAAABJRU5ErkJggg=="
)


class WalkthroughTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="wt-test-"))
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.run_dir = self.tmp / "run-demo"
        self.png1 = self.tmp / "shot1.png"
        self.png2 = self.tmp / "shot2.png"
        self.png1.write_bytes(TINY_PNG)
        self.png2.write_bytes(TINY_PNG)

    def run_cli(self, *args: str, stdin_data: dict | str | None = None) -> subprocess.CompletedProcess:
        inp = None
        if isinstance(stdin_data, dict):
            inp = json.dumps(stdin_data, ensure_ascii=False)
        elif isinstance(stdin_data, str):
            inp = stdin_data
        return subprocess.run(
            [sys.executable, str(SCRIPT), *args],
            input=inp,
            capture_output=True,
            text=True,
            timeout=30,
        )

    def base_init_cfg(self, **overrides: object) -> dict:
        cfg: dict = {
            "title": "Cloud Cost Estimator",
            "mode": "live",
            "sample_mode": "multi",
            "urls": ["https://example.test/estimator"],
            "roles": [
                {
                    "id": "eng",
                    "name": "Backend Engineer",
                    "background": "Familiar with cloud VMs",
                    "goal": "Estimate monthly cost for a 4 vCPU 16GB VM in Asia and export for manager",
                }
            ],
            "locked_rules": ["Currency defaults to USD"],
            "forbidden_actions": ["Do not submit billing forms"],
            "lang": "en",
        }
        cfg.update(overrides)
        return cfg

    def test_init_refuses_inside_git_repo_by_default(self) -> None:
        fake_repo = self.tmp / "repo"
        (fake_repo / ".git").mkdir(parents=True)
        res = self.run_cli("init", "--dir", str(fake_repo / "subrun"), "--json", "-", stdin_data=self.base_init_cfg())
        self.assertNotEqual(res.returncode, 0)
        self.assertIn("inside git repo", res.stderr)

    def test_init_single_sample_requires_reason_and_shared_account_forces_serial(self) -> None:
        bad = self.run_cli(
            "init",
            "--dir",
            str(self.run_dir),
            "--json",
            "-",
            stdin_data=self.base_init_cfg(sample_mode="single"),
        )
        self.assertNotEqual(bad.returncode, 0)
        self.assertIn("single_sample_reason", bad.stderr)

        two_roles = [
            {"id": "viewer", "name": "Viewer", "background": "Read-only user", "goal": "Inspect latency"},
            {"id": "ops", "name": "Ops", "background": "On-call engineer", "goal": "Inspect alerts"},
        ]
        ok = self.run_cli(
            "init",
            "--dir",
            str(self.run_dir),
            "--json",
            "-",
            stdin_data=self.base_init_cfg(
                sample_mode="single",
                single_sample_reason="Global settings singleton page",
                roles=two_roles,
                shared_account=True,
                execution_mode="parallel",
            ),
        )
        self.assertEqual(ok.returncode, 0, ok.stderr)
        out = json.loads(ok.stdout)
        self.assertEqual(out["execution_mode"], "serial")

    def test_gate1_blind_spoiler_check_and_sha256_lock(self) -> None:
        # Role text containing target hostname must be rejected by blind-prompt
        cfg = self.base_init_cfg(
            roles=[
                {
                    "id": "eng",
                    "name": "Eng",
                    "background": "Uses example.test daily",
                    "goal": "Check pricing",
                }
            ]
        )
        self.assertEqual(self.run_cli("init", "--dir", str(self.run_dir), "--json", "-", stdin_data=cfg).returncode, 0)
        # Must refuse blind-prompt before setup confirmed
        unconf = self.run_cli("blind-prompt", "--dir", str(self.run_dir), "--role", "eng")
        self.assertNotEqual(unconf.returncode, 0)
        self.assertIn("confirmed", unconf.stderr)

        self.assertEqual(
            self.run_cli("confirm-setup", "--dir", str(self.run_dir), "--json", "-", stdin_data={"notes": "ok"}).returncode,
            0,
        )
        spoiler = self.run_cli("blind-prompt", "--dir", str(self.run_dir), "--role", "eng")
        self.assertNotEqual(spoiler.returncode, 0)
        self.assertIn("spoiler", spoiler.stderr)

    def test_setup_page_escapes_script_tag(self) -> None:
        cfg = self.base_init_cfg(title="Demo </script><script>alert(1)</script>")
        self.assertEqual(self.run_cli("init", "--dir", str(self.run_dir), "--json", "-", stdin_data=cfg).returncode, 0)
        res = self.run_cli("setup-page", "--dir", str(self.run_dir))
        self.assertEqual(res.returncode, 0, res.stderr)
        html_text = Path(json.loads(res.stdout)["setup_html"]).read_text(encoding="utf-8")
        self.assertNotIn("</script><script>alert(1)", html_text)
        self.assertIn("<\\/script>", html_text)

    def test_full_lifecycle_gates_and_isomorphic_report(self) -> None:
        self.assertEqual(
            self.run_cli("init", "--dir", str(self.run_dir), "--json", "-", stdin_data=self.base_init_cfg(lang="zh")).returncode,
            0,
        )
        self.assertEqual(
            self.run_cli("confirm-setup", "--dir", str(self.run_dir), "--json", "-", stdin_data={"notes": "confirmed"}).returncode,
            0,
        )
        bp = self.run_cli("blind-prompt", "--dir", str(self.run_dir), "--role", "eng")
        self.assertEqual(bp.returncode, 0, bp.stderr)
        bp_text = Path(json.loads(bp.stdout)["blind_prompt"]).read_text(encoding="utf-8")
        self.assertNotIn("example.test", bp_text)

        # Intent before lock-script fails
        early = self.run_cli(
            "intent",
            "--dir",
            str(self.run_dir),
            "--role",
            "eng",
            "--json",
            "-",
            stdin_data={"will_do": "Open page", "expect_see": "Main add button", "expect_next_at": "Center hero"},
        )
        self.assertNotEqual(early.returncode, 0)

        script_payload = {
            "prior_familiar_tools": ["AWS Calculator", "Aliyun ECS"],
            "expected_first_move": "Find Add service CTA in main hero",
            "expected_steps": [{"step": 1, "action": "Pick VM", "expect_next_at": "Region & vCPU form"}],
            "self_rescue_habit": "Use top search bar",
        }
        lk = self.run_cli("lock-script", "--dir", str(self.run_dir), "--role", "eng", "--json", "-", stdin_data=script_payload)
        self.assertEqual(lk.returncode, 0, lk.stderr)
        self.assertEqual(len(json.loads(lk.stdout)["sha256"]), 64)

        # Double-lock rejected
        self.assertNotEqual(
            self.run_cli("lock-script", "--dir", str(self.run_dir), "--role", "eng", "--json", "-", stdin_data=script_payload).returncode,
            0,
        )

        # Vague intent rejected
        vague = self.run_cli(
            "intent",
            "--dir",
            str(self.run_dir),
            "--role",
            "eng",
            "--json",
            "-",
            stdin_data={"will_do": "Click button", "expect_see": "page updates", "expect_next_at": "below button"},
        )
        self.assertNotEqual(vague.returncode, 0)

        # Step 1: novel_self_evident adds 0 friction, preserves literal '$173.17'
        i1 = self.run_cli(
            "intent",
            "--dir",
            str(self.run_dir),
            "--role",
            "eng",
            "--json",
            "-",
            stdin_data={
                "will_do": "Open estimator and click Add to estimate",
                "expect_see": "Service catalog modal with Compute Engine",
                "expect_next_at": "Center modal card list",
            },
        )
        self.assertEqual(i1.returncode, 0, i1.stderr)
        tok1 = json.loads(i1.stdout)["token"]

        # Fake non-PNG screenshot rejected
        fake_png = self.tmp / "fake.png"
        fake_png.write_text("not a png", encoding="utf-8")
        bad_obs = self.run_cli(
            "observe",
            "--dir",
            str(self.run_dir),
            "--role",
            "eng",
            "--json",
            "-",
            stdin_data={
                "token": tok1,
                "screenshot": str(fake_png),
                "url": "https://example.test/estimator",
                "main_body_linked": "novel_self_evident",
                "outcome_matched": "yes",
                "next_at_hand": "yes",
                "needed_crutch": "no",
                "self_rescue": "na",
                "actual_summary": "Catalog opened cleanly",
            },
        )
        self.assertNotEqual(bad_obs.returncode, 0)

        # Valid observe on S01 -> 0 friction
        o1 = self.run_cli(
            "observe",
            "--dir",
            str(self.run_dir),
            "--role",
            "eng",
            "--json",
            "-",
            stdin_data={
                "token": tok1,
                "screenshot": str(self.png1),
                "url": "https://example.test/estimator",
                "main_body_linked": "novel_self_evident",
                "outcome_matched": "yes",
                "next_at_hand": "yes",
                "needed_crutch": "no",
                "self_rescue": "na",
                "actual_summary": "Novel layout self-evident in 3s; default estimate $67.01",
            },
        )
        self.assertEqual(o1.returncode, 0, o1.stderr)
        self.assertEqual(json.loads(o1.stdout)["step_friction"], 0)

        # Step 2: friction logged, literal '$173.17' preserved
        i2 = self.run_cli(
            "intent",
            "--dir",
            str(self.run_dir),
            "--role",
            "eng",
            "--json",
            "-",
            stdin_data={
                "will_do": "Switch Region to Singapore and inspect total",
                "expect_see": "Updated Singapore monthly total right away",
                "expect_next_at": "Right cost panel",
            },
        )
        tok2 = json.loads(i2.stdout)["token"]
        o2 = self.run_cli(
            "observe",
            "--dir",
            str(self.run_dir),
            "--role",
            "eng",
            "--json",
            "-",
            stdin_data={
                "token": tok2,
                "screenshot": str(self.png2),
                "url": "https://example.test/estimator?region=sg",
                "main_body_linked": "na",
                "outcome_matched": "no",
                "next_at_hand": "no",
                "needed_crutch": "yes",
                "self_rescue": "rescued",
                "actual_summary": "Stale $140.42 stayed live before updating to $173.17",
            },
        )
        self.assertEqual(o2.returncode, 0, o2.stderr)
        o2_data = json.loads(o2.stdout)
        self.assertEqual(o2_data["step_friction"], 3)
        self.assertEqual(o2_data["total_friction"], 3)
        trace_raw = (self.run_dir / "roles" / "eng" / "trace.jsonl").read_text(encoding="utf-8")
        self.assertIn("$173.17", trace_raw)

        # Register 0-click static screen
        rs = self.run_cli(
            "register-screen",
            "--dir",
            str(self.run_dir),
            "--role",
            "eng",
            "--json",
            "-",
            stdin_data={
                "screen_id": "SCR01",
                "screenshot": str(self.png1),
                "url": "https://example.test/estimator",
                "verbatim_quote": "Sign in banner + duplicate Add to estimate + redundant tooltip",
            },
        )
        self.assertEqual(rs.returncode, 0, rs.stderr)

        # Gate 5 first attempt: deliberately include a violation (promote without replaces_or_demotes + additive tooltip)
        bad_findings = {
            "audit_overrides": [{"step_id": "S01", "reason": "Confirmed clean."}],
            "preserved_good_designs": [{"area": "URL state", "why_keep": "Preserves estimate across reload"}],
            "findings": [
                {
                    "id": "F01",
                    "title": "Bad tooltip patch",
                    "severity": "high",
                    "evidence_type": "step",
                    "evidence_id": "S02",
                    "what_user_experienced": "Stale price shown",
                    "action_type": "rename_or_constrain",
                    "fix_proposal": "Keep label and add a tooltip explaining recalculation delay",
                    "promotes_to_primary_viewport": True,
                    "fills_missing_state": False,
                    "replaces_or_demotes": "",
                }
            ],
        }
        fpath = self.run_dir / "audit" / "findings.json"
        fpath.write_text(json.dumps(bad_findings, ensure_ascii=False), encoding="utf-8")
        c1 = self.run_cli("check-findings", "--dir", str(self.run_dir), "--findings", str(fpath))
        self.assertEqual(c1.returncode, 1)
        c1_out = json.loads(c1.stdout)
        self.assertTrue(c1_out["can_retry"])
        self.assertIn(str(self.png2.resolve()), c1_out["context_screenshots"])

        # Gate 5 second attempt with --accept-unvalidated: keep valid items + tag failing item [Unvalidated]
        mixed_findings = {
            "audit_overrides": [{"step_id": "S02", "reason": "Screenshot shows Share stayed clickable during stale price."}],
            "preserved_good_designs": [{"area": "No-login export", "why_keep": "Allows quick sharing without auth wall"}],
            "findings": [
                {
                    "id": "F01",
                    "title": "Stale price during async recalculation",
                    "severity": "high",
                    "evidence_type": "step",
                    "evidence_id": "S02",
                    "verbatim_quote": "ESTIMATED COST $140.42 / mo",
                    "cognitive_mechanism": "Change blindness",
                    "what_user_experienced": "Old $140.42 stayed live while $173.17 loaded",
                    "action_type": "displace_to_system",
                    "fix_proposal": "Lock Share and show loading skeleton in Cost details while recalculating",
                    "promotes_to_primary_viewport": False,
                    "fills_missing_state": True,
                    "honesty_tag": "Direct UI observation",
                    "pin": {"x_pct": 82.5, "y_pct": 24.0},
                },
                {
                    "id": "F02",
                    "title": "Delete redundant tooltip and duplicate banner",
                    "severity": "medium",
                    "evidence_type": "screen",
                    "evidence_id": "SCR01",
                    "verbatim_quote": "Sign in banner + duplicate Add to estimate",
                    "cognitive_mechanism": "Banner blindness",
                    "what_user_experienced": "Two sign-in banners compete on landing",
                    "action_type": "delete_noise",
                    "fix_proposal": "Delete the redundant tooltip and top sign-in banner",
                    "promotes_to_primary_viewport": False,
                    "fills_missing_state": False,
                    "honesty_tag": "Direct UI observation",
                },
                {
                    "id": "F03",
                    "title": "Still missing honesty tag on hide_advanced",
                    "severity": "low",
                    "evidence_type": "step",
                    "evidence_id": "S02",
                    "what_user_experienced": "Too many chip sub-series",
                    "action_type": "hide_advanced",
                    "fix_proposal": "Fold minor chip generations behind expandable group",
                    "honesty_tag": "Observed",
                },
            ],
            "attention_cards": [
                {
                    "page": "Compute Engine Form",
                    "core_question": "What does my 4C16G Asia VM cost per month?",
                    "after_top_focal_points": ["Region selector", "Compact vCPU/RAM + Disk", "Live breakdown + Share"],
                    "dispositions": [
                        {"element": "Top sign-in banner", "action": "Delete", "destination": "Removed"},
                        {"element": "11 chip sub-series", "action": "Hide", "destination": "All generations disclosure"},
                    ],
                }
            ],
        }
        fpath.write_text(json.dumps(mixed_findings, ensure_ascii=False), encoding="utf-8")
        c2 = self.run_cli("check-findings", "--dir", str(self.run_dir), "--findings", str(fpath), "--accept-unvalidated")
        self.assertEqual(c2.returncode, 0, c2.stdout + c2.stderr)
        c2_out = json.loads(c2.stdout)
        self.assertEqual(c2_out["unvalidated_count"], 1)

        # Build isomorphic report.md and report.html
        rep = self.run_cli("build-report", "--dir", str(self.run_dir))
        self.assertEqual(rep.returncode, 0, rep.stderr)
        rep_out = json.loads(rep.stdout)
        self.assertEqual(rep_out["validated_findings"], 2)
        self.assertEqual(rep_out["unvalidated_findings"], 1)

        md_text = Path(rep_out["report_md"]).read_text(encoding="utf-8")
        html_text = Path(rep_out["report_html"]).read_text(encoding="utf-8")
        self.assertIn("Stale price during async recalculation", md_text)
        self.assertIn("Delete redundant tooltip and duplicate banner", md_text)
        self.assertIn("[Unvalidated]", md_text)
        self.assertIn("Compute Engine Form", md_text)
        self.assertIn("Stale price during async recalculation", html_text)
        self.assertIn("decisions.md", html_text)
        self.assertIn("82.5", html_text)

    def test_screenshot_pack_mode_missing_screen_fallback(self) -> None:
        cfg = self.base_init_cfg(
            mode="screenshot-pack",
            urls=[],
            screenshot_pack=[str(self.png1)],
            sample_mode="single",
            single_sample_reason="Static screenshot handoff only",
        )
        self.assertEqual(self.run_cli("init", "--dir", str(self.run_dir), "--json", "-", stdin_data=cfg).returncode, 0)
        self.assertEqual(self.run_cli("confirm-setup", "--dir", str(self.run_dir), "--json", "-", stdin_data={}).returncode, 0)
        self.assertEqual(self.run_cli("blind-prompt", "--dir", str(self.run_dir), "--role", "eng").returncode, 0)
        self.assertEqual(
            self.run_cli(
                "lock-script",
                "--dir",
                str(self.run_dir),
                "--role",
                "eng",
                "--json",
                "-",
                stdin_data={
                    "prior_familiar_tools": ["AWS"],
                    "expected_first_move": "Click Add",
                    "expected_steps": [{"step": 1, "action": "Add VM", "expect_next_at": "Modal"}],
                    "self_rescue_habit": "Search box",
                },
            ).returncode,
            0,
        )
        i1 = self.run_cli(
            "intent",
            "--dir",
            str(self.run_dir),
            "--role",
            "eng",
            "--json",
            "-",
            stdin_data={"will_do": "Inspect landing screenshot", "expect_see": "Pricing form", "expect_next_at": "Next screenshot"},
        )
        tok = json.loads(i1.stdout)["token"]
        o1 = self.run_cli(
            "observe",
            "--dir",
            str(self.run_dir),
            "--role",
            "eng",
            "--json",
            "-",
            stdin_data={
                "token": tok,
                "screenshot": str(self.png1),
                "url": "",
                "main_body_linked": "yes",
                "outcome_matched": "no",
                "next_at_hand": "no",
                "needed_crutch": "no",
                "self_rescue": "blocked",
                "actual_summary": "UNVERIFIED_MISSING_SCREEN: modal after clicking Add not provided",
            },
        )
        self.assertEqual(o1.returncode, 0, o1.stderr)
        self.assertEqual(json.loads(o1.stdout)["status"], "blocked")

    def test_v11_file_url_sample_notes_isolation_and_audit_prompt(self) -> None:
        # Invalid scheme still rejected
        bad = self.run_cli(
            "init", "--dir", str(self.run_dir), "--json", "-",
            stdin_data=self.base_init_cfg(urls=["ftp://example.test/proto.html"]),
        )
        self.assertNotEqual(bad.returncode, 0)

        # file:// prototype URL + Stage-2B-only sample_notes accepted
        secret_demo_hint = "Switch prototype preview toggle to Legacy Fallback and Pool Error"
        cfg = self.base_init_cfg(
            urls=["file:///tmp/demo-proto.html"],
            sample_notes=secret_demo_hint,
        )
        self.assertEqual(self.run_cli("init", "--dir", str(self.run_dir), "--json", "-", stdin_data=cfg).returncode, 0)
        self.assertEqual(self.run_cli("confirm-setup", "--dir", str(self.run_dir), "--json", "-", stdin_data={}).returncode, 0)

        bp = self.run_cli("blind-prompt", "--dir", str(self.run_dir), "--role", "eng")
        self.assertEqual(bp.returncode, 0, bp.stderr)
        bp_text = Path(json.loads(bp.stdout)["blind_prompt"]).read_text(encoding="utf-8")
        self.assertNotIn("demo-proto.html", bp_text)
        self.assertNotIn(secret_demo_hint, bp_text)

        lk = self.run_cli(
            "lock-script", "--dir", str(self.run_dir), "--role", "eng", "--json", "-",
            stdin_data={
                "prior_familiar_tools": ["Grafana"],
                "expected_first_move": "Scan main status cards",
                "expected_steps": [{"step": 1, "action": "Check capacity", "expect_next_at": "Main panel"}],
                "self_rescue_habit": "Check top tabs",
            },
        )
        self.assertEqual(lk.returncode, 0, lk.stderr)
        wt_text = Path(json.loads(lk.stdout)["walkthrough_prompt"]).read_text(encoding="utf-8")
        self.assertIn("file:///tmp/demo-proto.html", wt_text)
        self.assertIn(secret_demo_hint, wt_text)

        ap = self.run_cli("audit-prompt", "--dir", str(self.run_dir))
        self.assertEqual(ap.returncode, 0, ap.stderr)
        ap_text = Path(json.loads(ap.stdout)["audit_prompt"]).read_text(encoding="utf-8")
        self.assertIn("attention_cards", ap_text)
        self.assertIn("preserved_good_designs", ap_text)
        self.assertIn("check-findings", ap_text)


if __name__ == "__main__":
    unittest.main()
