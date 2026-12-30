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
        self.assertIn("Anti-lazy-tab-split rule", ap_text)
        self.assertIn("check-findings", ap_text)

    def test_v12_prototype_brief_and_report_copy_controls(self) -> None:
        cfg = self.base_init_cfg(lang="zh", locked_rules=["默认仅展示只读状态"])
        self.assertEqual(self.run_cli("init", "--dir", str(self.run_dir), "--json", "-", stdin_data=cfg).returncode, 0)
        self.assertEqual(self.run_cli("confirm-setup", "--dir", str(self.run_dir), "--json", "-", stdin_data={}).returncode, 0)
        self.assertEqual(self.run_cli("blind-prompt", "--dir", str(self.run_dir), "--role", "eng").returncode, 0)
        self.assertEqual(
            self.run_cli(
                "lock-script", "--dir", str(self.run_dir), "--role", "eng", "--json", "-",
                stdin_data={
                    "prior_familiar_tools": ["Grafana"],
                    "expected_first_move": "先看主面板异常卡片",
                    "expected_steps": [{"step": 1, "action": "定位异常表", "expect_next_at": "列表顶部"}],
                    "self_rescue_habit": "看顶部筛选栏",
                },
            ).returncode,
            0,
        )
        tok = json.loads(
            self.run_cli(
                "intent", "--dir", str(self.run_dir), "--role", "eng", "--json", "-",
                stdin_data={"will_do": "扫描首屏并点击异常表", "expect_see": "异常原因和同步延迟", "expect_next_at": "右侧抽屉"},
            ).stdout
        )["token"]
        self.assertEqual(
            self.run_cli(
                "observe", "--dir", str(self.run_dir), "--role", "eng", "--json", "-",
                stdin_data={
                    "token": tok,
                    "screenshot": str(self.png1),
                    "url": "https://example.test/estimator",
                    "main_body_linked": "no",
                    "outcome_matched": "no",
                    "next_at_hand": "no",
                    "needed_crutch": "yes",
                    "self_rescue": "rescued",
                    "actual_summary": "首屏全是重复绿标，找不到异常入口",
                },
            ).returncode,
            0,
        )
        self.assertEqual(
            self.run_cli(
                "register-screen", "--dir", str(self.run_dir), "--role", "eng", "--json", "-",
                stdin_data={
                    "screen_id": "SCR01",
                    "screenshot": str(self.png2),
                    "url": "https://example.test/estimator",
                    "verbatim_quote": "Healthy Healthy Healthy",
                },
            ).returncode,
            0,
        )

        findings_path = self.run_dir / "audit" / "findings.json"
        findings_path.parent.mkdir(parents=True, exist_ok=True)
        findings_path.write_text(
            json.dumps(
                {
                    "audit_overrides": [],
                    "preserved_good_designs": [{"area": "右侧抽屉时间线", "why_keep": "0 摩擦直观展示最近 5 次任务"}],
                    "findings": [
                        {
                            "id": "F01",
                            "title": "删除满屏重复绿色 Healthy 徽章",
                            "severity": "high",
                            "evidence_type": "screen",
                            "evidence_id": "SCR01",
                            "verbatim_quote": "Healthy Healthy Healthy",
                            "cognitive_mechanism": "前注意通道过载",
                            "what_user_experienced": "20 行绿标淹没 1 行异常",
                            "action_type": "delete_noise",
                            "fix_proposal": "移除正常行的绿色底噪徽章，仅高亮异常状态",
                            "promotes_to_primary_viewport": False,
                            "fills_missing_state": False,
                        },
                        {
                            "id": "F02",
                            "title": "把低频高级参数收进折叠区",
                            "severity": "medium",
                            "evidence_type": "step",
                            "evidence_id": "S01",
                            "cognitive_mechanism": "信息密度过高",
                            "what_user_experienced": "首屏被 8 个低频开关占满",
                            "action_type": "hide_advanced",
                            "fix_proposal": "把 8 个低频开关折叠进“高级参数”面板",
                            "honesty_tag": "[频率假设：待结合真实频次确认]",
                            "promotes_to_primary_viewport": False,
                            "fills_missing_state": False,
                        },
                        {
                            "id": "F03",
                            "title": "违规补丁项（测试 unvalidated 默认不入原型）",
                            "severity": "low",
                            "evidence_type": "step",
                            "evidence_id": "S01",
                            "what_user_experienced": "看不懂字段",
                            "action_type": "rename_or_constrain",
                            "fix_proposal": "加个 tooltip 解释这个字段",
                            "promotes_to_primary_viewport": False,
                            "fills_missing_state": False,
                        },
                    ],
                    "attention_cards": [
                        {
                            "page": "主控制台",
                            "core_question": "现在同步是否健康、哪张表卡住了？",
                            "after_top_focal_points": ["全局异常摘要条", "异常表置顶列表", "一键下钻详情抽屉"],
                            "dispositions": [{"element": "重复绿标", "action": "Delete", "destination": "正常行纯文本"}],
                        }
                    ],
                },
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )
        # First check fails due to F03 tooltip patch; second check accepts unvalidated reserve
        self.assertNotEqual(
            self.run_cli("check-findings", "--dir", str(self.run_dir), "--findings", str(findings_path)).returncode, 0
        )
        chk = self.run_cli(
            "check-findings", "--dir", str(self.run_dir), "--findings", str(findings_path), "--accept-unvalidated"
        )
        self.assertEqual(chk.returncode, 0, chk.stderr)

        rep = self.run_cli("build-report", "--dir", str(self.run_dir))
        self.assertEqual(rep.returncode, 0, rep.stderr)
        report_html = (self.run_dir / "report.html").read_text(encoding="utf-8")
        self.assertIn("copy-btn", report_html)
        self.assertIn("proto-check", report_html)
        self.assertIn("buildDecisionsMarkdown", report_html)

        # Default prototype-brief accepts validated (F01, F02), flags F02 as unconfirmed hide fork, and keeps unvalidated (F03) undecided
        pb_default = self.run_cli("prototype-brief", "--dir", str(self.run_dir))
        self.assertEqual(pb_default.returncode, 0, pb_default.stderr)
        pb_meta = json.loads(pb_default.stdout)
        self.assertEqual(pb_meta["accepted_ids"], ["F01", "F02"])
        self.assertEqual(pb_meta["undecided_ids"], ["F03"])
        self.assertEqual(pb_meta["unconfirmed_hide_fork_ids"], ["F02"])
        default_brief_text = Path(pb_meta["prototype_brief"]).read_text(encoding="utf-8")
        self.assertIn("未显式拍板的收纳/拆页分叉项", default_brief_text)

        # Decisions markdown file respected (including user note and explicit REJECT -> clears unconfirmed fork)
        dec_md = self.run_dir / "decisions.md"
        dec_md.write_text(
            "# Demo — 拍板清单\n\n"
            "- [ACCEPT] **F01** (delete_noise): 删除满屏重复绿色 Healthy 徽章 — 异常行用红色左边框\n"
            "- [REJECT] **F02** (hide_advanced): 把低频高级参数收进折叠区 — 运营天天要看\n"
            "- [UNDECIDED] **F03** (rename_or_constrain): 违规补丁项\n",
            encoding="utf-8",
        )
        pb_dec = self.run_cli("prototype-brief", "--dir", str(self.run_dir), "--decisions", str(dec_md))
        self.assertEqual(pb_dec.returncode, 0, pb_dec.stderr)
        dec_meta = json.loads(pb_dec.stdout)
        self.assertEqual(dec_meta["accepted_ids"], ["F01"])
        self.assertEqual(dec_meta["rejected_ids"], ["F02"])
        self.assertEqual(dec_meta["undecided_ids"], ["F03"])
        self.assertEqual(dec_meta["unconfirmed_hide_fork_ids"], [])

        brief_text = Path(dec_meta["prototype_brief"]).read_text(encoding="utf-8")
        self.assertIn("异常行用红色左边框", brief_text)
        self.assertIn("[REJECT] F02", brief_text)
        self.assertIn("右侧抽屉时间线", brief_text)
        self.assertIn("默认仅展示只读状态", brief_text)
        self.assertIn("全局异常摘要条", brief_text)

        # Guardrails: unknown ID or overlapping accept/reject rejected
        self.assertNotEqual(
            self.run_cli("prototype-brief", "--dir", str(self.run_dir), "--accept", "F99").returncode, 0
        )
        self.assertNotEqual(
            self.run_cli("prototype-brief", "--dir", str(self.run_dir), "--accept", "F01", "--reject", "F01").returncode,
            0,
        )

    def test_v13_progressive_decision_report_and_parallel_readonly(self) -> None:
        two_roles = [
            {"id": "consumer", "name": "业务接入研发", "background": "熟悉 REST API", "goal": "找到服务接口文档与令牌"},
            {"id": "ops", "name": "值班运维", "background": "熟悉监控大盘", "goal": "巡检服务健康与异常告警"},
        ]
        cfg = self.base_init_cfg(
            lang="zh",
            roles=two_roles,
            shared_account=True,
            mutable_backend=False,
            execution_mode="parallel",
            isolation_level="tier3_host_browser",
        )
        init_res = self.run_cli("init", "--dir", str(self.run_dir), "--json", "-", stdin_data=cfg)
        self.assertEqual(init_res.returncode, 0, init_res.stderr)
        self.assertEqual(json.loads(init_res.stdout)["execution_mode"], "parallel")
        self.assertEqual(self.run_cli("confirm-setup", "--dir", str(self.run_dir), "--json", "-", stdin_data={}).returncode, 0)

        for rid in ("consumer", "ops"):
            self.assertEqual(self.run_cli("blind-prompt", "--dir", str(self.run_dir), "--role", rid).returncode, 0)
            lk = self.run_cli(
                "lock-script", "--dir", str(self.run_dir), "--role", rid, "--json", "-",
                stdin_data={
                    "prior_familiar_tools": ["Grafana"],
                    "expected_first_move": "先看主目录",
                    "expected_steps": [{"step": 1, "action": "查看服务状态", "expect_next_at": "列表主体"}],
                    "self_rescue_habit": "看左侧导航",
                },
            )
            self.assertEqual(lk.returncode, 0, lk.stderr)
            wt_prompt = Path(json.loads(lk.stdout)["walkthrough_prompt"]).read_text(encoding="utf-8")
            self.assertIn("'na' is FORBIDDEN on S01", wt_prompt)
            self.assertIn("NEVER escape '$' as '\\$'", wt_prompt)
            self.assertIn("tier3_host_browser", wt_prompt)

        tok = json.loads(
            self.run_cli(
                "intent", "--dir", str(self.run_dir), "--role", "consumer", "--json", "-",
                stdin_data={"will_do": "打开服务列表", "expect_see": "统一服务目录与健康状态", "expect_next_at": "主列表服务行右侧操作区"},
            ).stdout
        )["token"]
        self.assertEqual(
            self.run_cli(
                "observe", "--dir", str(self.run_dir), "--role", "consumer", "--json", "-",
                stdin_data={
                    "token": tok,
                    "screenshot": str(self.png1),
                    "url": "https://example.test/estimator",
                    "main_body_linked": "no",
                    "outcome_matched": "no",
                    "next_at_hand": "no",
                    "needed_crutch": "yes",
                    "self_rescue": "rescued",
                    "actual_summary": "7 个页签割裂且今日开销 $42.65 与 $3.75 冲突",
                },
            ).returncode,
            0,
        )

        # Gate 5 rejects needs_owner_decision=true when decision_options are missing
        bad_fork = {
            "audit_overrides": [],
            "preserved_good_designs": [],
            "findings": [
                {
                    "id": "F01",
                    "title": "空壳页处置",
                    "severity": "high",
                    "needs_owner_decision": True,
                    "role": "consumer",
                    "evidence_type": "step",
                    "evidence_id": "S01",
                    "what_user_experienced": "点进去是静态空页",
                    "action_type": "delete_noise",
                    "fix_proposal": "移除静态空页",
                }
            ],
        }
        fpath = self.run_dir / "audit" / "findings.json"
        fpath.write_text(json.dumps(bad_fork, ensure_ascii=False), encoding="utf-8")
        self.assertNotEqual(self.run_cli("check-findings", "--dir", str(self.run_dir), "--findings", str(fpath)).returncode, 0)

        # Reset attempts or test clean run in fresh findings payload on fresh check
        good_payload = {
            "redesign_blueprint": {
                "headline": "把 7 个割裂二级页重组成「服务目录 / 调用凭证 / 算力调度」3 个核心页。",
                "before_after": [
                    {"before": "7 个分散二级页签", "after": "3 个按服务主键对齐的任务页", "core_job": "3 秒看清有哪些服务、健康度与接入方式"}
                ],
            },
            "fact_contradictions": [
                {"topic": "今日算力开销", "conflict": "A 页显示 $42.65 vs B 页显示 $3.75", "question_for_owner": "以哪个计费源为准？"}
            ],
            "audit_overrides": [],
            "preserved_good_designs": [{"area": "文档跳令牌带参预选", "why_keep": "零记忆负担直达"}],
            "findings": [
                {
                    "id": "F01",
                    "title": "空壳页签从生产主导航剥离",
                    "one_line_summary": "移出不连生产机的静态演示页签，避免误导巡检",
                    "severity": "high",
                    "needs_owner_decision": True,
                    "decision_question": "这个不连生产机的静态空页该如何处置？",
                    "decision_options": [
                        {"id": "A", "label": "从生产主导航彻底下线", "recommended": True},
                        {"id": "B", "label": "移入开发者本地测试入口", "recommended": False},
                    ],
                    "role": "consumer",
                    "evidence_type": "step",
                    "evidence_id": "S01",
                    "what_user_experienced": "点进第 2 个页签发现是空态静态夹具",
                    "action_type": "delete_noise",
                    "fix_proposal": "从主二级导航移除空壳页签",
                },
                {
                    "id": "F02",
                    "title": "切版本弹窗默认改为安全演练模式",
                    "one_line_summary": "把执行模式移到顶部并默认选中 dry-run，防误改生产",
                    "severity": "high",
                    "needs_owner_decision": False,
                    "role": "consumer",
                    "evidence_type": "step",
                    "evidence_id": "S01",
                    "what_user_experienced": "默认勾选远端真实执行",
                    "action_type": "displace_to_system",
                    "fix_proposal": "前置执行模式并默认落至 dry-run 演练",
                },
            ],
            "attention_cards": [
                {
                    "page": "服务目录",
                    "core_question": "有哪些可用服务、当前是否健康？",
                    "after_top_focal_points": ["全局异常摘要", "1 行 1 服务主表", "文档与令牌直达"],
                    "dispositions": [{"element": "空壳页签", "action": "Delete", "destination": "移出主导航"}],
                }
            ],
        }
        fpath.write_text(json.dumps(good_payload, ensure_ascii=False), encoding="utf-8")
        self.assertEqual(self.run_cli("check-findings", "--dir", str(self.run_dir), "--findings", str(fpath)).returncode, 0)

        rep = self.run_cli("build-report", "--dir", str(self.run_dir))
        self.assertEqual(rep.returncode, 0, rep.stderr)
        rep_meta = json.loads(rep.stdout)
        self.assertEqual(rep_meta["fork_findings"], 1)
        self.assertEqual(rep_meta["bundled_findings"], 1)

        md_text = (self.run_dir / "report.md").read_text(encoding="utf-8")
        self.assertIn("1. 新方案全景蓝图", md_text)
        self.assertIn("2. 需你拍板的关键分叉 (1)", md_text)
        self.assertIn("界面数据打架待核实清单", md_text)
        self.assertIn("3. 默认一并落实的无争议修复包 (1)", md_text)

        html_text = (self.run_dir / "report.html").read_text(encoding="utf-8")
        self.assertIn("sec-blueprint", html_text)
        self.assertIn("sec-forks", html_text)
        self.assertIn("sec-bundle", html_text)

        dec_md = self.run_dir / "decisions.md"
        dec_md.write_text(
            "# Demo — 拍板清单\n\n"
            "- [ACCEPT:B] **F01** (delete_noise): 空壳页签从生产主导航剥离 — 选 B: 移入开发者本地测试入口\n"
            "- [ACCEPT] **F02** (displace_to_system): 切版本弹窗默认改为安全演练模式\n",
            encoding="utf-8",
        )
        pb = self.run_cli("prototype-brief", "--dir", str(self.run_dir), "--decisions", str(dec_md))
        self.assertEqual(pb.returncode, 0, pb.stderr)
        brief_text = Path(json.loads(pb.stdout)["prototype_brief"]).read_text(encoding="utf-8")
        self.assertIn("Option B (移入开发者本地测试入口)", brief_text)

    def test_v14_forbids_silent_hide_advanced_and_checks_anti_regression_prompts(self) -> None:
        cfg = self.base_init_cfg(lang="zh", locked_rules=["两套令牌独立管理"])
        self.assertEqual(self.run_cli("init", "--dir", str(self.run_dir), "--json", "-", stdin_data=cfg).returncode, 0)
        self.assertEqual(self.run_cli("confirm-setup", "--dir", str(self.run_dir), "--json", "-", stdin_data={}).returncode, 0)
        self.assertEqual(self.run_cli("blind-prompt", "--dir", str(self.run_dir), "--role", "eng").returncode, 0)
        lk = self.run_cli(
            "lock-script", "--dir", str(self.run_dir), "--role", "eng", "--json", "-",
            stdin_data={
                "prior_familiar_tools": ["Grafana"],
                "expected_first_move": "先看主拓扑",
                "expected_steps": [{"step": 1, "action": "查看拓扑水位", "expect_next_at": "拓扑下方列表"}],
                "self_rescue_habit": "看顶栏切换",
            },
        )
        self.assertEqual(lk.returncode, 0, lk.stderr)
        wt_text = Path(json.loads(lk.stdout)["walkthrough_prompt"]).read_text(encoding="utf-8")
        self.assertIn("never demand top banners announcing two unrelated subsystems are separate", wt_text)

        tok = json.loads(
            self.run_cli(
                "intent", "--dir", str(self.run_dir), "--role", "eng", "--json", "-",
                stdin_data={"will_do": "查看算力调度页首屏", "expect_see": "实时调度拓扑与卡列表", "expect_next_at": "拓扑下方显卡表"},
            ).stdout
        )["token"]
        self.assertEqual(
            self.run_cli(
                "observe", "--dir", str(self.run_dir), "--role", "eng", "--json", "-",
                stdin_data={
                    "token": tok,
                    "screenshot": str(self.png1),
                    "url": "https://example.test/estimator",
                    "main_body_linked": "yes",
                    "outcome_matched": "yes",
                    "next_at_hand": "no",
                    "needed_crutch": "no",
                    "self_rescue": "na",
                    "actual_summary": "拓扑图占首屏上半部分，下方表格需略微滚动",
                },
            ).returncode,
            0,
        )

        ap = self.run_cli("audit-prompt", "--dir", str(self.run_dir))
        self.assertEqual(ap.returncode, 0, ap.stderr)
        ap_text = Path(json.loads(ap.stdout)["audit_prompt"]).read_text(encoding="utf-8")
        self.assertIn("NEVER set `needs_owner_decision: false` on `hide_advanced`", ap_text)
        self.assertIn("canonical peer pages instead of cloning duplicate sub-tabs", ap_text)

        # Gate 5 must reject hide_advanced with needs_owner_decision=False (prevents silently folding hero diagrams)
        fpath = self.run_dir / "audit" / "findings.json"
        silent_hide = {
            "audit_overrides": [],
            "preserved_good_designs": [],
            "findings": [
                {
                    "id": "F01",
                    "title": "默认折叠首屏实时拓扑图",
                    "severity": "medium",
                    "needs_owner_decision": False,
                    "evidence_type": "step",
                    "evidence_id": "S01",
                    "what_user_experienced": "拓扑占首屏高度",
                    "action_type": "hide_advanced",
                    "fix_proposal": "将首屏拓扑图默认折叠收起",
                    "honesty_tag": "[频率假设：待结合真实频次确认]",
                }
            ],
        }
        fpath.write_text(json.dumps(silent_hide, ensure_ascii=False), encoding="utf-8")
        bad_chk = self.run_cli("check-findings", "--dir", str(self.run_dir), "--findings", str(fpath))
        self.assertNotEqual(bad_chk.returncode, 0)
        self.assertIn("cannot set needs_owner_decision=false", bad_chk.stdout)

        # Explicitly surfacing hide_advanced as an owner decision fork passes cleanly
        explicit_fork = dict(silent_hide)
        explicit_fork["findings"] = [
            dict(
                silent_hide["findings"][0],
                needs_owner_decision=True,
                decision_question="首屏实时拓扑图是否保持默认展开？",
                decision_options=[
                    {"id": "A", "label": "保持拓扑图默认展开，压缩下方卡片间距", "recommended": True},
                    {"id": "B", "label": "默认收起拓扑图，优先露下方明细表", "recommended": False},
                ],
            )
        ]
        fpath.write_text(json.dumps(explicit_fork, ensure_ascii=False), encoding="utf-8")
        ok_chk = self.run_cli("check-findings", "--dir", str(self.run_dir), "--findings", str(fpath))
        self.assertEqual(ok_chk.returncode, 0, ok_chk.stdout + ok_chk.stderr)

    def test_v14_en_roundtrip_html_script_safety_and_cli_decision_contracts(self) -> None:
        import re as _re
        import shutil as _shutil

        two_roles = [
            {"id": "eng", "name": "Service Developer", "background": "Uses REST APIs", "goal": "Inspect endpoints"},
            {"id": "ops", "name": "On-Call SRE", "background": "Monitors dashboards", "goal": "Check live health"},
        ]
        # Start parallel (mutable_backend=False), then confirm-setup flips mutable_backend=True -> must force serial!
        cfg = self.base_init_cfg(
            lang="en",
            roles=two_roles,
            shared_account=True,
            mutable_backend=False,
            execution_mode="parallel",
        )
        init_res = self.run_cli("init", "--dir", str(self.run_dir), "--json", "-", stdin_data=cfg)
        self.assertEqual(init_res.returncode, 0, init_res.stderr)
        self.assertEqual(json.loads(init_res.stdout)["execution_mode"], "parallel")

        conf_res = self.run_cli(
            "confirm-setup", "--dir", str(self.run_dir), "--json", "-", stdin_data={"mutable_backend": True}
        )
        self.assertEqual(conf_res.returncode, 0, conf_res.stderr)
        self.assertEqual(json.loads(conf_res.stdout)["execution_mode"], "serial")

        for rid in ("eng", "ops"):
            self.assertEqual(self.run_cli("blind-prompt", "--dir", str(self.run_dir), "--role", rid).returncode, 0)
            self.assertEqual(
                self.run_cli(
                    "lock-script", "--dir", str(self.run_dir), "--role", rid, "--json", "-",
                    stdin_data={
                        "prior_familiar_tools": ["Grafana"],
                        "expected_first_move": "Scan main table",
                        "expected_steps": [{"step": 1, "action": "Check service row", "expect_next_at": "Row action column"}],
                        "self_rescue_habit": "Check left nav",
                    },
                ).returncode,
                0,
            )

        tok = json.loads(
            self.run_cli(
                "intent", "--dir", str(self.run_dir), "--role", "eng", "--json", "-",
                stdin_data={"will_do": "Open service directory", "expect_see": "Unified service table", "expect_next_at": "Row right actions"},
            ).stdout
        )["token"]
        self.assertEqual(
            self.run_cli(
                "observe", "--dir", str(self.run_dir), "--role", "eng", "--json", "-",
                stdin_data={
                    "token": tok,
                    "screenshot": str(self.png1),
                    "url": "https://example.test/estimator",
                    "main_body_linked": "yes",
                    "outcome_matched": "no",
                    "next_at_hand": "no",
                    "needed_crutch": "yes",
                    "self_rescue": "rescued",
                    "actual_summary": "Header comment <!-- debug --> and conflicting spend totals",
                },
            ).returncode,
            0,
        )

        # English audit-prompt must preview English banned phrases and show decision_options: []
        ap = self.run_cli("audit-prompt", "--dir", str(self.run_dir))
        self.assertEqual(ap.returncode, 0, ap.stderr)
        ap_text = Path(json.loads(ap.stdout)["audit_prompt"]).read_text(encoding="utf-8")
        self.assertIn("'add a tooltip'", ap_text)
        self.assertIn('"decision_options": []', ap_text)

        # Gate 5 must also reject exception_inline_cue with needs_owner_decision=False and invalid option IDs
        fpath = self.run_dir / "audit" / "findings.json"
        bad_exc = {
            "audit_overrides": [],
            "preserved_good_designs": [],
            "findings": [
                {
                    "id": "F01",
                    "title": "Inline warning cue",
                    "severity": "medium",
                    "needs_owner_decision": False,
                    "role": "eng",
                    "evidence_type": "step",
                    "evidence_id": "S01",
                    "what_user_experienced": "Silent unit mismatch",
                    "action_type": "exception_inline_cue",
                    "exception_justification": "Irreversible billing unit ambiguity",
                    "fix_proposal": "Add 6-word unit label beside field",
                },
                {
                    "id": "F02",
                    "title": "Bad option ID",
                    "severity": "medium",
                    "needs_owner_decision": True,
                    "decision_question": "Which layout?",
                    "decision_options": [
                        {"id": "Option A", "label": "Keep", "recommended": True},
                        {"id": "B", "label": "Fold", "recommended": False},
                    ],
                    "role": "eng",
                    "evidence_type": "step",
                    "evidence_id": "S01",
                    "what_user_experienced": "Crowded header",
                    "action_type": "combine",
                    "fix_proposal": "Merge cards",
                },
            ],
        }
        fpath.write_text(json.dumps(bad_exc, ensure_ascii=False), encoding="utf-8")
        chk1 = self.run_cli("check-findings", "--dir", str(self.run_dir), "--findings", str(fpath))
        self.assertNotEqual(chk1.returncode, 0)
        self.assertIn("exception_inline_cue cannot set needs_owner_decision=false", chk1.stdout)
        self.assertIn("must match [A-Za-z0-9]", chk1.stdout)

        # Second check with optional blueprint error + 1 unvalidated finding + HTML comment <!-- --> + decision_options: []
        payload = {
            "redesign_blueprint": {"headline": "", "before_after": []},
            "fact_contradictions": [
                {
                    "topic": "Daily Spend | Quota",
                    "conflict": "Tab A <!-- raw --> shows $42.65\nTab B </script> shows $3.75",
                    "question_for_owner": "Which billing source is authoritative?",
                }
            ],
            "audit_overrides": [],
            "preserved_good_designs": [{"area": "Deep-linked token jump", "why_keep": "Zero friction"}],
            "findings": [
                {
                    "id": "F01",
                    "title": "Live topology — default visibility",
                    "one_line_summary": "Keep live topology expanded above the GPU table",
                    "severity": "high",
                    "needs_owner_decision": True,
                    "decision_question": "Should the live topology stay expanded by default?",
                    "decision_options": [
                        {"id": "A", "label": "Keep topology expanded — tighten card padding", "recommended": True},
                        {"id": "B", "label": "Collapse topology behind a toggle", "recommended": False},
                    ],
                    "role": "eng",
                    "evidence_type": "step",
                    "evidence_id": "S01",
                    "verbatim_quote": "<!-- gpu-node --> Healthy </script>",
                    "what_user_experienced": "Topology occupies top half of viewport",
                    "action_type": "hide_advanced",
                    "fix_proposal": "Collapse topology behind a toggle by default",
                    "honesty_tag": "[Frequency Hypothesis — confirm usage frequency with owner]",
                },
                {
                    "id": "F02",
                    "title": "Legacy hide fork without explicit options",
                    "severity": "medium",
                    "role": "eng",
                    "evidence_type": "step",
                    "evidence_id": "S01",
                    "what_user_experienced": "Rare debug flags occupy top bar",
                    "action_type": "hide_advanced",
                    "fix_proposal": "Move rare debug flags into Advanced drawer",
                    "honesty_tag": "[Frequency Hypothesis — confirm with owner]",
                },
                {
                    "id": "F03",
                    "title": "Default dry-run mode on switch modal",
                    "severity": "high",
                    "needs_owner_decision": False,
                    "decision_options": [],
                    "role": "eng",
                    "evidence_type": "step",
                    "evidence_id": "S01",
                    "what_user_experienced": "Modal defaults to live production mutation",
                    "action_type": "displace_to_system",
                    "fix_proposal": "Default modal execution mode to dry-run",
                },
                {
                    "id": "F04",
                    "title": "Unvalidated reserve item",
                    "severity": "low",
                    "needs_owner_decision": False,
                    "role": "eng",
                    "evidence_type": "step",
                    "evidence_id": "S01",
                    "what_user_experienced": "Unclear unit",
                    "action_type": "rename_or_constrain",
                    "fix_proposal": "Please add a tooltip next to field",
                },
            ],
            "attention_cards": [
                {
                    "page": "Scheduler | Main",
                    "core_question": "Are GPUs healthy?",
                    "after_top_focal_points": ["Live topology", "GPU table"],
                    "dispositions": [{"element": "Debug flags | top", "action": "Hide", "destination": "Drawer"}],
                }
            ],
        }
        fpath.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
        # Blueprint error must NOT block --accept-unvalidated fallback on attempt >= 2
        chk2 = self.run_cli(
            "check-findings", "--dir", str(self.run_dir), "--findings", str(fpath), "--accept-unvalidated"
        )
        self.assertEqual(chk2.returncode, 0, chk2.stdout + chk2.stderr)

        rep = self.run_cli("build-report", "--dir", str(self.run_dir))
        self.assertEqual(rep.returncode, 0, rep.stderr)
        html_text = (self.run_dir / "report.html").read_text(encoding="utf-8")
        md_text = (self.run_dir / "report.md").read_text(encoding="utf-8")
        self.assertIn("1. Redesign Blueprint (Before → After)", md_text)
        self.assertIn("Daily Spend \\| Quota", md_text)

        # Embedded JSON inside <script id="report-data"> must be 100% RFC 8259 valid JSON and contain no raw <!-- or </script>
        m_json = _re.search(r'<script id="report-data" type="application/json">(.*?)</script>', html_text, _re.S)
        self.assertIsNotNone(m_json)
        raw_embedded = m_json.group(1)  # type: ignore[union-attr]
        self.assertNotIn("<!--", raw_embedded)
        self.assertNotIn("</script>", raw_embedded.lower())
        parsed_embedded = json.loads(raw_embedded)
        self.assertIn("<!-- gpu-node -->", json.dumps(parsed_embedded))

        # Default prototype-brief (no --decisions) must backfill recommended Option A on F01!
        pb_def = self.run_cli("prototype-brief", "--dir", str(self.run_dir))
        self.assertEqual(pb_def.returncode, 0, pb_def.stderr)
        pb_def_meta = json.loads(pb_def.stdout)
        self.assertEqual(pb_def_meta["selected_options"]["F01"], "A")
        pb_def_md = Path(pb_def_meta["prototype_brief"]).read_text(encoding="utf-8")
        self.assertIn("Option A (Keep topology expanded — tighten card padding)", pb_def_md)
        self.assertIn("*(Recommended default)*", pb_def_md)
        self.assertIn("Data Source Clarifications & Surface Fact Contradictions", pb_def_md)

        # --option F02:B (synthetic keep-current option) + --include-unvalidated F04 + --reject F03
        pb_flags = self.run_cli(
            "prototype-brief",
            "--dir",
            str(self.run_dir),
            "--option",
            "F02:B",
            "--reject",
            "F03",
            "--include-unvalidated",
            "F04",
        )
        self.assertEqual(pb_flags.returncode, 0, pb_flags.stderr)
        flags_meta = json.loads(pb_flags.stdout)
        self.assertEqual(sorted(flags_meta["accepted_ids"]), ["F01", "F02", "F04"])
        self.assertEqual(flags_meta["rejected_ids"], ["F03"])
        flags_md = Path(flags_meta["prototype_brief"]).read_text(encoding="utf-8")
        self.assertIn("Honor Option B by keeping the current on-screen layout unchanged", flags_md)

        # Explicit --accept F01:B whitelist mode
        pb_wl = self.run_cli("prototype-brief", "--dir", str(self.run_dir), "--accept", "F01:B")
        self.assertEqual(pb_wl.returncode, 0, pb_wl.stderr)
        wl_meta = json.loads(pb_wl.stdout)
        self.assertEqual(wl_meta["accepted_ids"], ["F01"])
        self.assertEqual(wl_meta["selected_options"], {"F01": "B"})

        # JSON decisions file with _fact_clarifications and _next_step=report_only, plus negative tests
        dec_json = self.run_dir / "decisions.json"
        dec_json.write_text(
            json.dumps(
                {
                    "F01": {"status": "accept", "option": "B", "note": "Fold behind button — keep counter"},
                    "F02": "reject",
                    "F03": {"status": "accept"},
                    "_fact_clarifications": [{"topic": "Daily Spend | Quota", "note": "Billing ledger wins"}],
                    "_next_step": "report_only",
                }
            ),
            encoding="utf-8",
        )
        pb_j = self.run_cli("prototype-brief", "--dir", str(self.run_dir), "--decisions", str(dec_json))
        self.assertEqual(pb_j.returncode, 0, pb_j.stderr)
        j_meta = json.loads(pb_j.stdout)
        self.assertTrue(j_meta["report_only"])
        self.assertFalse(j_meta["build_prototype"])
        self.assertEqual(j_meta["fact_clarification_count"], 1)
        j_md = Path(j_meta["prototype_brief"]).read_text(encoding="utf-8")
        self.assertIn("[REPORT_ONLY]", j_md)
        self.assertIn("Billing ledger wins", j_md)
        self.assertIn("Fold behind button — keep counter", j_md)

        # Malformed or unknown option/ID in --decisions must fail loudly (non-zero exit code)
        bad_dec = self.run_dir / "bad_decisions.md"
        bad_dec.write_text("- [ACCEPT:Z] **F01** (hide_advanced): Live topology\n", encoding="utf-8")
        self.assertNotEqual(
            self.run_cli("prototype-brief", "--dir", str(self.run_dir), "--decisions", str(bad_dec)).returncode, 0
        )
        empty_dec = self.run_dir / "empty_decisions.md"
        empty_dec.write_text("# Empty decisions\n\nNo bullets here.\n", encoding="utf-8")
        self.assertNotEqual(
            self.run_cli("prototype-brief", "--dir", str(self.run_dir), "--decisions", str(empty_dec)).returncode, 0
        )

        # Real JS -> Python round-trip: execute report.html's inline buildDecisionsMarkdown() via Node if available
        node_bin = _shutil.which("node")
        if node_bin:
            scripts = _re.findall(r"<script(?![^>]*type=['\"]application/json['\"])[^>]*>(.*?)</script>", html_text, _re.S)
            self.assertEqual(len(scripts), 1)
            js_harness = self.run_dir / "eval_report_js.js"
            js_harness.write_text(
                """
                const fs = require('fs');
                const vm = require('vm');
                const html = fs.readFileSync(process.argv[2], 'utf8');
                const jsonRaw = html.match(/<script id="report-data" type="application\\/json">([\\s\\S]*?)<\\/script>/)[1];
                const jsCode = html.match(/<script>([\\s\\S]*?)<\\/script>/)[1];
                function makeNode(tag) {
                  return {
                    tagName: tag, className: '', textContent: '', value: '', type: '', name: '',
                    checked: true, open: false, style: {}, children: [],
                    classList: { toggle(){}, add(){}, remove(){} },
                    appendChild(c){ this.children.push(c); return c; },
                    removeChild(c){ return c; },
                    append(...cs){ this.children.push(...cs); },
                    querySelector(){ return makeNode('input'); },
                    dispatchEvent(){}, focus(){}, select(){}
                  };
                }
                const byId = {};
                ['r-title','r-subtitle','r-pills','sec-blueprint','sec-forks','sec-bundle','sec-unval','sec-ledger',
                 'dec-summary','proto-check','proto-label','copy-btn','export-btn','copy-fallback','copy-fallback-msg','copy-fallback-ta'
                ].forEach(id => { byId[id] = makeNode('div'); });
                byId['report-data'] = { textContent: jsonRaw };
                const ctx = {
                  document: {
                    getElementById(id){ return byId[id] || makeNode('div'); },
                    createElement(t){ return makeNode(t); },
                    createTextNode(t){ return { textContent: t }; },
                    body: makeNode('body'),
                    execCommand(){ return false; }
                  },
                  navigator: {},
                  Blob: function(){},
                  URL: { createObjectURL(){ return ''; } },
                  setTimeout: () => {}
                };
                vm.createContext(ctx);
                vm.runInContext(jsCode, ctx);
                // Simulate user note with em-dash, fact note, and unchecking prototype toggle
                ctx.vm_test = () => {
                  // Test clipboard restricted fallback (execCommand returns false -> must open copy-fallback)
                  byId['copy-btn'].onclick();
                  return JSON.stringify({
                    md_default: ctx.buildDecisionsMarkdown(),
                    fallback_display: byId['copy-fallback'].style.display,
                    btn_label: byId['copy-btn'].textContent
                  });
                };
                process.stdout.write(ctx.vm_test());
                """,
                encoding="utf-8",
            )
            node_run = subprocess.run(
                [node_bin, str(js_harness), str(self.run_dir / "report.html")],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(node_run.returncode, 0, node_run.stderr)
            js_out = json.loads(node_run.stdout)
            self.assertEqual(js_out["fallback_display"], "block")
            self.assertNotEqual(js_out["btn_label"], "Copied")

            real_dec_md = self.run_dir / "real_js_decisions.md"
            real_dec_md.write_text(js_out["md_default"], encoding="utf-8")
            pb_real = self.run_cli("prototype-brief", "--dir", str(self.run_dir), "--decisions", str(real_dec_md))
            self.assertEqual(pb_real.returncode, 0, pb_real.stderr)
            real_meta = json.loads(pb_real.stdout)
            self.assertEqual(real_meta["accepted_ids"], ["F01", "F03", "F02"])
            # Real JS export with no user note must NOT fabricate a User note from "Option A: ..."
            real_brief_md = Path(real_meta["prototype_brief"]).read_text(encoding="utf-8")
            self.assertNotIn("User note", real_brief_md)

    def test_parallel_multiprocess_state_locking(self) -> None:
        par_dir = self.tmp / "run_parallel_mp"
        roles = [
            {"id": f"role{i}", "name": f"Role {i}", "background": "Web user", "goal": f"Goal {i}"}
            for i in range(1, 4)
        ]
        cfg = self.base_init_cfg(
            roles=roles,
            shared_account=True,
            mutable_backend=False,
            execution_mode="parallel",
        )
        self.assertEqual(self.run_cli("init", "--dir", str(par_dir), "--json", "-", stdin_data=cfg).returncode, 0)
        self.assertEqual(self.run_cli("confirm-setup", "--dir", str(par_dir), "--json", "-", stdin_data={}).returncode, 0)

        # Spawn 3 concurrent worker scripts hammering lock-script, 3 intent/observe pairs, and register-screen
        worker_code = (
            "import json, subprocess, sys\n"
            "wt, rdir, rid, png = sys.argv[1:5]\n"
            "def call(*a, data=None):\n"
            "    p = subprocess.run([sys.executable, wt, *a], input=json.dumps(data) if data else None, text=True, capture_output=True)\n"
            "    assert p.returncode == 0, f'{rid} {a}: {p.stdout} {p.stderr}'\n"
            "    return json.loads(p.stdout)\n"
            "call('lock-script', '--dir', rdir, '--role', rid, '--json', '-', data={\n"
            "    'prior_familiar_tools': ['Tool'], 'expected_first_move': 'Start main',\n"
            "    'expected_steps': [{'step': 1, 'action': 'Act', 'expect_next_at': 'Main panel'}], 'self_rescue_habit': 'Nav'\n"
            "})\n"
            "for s in range(3):\n"
            "    tok = call('intent', '--dir', rdir, '--role', rid, '--json', '-', data={\n"
            "        'will_do': f'Step {s} action', 'expect_see': 'Updated table state', 'expect_next_at': 'Right side panel'\n"
            "    })['token']\n"
            "    call('observe', '--dir', rdir, '--role', rid, '--json', '-', data={\n"
            "        'token': tok, 'screenshot': png, 'url': 'https://example.test/estimator',\n"
            "        'main_body_linked': 'yes' if s == 0 else 'na', 'outcome_matched': 'yes',\n"
            "        'next_at_hand': 'done' if s == 2 else 'yes', 'needed_crutch': 'no', 'self_rescue': 'na',\n"
            "        'actual_summary': f'Completed step {s}'\n"
            "    })\n"
            "call('register-screen', '--dir', rdir, '--role', rid, '--json', '-', data={\n"
            "    'screen_id': 'SCR01', 'screenshot': png, 'url': 'https://example.test/estimator', 'verbatim_quote': 'Healthy'\n"
            "})\n"
        )
        procs = [
            subprocess.Popen(
                [sys.executable, "-c", worker_code, str(SCRIPT), str(par_dir), f"role{i}", str(self.png1)],
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
            )
            for i in range(1, 4)
        ]
        for p in procs:
            out, err = p.communicate(timeout=30)
            self.assertEqual(p.returncode, 0, f"stdout={out}\nstderr={err}")

        final_state = json.loads((par_dir / "state.json").read_text(encoding="utf-8"))
        for i in range(1, 4):
            rid = f"role{i}"
            self.assertEqual(final_state["roles"][rid]["step_count"], 3)
            self.assertEqual(final_state["roles"][rid]["screen_count"], 1)
            self.assertEqual(final_state["roles"][rid]["status"], "completed_effortless")
            lines = (par_dir / "roles" / rid / "trace.jsonl").read_text(encoding="utf-8").strip().splitlines()
            self.assertEqual([json.loads(x)["step_id"] for x in lines], ["S01", "S02", "S03"])

    def test_v15_option_specific_fix_and_attention_card_filtering_prevent_contradictory_brief(self) -> None:
        cfg = self.base_init_cfg(lang="zh")
        self.assertEqual(self.run_cli("init", "--dir", str(self.run_dir), "--json", "-", stdin_data=cfg).returncode, 0)
        self.assertEqual(self.run_cli("confirm-setup", "--dir", str(self.run_dir), "--json", "-", stdin_data={}).returncode, 0)
        self.assertEqual(self.run_cli("blind-prompt", "--dir", str(self.run_dir), "--role", "eng").returncode, 0)
        self.assertEqual(
            self.run_cli(
                "lock-script", "--dir", str(self.run_dir), "--role", "eng", "--json", "-",
                stdin_data={
                    "prior_familiar_tools": ["Artificial Analysis"],
                    "expected_first_move": "扫读主榜单",
                    "expected_steps": [{"step": 1, "action": "查看产品墙与热力表", "expect_next_at": "卡片与表格主体"}],
                    "self_rescue_habit": "看顶部导航",
                },
            ).returncode,
            0,
        )
        tok = json.loads(
            self.run_cli(
                "intent", "--dir", str(self.run_dir), "--role", "eng", "--json", "-",
                stdin_data={"will_do": "打开产品墙与榜单", "expect_see": "产品卡片与完整热力矩阵", "expect_next_at": "卡片正面入口"},
            ).stdout
        )["token"]
        self.assertEqual(
            self.run_cli(
                "observe", "--dir", str(self.run_dir), "--role", "eng", "--json", "-",
                stdin_data={
                    "token": tok,
                    "screenshot": str(self.png1),
                    "url": "https://example.test/estimator",
                    "main_body_linked": "yes",
                    "outcome_matched": "no",
                    "next_at_hand": "no",
                    "needed_crutch": "no",
                    "self_rescue": "rescued",
                    "actual_summary": "产品墙需悬停翻牌，热力表右缘微切",
                },
            ).returncode,
            0,
        )

        payload = {
            "audit_overrides": [],
            "preserved_good_designs": [{"area": "中英零刷新切换", "why_keep": "切换流畅"}],
            "findings": [
                {
                    "id": "F02",
                    "title": "清除单厂商暖橙偏袒底纹",
                    "severity": "high",
                    "needs_owner_decision": False,
                    "evidence_type": "step",
                    "evidence_id": "S01",
                    "what_user_experienced": "单家系统垫底仍高亮",
                    "action_type": "delete_noise",
                    "fix_proposal": "移除绑定单厂商的专属暖橙行底，统一采用中性底色",
                },
                {
                    "id": "F04",
                    "title": "热力矩阵右缘微切处置",
                    "severity": "high",
                    "needs_owner_decision": True,
                    "decision_question": "15 列热力矩阵在 1440px 右缘微切如何处理？",
                    "decision_options": [
                        {"id": "A", "label": "收紧列间距并保留显式横向滚动，15 列继续同屏平铺", "fix_proposal": "收紧列内边距并增加右缘渐隐滚动提示，保持全部 15 列同表平铺", "recommended": True},
                        {"id": "B", "label": "按维度拆成两组切换", "fix_proposal": "拆成核心与难度两个分组页签切换", "recommended": False},
                    ],
                    "evidence_type": "step",
                    "evidence_id": "S01",
                    "what_user_experienced": "最右列被截断",
                    "action_type": "hide_advanced",
                    "fix_proposal": "拆成核心与难度两个分组页签切换",
                    "honesty_tag": "[频率假设：待确认]",
                },
                {
                    "id": "F08",
                    "title": "产品墙翻牌与定性六维图层级",
                    "severity": "high",
                    "needs_owner_decision": True,
                    "decision_question": "产品墙翻牌卡片与六维定性画像如何处置？",
                    "decision_options": [
                        {
                            "id": "A",
                            "label": "客观实测优先 + 取消翻牌改为直达卡",
                            "detail": "取消产品墙悬停翻牌机制，替换为紧凑直达卡并将六维画像下移至次屏",
                            "recommended": True,
                        },
                        {
                            "id": "B",
                            "label": "保留渐变卡但取消自动翻牌",
                            "detail": "保留彩色渐变背景，取消翻牌背面改为正面底部按钮",
                            "recommended": False,
                        },
                        {
                            "id": "C",
                            "label": "维持六维定性画像居首与翻牌交互，仅补全定性口径标签与缺项定价",
                            "detail": "保留现有产品墙渐变翻牌交互与档案页首屏六维定性画像顺序，仅把卡片整体收小一档并补齐定性评分标签与公开定价口径",
                            "recommended": False,
                        },
                    ],
                    "evidence_type": "step",
                    "evidence_id": "S01",
                    "what_user_experienced": "正面裸分无标签",
                    "action_type": "rearrange_to_hand",
                    "promotes_to_primary_viewport": True,
                    "fills_missing_state": False,
                    "replaces_or_demotes": "移除翻牌背面并将主观定性六维雷达图下移至次屏",
                    "fix_proposal": "取消产品墙悬停翻牌机制，压缩卡片高度并将主观定性六维画像移至客观三榜之后",
                },
            ],
            "attention_cards": [
                {
                    "page": "产品墙与榜单",
                    "core_question": "各家平台实测谁领先？",
                    "after_top_focal_points": ["中性榜单", "产品墙"],
                    "dispositions": [
                        {"element": "单厂商暖橙高亮底纹", "action": "Delete", "destination": "全部改用中性行底", "finding_id": "F02"},
                        {"element": "15 列平铺热力矩阵", "action": "Combine", "destination": "按维度分组切换", "finding_id": "F04", "option_id": "B"},
                        {"element": "产品墙大尺寸渐变卡与悬停翻牌", "action": "Delete", "destination": "替换为无翻牌紧凑直达卡", "finding_id": "F08", "option_id": "A"},
                        {"element": "产品墙裸数字 89/86", "action": "Rearrange", "destination": "补全定性均分/100 标签并收小卡片", "finding_id": "F08", "option_id": "C"},
                        {"element": "未绑定建议编号的首页平铺两榜", "action": "Delete", "destination": "浓缩为三张导览摘要卡"},
                    ],
                }
            ],
        }
        fpath = self.run_dir / "audit" / "findings.json"
        fpath.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
        chk = self.run_cli("check-findings", "--dir", str(self.run_dir), "--findings", str(fpath))
        self.assertEqual(chk.returncode, 0, chk.stdout + chk.stderr)
        self.assertEqual(self.run_cli("build-report", "--dir", str(self.run_dir)).returncode, 0)

        dec_md = self.run_dir / "decisions.md"
        dec_md.write_text(
            "# Demo — 拍板清单\n\n"
            "- [ACCEPT] **F02** (delete_noise): 清除单厂商暖橙偏袒底纹\n"
            "- [REJECT] **F04** (hide_advanced): 热力矩阵右缘微切处置\n"
            "- [ACCEPT:C] **F08** (rearrange_to_hand): 产品墙翻牌与定性六维图层级 — 选 C: 维持六维定性画像居首 | 批注: 产品墙设计很好，改小一档即可\n",
            encoding="utf-8",
        )
        pb = self.run_cli("prototype-brief", "--dir", str(self.run_dir), "--decisions", str(dec_md))
        self.assertEqual(pb.returncode, 0, pb.stderr)
        brief_md = Path(json.loads(pb.stdout)["prototype_brief"]).read_text(encoding="utf-8")

        # Chosen Option C detail and matching disposition must appear
        self.assertIn("保留现有产品墙渐变翻牌交互与档案页首屏六维定性画像顺序", brief_md)
        self.assertIn("补全定性均分/100 标签并收小卡片", brief_md)
        self.assertIn("全部改用中性行底", brief_md)

        # Unchosen Option A fix_proposal, replaces_or_demotes, rejected F04 disposition, and unlinked destructive disposition MUST NOT leak!
        self.assertNotIn("取消产品墙悬停翻牌机制", brief_md)
        self.assertNotIn("移除翻牌背面", brief_md)
        self.assertNotIn("替换为无翻牌紧凑直达卡", brief_md)
        self.assertNotIn("按维度分组切换", brief_md)
        self.assertNotIn("浓缩为三张导览摘要卡", brief_md)

    def test_v15_co_visibility_loss_forces_owner_fork_while_allowing_30_field_form_grouping(self) -> None:
        cfg = self.base_init_cfg(lang="zh")
        self.assertEqual(self.run_cli("init", "--dir", str(self.run_dir), "--json", "-", stdin_data=cfg).returncode, 0)
        self.assertEqual(self.run_cli("confirm-setup", "--dir", str(self.run_dir), "--json", "-", stdin_data={}).returncode, 0)
        self.assertEqual(self.run_cli("blind-prompt", "--dir", str(self.run_dir), "--role", "eng").returncode, 0)
        self.assertEqual(
            self.run_cli(
                "lock-script", "--dir", str(self.run_dir), "--role", "eng", "--json", "-",
                stdin_data={
                    "prior_familiar_tools": ["Grafana"],
                    "expected_first_move": "填写核心配置",
                    "expected_steps": [{"step": 1, "action": "提交表单", "expect_next_at": "底部保存区"}],
                    "self_rescue_habit": "看分组标题",
                },
            ).returncode,
            0,
        )
        tok = json.loads(
            self.run_cli(
                "intent", "--dir", str(self.run_dir), "--role", "eng", "--json", "-",
                stdin_data={"will_do": "打开后台配置页与热力表", "expect_see": "清晰核心字段与完整表格", "expect_next_at": "主表单顶部"},
            ).stdout
        )["token"]
        self.assertEqual(
            self.run_cli(
                "observe", "--dir", str(self.run_dir), "--role", "eng", "--json", "-",
                stdin_data={
                    "token": tok,
                    "screenshot": str(self.png1),
                    "url": "https://example.test/estimator",
                    "main_body_linked": "no",
                    "outcome_matched": "no",
                    "next_at_hand": "no",
                    "needed_crutch": "yes",
                    "self_rescue": "rescued",
                    "actual_summary": "30 个未分组配置项平铺占满两屏，下方 15 列矩阵右缘微切",
                },
            ).returncode,
            0,
        )

        fpath = self.run_dir / "audit" / "findings.json"
        # 1. Disguised table-split labeled rename_or_constrain with needs_owner_decision=False MUST be rejected by Gate 5
        sneaky_split = {
            "audit_overrides": [],
            "preserved_good_designs": [],
            "findings": [
                {
                    "id": "F04",
                    "title": "收紧宽表列宽与分组",
                    "severity": "high",
                    "needs_owner_decision": False,
                    "co_visibility_loss": "15 列热力矩阵被拆为「核心+平台(9列)」与「难度+品牌(6列)」双页签切换，不再能同屏一眼横扫全部 15 列",
                    "evidence_type": "step",
                    "evidence_id": "S01",
                    "what_user_experienced": "最右列被截断",
                    "action_type": "rename_or_constrain",
                    "fix_proposal": "将 15 列热力矩阵按业务维度拆为两组切换",
                }
            ],
        }
        fpath.write_text(json.dumps(sneaky_split, ensure_ascii=False), encoding="utf-8")
        bad_chk = self.run_cli("check-findings", "--dir", str(self.run_dir), "--findings", str(fpath))
        self.assertNotEqual(bad_chk.returncode, 0)
        self.assertIn("co_visibility_loss", bad_chk.stdout)

        # 2. Positive control: 30-field admin form grouping passes cleanly when co_visibility_loss is disclosed as an owner fork
        honest_form_grouping = {
            "audit_overrides": [],
            "preserved_good_designs": [],
            "findings": [
                {
                    "id": "F01",
                    "title": "收纳 30 字段配置表单中的 22 项低频参数",
                    "one_line_summary": "首屏仅保留 8 个必填连接项，22 个低频 TLS 与重试参数收进高级折叠面板",
                    "severity": "high",
                    "needs_owner_decision": True,
                    "co_visibility_loss": "22 个低频 TLS 证书与退避重试输入框收进「高级连接参数 (22) ▸」后不再默认同屏展开",
                    "decision_question": "是否将 22 个低频 TLS 与重试参数收进高级折叠区（首屏仅留 8 个核心必填项）？",
                    "decision_options": [
                        {
                            "id": "A",
                            "label": "收纳 22 项低频参数进折叠面板，首屏聚焦 8 个必填项",
                            "fix_proposal": "首屏展示 8 个必填连接参数，将其余 22 个低频参数收进带计数的「高级连接参数 (22) ▸」折叠区",
                            "recommended": True,
                        },
                        {
                            "id": "B",
                            "label": "保持全部 30 个字段同页平铺，仅加三组小标题分隔",
                            "fix_proposal": "保留全部 30 个字段默认平铺展开，仅按连接、鉴权、重试添加三行轻量分组小标题",
                            "recommended": False,
                        },
                    ],
                    "evidence_type": "step",
                    "evidence_id": "S01",
                    "what_user_experienced": "30 个输入框无分组平铺导致漏填必填项",
                    "action_type": "hide_advanced",
                    "fix_proposal": "首屏展示 8 个必填连接参数，将其余 22 个低频参数收进带计数的「高级连接参数 (22) ▸」折叠区",
                    "honesty_tag": "[频率假设：待结合真实配置频次确认]",
                }
            ],
        }
        fpath.write_text(json.dumps(honest_form_grouping, ensure_ascii=False), encoding="utf-8")
        ok_chk = self.run_cli("check-findings", "--dir", str(self.run_dir), "--findings", str(fpath))
        self.assertEqual(ok_chk.returncode, 0, ok_chk.stdout + ok_chk.stderr)

        rep = self.run_cli("build-report", "--dir", str(self.run_dir))
        self.assertEqual(rep.returncode, 0, rep.stderr)
        md_text = (self.run_dir / "report.md").read_text(encoding="utf-8")
        html_text = (self.run_dir / "report.html").read_text(encoding="utf-8")
        self.assertIn("22 个低频 TLS 证书与退避重试输入框", md_text)
        self.assertIn("同屏可见性代价", md_text)
        # report.md must render per-option fix_proposal isomorphically with report.html (F6)
        self.assertIn("保留全部 30 个字段默认平铺展开，仅按连接、鉴权、重试添加三行轻量分组小标题", md_text)
        # report.html embedded JSON payload must contain the actual dynamic co_visibility_loss and effective_co_visibility_loss (non-tautological, F10)
        import re as _re

        embedded_match = _re.search(r'<script id="report-data" type="application/json">([\s\S]*?)</script>', html_text)
        self.assertIsNotNone(embedded_match)
        embedded_data = json.loads(embedded_match.group(1))
        self.assertEqual(
            embedded_data["findings"][0]["co_visibility_loss"],
            "22 个低频 TLS 证书与退避重试输入框收进「高级连接参数 (22) ▸」后不再默认同屏展开",
        )
        self.assertEqual(
            embedded_data["findings"][0]["decision_options"][0]["effective_co_visibility_loss"],
            "22 个低频 TLS 证书与退避重试输入框收进「高级连接参数 (22) ▸」后不再默认同屏展开",
        )
        self.assertEqual(embedded_data["findings"][0]["decision_options"][1]["effective_co_visibility_loss"], "")

        # Gate 5 must also reject additive patch phrases hidden inside decision_options[i].fix_proposal, and unknown disposition option_id (F6)
        bad_opt_patch = json.loads(json.dumps(honest_form_grouping, ensure_ascii=False))
        bad_opt_patch["findings"][0]["decision_options"][1]["fix_proposal"] = "保持平铺并加个 tooltip 说明字段含义"
        bad_opt_patch["attention_cards"] = [
            {
                "page": "连接配置",
                "core_question": "如何完成连接？",
                "after_top_focal_points": ["8 个必填项"],
                "dispositions": [{"element": "TLS 参数", "action": "Hide", "destination": "折叠区", "finding_id": "F01", "option_id": "Z"}],
            }
        ]
        fpath.write_text(json.dumps(bad_opt_patch, ensure_ascii=False), encoding="utf-8")
        bad_opt_chk = self.run_cli("check-findings", "--dir", str(self.run_dir), "--findings", str(fpath))
        self.assertNotEqual(bad_opt_chk.returncode, 0)
        self.assertIn("decision_options[1] fix_proposal contains additive patch phrase", bad_opt_chk.stdout)
        self.assertIn("unknown option_id 'Z'", bad_opt_chk.stdout)
        # Restore valid findings
        fpath.write_text(json.dumps(honest_form_grouping, ensure_ascii=False), encoding="utf-8")
        self.assertEqual(self.run_cli("check-findings", "--dir", str(self.run_dir), "--findings", str(fpath)).returncode, 0)

        # Execute report_page.html buildDecisionsMarkdown() in Node VM (when available) AND test pipe '|' inside co_visibility_loss / optionLabel (F5, F10)
        import shutil as _shutil

        node_bin = _shutil.which("node")
        if node_bin:
            js_covis_harness = self.run_dir / "eval_covis_report.js"
            js_covis_harness.write_text(
                """
                const fs = require('fs');
                const vm = require('vm');
                const html = fs.readFileSync(process.argv[2], 'utf8');
                const jsonRaw = html.match(/<script id="report-data" type="application\\/json">([\\s\\S]*?)<\\/script>/)[1];
                const jsCode = html.match(/<script>([\\s\\S]*?)<\\/script>/)[1];
                function makeNode(tag) {
                  return {
                    tagName: tag, className: '', textContent: '', value: '', type: '', name: '',
                    checked: true, open: false, style: {}, children: [],
                    classList: { toggle(){}, add(){}, remove(){} },
                    appendChild(c){ this.children.push(c); return c; },
                    removeChild(c){ return c; },
                    append(...cs){ this.children.push(...cs); },
                    querySelector(){ return makeNode('input'); },
                    dispatchEvent(){}, focus(){}, select(){}
                  };
                }
                const byId = {};
                ['r-title','r-subtitle','r-pills','sec-blueprint','sec-forks','sec-bundle','sec-unval','sec-ledger',
                 'dec-summary','proto-check','proto-label','copy-btn','export-btn','copy-fallback','copy-fallback-msg','copy-fallback-ta'
                ].forEach(id => { byId[id] = makeNode('div'); });
                byId['report-data'] = { textContent: jsonRaw };
                const ctx = {
                  document: {
                    getElementById(id){ return byId[id] || makeNode('div'); },
                    createElement(t){ return makeNode(t); },
                    createTextNode(t){ return { textContent: t }; },
                    body: makeNode('body'),
                    execCommand(){ return false; }
                  },
                  navigator: {}, Blob: function(){}, URL: { createObjectURL(){ return ''; } }, setTimeout: () => {}
                };
                vm.createContext(ctx);
                vm.runInContext(jsCode, ctx);
                const mdOptA = ctx.buildDecisionsMarkdown();
                const forkCard = byId['sec-forks'].children[1];
                const coVisBanner = forkCard.children.find(c => c.className === 'co-vis-warn');
                const bannerOptADisplay = coVisBanner.style.display;
                const bannerOptAText = coVisBanner.textContent;
                const optList = forkCard.children.find(c => c.className === 'opt-list');
                const optADetails = optList.children[0].children[1].children.map(c => c.textContent || '');
                // Simulate clicking Option B radio (flat-preserving option -> must omit co-visibility trade-off AND hide coVisBanner!)
                const optBRadio = optList.children[1].children[0];
                optBRadio.onchange();
                const bannerOptBDisplay = coVisBanner.style.display;
                const mdOptB = ctx.buildDecisionsMarkdown();
                // Switch back to Option A then click Skip radio -> must also hide coVisBanner
                optList.children[0].children[0].onchange();
                const skipRadio = optList.children[optList.children.length - 1].children[0];
                skipRadio.onchange();
                const bannerSkipDisplay = coVisBanner.style.display;
                process.stdout.write(JSON.stringify({ mdOptA, mdOptB, bannerOptADisplay, bannerOptAText, bannerOptBDisplay, bannerSkipDisplay, optADetails }));
                """,
                encoding="utf-8",
            )
            nr_covis = subprocess.run([node_bin, str(js_covis_harness), str(self.run_dir / "report.html")], capture_output=True, text=True)
            self.assertEqual(nr_covis.returncode, 0, nr_covis.stderr)
            covis_js_out = json.loads(nr_covis.stdout)
            self.assertIn("同屏可见性代价: 22 个低频 TLS 证书", covis_js_out["mdOptA"])
            self.assertNotIn("同屏可见性代价:", covis_js_out["mdOptB"])
            self.assertEqual(covis_js_out["bannerOptADisplay"], "block")
            self.assertIn("22 个低频 TLS 证书", covis_js_out["bannerOptAText"])
            self.assertEqual(covis_js_out["bannerOptBDisplay"], "none")
            self.assertEqual(covis_js_out["bannerSkipDisplay"], "none")
            self.assertTrue(any("选项共视代价：" in d for d in covis_js_out["optADetails"]))

            dec_from_js = self.run_dir / "decisions_from_js.md"
            dec_from_js.write_text(covis_js_out["mdOptA"], encoding="utf-8")
            pb_js = self.run_cli("prototype-brief", "--dir", str(self.run_dir), "--decisions", str(dec_from_js))
            self.assertEqual(pb_js.returncode, 0, pb_js.stderr)
            pb_js_txt = Path(json.loads(pb_js.stdout)["prototype_brief"]).read_text(encoding="utf-8")
            self.assertIn("已确认的同屏可见性取舍", pb_js_txt)
            self.assertNotIn("用户批注", pb_js_txt)

        # Pipe '|' inside optionLabel and co_visibility_loss must NOT fabricate a fake User note (F5)
        dec_covis = self.run_dir / "decisions_covis.md"
        dec_covis.write_text(
            "# Demo — 拍板清单\n\n"
            "- [ACCEPT:A] **F01** (hide_advanced): 收纳 30 字段配置表单中的 22 项低频参数 — 选 A: 拆为 Tab A | Tab B 两栏 | 同屏可见性代价: 拆为 Core | Advanced 两页签后 22 项不再默认同屏展开\n",
            encoding="utf-8",
        )
        pb_covis = self.run_cli("prototype-brief", "--dir", str(self.run_dir), "--decisions", str(dec_covis))
        self.assertEqual(pb_covis.returncode, 0, pb_covis.stderr)
        pb_covis_txt = Path(json.loads(pb_covis.stdout)["prototype_brief"]).read_text(encoding="utf-8")
        self.assertIn("已确认的同屏可见性取舍", pb_covis_txt)
        self.assertNotIn("用户批注", pb_covis_txt)

    def test_v15_setup_captures_style_reference_protected_areas_and_co_visible_blocks_without_leaking_to_blind_prompt(self) -> None:
        cfg = self.base_init_cfg(
            lang="zh",
            style_reference="https://artificialanalysis.ai/ （纯白底大号衬线标题与克制细线）",
            protected_areas=["产品墙渐变卡片格调", "首页三大榜单纵向连续平铺"],
        )
        self.assertEqual(self.run_cli("init", "--dir", str(self.run_dir), "--json", "-", stdin_data=cfg).returncode, 0)
        # confirm-setup can also update co_visible_blocks and append/override protected_areas
        conf = self.run_cli(
            "confirm-setup",
            "--dir",
            str(self.run_dir),
            "--json",
            "-",
            stdin_data={
                "co_visible_blocks": [
                    {
                        "page": "首页 (/)",
                        "scope": "same_page_scroll",
                        "items": ["受众预测 v0.1", "描述找达人 v2.2", "相似找达人"],
                    },
                    {
                        "page": "描述找达人榜",
                        "scope": "same_screen",
                        "items": ["15 列全量切片热力矩阵"],
                    },
                ]
            },
        )
        self.assertEqual(conf.returncode, 0, conf.stderr)

        # setup-page HTML must embed style_reference, protected_areas, and co_visible_blocks, and pipe-string co_visible_blocks must round-trip cleanly (F13, F14)
        sp_res = self.run_cli("setup-page", "--dir", str(self.run_dir))
        self.assertEqual(sp_res.returncode, 0, sp_res.stderr)
        setup_html_text = Path(json.loads(sp_res.stdout)["setup_html"]).read_text(encoding="utf-8")
        self.assertIn("artificialanalysis.ai", setup_html_text)
        self.assertIn("产品墙渐变卡片格调", setup_html_text)
        self.assertIn("15 列全量切片热力矩阵", setup_html_text)
        self.assertIn("co-visible-blocks", setup_html_text)

        pipe_conf = self.run_cli(
            "confirm-setup",
            "--dir",
            str(self.run_dir),
            "--json",
            "-",
            stdin_data={
                "co_visible_blocks": [
                    "首页 (/) | same_page_scroll | 受众预测 v0.1, 描述找达人 v2.2, 相似找达人",
                    "描述找达人榜 | same_screen | 15 列全量切片热力矩阵",
                ]
            },
        )
        self.assertEqual(pipe_conf.returncode, 0, pipe_conf.stderr)

        # Execute setup_page.html in Node VM (when available) to verify #co-visible-blocks rendering, buildPayload(), and 400 error handling without offline fallback, plus live serve-setup HTTP 400 -> 200 round-trip (R2 F7)
        import re as _re
        import shutil as _shutil
        import urllib.error as _urlerr
        import urllib.request as _urlreq

        node_bin = _shutil.which("node")
        if node_bin:
            setup_js_test = self.run_dir / "eval_setup_page.js"
            setup_js_test.write_text(
                """
                const fs = require('fs');
                const vm = require('vm');
                const html = fs.readFileSync(process.argv[2], 'utf8');
                const rawJson = html.match(/<script id="setup-data" type="application\\/json">([\\s\\S]*?)<\\/script>/)[1];
                const parsed = JSON.parse(rawJson);
                parsed.server_mode = true;
                parsed.csrf_token = 'tok123';
                const jsCode = html.match(/<script>([\\s\\S]*?)<\\/script>/)[1];
                const els = {};
                function el(id) {
                  if (!els[id]) {
                    els[id] = {
                      id, value: '', textContent: '', disabled: false, style: { display: 'none', color: '' },
                      children: [], listeners: {},
                      appendChild(c){ this.children.push(c); return c; },
                      append(...cs){ this.children.push(...cs); },
                      addEventListener(ev, fn){ this.listeners[ev] = fn; }
                    };
                  }
                  return els[id];
                }
                el('setup-data').textContent = JSON.stringify(parsed);
                let nextStatus = 400;
                const ctx = {
                  document: {
                    getElementById(id){ return el(id); },
                    createElement(t){ return el('dyn_' + t + '_' + Math.random()); }
                  },
                  fetch: async () => ({
                    ok: nextStatus === 200,
                    status: nextStatus,
                    json: async () => (nextStatus === 400 ? { ok: false, error: '单样本模式必须填写单样本理由' } : { ok: true })
                  })
                };
                vm.createContext(ctx);
                vm.runInContext(jsCode, ctx);
                (async () => {
                  const initialCovis = el('co-visible-blocks').value;
                  el('sample-mode').value = 'single';
                  el('single-reason').value = '';
                  const payloadBuilt = ctx.buildPayload();
                  await el('confirm-btn').listeners['click']();
                  const errText = el('status-msg').textContent;
                  const errColor = el('status-msg').style.color;
                  const fallbackAfter400 = el('fallback').style.display;
                  process.stdout.write(JSON.stringify({ initialCovis, payloadBuilt, errText, errColor, fallbackAfter400 }));
                })();
                """,
                encoding="utf-8",
            )
            nr_sp = subprocess.run([node_bin, str(setup_js_test), str(self.run_dir / "setup" / "setup.html")], capture_output=True, text=True)
            self.assertEqual(nr_sp.returncode, 0, nr_sp.stderr)
            sp_js_out = json.loads(nr_sp.stdout)
            self.assertIn("same_page_scroll", sp_js_out["initialCovis"])
            self.assertEqual(len(sp_js_out["payloadBuilt"]["co_visible_blocks"]), 2)
            self.assertIn("单样本模式必须填写单样本理由", sp_js_out["errText"])
            self.assertEqual(sp_js_out["errColor"], "#b91c1c")
            self.assertEqual(sp_js_out["fallbackAfter400"], "none")

        # Live serve-setup loopback HTTP 400 JSON validation error followed by valid 200 confirmation
        srv_dir = self.tmp / "serve_setup_v15"
        self.assertEqual(self.run_cli("init", "--dir", str(srv_dir), "--json", "-", stdin_data=cfg).returncode, 0)
        srv_proc = subprocess.Popen(
            [sys.executable, str(SCRIPT), "serve-setup", "--dir", str(srv_dir), "--timeout", "15"],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        try:
            assert srv_proc.stdout is not None
            first_line = srv_proc.stdout.readline().strip()
            srv_url = json.loads(first_line)["url"]
            with _urlreq.urlopen(srv_url, timeout=5) as r_page:
                page_body = r_page.read().decode("utf-8")
            m_setup = _re.search(r'<script id="setup-data" type="application/json">([\s\S]*?)</script>', page_body)
            self.assertIsNotNone(m_setup)
            csrf_tok = json.loads(m_setup.group(1))["csrf_token"]

            bad_req = _urlreq.Request(
                srv_url + "confirm",
                data=json.dumps({"csrf_token": csrf_tok, "sample_mode": "single", "single_sample_reason": ""}).encode("utf-8"),
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with self.assertRaises(_urlerr.HTTPError) as ctx400:
                _urlreq.urlopen(bad_req, timeout=5)
            try:
                self.assertEqual(ctx400.exception.code, 400)
                err_payload = json.loads(ctx400.exception.read().decode("utf-8"))
                self.assertFalse(err_payload["ok"])
                self.assertIn("single_sample_reason", err_payload["error"])
            finally:
                ctx400.exception.close()

            ok_req = _urlreq.Request(
                srv_url + "confirm",
                data=json.dumps({"csrf_token": csrf_tok, "sample_mode": "single", "single_sample_reason": "Singleton settings page"}).encode("utf-8"),
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with _urlreq.urlopen(ok_req, timeout=5) as r_ok:
                ok_resp = json.loads(r_ok.read().decode("utf-8"))
            self.assertTrue(ok_resp["ok"])
            srv_proc.wait(timeout=5)
            self.assertEqual(srv_proc.returncode, 0)
        finally:
            if srv_proc.poll() is None:
                srv_proc.kill()
                srv_proc.wait(timeout=5)
            if srv_proc.stdout is not None:
                srv_proc.stdout.close()
            if srv_proc.stderr is not None:
                srv_proc.stderr.close()

        # Beat A blind_prompt MUST NOT leak style_reference, protected_areas, or co_visible_blocks
        bp = self.run_cli("blind-prompt", "--dir", str(self.run_dir), "--role", "eng")
        self.assertEqual(bp.returncode, 0, bp.stderr)
        blind_txt = Path(json.loads(bp.stdout)["blind_prompt"]).read_text(encoding="utf-8")
        self.assertNotIn("artificialanalysis.ai", blind_txt)
        self.assertNotIn("产品墙渐变卡片格调", blind_txt)
        self.assertNotIn("15 列全量切片热力矩阵", blind_txt)

        self.assertEqual(
            self.run_cli(
                "lock-script", "--dir", str(self.run_dir), "--role", "eng", "--json", "-",
                stdin_data={
                    "prior_familiar_tools": ["Stripe"],
                    "expected_first_move": "扫读主榜单",
                    "expected_steps": [{"step": 1, "action": "查看表格", "expect_next_at": "表格主体"}],
                    "self_rescue_habit": "看导航栏",
                },
            ).returncode,
            0,
        )
        tok = json.loads(
            self.run_cli(
                "intent", "--dir", str(self.run_dir), "--role", "eng", "--json", "-",
                stdin_data={"will_do": "打开首页", "expect_see": "评测榜单", "expect_next_at": "榜单下方"},
            ).stdout
        )["token"]
        self.assertEqual(
            self.run_cli(
                "observe", "--dir", str(self.run_dir), "--role", "eng", "--json", "-",
                stdin_data={
                    "token": tok,
                    "screenshot": str(self.png1),
                    "url": "https://example.test/estimator",
                    "main_body_linked": "yes",
                    "outcome_matched": "yes",
                    "next_at_hand": "done",
                    "needed_crutch": "no",
                    "self_rescue": "na",
                    "actual_summary": "榜单平铺清晰",
                },
            ).returncode,
            0,
        )

        # Stage 3 audit-prompt MUST receive style_reference, protected_areas, and co_visible_blocks
        ap = self.run_cli("audit-prompt", "--dir", str(self.run_dir))
        self.assertEqual(ap.returncode, 0, ap.stderr)
        ap_txt = Path(json.loads(ap.stdout)["audit_prompt"]).read_text(encoding="utf-8")
        self.assertIn("artificialanalysis.ai", ap_txt)
        self.assertIn("产品墙渐变卡片格调", ap_txt)
        self.assertIn("受众预测 v0.1", ap_txt)
        self.assertIn("15 列全量切片热力矩阵", ap_txt)

        # Stage 5 prototype-brief MUST receive style_reference, protected_areas, co_visible_blocks, and forbid fake sample numbers
        fpath = self.run_dir / "audit" / "findings.json"
        fpath.write_text(
            json.dumps(
                {
                    "audit_overrides": [],
                    "preserved_good_designs": [{"area": "三大榜单平铺", "why_keep": "零点击扫读"}],
                    "findings": [],
                },
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )
        self.assertEqual(self.run_cli("check-findings", "--dir", str(self.run_dir), "--findings", str(fpath)).returncode, 0)
        pb = self.run_cli("prototype-brief", "--dir", str(self.run_dir))
        self.assertEqual(pb.returncode, 0, pb.stderr)
        pb_txt = Path(json.loads(pb.stdout)["prototype_brief"]).read_text(encoding="utf-8")
        self.assertIn("artificialanalysis.ai", pb_txt)
        self.assertIn("产品墙渐变卡片格调", pb_txt)
        self.assertIn("受众预测 v0.1", pb_txt)
        self.assertNotIn("脱敏样例数据", pb_txt)
        self.assertIn("逐字保真", pb_txt)

    def test_v15_snapshot_script_and_reconcile_prototype_catch_dropped_sections_and_wrong_numbers(self) -> None:
        import shutil as _shutil

        cfg = self.base_init_cfg(
            lang="zh",
            style_reference="https://artificialanalysis.ai/",
            protected_areas=["首页三大榜单纵向连续平铺", "15 列热力矩阵同屏横扫"],
        )
        self.assertEqual(self.run_cli("init", "--dir", str(self.run_dir), "--json", "-", stdin_data=cfg).returncode, 0)
        self.assertEqual(self.run_cli("confirm-setup", "--dir", str(self.run_dir), "--json", "-", stdin_data={}).returncode, 0)
        self.assertEqual(self.run_cli("blind-prompt", "--dir", str(self.run_dir), "--role", "eng").returncode, 0)
        self.assertEqual(
            self.run_cli(
                "lock-script", "--dir", str(self.run_dir), "--role", "eng", "--json", "-",
                stdin_data={
                    "prior_familiar_tools": ["Artificial Analysis"],
                    "expected_first_move": "扫读主榜单",
                    "expected_steps": [{"step": 1, "action": "查看首页与热力矩阵", "expect_next_at": "表格行"}],
                    "self_rescue_habit": "看顶栏",
                },
            ).returncode,
            0,
        )
        tok = json.loads(
            self.run_cli(
                "intent", "--dir", str(self.run_dir), "--role", "eng", "--json", "-",
                stdin_data={"will_do": "查看首页与热力矩阵", "expect_see": "三榜平铺与 15 列矩阵", "expect_next_at": "表格右侧"},
            ).stdout
        )["token"]
        self.assertEqual(
            self.run_cli(
                "observe", "--dir", str(self.run_dir), "--role", "eng", "--json", "-",
                stdin_data={
                    "token": tok,
                    "screenshot": str(self.png1),
                    "url": "https://example.test/estimator",
                    "main_body_linked": "yes",
                    "outcome_matched": "no",
                    "next_at_hand": "yes",
                    "needed_crutch": "no",
                    "self_rescue": "na",
                    "actual_summary": "首页右栏 5 条撑出左栏白洞，热力表右缘微切",
                },
            ).returncode,
            0,
        )

        # 1. snapshot-script (both plain and --include-dom-export) must output valid executable browser JS (F8, F14)
        snap_js_path = self.run_dir / "extract_snapshot.js"
        ss = self.run_cli("snapshot-script", "--out", str(snap_js_path))
        self.assertEqual(ss.returncode, 0, ss.stderr)
        self.assertTrue(snap_js_path.is_file())
        snap_dom_js_path = self.run_dir / "extract_snapshot_dom.js"
        ss_dom = self.run_cli("snapshot-script", "--include-dom-export", "--out", str(snap_dom_js_path))
        self.assertEqual(ss_dom.returncode, 0, ss_dom.stderr)
        self.assertTrue(snap_dom_js_path.is_file())
        node_bin = _shutil.which("node")
        if node_bin:
            chk_js = subprocess.run([node_bin, "--check", str(snap_js_path)], capture_output=True, text=True)
            self.assertEqual(chk_js.returncode, 0, chk_js.stderr)
            chk_dom_js = subprocess.run([node_bin, "--check", str(snap_dom_js_path)], capture_output=True, text=True)
            self.assertEqual(chk_dom_js.returncode, 0, chk_dom_js.stderr)

        # 2. Validate findings (F01 only trims right sidebar, zero co_visibility_loss; F04 split is REJECTED by user)
        fpath = self.run_dir / "audit" / "findings.json"
        fpath.write_text(
            json.dumps(
                {
                    "audit_overrides": [],
                    "preserved_good_designs": [{"area": "三大榜单平铺", "why_keep": "零点击全景对比"}],
                    "findings": [
                        {
                            "id": "F01",
                            "title": "首页右栏收口回 2 条消除左栏白洞",
                            "severity": "high",
                            "needs_owner_decision": False,
                            "co_visibility_loss": "",
                            "evidence_type": "step",
                            "evidence_id": "S01",
                            "what_user_experienced": "右栏 5 条撑高左栏留白",
                            "action_type": "delete_noise",
                            "fix_proposal": "将右栏动态由 5 条精简为 2 条精选更新",
                        },
                        {
                            "id": "F04",
                            "title": "热力矩阵拆组或紧缩",
                            "severity": "high",
                            "needs_owner_decision": True,
                            "co_visibility_loss": "拆成双页签后无法同屏看到难度与品牌切片列",
                            "decision_question": "15 列热力矩阵如何消除右切？",
                            "decision_options": [
                                {"id": "A", "label": "收紧列宽并加滚动提示，保持全列平铺", "fix_proposal": "收紧内边距保持全列同表", "recommended": True},
                                {"id": "B", "label": "拆为两组页签切换", "fix_proposal": "拆为两组页签", "recommended": False},
                            ],
                            "evidence_type": "step",
                            "evidence_id": "S01",
                            "what_user_experienced": "最右列被切",
                            "action_type": "hide_advanced",
                            "fix_proposal": "拆为两组页签",
                            "honesty_tag": "[频率假设：待确认]",
                        },
                    ],
                },
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )
        self.assertEqual(self.run_cli("check-findings", "--dir", str(self.run_dir), "--findings", str(fpath)).returncode, 0)
        # User rejects F04 split and accepts F01
        pb = self.run_cli("prototype-brief", "--dir", str(self.run_dir), "--reject", "F04")
        self.assertEqual(pb.returncode, 0, pb.stderr)

        before_snap = {
            "schema_version": 1,
            "url": "http://127.0.0.1:4173/",
            "viewport": {"width": 1440, "height": 900},
            "sections": [
                {"heading": "受众预测 v0.1", "level": "h2", "above_fold": True},
                {"heading": "检索评测 (EvalBench v2.2)", "level": "h2", "above_fold": False},
                {"heading": "相似检索榜", "level": "h2", "above_fold": False},
            ],
            "tables": [
                {
                    "caption_or_heading": "全量 11 维切片与单裁判热力矩阵",
                    "headers": ["", "Strong@10", "IG (20)", "YT (20)", "T3 小众 (9)"],
                    "rows": {
                        "System Alpha": {"Strong@10": ["46.0"], "IG (20)": ["52.0"], "YT (20)": ["32.0"], "T3 小众 (9)": ["24.4"]},
                        "System Beta": {"Strong@10": ["46.0"], "IG (20)": ["49.5"], "YT (20)": ["31.5"], "T3 小众 (9)": ["37.8"]},
                    },
                }
            ],
            "chrome_counts": {"buttons": 4, "tabs_or_segments": 2, "pills_or_badges": 6, "drawers_or_details": 0},
            "style_tokens": {"body_bg": "rgb(255, 255, 255)", "heading_font": "Source Serif 4", "card_radii": ["8px"], "card_shadows": ["none"]},
            "unverifiable_regions": [{"kind": "canvas", "count": 1, "note": "radar chart canvas"}],
        }
        before_path = self.run_dir / "before_snap.json"
        before_path.write_text(json.dumps(before_snap, ensure_ascii=False), encoding="utf-8")

        # 3. Bad prototype (benchmark failure replay): silently drops 2 homepage sections, drops T3 column, and corrupts Strong@10/IG/YT numbers!
        bad_after_snap = {
            "schema_version": 1,
            "url": "file:///tmp/prototype.html",
            "viewport": {"width": 1440, "height": 900},
            "sections": [
                {"heading": "受众预测 v0.1", "level": "h2", "above_fold": True},
            ],
            "tables": [
                {
                    "caption_or_heading": "分维切片矩阵 — 全量 11 维切片与单裁判热力矩阵",
                    "headers": ["", "Strong@10", "IG (20)", "YT (20)"],
                    "rows": {
                        "System Alpha": {"Strong@10": ["41.0"], "IG (20)": ["46.5"], "YT (20)": ["37.5"]},
                        "System Beta": {"Strong@10": ["46.0"], "IG (20)": ["45.0"], "YT (20)": ["36.0"]},
                    },
                }
            ],
            "chrome_counts": {"buttons": 9, "tabs_or_segments": 5, "pills_or_badges": 22, "drawers_or_details": 2},
            "style_tokens": {"body_bg": "rgb(250, 249, 246)", "heading_font": "PingFang SC", "card_radii": ["8px", "12px"], "card_shadows": ["0 4px 14px rgba(0,0,0,.04)"]},
            "unverifiable_regions": [],
        }
        bad_after_path = self.run_dir / "bad_after_snap.json"
        bad_after_path.write_text(json.dumps(bad_after_snap, ensure_ascii=False), encoding="utf-8")

        bad_rec = self.run_cli(
            "reconcile-prototype", "--dir", str(self.run_dir), "--before", str(before_path), "--after", str(bad_after_path)
        )
        self.assertEqual(bad_rec.returncode, 1)
        bad_report = json.loads(bad_rec.stdout)
        self.assertFalse(bad_report["ok"])
        self.assertGreaterEqual(len(bad_report["unapproved_dropped_sections"]), 2)
        self.assertIn("T3 小众 (9)", json.dumps(bad_report["unapproved_dropped_columns"], ensure_ascii=False))
        self.assertGreaterEqual(len(bad_report["mutated_numbers"]), 3)
        self.assertIn("Strong@10", json.dumps(bad_report["mutated_numbers"], ensure_ascii=False))
        self.assertIn("52.0", json.dumps(bad_report["mutated_numbers"], ensure_ascii=False))
        self.assertIn("46.5", json.dumps(bad_report["mutated_numbers"], ensure_ascii=False))

        # 4. Good faithful prototype: preserves all 3 sections, all 5 columns, and exact numbers, while reporting canvas/chrome drift honestly
        good_after_snap = dict(before_snap)
        good_after_snap["chrome_counts"] = {"buttons": 5, "tabs_or_segments": 2, "pills_or_badges": 6, "drawers_or_details": 0}
        good_after_path = self.run_dir / "good_after_snap.json"
        good_after_path.write_text(json.dumps(good_after_snap, ensure_ascii=False), encoding="utf-8")

        good_rec = self.run_cli(
            "reconcile-prototype", "--dir", str(self.run_dir), "--before", str(before_path), "--after", str(good_after_path)
        )
        self.assertEqual(good_rec.returncode, 0, good_rec.stdout + good_rec.stderr)
        good_report = json.loads(good_rec.stdout)
        self.assertTrue(good_report["ok"])
        self.assertEqual(good_report["unapproved_dropped_sections"], [])
        self.assertEqual(good_report["unapproved_dropped_columns"], [])
        self.assertEqual(good_report["unapproved_dropped_rows"], [])
        self.assertEqual(good_report["mutated_numbers"], [])
        self.assertTrue(good_report["needs_visual_signoff"])
        self.assertEqual(good_report["chrome_drift"]["buttons"], 1)
        self.assertEqual(len(good_report["unverifiable_regions"]), 1)

        # 4b. Accepting flat-preserving recommended Option A on F04 MUST NOT authorize column drops (F1, F7, F10)
        pb_opt_a = self.run_cli("prototype-brief", "--dir", str(self.run_dir), "--option", "F04:A")
        self.assertEqual(pb_opt_a.returncode, 0, pb_opt_a.stderr)
        contract_a = json.loads((self.run_dir / "prototype_contract.json").read_text(encoding="utf-8"))
        self.assertNotIn("F04", contract_a["approved_co_visibility_losses"])
        drop_col_snap = json.loads(json.dumps(before_snap, ensure_ascii=False))
        drop_col_snap["tables"][0]["headers"] = ["", "Strong@10", "IG (20)", "YT (20)"]
        drop_col_path = self.run_dir / "drop_col_snap.json"
        drop_col_path.write_text(json.dumps(drop_col_snap, ensure_ascii=False), encoding="utf-8")
        rec_opt_a = self.run_cli(
            "reconcile-prototype", "--dir", str(self.run_dir), "--before", str(before_path), "--after", str(drop_col_path)
        )
        self.assertEqual(rec_opt_a.returncode, 1)
        self.assertIn("T3 小众 (9)", json.dumps(json.loads(rec_opt_a.stdout)["unapproved_dropped_columns"], ensure_ascii=False))

        # 4c. Accepting split Option B on F04 (with explicit loss mentioning T3 小众 (9)) authorizes ONLY that drop;
        #     also test deleted row blocking, fabricated number in '—' cell blocking, shared-prefix sibling detection,
        #     style_drift alone triggering needs_visual_signoff, clarified_fact_topics exemption, and pure 'pass' verdict (F1..F4, F10)
        fpath_b = json.loads(fpath.read_text(encoding="utf-8"))
        fpath_b["findings"][1]["decision_options"][1]["co_visibility_loss"] = "拆为两组页签后 T3 小众 (9) 列移入第二页签不再默认同屏可见"
        fpath.write_text(json.dumps(fpath_b, ensure_ascii=False), encoding="utf-8")
        self.assertEqual(self.run_cli("check-findings", "--dir", str(self.run_dir), "--findings", str(fpath)).returncode, 0)
        pb_opt_b = self.run_cli("prototype-brief", "--dir", str(self.run_dir), "--option", "F04:B")
        self.assertEqual(pb_opt_b.returncode, 0, pb_opt_b.stderr)
        rec_opt_b = self.run_cli(
            "reconcile-prototype", "--dir", str(self.run_dir), "--before", str(before_path), "--after", str(drop_col_path)
        )
        self.assertEqual(rec_opt_b.returncode, 0, rec_opt_b.stdout + rec_opt_b.stderr)
        self.assertEqual(json.loads(rec_opt_b.stdout)["unapproved_dropped_columns"], [])

        # Shared-prefix siblings ('Leaderboard: A' & 'Leaderboard: B'), truncated row ('System Beta' deleted), and '—' -> fake number MUST block!
        sib_before = {
            "schema_version": 1,
            "sections": [{"heading": "Leaderboard: A"}, {"heading": "Leaderboard: B"}],
            "tables": [
                {
                    "caption_or_heading": "Latency Matrix",
                    "headers": ["Service", "Latency (p50)", "Latency (p99)", "Quota"],
                    "rows": {
                        "System Alpha": {"Latency (p50)": ["12"], "Latency (p99)": ["45"], "Quota": []},
                        "System Beta": {"Latency (p50)": ["15"], "Latency (p99)": ["60"], "Quota": []},
                    },
                }
            ],
            "chrome_counts": {"buttons": 2, "tabs_or_segments": 0, "pills_or_badges": 0, "drawers_or_details": 0},
            "style_tokens": {"body_bg": "rgb(255, 255, 255)", "heading_font": "Inter", "card_radii": ["8px"], "card_shadows": []},
            "unverifiable_regions": [],
        }
        sib_after_bad = {
            "schema_version": 1,
            "sections": [{"heading": "Leaderboard: A"}],
            "tables": [
                {
                    "caption_or_heading": "Latency Matrix",
                    "headers": ["Service", "Latency (p50)", "Quota"],
                    "rows": {
                        "System Alpha": {"Latency (p50)": ["12"], "Quota": ["999"]},
                    },
                }
            ],
            "chrome_counts": {"buttons": 2, "tabs_or_segments": 0, "pills_or_badges": 0, "drawers_or_details": 0},
            "style_tokens": {"body_bg": "rgb(255, 255, 255)", "heading_font": "Inter", "card_radii": ["8px"], "card_shadows": []},
            "unverifiable_regions": [],
        }
        sib_b_p = self.run_dir / "sib_before.json"
        sib_a_p = self.run_dir / "sib_after_bad.json"
        sib_b_p.write_text(json.dumps(sib_before), encoding="utf-8")
        sib_a_p.write_text(json.dumps(sib_after_bad), encoding="utf-8")
        sib_rec = self.run_cli("reconcile-prototype", "--dir", str(self.run_dir), "--before", str(sib_b_p), "--after", str(sib_a_p))
        self.assertEqual(sib_rec.returncode, 1)
        sib_rep = json.loads(sib_rec.stdout)
        self.assertIn("Leaderboard: B", sib_rep["unapproved_dropped_sections"])
        self.assertIn("Latency (p99)", json.dumps(sib_rep["unapproved_dropped_columns"]))
        self.assertIn("System Beta", json.dumps(sib_rep["unapproved_dropped_rows"]))
        self.assertIn("999", json.dumps(sib_rep["mutated_numbers"]))

        # Pure 'pass' verdict (zero drift, zero unverifiable_regions) vs style_drift alone vs clarified_fact_topics exemption
        pure_rec = self.run_cli("reconcile-prototype", "--dir", str(self.run_dir), "--before", str(sib_b_p), "--after", str(sib_b_p))
        self.assertEqual(pure_rec.returncode, 0, pure_rec.stdout)
        pure_rep = json.loads(pure_rec.stdout)
        self.assertEqual(pure_rep["verdict"], "pass")
        self.assertFalse(pure_rep["needs_visual_signoff"])

        style_only_snap = json.loads(json.dumps(sib_before))
        style_only_snap["style_tokens"]["body_bg"] = "rgb(250, 249, 246)"
        style_only_p = self.run_dir / "style_only.json"
        style_only_p.write_text(json.dumps(style_only_snap), encoding="utf-8")
        style_rec = self.run_cli("reconcile-prototype", "--dir", str(self.run_dir), "--before", str(sib_b_p), "--after", str(style_only_p))
        self.assertEqual(style_rec.returncode, 0)
        style_rep = json.loads(style_rec.stdout)
        self.assertEqual(style_rep["verdict"], "pass_needs_visual_signoff")
        self.assertTrue(style_rep["needs_visual_signoff"])
        self.assertIn("body_bg", style_rep["style_drift"])

        dec_clar = self.run_dir / "dec_clar.json"
        dec_clar.write_text(
            json.dumps({"F01": "accept", "F04": "reject", "_fact_clarifications": [{"topic": "Latency (p50)", "note": "Authoritative p50 is 14ms"}]}),
            encoding="utf-8",
        )
        self.assertEqual(self.run_cli("prototype-brief", "--dir", str(self.run_dir), "--decisions", str(dec_clar)).returncode, 0)
        clar_snap = json.loads(json.dumps(sib_before))
        clar_snap["tables"][0]["rows"]["System Alpha"]["Latency (p50)"] = ["14"]
        clar_p = self.run_dir / "clar_snap.json"
        clar_p.write_text(json.dumps(clar_snap), encoding="utf-8")
        clar_rec = self.run_cli("reconcile-prototype", "--dir", str(self.run_dir), "--before", str(sib_b_p), "--after", str(clar_p))
        self.assertEqual(clar_rec.returncode, 0, clar_rec.stdout)
        self.assertEqual(json.loads(clar_rec.stdout)["mutated_numbers"], [])

        # 5. --screenshot-pack-only must be rejected in live mode and allowed in screenshot-pack mode (F11)
        sp_live_bad = self.run_cli("reconcile-prototype", "--dir", str(self.run_dir), "--screenshot-pack-only")
        self.assertNotEqual(sp_live_bad.returncode, 0)

        sp_dir = self.tmp / "sp_run_v15"
        sp_cfg = self.base_init_cfg(mode="screenshot-pack", urls=[], screenshot_pack=[str(self.png1)])
        self.assertEqual(self.run_cli("init", "--dir", str(sp_dir), "--json", "-", stdin_data=sp_cfg).returncode, 0)
        (sp_dir / "prototype_contract.json").write_text(json.dumps({"accepted_ids": []}), encoding="utf-8")
        sp_rec = self.run_cli("reconcile-prototype", "--dir", str(sp_dir), "--screenshot-pack-only")
        self.assertEqual(sp_rec.returncode, 0, sp_rec.stderr)
        sp_rep = json.loads(sp_rec.stdout)
        self.assertEqual(sp_rep["verdict"], "unverifiable_screenshot_pack")
        self.assertIn("reconcile_report", sp_rep)

        bogus_dir = self.tmp / "uninitialized_dir"
        bad_dir_res = self.run_cli("confirm-setup", "--dir", str(bogus_dir), "--json", "-", stdin_data={})
        self.assertNotEqual(bad_dir_res.returncode, 0)
        self.assertFalse((bogus_dir / ".state.lock").exists())

        # First verify R2/R3 contracts on Gate 5 + normalize_finding_for_decision + prototype-brief:
        # Omitting needs_owner_decision (None, not False) when decision_options[1].co_visibility_loss is non-empty MUST fail specifically on co_visibility_loss rule (R3 F4)
        opt_only_bad = {
            "audit_overrides": [],
            "preserved_good_designs": [],
            "findings": [
                {
                    "id": "F09",
                    "title": "Option-level loss without needs_owner_decision=true must fail",
                    "severity": "medium",
                    "co_visibility_loss": "",
                    "decision_options": [
                        {"id": "A", "label": "Tighten cell padding", "recommended": True},
                        {"id": "B", "label": "Split tabs", "co_visibility_loss": "Loses side-by-side comparison", "recommended": False},
                    ],
                    "evidence_type": "step",
                    "evidence_id": "S01",
                    "what_user_experienced": "Wide matrix",
                    "action_type": "combine",
                    "fix_proposal": "Align columns",
                }
            ],
        }
        fpath.write_text(json.dumps(opt_only_bad, ensure_ascii=False), encoding="utf-8")
        opt_bad_res = self.run_cli("check-findings", "--dir", str(self.run_dir), "--findings", str(fpath))
        self.assertNotEqual(opt_bad_res.returncode, 0)
        self.assertIn("non-empty 'co_visibility_loss'", opt_bad_res.stdout)

        # Positive option-level co_visibility_loss (top-level='', Option B has explicit loss, Option A omits co_visibility_loss and uses neutral wording '紧凑收窄列间距'):
        # Option A must default eff_cv='' (R3 F3), report.md & report.html must render Option B's option-level trade-off, and Option A must NOT leak top-level split directive even with compound wording!
        opt_level_good = {
            "audit_overrides": [],
            "preserved_good_designs": [],
            "findings": [
                {
                    "id": "F05",
                    "title": "宽表列收纳或紧凑平铺",
                    "severity": "high",
                    "needs_owner_decision": True,
                    "co_visibility_loss": "",
                    "decision_question": "如何处理宽表 Q1 季度列？",
                    "decision_options": [
                        {"id": "A", "label": "紧凑收窄列间距并增加横向滚动提示", "recommended": True},
                        {"id": "B", "label": "将 Q1 列收进二级抽屉", "co_visibility_loss": "在 Latency Matrix 中将 Q1 列收进抽屉后不再默认同屏展示", "recommended": False},
                    ],
                    "evidence_type": "step",
                    "evidence_id": "S01",
                    "what_user_experienced": "右缘微切",
                    "action_type": "rearrange_to_hand",
                    "promotes_to_primary_viewport": True,
                    "fills_missing_state": False,
                    "replaces_or_demotes": "将 Q1 列移出首屏主表",
                    "fix_proposal": "拆出 Q1 列收进点击抽屉",
                }
            ],
        }
        fpath.write_text(json.dumps(opt_level_good, ensure_ascii=False), encoding="utf-8")
        self.assertEqual(self.run_cli("check-findings", "--dir", str(self.run_dir), "--findings", str(fpath)).returncode, 0)
        self.assertEqual(self.run_cli("build-report", "--dir", str(self.run_dir)).returncode, 0)
        opt_good_md = (self.run_dir / "report.md").read_text(encoding="utf-8")
        opt_good_html = (self.run_dir / "report.html").read_text(encoding="utf-8")
        self.assertIn("同屏可见性代价: 在 Latency Matrix 中将 Q1 列收进抽屉后不再默认同屏展示", opt_good_md)
        self.assertIn("在 Latency Matrix 中将 Q1 列收进抽屉后不再默认同屏展示", opt_good_html)
        pb_opt_good_a = self.run_cli("prototype-brief", "--dir", str(self.run_dir))
        self.assertEqual(pb_opt_good_a.returncode, 0, pb_opt_good_a.stderr)
        opt_good_a_brief = Path(json.loads(pb_opt_good_a.stdout)["prototype_brief"]).read_text(encoding="utf-8")
        self.assertIn("紧凑收窄列间距并增加横向滚动提示", opt_good_a_brief)
        self.assertNotIn("拆出 Q1 列收进点击抽屉", opt_good_a_brief)
        self.assertNotIn("将 Q1 列移出首屏主表", opt_good_a_brief)
        self.assertEqual(
            json.loads((self.run_dir / "prototype_contract.json").read_text(encoding="utf-8"))["approved_co_visibility_losses"],
            {},
        )

        # Compound negated flat option ('不拆页签切换') with explicit co_visibility_loss='' and omitted fix_proposal/replaces_or_demotes MUST NOT clear sibling split option's inherited co_visibility_loss, and MUST NOT leak top-level split/demote text when Option A is chosen (R3 F3)!
        r2_fork_payload = {
            "audit_overrides": [],
            "preserved_good_designs": [],
            "findings": [
                {
                    "id": "F05",
                    "title": "宽表列收纳或紧凑平铺",
                    "severity": "high",
                    "needs_owner_decision": True,
                    "co_visibility_loss": "在 Latency Matrix 中将 Q1 列收进抽屉后不再默认同屏展示",
                    "decision_question": "如何处理宽表 Q1 季度列？",
                    "decision_options": [
                        {"id": "A", "label": "收紧列内边距，不拆页签切换", "co_visibility_loss": "", "recommended": True},
                        {"id": "B", "label": "将 Q1 列收进二级抽屉", "recommended": False},
                    ],
                    "evidence_type": "step",
                    "evidence_id": "S01",
                    "what_user_experienced": "右缘微切",
                    "action_type": "rearrange_to_hand",
                    "promotes_to_primary_viewport": True,
                    "fills_missing_state": False,
                    "replaces_or_demotes": "将 Q1 列移出首屏主表",
                    "fix_proposal": "拆出 Q1 列收进点击抽屉",
                }
            ],
            "attention_cards": [
                {
                    "page": "全卡未绑定测试页",
                    "core_question": "测试未绑定标记与严格剔除",
                    "after_top_focal_points": ["主表"],
                    "dispositions": [{"element": "未绑定三榜", "action": "Delete", "destination": "静默删除"}],
                }
            ],
        }
        fpath.write_text(json.dumps(r2_fork_payload, ensure_ascii=False), encoding="utf-8")
        self.assertEqual(self.run_cli("check-findings", "--dir", str(self.run_dir), "--findings", str(fpath)).returncode, 0)
        self.assertEqual(self.run_cli("build-report", "--dir", str(self.run_dir)).returncode, 0)
        r2_rep_md = (self.run_dir / "report.md").read_text(encoding="utf-8")
        self.assertIn("[未绑定建议]", r2_rep_md)

        # Default prototype-brief picks Option A (flat): must NOT leak top-level '拆出 Q1 列' or '移出首屏主表', and must drop unlinked Delete disposition!
        pb_r2_def = self.run_cli("prototype-brief", "--dir", str(self.run_dir))
        self.assertEqual(pb_r2_def.returncode, 0, pb_r2_def.stderr)
        r2_def_brief = Path(json.loads(pb_r2_def.stdout)["prototype_brief"]).read_text(encoding="utf-8")
        self.assertIn("收紧列内边距，不拆页签切换", r2_def_brief)
        self.assertNotIn("拆出 Q1 列收进点击抽屉", r2_def_brief)
        self.assertNotIn("将 Q1 列移出首屏主表", r2_def_brief)
        self.assertNotIn("静默删除", r2_def_brief)

        # Selecting Option B (split, omitted co_visibility_loss) MUST inherit top-level co_visibility_loss; and running default when Option B is recommended MUST flag F05 in unconfirmed_hide_fork_ids even though action_type is rearrange_to_hand!
        pb_r2_b = self.run_cli("prototype-brief", "--dir", str(self.run_dir), "--option", "F05:B")
        self.assertEqual(pb_r2_b.returncode, 0, pb_r2_b.stderr)
        r2_b_contract = json.loads((self.run_dir / "prototype_contract.json").read_text(encoding="utf-8"))
        self.assertIn("Q1", r2_b_contract["approved_co_visibility_losses"]["F05"])

        # Verify F5 + R3 F4: co_visibility_loss mentioning 'Latency Matrix' and 2-char ASCII 'Q1' exempts ONLY 'Q1', while STILL blocking unapproved drop of 'Latency (p99)' and row 'System Beta' on an otherwise clean snapshot (with Leaderboard: B and Quota untouched)!
        f5_before = json.loads(json.dumps(sib_before))
        f5_before["tables"][0]["headers"].append("Q1")
        f5_before["tables"][0]["rows"]["System Alpha"]["Q1"] = ["88"]
        f5_before["tables"][0]["rows"]["System Beta"]["Q1"] = ["77"]
        f5_b_p = self.run_dir / "f5_before.json"
        f5_b_p.write_text(json.dumps(f5_before), encoding="utf-8")

        # Dropping Q1 alone is approved -> exit 0
        f5_ok_p = self.run_dir / "f5_ok_drop_q1.json"
        f5_ok_p.write_text(json.dumps(sib_before), encoding="utf-8")
        self.assertEqual(
            self.run_cli("reconcile-prototype", "--dir", str(self.run_dir), "--before", str(f5_b_p), "--after", str(f5_ok_p)).returncode,
            0,
        )
        # Clean snapshot keeping Leaderboard: B and unmutated Quota, ONLY dropping Q1 (approved) + Latency (p99) (unapproved) + System Beta (unapproved) MUST block specifically on column & row!
        f5_isolated_bad = json.loads(json.dumps(sib_before))
        f5_isolated_bad["tables"][0]["headers"] = ["Service", "Latency (p50)", "Quota"]
        f5_isolated_bad["tables"][0]["rows"] = {"System Alpha": {"Latency (p50)": ["12"], "Quota": []}}
        f5_iso_bad_p = self.run_dir / "f5_iso_bad.json"
        f5_iso_bad_p.write_text(json.dumps(f5_isolated_bad), encoding="utf-8")
        f5_iso_res = self.run_cli("reconcile-prototype", "--dir", str(self.run_dir), "--before", str(f5_b_p), "--after", str(f5_iso_bad_p))
        self.assertEqual(f5_iso_res.returncode, 1)
        f5_iso_rep = json.loads(f5_iso_res.stdout)
        self.assertEqual(f5_iso_rep["unapproved_dropped_sections"], [])
        self.assertEqual(f5_iso_rep["mutated_numbers"], [])
        self.assertEqual(f5_iso_rep["unapproved_dropped_columns"], [{"table": "Latency Matrix", "column": "Latency (p99)"}])
        self.assertEqual(f5_iso_rep["unapproved_dropped_rows"], [{"table": "Latency Matrix", "row": "System Beta"}])

        r2_fork_payload["findings"][0]["decision_options"][0]["recommended"] = False
        r2_fork_payload["findings"][0]["decision_options"][1]["recommended"] = True
        fpath.write_text(json.dumps(r2_fork_payload, ensure_ascii=False), encoding="utf-8")
        self.assertEqual(self.run_cli("check-findings", "--dir", str(self.run_dir), "--findings", str(fpath)).returncode, 0)
        pb_unconf = self.run_cli("prototype-brief", "--dir", str(self.run_dir))
        self.assertIn("F05", json.loads(pb_unconf.stdout)["unconfirmed_hide_fork_ids"])

        if node_bin:
            dom_eval = self.run_dir / "test_snap_dom.js"
            dom_eval.write_text(
                f"""
                const fs = require('fs');
                const vm = require('vm');
                const code = fs.readFileSync({json.dumps(str(snap_dom_js_path))}, 'utf8');
                function runDom(mode) {{
                  const dropCheckboxCol = mode !== 'baseline';
                  const swapEntities = mode === 'swap_entities';
                  const foldGroupB = mode === 'fold_group_b';
                  const protoBtn = {{ tagName: 'BUTTON', innerText: 'Preview Toggle', closest: sel => true, getBoundingClientRect: () => ({{width:80,height:24,top:10}}) }};
                  const h2 = {{ tagName: 'H2', innerText: '受众预测 v0.1', textContent: '受众预测 v0.1', closest: () => false, getBoundingClientRect: () => ({{width:400,height:32,top:120}}) }};
                  const tdCb = {{ tagName: 'TD', innerText: '', closest: () => false }};
                  const tdRank1 = {{ tagName: 'TD', innerText: '1', closest: () => false }};
                  const tdRank2 = {{ tagName: 'TD', innerText: '2', closest: () => false }};
                  const tdRank3 = {{ tagName: 'TD', innerText: '3', closest: () => false }};
                  const tdEnt1 = {{ tagName: 'TD', innerText: swapEntities ? 'System Beta' : 'System Alpha', closest: () => false }};
                  const tdEnt2 = {{ tagName: 'TD', innerText: swapEntities ? 'System Alpha' : 'System Beta', closest: () => false }};
                  const tdEnt3 = {{ tagName: 'TD', innerText: 'System Alpha', closest: () => false }};
                  const td1a = {{ tagName: 'TD', innerText: '52.0%', closest: () => false }};
                  const td2a = {{ tagName: 'TD', innerText: '32.0%', closest: () => false }};
                  const td1b = {{ tagName: 'TD', innerText: '49.5%', closest: () => false }};
                  const td2b = {{ tagName: 'TD', innerText: '31.5%', closest: () => false }};
                  const td1c = {{ tagName: 'TD', innerText: '48.0%', closest: () => false }};
                  const td2c = {{ tagName: 'TD', innerText: '30.0%', closest: () => false }};
                  const buildCells = (rk, ent, c1, c2) => {{
                    const core = foldGroupB ? [rk, ent, c1] : [rk, ent, c1, c2];
                    return dropCheckboxCol ? core : [tdCb, ...core];
                  }};
                  const tr1 = {{ tagName: 'TR', closest: () => false, getBoundingClientRect: () => ({{width:600,height:30,top:200}}), querySelectorAll: () => buildCells(tdRank1, tdEnt1, td1a, td2a) }};
                  const tr2 = {{ tagName: 'TR', closest: () => false, getBoundingClientRect: () => ({{width:600,height:30,top:230}}), querySelectorAll: () => buildCells(tdRank2, tdEnt2, td1b, td2b) }};
                  const tr3 = {{ tagName: 'TR', closest: () => false, getBoundingClientRect: () => ({{width:600,height:30,top:260}}), querySelectorAll: () => buildCells(tdRank3, tdEnt3, td1c, td2c) }};
                  const thCorner = {{ tagName: 'TH', innerText: '', colSpan: dropCheckboxCol ? 0 : 1, rowSpan: 2 }};
                  const thRank = {{ tagName: 'TH', innerText: '#', colSpan: 1, rowSpan: 2 }};
                  const thEnt = {{ tagName: 'TH', innerText: 'Model', colSpan: 1, rowSpan: 2 }};
                  const thGroupA = {{ tagName: 'TH', innerText: 'IG Group', colSpan: 1, rowSpan: 1 }};
                  const thGroupB = {{ tagName: 'TH', innerText: 'YT Group', colSpan: 1, rowSpan: 1 }};
                  const thDupLeafA = {{ tagName: 'TH', innerText: 'Strong@10', colSpan: 1, rowSpan: 1 }};
                  const thDupLeafB = {{ tagName: 'TH', innerText: 'Strong@10', colSpan: 1, rowSpan: 1 }};
                  const row0Ths = [
                    ...(dropCheckboxCol ? [] : [thCorner]),
                    thRank, thEnt, thGroupA,
                    ...(foldGroupB ? [] : [thGroupB])
                  ];
                  const row1Ths = foldGroupB ? [thDupLeafA] : [thDupLeafA, thDupLeafB];
                  const theadTr0 = {{ tagName: 'TR', closest: () => false, getBoundingClientRect: () => ({{width:600,height:24,top:150}}), querySelectorAll: () => row0Ths }};
                  const theadTr1 = {{ tagName: 'TR', closest: () => false, getBoundingClientRect: () => ({{width:600,height:24,top:174}}), querySelectorAll: () => row1Ths }};
                  const tbl = {{
                    tagName: 'TABLE', closest: () => false, parentElement: null, previousElementSibling: h2,
                    getBoundingClientRect: () => ({{width:600,height:120,top:180}}),
                    querySelector: s => null,
                    querySelectorAll: s => s === 'thead tr' ? [theadTr0, theadTr1] : (s === 'tbody tr' ? [tr1, tr2, tr3] : [])
                  }};
                  const canvasEl = {{ tagName: 'CANVAS', closest: () => false, getBoundingClientRect: () => ({{width:300,height:200,top:350}}) }};
                  const virtEl = {{ tagName: 'DIV', closest: () => false, getBoundingClientRect: () => ({{width:500,height:300,top:580}}) }};
                  const badSheet = {{
                    href: 'https://cdn.example.test/app.css',
                    get cssRules() {{ const e = new Error('Cross-origin'); e.name = 'SecurityError'; throw e; }}
                  }};
                  const okSheet = {{ href: null, cssRules: [{{ cssText: 'body {{ margin: 0; }}' }}] }};
                  const ctx = {{
                    window: {{
                      location: {{ href: 'http://127.0.0.1:4173/' }},
                      innerWidth: 1440, innerHeight: 900,
                      getComputedStyle: () => ({{ display: 'block', visibility: 'visible', opacity: '1', backgroundColor: 'rgb(255, 255, 255)', fontFamily: 'Source Serif 4', borderRadius: '8px', boxShadow: 'none' }})
                    }},
                    document: {{
                      body: {{ innerHTML: '<main>rendered</main>' }},
                      styleSheets: [okSheet, badSheet],
                      querySelectorAll: sel => {{
                        if (sel === 'h1, h2, h3') return [h2];
                        if (sel === 'table') return [tbl];
                        if (sel.startsWith('button')) return [protoBtn];
                        if (sel === 'canvas') return [canvasEl];
                        if (sel.includes('aria-rowcount')) return [virtEl];
                        return [];
                      }}
                    }}
                  }};
                  return vm.runInNewContext(code, ctx);
                }}
                process.stdout.write(JSON.stringify({{
                  before: runDom('baseline'),
                  afterCleanNoCheckbox: runDom('clean'),
                  afterSwappedEntities: runDom('swap_entities'),
                  afterFoldedGroupB: runDom('fold_group_b')
                }}));
                """,
                encoding="utf-8",
            )
            nr = subprocess.run([node_bin, str(dom_eval)], capture_output=True, text=True)
            self.assertEqual(nr.returncode, 0, nr.stderr)
            dom_snaps = json.loads(nr.stdout)
            snap_out = dom_snaps["before"]
            self.assertEqual(snap_out["sections"][0]["heading"], "受众预测 v0.1")
            # Leading blank checkbox (col 0) AND leading sequential '#' rank (col 1) are skipped so Model (col 2) is key_col_index!
            self.assertEqual(snap_out["tables"][0]["key_col_index"], 2)
            self.assertEqual(snap_out["tables"][0]["rows"]["System Alpha"]["IG Group / Strong@10"], ["52.0"])
            self.assertEqual(snap_out["tables"][0]["rows"]["System Alpha"]["YT Group / Strong@10"], ["32.0"])
            self.assertEqual(snap_out["tables"][0]["rows"]["System Alpha #2"]["IG Group / Strong@10"], ["48.0"])
            self.assertEqual(snap_out["chrome_counts"]["buttons"], 0)
            self.assertIn("body { margin: 0; }", snap_out["inlined_css"])
            self.assertEqual(len(snap_out["skipped_stylesheets"]), 1)
            self.assertEqual(snap_out["skipped_stylesheets"][0]["href"], "https://cdn.example.test/app.css")
            unver_kinds = {u["kind"] for u in snap_out["unverifiable_regions"]}
            self.assertEqual(unver_kinds, {"canvas", "virtual_list", "cross_origin_stylesheet"})

            # End-to-end reconcile-prototype on real Node-extracted snapshots:
            # 1) Removing empty checkbox col_0 passes (exit 0)
            # 2) Swapping System Alpha & System Beta names under leading rank column '#' MUST block (exit 1, R3 F1)
            # 3) Folding YT Group when approved in co_visibility_loss MUST keep IG Group / Strong@10 wire-format stable and pass (exit 0, R3 F2)
            e2e_b = self.run_dir / "e2e_before.json"
            e2e_a_ok = self.run_dir / "e2e_after_ok.json"
            e2e_a_swap = self.run_dir / "e2e_after_swap.json"
            e2e_a_fold = self.run_dir / "e2e_after_fold.json"
            e2e_b.write_text(json.dumps(dom_snaps["before"], ensure_ascii=False), encoding="utf-8")
            e2e_a_ok.write_text(json.dumps(dom_snaps["afterCleanNoCheckbox"], ensure_ascii=False), encoding="utf-8")
            e2e_a_swap.write_text(json.dumps(dom_snaps["afterSwappedEntities"], ensure_ascii=False), encoding="utf-8")
            e2e_a_fold.write_text(json.dumps(dom_snaps["afterFoldedGroupB"], ensure_ascii=False), encoding="utf-8")

            e2e_ok_res = self.run_cli("reconcile-prototype", "--dir", str(self.run_dir), "--before", str(e2e_b), "--after", str(e2e_a_ok))
            self.assertEqual(e2e_ok_res.returncode, 0, e2e_ok_res.stdout + e2e_ok_res.stderr)

            e2e_swap_res = self.run_cli("reconcile-prototype", "--dir", str(self.run_dir), "--before", str(e2e_b), "--after", str(e2e_a_swap))
            self.assertEqual(e2e_swap_res.returncode, 1)
            self.assertIn("52.0", json.dumps(json.loads(e2e_swap_res.stdout)["mutated_numbers"]))

            r2_fork_payload["findings"][0]["co_visibility_loss"] = "将 YT Group 列收进次级页签"
            fpath.write_text(json.dumps(r2_fork_payload, ensure_ascii=False), encoding="utf-8")
            self.assertEqual(self.run_cli("check-findings", "--dir", str(self.run_dir), "--findings", str(fpath)).returncode, 0)
            self.assertEqual(self.run_cli("prototype-brief", "--dir", str(self.run_dir), "--option", "F05:B").returncode, 0)
            e2e_fold_res = self.run_cli("reconcile-prototype", "--dir", str(self.run_dir), "--before", str(e2e_b), "--after", str(e2e_a_fold))
            self.assertEqual(e2e_fold_res.returncode, 0, e2e_fold_res.stdout + e2e_fold_res.stderr)

            # Verify multi-column headerless shift, Order ID integer PK, pure-metric '#' table, tied Rank sorting, and group-qualified column coverage
            edge_dom_js = self.run_dir / "test_edge_dom.js"
            edge_dom_js.write_text(
                f"""
                const fs = require('fs');
                const vm = require('vm');
                const code = fs.readFileSync({json.dumps(str(snap_dom_js_path))}, 'utf8');
                function evalTables(tableDefs) {{
                  const h2s = tableDefs.map((d, i) => ({{ tagName: 'H2', innerText: d.heading, textContent: d.heading, closest: () => false, getBoundingClientRect: () => ({{width:400,height:30,top:100*i}}) }}));
                  const tbls = tableDefs.map((d, i) => {{
                    const theadTrs = (d.thead || []).map(row => ({{
                      tagName: 'TR', closest: () => false, getBoundingClientRect: () => ({{width:600,height:24,top:100*i+30}}),
                      querySelectorAll: () => row.map(cell => ({{ tagName: 'TH', innerText: cell.t, colSpan: cell.cs || 1, rowSpan: cell.rs || 1 }}))
                    }}));
                    const tbodyTrs = d.rows.map(r => ({{
                      tagName: 'TR', closest: () => false, getBoundingClientRect: () => ({{width:600,height:24,top:100*i+60}}),
                      querySelectorAll: () => r.map(v => ({{ tagName: 'TD', innerText: v, closest: () => false }}))
                    }}));
                    return {{
                      tagName: 'TABLE', closest: () => false, parentElement: null, previousElementSibling: h2s[i],
                      getBoundingClientRect: () => ({{width:600,height:100,top:100*i+30}}),
                      querySelector: () => null,
                      querySelectorAll: s => s === 'thead tr' ? theadTrs : (s === 'tbody tr' ? tbodyTrs : [])
                    }};
                  }});
                  const ctx = {{
                    window: {{
                      location: {{ href: 'http://127.0.0.1:4173/' }}, innerWidth: 1440, innerHeight: 900,
                      getComputedStyle: () => ({{ display: 'block', visibility: 'visible', opacity: '1', backgroundColor: 'rgb(255,255,255)', fontFamily: 'Inter', borderRadius: '4px', boxShadow: 'none' }})
                    }},
                    document: {{
                      body: {{ innerHTML: '<main>ok</main>' }}, styleSheets: [],
                      querySelectorAll: sel => sel === 'h1, h2, h3' ? h2s : (sel === 'table' ? tbls : [])
                    }}
                  }};
                  return vm.runInNewContext(code, ctx);
                }}
                const beforeSnap = evalTables([
                  {{ heading: 'Headerless Shift', thead: [], rows: [['', 'System Alpha', '52.0%', '12.0'], ['', 'System Beta', '48.0%', '15.0']] }},
                  {{ heading: 'Order Ledger', thead: [[{{t:'Order ID'}}, {{t:'Status'}}, {{t:'Amount'}}]], rows: [['1001', 'Pending', '$50.0'], ['1002', 'Pending', '$80.0']] }},
                  {{ heading: 'Pure Metric', thead: [[{{t:'#'}}, {{t:'Latency (p50)'}}, {{t:'Latency (p99)'}}]], rows: [['1', '12.4 ms', '28.0 ms'], ['2', '15.0 ms', '31.0 ms']] }},
                  {{ heading: 'Tied Rank Board', thead: [[{{t:'Rank'}}, {{t:'Model'}}, {{t:'Score'}}]], rows: [['1', 'System Alpha', '90'], ['1', 'System Beta', '90'], ['3', 'System Gamma', '85']] }},
                  {{ heading: 'Deep Group Matrix', thead: [
                      [{{t:'Model', rs:3}}, {{t:'Bench', cs:3}}],
                      [{{t:'IG Group', cs:2}}, {{t:'平台切片 (40)', cs:1}}],
                      [{{t:'Strong@10'}}, {{t:'Sample Size'}}, {{t:'T3 小众 (9)'}}]
                    ], rows: [['System Alpha', '52.0', '100', '41.0']] }}
                ]);
                const afterCleanSnap = evalTables([
                  {{ heading: 'Headerless Shift', thead: [], rows: [['System Alpha', '52.0%', '12.0'], ['System Beta', '48.0%', '15.0']] }},
                  {{ heading: 'Order Ledger', thead: [[{{t:'Order ID'}}, {{t:'Status'}}, {{t:'Amount'}}]], rows: [['1002', 'Pending', '$80.0'], ['1001', 'Pending', '$50.0']] }},
                  {{ heading: 'Pure Metric', thead: [[{{t:'#'}}, {{t:'Latency (p50)'}}, {{t:'Latency (p99)'}}]], rows: [['1', '12.4 ms', '28.0 ms'], ['2', '15.0 ms', '31.0 ms']] }},
                  {{ heading: 'Tied Rank Board', thead: [[{{t:'Rank'}}, {{t:'Model'}}, {{t:'Score'}}]], rows: [['1', 'System Beta', '90'], ['2', 'System Alpha', '90'], ['3', 'System Gamma', '85']] }},
                  {{ heading: 'Deep Group Matrix', thead: [
                      [{{t:'Model', rs:2}}, {{t:'IG Group', cs:1}}],
                      [{{t:'Strong@10'}}]
                    ], rows: [['System Alpha', '52.0']] }}
                ]);
                process.stdout.write(JSON.stringify({{ beforeSnap, afterCleanSnap }}));
                """,
                encoding="utf-8",
            )
            nr_edge = subprocess.run([node_bin, str(edge_dom_js)], capture_output=True, text=True)
            self.assertEqual(nr_edge.returncode, 0, nr_edge.stderr)
            edge_snaps = json.loads(nr_edge.stdout)
            # Order ID must remain key_col_index == 0; Pure Metric must remain key_col_index == 0 so Latency (p50) is reconciled; Tied Rank must select Model (key_col_index == 1)
            self.assertEqual(edge_snaps["beforeSnap"]["tables"][1]["key_col_index"], 0)
            self.assertEqual(edge_snaps["beforeSnap"]["tables"][2]["key_col_index"], 0)
            self.assertIn("Latency (p50)", edge_snaps["beforeSnap"]["tables"][2]["rows"]["1"])
            self.assertEqual(edge_snaps["beforeSnap"]["tables"][3]["key_col_index"], 1)

            edge_b_p = self.run_dir / "edge_before.json"
            edge_a_p = self.run_dir / "edge_after_clean.json"
            edge_b_p.write_text(json.dumps(edge_snaps["beforeSnap"], ensure_ascii=False), encoding="utf-8")
            edge_a_p.write_text(json.dumps(edge_snaps["afterCleanSnap"], ensure_ascii=False), encoding="utf-8")

            # Approve ONLY 'IG Group' -> 'Sample Size' AND unique 3-level leaf core 'T3 小众': should pass when Strong@10 stays!
            r2_fork_payload["findings"][0]["co_visibility_loss"] = "在 IG Group 中将 Sample Size 列收进抽屉，并将 T3 小众 列收进次级面板"
            fpath.write_text(json.dumps(r2_fork_payload, ensure_ascii=False), encoding="utf-8")
            self.assertEqual(self.run_cli("check-findings", "--dir", str(self.run_dir), "--findings", str(fpath)).returncode, 0)
            self.assertEqual(self.run_cli("prototype-brief", "--dir", str(self.run_dir), "--option", "F05:B").returncode, 0)
            edge_ok_res = self.run_cli("reconcile-prototype", "--dir", str(self.run_dir), "--before", str(edge_b_p), "--after", str(edge_a_p))
            self.assertEqual(edge_ok_res.returncode, 0, edge_ok_res.stdout + edge_ok_res.stderr)

            # Now test blocking cases:
            # (a) Dropping sibling 'IG Group / Strong@10' without approval (even though 'IG Group' was mentioned for 'Sample Size') MUST block!
            # (b) Replacing 'IG Group / Strong@10' with 'YT Group / Strong@10' MUST block!
            # (c) Dropping one of the two unnamed columns in Headerless Shift MUST report unapproved_dropped_columns!
            # (d) Mutating 'Latency (p50)' in Pure Metric MUST report mutated_numbers!
            edge_bad = json.loads(json.dumps(edge_snaps["afterCleanSnap"]))
            edge_bad["tables"][0]["rows"]["System Alpha"] = {"col_1": ["12.0"]}
            edge_bad["tables"][0]["rows"]["System Beta"] = {"col_1": ["15.0"]}
            edge_bad["tables"][2]["rows"]["1"]["Latency (p50)"] = ["99.9"]
            edge_bad["tables"][4]["headers"] = ["Model", "YT Group / Strong@10"]
            edge_bad["tables"][4]["rows"]["System Alpha"] = {"YT Group / Strong@10": ["52.0"]}
            edge_bad_p = self.run_dir / "edge_after_bad.json"
            edge_bad_p.write_text(json.dumps(edge_bad, ensure_ascii=False), encoding="utf-8")
            edge_bad_res = self.run_cli("reconcile-prototype", "--dir", str(self.run_dir), "--before", str(edge_b_p), "--after", str(edge_bad_p))
            self.assertEqual(edge_bad_res.returncode, 1)
            edge_bad_rep = json.loads(edge_bad_res.stdout)
            dropped_cols_set = {(d["table"], d["column"]) for d in edge_bad_rep["unapproved_dropped_columns"]}
            self.assertIn(("Headerless Shift", "col_2"), dropped_cols_set)
            self.assertIn(("Deep Group Matrix", "Bench / IG Group / Strong@10"), dropped_cols_set)
            self.assertTrue(any(m["table"] == "Pure Metric" and m["column"] == "Latency (p50)" for m in edge_bad_rep["mutated_numbers"]))

            # Also verify Pass 1 exact match priority over Pass 3 leaf fallback: ['IG Group / Score', 'Score'] -> ['Score'] reports 'IG Group / Score' dropped!
            p1_b = {"sections": [], "tables": [{"caption_or_heading": "Score Mix", "headers": ["Model", "IG Group / Score", "Score"], "key_col_index": 0, "row_count": 1, "rows": {"System Alpha": {"IG Group / Score": ["10"], "Score": ["95"]}}}]}
            p1_a = {"sections": [], "tables": [{"caption_or_heading": "Score Mix", "headers": ["Model", "Score"], "key_col_index": 0, "row_count": 1, "rows": {"System Alpha": {"Score": ["95"]}}}]}
            p1_b_p = self.run_dir / "p1_b.json"
            p1_a_p = self.run_dir / "p1_a.json"
            p1_b_p.write_text(json.dumps(p1_b), encoding="utf-8")
            p1_a_p.write_text(json.dumps(p1_a), encoding="utf-8")
            p1_res = self.run_cli("reconcile-prototype", "--dir", str(self.run_dir), "--before", str(p1_b_p), "--after", str(p1_a_p))
            self.assertEqual(p1_res.returncode, 1)
            p1_rep = json.loads(p1_res.stdout)
            self.assertEqual(p1_rep["unapproved_dropped_columns"], [{"table": "Score Mix", "column": "IG Group / Score"}])
            self.assertEqual(p1_rep["mutated_numbers"], [])


if __name__ == "__main__":
    unittest.main()
