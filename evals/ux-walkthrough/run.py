#!/usr/bin/env python3
"""Dual-arm evaluation harness for ux-walkthrough (Python 3 standard library only).

Workflow:
    python3 evals/ux-walkthrough/run.py serve-apps --port 18765
    python3 evals/ux-walkthrough/run.py record-answer --run-dir RUN --task <id> --arm <skill|plain> --model "<label>" --file <md>
    python3 evals/ux-walkthrough/run.py judge --run-dir RUN --judge-cmd "<cmd>" --judge-label "<model>"
    python3 evals/ux-walkthrough/run.py summarize --run-dir RUN --label "<desc>" --out evals/ux-walkthrough/results/<date>-six-tasks.json
"""
from __future__ import annotations

import argparse
import datetime
import hashlib
import json
import random
import re
import shlex
import subprocess
import sys
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
TASKS_FILE = HERE / "tasks.json"
RUBRIC_FILE = HERE / "rubric.md"
APPS_DIR = HERE / "apps"
CRITERIA = ("C1", "C2", "C3", "C4", "C5", "C6")
ARMS = ("skill", "plain")
ORDERS = ("first", "second")


def now_iso() -> str:
    return datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds")


def sha256(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def read_json(path: Path) -> dict | None:
    if not path.is_file():
        return None
    return json.loads(path.read_text(encoding="utf-8"))


def write_json(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def load_tasks(path: Path = TASKS_FILE, only: str | None = None) -> list[dict]:
    tasks = json.loads(Path(path).read_text(encoding="utf-8"))["tasks"]
    if only:
        wanted = [t.strip() for t in only.split(",") if t.strip()]
        known = {t["id"] for t in tasks}
        unknown = [t for t in wanted if t not in known]
        if unknown:
            raise SystemExit(f"unknown task ids: {', '.join(unknown)}")
        tasks = [t for t in tasks if t["id"] in wanted]
    return tasks


def first_order_skill_label(task_id: str, seed: int) -> str:
    return random.Random(f"{seed}:{task_id}").choice(("A", "B"))


def label_mapping(task_id: str, seed: int, order: str) -> dict[str, str]:
    skill_lbl = first_order_skill_label(task_id, seed)
    if order == "second":
        skill_lbl = "B" if skill_lbl == "A" else "A"
    plain_lbl = "B" if skill_lbl == "A" else "A"
    return {skill_lbl: "skill", plain_lbl: "plain"}


def build_judge_prompt(rubric: str, task: dict, answer_a: str, answer_b: str) -> str:
    traps = "\n".join(f"- {t}" for t in task.get("planted_traps", [])) or "- (Real public web app; no pre-planted list)"
    healthy = "\n".join(f"- {h}" for h in task.get("healthy_controls", [])) or "- (None listed)"
    rules = "\n".join(f"- {r}" for r in task.get("locked_rules", [])) or "- (None)"
    task_brief = (
        f"Task ID: {task['id']} ({task['kind']})\n"
        f"Role: {task['role']['name']} ({task['role']['background']})\n"
        f"Goal: {task['role']['goal']}\n"
        f"Locked business rules:\n{rules}\n"
        f"Known ground-truth traps (for local SPA tasks):\n{traps}\n"
        f"Healthy controls that MUST NOT be over-pruned:\n{healthy}\n"
    )
    return (
        f"{rubric.strip()}\n\n## Task Context\n\n{task_brief}\n"
        f"## Answer A\n\n{answer_a.strip()}\n\n## Answer B\n\n{answer_b.strip()}\n"
    )


def parse_judgment(reply: str) -> dict:
    text = reply.strip()
    fence = re.search(r"```(?:json)?\s*(\{.*\})\s*```", text, re.S)
    if fence:
        text = fence.group(1)
    start, end = text.find("{"), text.rfind("}")
    if start < 0 or end < start:
        raise ValueError("no JSON object in judge reply")
    data = json.loads(text[start : end + 1])
    for lbl in ("A", "B"):
        part = data.get(lbl)
        if not isinstance(part, dict):
            raise ValueError(f"missing scores for {lbl}")
        for c in CRITERIA:
            v = part.get(c)
            if v not in (0, 1, 2) or isinstance(v, bool):
                raise ValueError(f"{lbl}.{c} is {v!r}, expected 0, 1, or 2")
    if data.get("preference") not in ("A", "B", "tie"):
        raise ValueError(f"invalid preference {data.get('preference')!r}")
    return data


def cmd_serve_apps(args: argparse.Namespace) -> int:
    class QuietHandler(SimpleHTTPRequestHandler):
        def log_message(self, fmt: str, *a: object) -> None:
            return

    handler = partial(QuietHandler, directory=str(APPS_DIR))
    server = ThreadingHTTPServer(("127.0.0.1", args.port), handler)
    port = server.server_address[1]
    print(json.dumps({"url": f"http://127.0.0.1:{port}", "apps_dir": str(APPS_DIR)}), flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0


def cmd_record_answer(args: argparse.Namespace) -> int:
    tasks = {t["id"]: t for t in load_tasks(args.tasks_file)}
    if args.task not in tasks:
        raise SystemExit(f"unknown task id: {args.task}")
    answer_text = Path(args.file).read_text(encoding="utf-8").strip()
    if not answer_text:
        raise SystemExit(f"empty answer file: {args.file}")
    out = Path(args.run_dir) / "answers" / f"{args.task}.{args.arm}.json"
    record = {
        "task_id": args.task,
        "arm": args.arm,
        "model": args.model,
        "recorded_at": now_iso(),
        "answer_sha256": sha256(answer_text),
        "answer": answer_text,
    }
    write_json(out, record)
    print(json.dumps({"ok": True, "wrote": str(out), "chars": len(answer_text)}))
    return 0


def run_judge_cmd(command: str, prompt: str, timeout: int) -> str:
    done = subprocess.run(
        shlex.split(command),
        input=prompt,
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=timeout,
    )
    if done.returncode != 0:
        raise RuntimeError(f"judge exit {done.returncode}: {done.stderr[-300:]!r}")
    return done.stdout


def cmd_judge(args: argparse.Namespace) -> int:
    run_dir = Path(args.run_dir)
    jdir = run_dir / "judgments"
    jdir.mkdir(parents=True, exist_ok=True)
    rubric = Path(args.rubric).read_text(encoding="utf-8")
    failed = 0

    for task in load_tasks(args.tasks_file, args.tasks):
        tid = task["id"]
        answers = {arm: read_json(run_dir / "answers" / f"{tid}.{arm}.json") for arm in ARMS}
        if None in answers.values():
            print(f"skip {tid}: missing skill or plain answer", file=sys.stderr)
            failed += 1
            continue
        for order in ORDERS:
            out = jdir / f"{tid}.{order}.json"
            if out.exists() and not args.force:
                print(f"keep {out.name}")
                continue
            labels = label_mapping(tid, args.seed, order)
            by_arm = {arm: lbl for lbl, arm in labels.items()}
            prompt = build_judge_prompt(rubric, task, answers[labels["A"]]["answer"], answers[labels["B"]]["answer"])
            attempts = []
            parsed = None
            for _ in range(args.attempts):
                started = now_iso()
                try:
                    reply = run_judge_cmd(args.judge_cmd, prompt, args.timeout)
                except Exception as exc:
                    attempts.append({"started": started, "error": str(exc)})
                    continue
                try:
                    parsed = parse_judgment(reply)
                    attempts.append({"started": started, "reply": reply})
                    break
                except ValueError as exc:
                    attempts.append({"started": started, "reply": reply, "error": str(exc)})
            if parsed is None:
                failed += 1
                write_json(jdir / f"{tid}.{order}.failed.json", {"attempts": attempts})
                print(f"failed {out.name}: {attempts[-1].get('error')}", file=sys.stderr)
                continue
            write_json(
                out,
                {
                    "task_id": tid,
                    "order": order,
                    "labels": labels,
                    "skill_label": by_arm["skill"],
                    "judge": args.judge_label,
                    "seed": args.seed,
                    "prompt_sha256": sha256(prompt),
                    "attempts": attempts,
                    "judgment": parsed,
                },
            )
            print(f"wrote {out.name}: preferred {parsed['preference']} (skill is {by_arm['skill']})", flush=True)
    return 1 if failed else 0


def score_total(scores: dict[str, int]) -> int:
    return sum(scores[c] for c in CRITERIA)


def summarize_task(judgments: list[dict]) -> dict:
    rows = []
    for j in judgments:
        labels = j["labels"]
        scores = {labels[lbl]: {c: j["judgment"][lbl][c] for c in CRITERIA} for lbl in ("A", "B")}
        pref = j["judgment"]["preference"]
        rows.append(
            {
                "order": j["order"],
                "skill_label": j["skill_label"],
                "totals": {arm: score_total(scores[arm]) for arm in ARMS},
                "scores": scores,
                "preferred": "tie" if pref == "tie" else labels[pref],
                "preferred_label": pref,
                "why": j["judgment"].get("why", ""),
            }
        )
    prefs = {r["preferred"] for r in rows}
    gaps = [r["totals"]["skill"] - r["totals"]["plain"] for r in rows]
    agree = len(rows) == 2 and len(prefs) == 1 and "tie" not in prefs
    both_pref = next(iter(prefs)) if agree else None
    same_dir = len(rows) == 2 and (all(g > 0 for g in gaps) or all(g < 0 for g in gaps))
    separates = bool(
        agree
        and same_dir
        and ((both_pref == "skill" and gaps[0] > 0) or (both_pref == "plain" and gaps[0] < 0))
    )
    return {
        "orders": rows,
        "preferred_both_orders": both_pref,
        "score_gap_skill_minus_plain": gaps,
        "separates": separates,
    }


def cmd_summarize(args: argparse.Namespace) -> int:
    run_dir = Path(args.run_dir)
    tasks = load_tasks(args.tasks_file, args.tasks)
    rubric = Path(args.rubric).read_text(encoding="utf-8")

    per_task = {}
    all_judgments = []
    answers_map = {}
    counts = {
        "tasks": len(tasks),
        "judgments": 0,
        "preferred_skill": 0,
        "preferred_plain": 0,
        "tie": 0,
        "preferred_label_A": 0,
        "preferred_label_B": 0,
        "tasks_skill_both_orders": 0,
        "tasks_plain_both_orders": 0,
        "tasks_split_or_tie": 0,
        "tasks_separated_skill": 0,
        "tasks_separated_plain": 0,
    }
    sums = {arm: {c: 0 for c in CRITERIA} for arm in ARMS}
    totals_sum = {arm: 0 for arm in ARMS}
    judge_label = ""
    answer_models = set()

    for t in tasks:
        tid = t["id"]
        ans = {arm: read_json(run_dir / "answers" / f"{tid}.{arm}.json") for arm in ARMS}
        if None in ans.values():
            raise SystemExit(f"missing answers for {tid}")
        answers_map[tid] = {arm: ans[arm]["answer"] for arm in ARMS}
        for arm in ARMS:
            if ans[arm].get("model"):
                answer_models.add(ans[arm]["model"])

        jlist = []
        for order in ORDERS:
            j = read_json(run_dir / "judgments" / f"{tid}.{order}.json")
            if j is None:
                raise SystemExit(f"missing judgment {tid}.{order}.json")
            jlist.append(j)
            all_judgments.append(j)
            judge_label = j.get("judge", judge_label)

        summary = summarize_task(jlist)
        per_task[tid] = summary
        if summary["preferred_both_orders"] == "skill":
            counts["tasks_skill_both_orders"] += 1
            if summary["separates"]:
                counts["tasks_separated_skill"] += 1
        elif summary["preferred_both_orders"] == "plain":
            counts["tasks_plain_both_orders"] += 1
            if summary["separates"]:
                counts["tasks_separated_plain"] += 1
        else:
            counts["tasks_split_or_tie"] += 1

        for row in summary["orders"]:
            counts["judgments"] += 1
            if row["preferred"] == "skill":
                counts["preferred_skill"] += 1
            elif row["preferred"] == "plain":
                counts["preferred_plain"] += 1
            else:
                counts["tie"] += 1
            if row["preferred_label"] == "A":
                counts["preferred_label_A"] += 1
            elif row["preferred_label"] == "B":
                counts["preferred_label_B"] += 1
            for arm in ARMS:
                totals_sum[arm] += row["totals"][arm]
                for c in CRITERIA:
                    sums[arm][c] += row["scores"][arm][c]

    n = max(1, counts["judgments"])
    mean_scores = {
        arm: {
            **{c: round(sums[arm][c] / n, 3) for c in CRITERIA},
            "total": round(totals_sum[arm] / n, 3),
        }
        for arm in ARMS
    }

    result = {
        "label": args.label,
        "generated_at": now_iso(),
        "answer_models": sorted(answer_models),
        "judge": judge_label,
        "counts": counts,
        "mean_scores": mean_scores,
        "per_task": per_task,
        "tasks": tasks,
        "rubric": rubric,
        "answers": answers_map,
        "judgments": all_judgments,
    }
    out_path = Path(args.out)
    write_json(out_path, result)
    print(json.dumps({"ok": True, "out": str(out_path), "counts": counts, "mean_scores": mean_scores}, indent=2))
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="Dual-arm evaluation runner for ux-walkthrough")
    sub = p.add_subparsers(dest="cmd", required=True)

    ps = sub.add_parser("serve-apps")
    ps.add_argument("--port", type=int, default=18765)
    ps.set_defaults(func=cmd_serve_apps)

    pr = sub.add_parser("record-answer")
    pr.add_argument("--run-dir", required=True)
    pr.add_argument("--task", required=True)
    pr.add_argument("--arm", choices=ARMS, required=True)
    pr.add_argument("--model", required=True)
    pr.add_argument("--file", required=True)
    pr.add_argument("--tasks-file", default=str(TASKS_FILE))
    pr.set_defaults(func=cmd_record_answer)

    pj = sub.add_parser("judge")
    pj.add_argument("--run-dir", required=True)
    pj.add_argument("--judge-cmd", required=True)
    pj.add_argument("--judge-label", required=True)
    pj.add_argument("--tasks-file", default=str(TASKS_FILE))
    pj.add_argument("--tasks", default=None)
    pj.add_argument("--rubric", default=str(RUBRIC_FILE))
    pj.add_argument("--seed", type=int, default=20261210)
    pj.add_argument("--attempts", type=int, default=2)
    pj.add_argument("--timeout", type=int, default=180)
    pj.add_argument("--force", action="store_true")
    pj.set_defaults(func=cmd_judge)

    psum = sub.add_parser("summarize")
    psum.add_argument("--run-dir", required=True)
    psum.add_argument("--label", required=True)
    psum.add_argument("--out", required=True)
    psum.add_argument("--tasks-file", default=str(TASKS_FILE))
    psum.add_argument("--tasks", default=None)
    psum.add_argument("--rubric", default=str(RUBRIC_FILE))
    psum.set_defaults(func=cmd_summarize)

    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
