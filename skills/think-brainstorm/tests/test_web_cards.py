"""Sourced-card acceptance tests. Legacy snapshots were recorded from git 70d0614."""

import contextlib
import io
import http.client
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
import types
import threading
import unittest

from test_brainstorm import FIXTURES, FakeHost, RunCase, data_block
import brainstorm as bs
import review
import test_review as legacy_review


def first_prompts(module, root, cards):
    run = root / "snapshot-run"
    with contextlib.redirect_stdout(io.StringIO()):
        assert module.main(["init", "--dir", str(run), "--question-file", str(FIXTURES / "question.txt"),
                            "--cards", str(cards), "--cards-source", "user", "--seed", "7"]) == 0
        assert module.main(["next", "--dir", str(run)]) == 0
    state = module.load_state(run)
    prompts = []
    for task in state["tasks"].values():
        text = Path(task["prompt"]).read_text(encoding="utf-8")
        # Only the one delivery path varies across machines; no other normalisation.
        prompts.append(text.replace(str(task["output"]), "$ANSWER_PATH"))
    return prompts


class LegacyCardTests(RunCase):
    def test_legacy_prompts_match_baseline_bytes(self):
        for name, source in (("jsonl", "cards.jsonl"), ("plain", "cards_plain.txt")):
            with self.subTest(format=name):
                root = Path(self.tmp.name) / name
                actual = first_prompts(bs, root, FIXTURES / source)
                expected = json.loads((FIXTURES / f"legacy_{name}_prompts.json").read_text(encoding="utf-8"))
                self.assertEqual(actual, expected)


class SourcedCardTests(RunCase):
    def test_next_only_exposes_id_and_text(self):
        card = {"id": "c01", "text": "Visible fact", "category": "failure",
                "source": "https://metadata-sentinel.example/fact", "date": "1973-02"}
        path = Path(self.tmp.name) / "cards.json"
        path.write_text(json.dumps([card]), encoding="utf-8")
        host = FakeHost(self.dir)
        host.cli("init", "--dir", str(self.dir), "--question", "q", "--cards", str(path),
                 "--cards-source", "agent", "--seed", "7")
        self.assertEqual(self.state()["cards"], [card])
        action = host.cli("next", "--dir", str(self.dir))
        for task in action["tasks"]:
            prompt = Path(task["prompt"]).read_text(encoding="utf-8")
            self.assertEqual(data_block(prompt, "Assigned cards:"), [{"id": "c01", "text": "Visible fact"}])
            for key in ("category", "source", "date"):
                self.assertNotIn(card[key], prompt)

    def test_init_preserves_optional_fields_and_source_boundary(self):
        host = FakeHost(self.dir)
        host.cli("init", "--dir", str(self.dir), "--question", "q", "--cards-source", "agent",
                 "--cards", str(FIXTURES / "cards_sourced.jsonl"), "--seed", "7")
        self.assertEqual(self.state()["cards"], json.loads("[" + ",".join(
            (FIXTURES / "cards_sourced.jsonl").read_text(encoding="utf-8").splitlines()) + "]"))
        for date in ("2026", "2026-08", "2026-08-12"):
            bs.validate_card({"id": "c", "text": "x", "date": date}, 1, extra_keys=True)
        source = "https://a/" + "x" * (2000 - len("https://a/"))
        bs.validate_card({"id": "c", "text": "x", "source": source}, 1, extra_keys=True)
        with self.assertRaisesRegex(ValueError, "card 1.*source"):
            bs.validate_card({"id": "c", "text": "x", "source": source + "x"}, 1, extra_keys=True)

    def test_invalid_metadata_names_card_and_key(self):
        cases = [("category", "x"), ("source", "javascript:alert(1)"), ("source", "ftp://a"),
                 ("source", "https://a/a b"), ("source", "https://a/\nb"), ("source", "https://a/\tb"),
                 ("date", "2026/08"), ("url", "https://a")]
        cases += [(key, value) for key in ("category", "source", "date") for value in (4, None)]
        # No fuzz framework: malformed/truncated, mismatched, repeated and surrogate inputs.
        cases += [("source", "https://["), ("source", "https:\"//a"), ("date", "2026-" * 1000),
                  ("category", "\ud800")]
        for key, value in cases:
            with self.subTest(key=key, value=repr(value)):
                card = {"id": "c", "text": "x", key: value}
                with self.assertRaisesRegex(ValueError, f"card 2.*{key}"):
                    bs.validate_card(card, 2, extra_keys=True)
                path = Path(self.tmp.name) / "bad.json"
                path.write_text(json.dumps([{"id": "ok", "text": "ok"}, card]), encoding="utf-8")
                with self.assertRaisesRegex(bs.RunError, f"card 2.*{key}"):
                    bs.read_cards(path)

    def test_methods_cli_remains_strict(self):
        path = Path(self.tmp.name) / "methods.json"
        path.write_text(json.dumps([{"id": f"m{i}", "text": "x", "source": "https://a"}
                                    for i in range(3)]), encoding="utf-8")
        error = io.StringIO()
        with contextlib.redirect_stderr(error):
            code = bs.main(["init", "--dir", str(self.dir), "--question", "q", "--methods", str(path)])
        self.assertEqual(code, 1)
        self.assertIn("method 1", error.getvalue())
        self.assertIn("source", error.getvalue())

    def test_peer_moves_library_and_generated_instructions(self):
        expected = ("First list concrete moves that other companies in this field or next to it have made: "
                    "from the cards where they give any, otherwise from what you know, and name the company each time. "
                    "Every idea must copy one such move into this situation, do its opposite, or do what those companies "
                    "cannot do here; say which move it starts from.")
        library = bs.read_methods(bs.METHOD_LIBRARY)
        self.assertEqual(len(library), 19)
        self.assertEqual(next(row["text"] for row in library if row["id"] == "peer-moves"), expected)
        names = bs.method_names()["peer-moves"]
        self.assertEqual(names["en"]["name"], "Peer moves")
        self.assertEqual(names["zh"]["name"], "同行动作")
        self.assertIn("否则", names["zh"]["text"])
        self.init("--methods", "library")
        FakeHost(self.dir).run()
        tasks = [task for task in self.state()["tasks"].values() if task.get("method") == "peer-moves"]
        self.assertTrue(tasks)
        for task in tasks:
            self.assertIn(expected, Path(task["prompt"]).read_text(encoding="utf-8"))


class WebReviewTests(legacy_review.ReviewCase):
    def node(self, assertions, *, draft=None):
        if not shutil.which("node"):
            self.skipTest("node is not installed")
        script = review.PAGE.read_text(encoding="utf-8").split("<script>\n", 1)[1].split("</script>", 1)[0]
        checked = subprocess.run(["node", "--check"], input=script, text=True, capture_output=True)
        self.assertEqual(checked.returncode, 0, checked.stderr)
        # Run the actual page functions, without bootstrapping a browser DOM.
        functions = script[:script.index('$("run").textContent')]
        prelude = ("const assert = require('node:assert/strict');\n"
                   "const window = {addEventListener(){}}; const localStorage = {getItem(){return null;}};\n"
                   "const document = {getElementById(){return {textContent: "
                    + json.dumps(json.dumps(self.draft_json() if draft is None else draft)) + "};}};\n")
        result = subprocess.run(["node"], input=prelude + functions + assertions, text=True, capture_output=True)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_page_card_metadata_additions_and_payload(self):
        self.draft("--cards", str(FIXTURES / "cards_sourced.jsonl"), lang="zh")
        self.node('''
const row = cardRow({...S.cards[0], source: 'https://example.org/?q="<bad>&'}, 0);
assert.ok(row.includes('同行动作'));
assert.ok(row.includes('rel="noopener noreferrer"'));
assert.ok(row.includes('href="https://example.org/?q=&quot;&lt;bad&gt;&amp;"'));
assert.ok(row.includes('example.org'));
assert.ok(row.includes('2026-08'));
assert.equal(nextCardId([{id:'u01'}, {id:'u03'}]), 'u02');
assert.ok(cardRow(S.cards[0], 0).includes('data-edited="0" hidden'));
S.cards[0].text = 'Changed fact';
assert.ok(cardEdited(S.cards[0]));
assert.ok(!cardRow(S.cards[0], 0).includes('data-edited="0" hidden'));
assert.equal(payload().cards[0].source, 'https://example.org/peer?ref=card&view=full');
S.cards.push({id:nextCardId(S.cards), text:'New card', source:'https://example.org/new'});
assert.equal(payload().cards.at(-1).id, 'u01');
assert.equal(payload().cards.at(-1).source, 'https://example.org/new');
assert.ok(!cardRow({id:'u02', text:'x', source:'javascript:alert(1)'}, 2).includes('href='));
D.cards_source = null;
assert.equal(payload().cards_source, 'user');
''')

    def test_bad_source_response_shows_validation_reason_and_allows_retry(self):
        self.draft(lang="zh")
        with self.assertRaises(ValueError) as caught:
            bs.validate_card({"id": "u01", "text": "New fact", "source": "example.org/x"}, 3, extra_keys=True)
        self.node('''
const elements = {go:{}, result:{textContent:'', innerHTML:''}};
document.getElementById = id => elements[id];
S.seen = true;
S.constraints.forEach(c => c.state = 'keep');
renderBar = () => { elements.go.disabled = S.sent; };
let attempts = 0;
globalThis.fetch = async () => (++attempts === 1 ? {ok:false, status:400, text:async () => '''
                  + json.dumps(str(caught.exception)) + '''} : {ok:true});
(async () => {
  await confirmRun();
  assert.equal(elements.result.className, 'result err');
  assert.ok(elements.result.textContent.includes('card 3: source must be'));
  assert.ok(!String(elements.result.innerHTML).includes(L.errMsg));
  assert.equal(S.sent, false);
  assert.equal(elements.go.disabled, false);
  await confirmRun();
  assert.equal(elements.result.textContent, L.okMsg);
  assert.equal(S.sent, true);
})().catch(error => { console.error(error); process.exitCode = 1; });
''')

    def test_confirmed_page_keeps_edited_marker_without_changing_card_schema(self):
        self.draft("--cards", str(FIXTURES / "cards_sourced.jsonl"))
        draft = self.draft_json()
        cards = [{**card} for card in draft["cards"]]
        cards[0]["text"] = "Changed sourced fact"
        cards.append({"id": "u01", "text": "User addition"})
        code, _, err = self.confirm(self.answer(cards=cards, cards_source="agent"))
        self.assertEqual(code, 0, err)
        page = (self.dir / "review" / "confirmed.html").read_text(encoding="utf-8")
        confirmed = json.loads(re.search(r'type="application/json">(.*?)</script>', page, re.S)[1])
        self.assertEqual(confirmed["cards"], cards)
        saved = json.loads((self.dir / "review" / "confirmed.json").read_text(encoding="utf-8"))
        self.assertEqual(saved["cards"], cards)
        self.node('''
assert.equal(D.readonly, true);
assert.equal(cardEdited(S.cards[0]), true);
assert.ok(!cardRow(S.cards[0], 0).includes('data-edited="0" hidden'));
assert.equal(cardEdited(S.cards[1]), false);
assert.ok(cardRow(S.cards[1], 1).includes('data-edited="1" hidden'));
assert.equal(cardEdited(S.cards[2]), false);
assert.equal(S.cards[0].source, 'https://example.org/peer?ref=card&view=full');
''', draft=confirmed)

    def test_peer_default_is_separate_from_the_measured_methods(self):
        for case in ("peer", "ordinary", "none"):
            self.dir = self.root / case
            if case == "peer":
                self.draft("--cards", str(FIXTURES / "cards_sourced.jsonl"))
            else:
                self.draft(cards=case != "none")
            methods = {m["id"]: m for m in self.draft_json()["methods"]["items"]}
            self.assertEqual(methods["peer-moves"]["default"], case == "peer")
            self.assertFalse(methods["peer-moves"]["measured"])
            for key in legacy_review.DEFAULT_METHODS:
                self.assertTrue(methods[key]["default"])
                self.assertTrue(methods[key]["measured"])
            if case == "peer":
                self.node('''
assert.equal(S.methods.size, 5);
assert.ok(deviations().includes(L.dM));
S.methods = new Set(['analogy','reverse','person','resources']);
assert.ok(!deviations().includes(L.dM));
''')

    def test_reusing_deleted_card_id_still_offers_new_source_input(self):
        path = self.root / "cards.json"
        path.write_text(json.dumps([{"id": "u01", "text": "Original", "source": "https://example.org/old"}]),
                        encoding="utf-8")
        self.draft("--cards", str(path))
        self.node('''
S.cards = [];
S.cards.push({id: nextCardId(S.cards), text:'New card'});
assert.equal(S.cards[0].id, 'u01');
assert.ok(cardRow(S.cards[0], 0).includes('class="card-source"'));
assert.ok(!cardRow(S.cards[0], 0).includes('data-edited='));
''')

    def test_skill_version_is_1_1(self):
        skill = (Path(bs.__file__).parents[1] / "SKILL.md").read_text(encoding="utf-8")
        self.assertRegex(skill, r'(?m)^  version: "1\.1"$')

    def test_http_rejects_bad_source_and_duplicates_then_saves_edits_and_additions(self):
        self.draft("--cards", str(FIXTURES / "cards_sourced.jsonl"))
        draft = self.draft_json()
        self.assertEqual(draft["cards"][0]["source"], "https://example.org/peer?ref=card&view=full")
        self.assertEqual(draft["cards"][0]["category"], "peer")
        self.assertEqual(draft["cards"][0]["date"], "2026-08")
        server = review.make_server(self.dir, port=0)
        thread = threading.Thread(target=server.serve_until_confirmed, args=(10,), daemon=True)
        thread.start()

        def post(value):
            conn = http.client.HTTPConnection("127.0.0.1", server.server_address[1], timeout=5)
            conn.request("POST", "/confirm", json.dumps(value), {"X-Review-Token": server.token,
                         "Content-Type": "application/json"})
            response = conn.getresponse()
            result = response.status, response.read().decode()
            conn.close()
            return result

        try:
            original = draft["cards"][0]
            status, error = post(self.answer(cards=[{**original, "source": "javascript:x"}]))
            self.assertEqual(status, 400)
            self.assertRegex(error, "card 1.*source")
            self.assertFalse((self.dir / "review" / "confirmed.json").exists())
            status, error = post(self.answer(cards=[original, original]))
            self.assertEqual(status, 400)
            self.assertRegex(error, "card 2.*repeated id")
            edited = {**original, "text": "Edited fact"}
            added = {"id": "u01", "text": "User addition", "source": "https://example.org/new"}
            status, _ = post(self.answer(cards=[edited, added]))
            self.assertEqual(status, 200)
            saved = json.loads((self.dir / "review" / "confirmed.json").read_text(encoding="utf-8"))
            self.assertEqual(saved["cards"], [edited, added])
        finally:
            server.confirmed = "stop"
            thread.join(2)
            server.server_close()

    def test_zero_card_draft_accepts_only_user_addition(self):
        self.draft(cards=False)
        cards = [{"id": "u01", "text": "Added by the user"}]
        code, _, err = self.confirm(self.answer(cards=cards, cards_source="agent"))
        self.assertEqual(code, 1)
        self.assertIn("cards_source", err)
        self.assertFalse((self.dir / "review" / "confirmed.json").exists())
        code, _, err = self.confirm(self.answer(cards=cards, cards_source="user"))
        self.assertEqual(code, 0, err)
        saved = json.loads((self.dir / "review" / "confirmed.json").read_text(encoding="utf-8"))
        self.assertEqual(saved["cards"], cards)
        page = (self.dir / "review" / "confirmed.html").read_text(encoding="utf-8")
        embedded = json.loads(re.search(r'type="application/json">(.*?)</script>', page, re.S)[1])
        self.assertEqual(embedded["cards_source"], "user")


class ReportCardTests(RunCase):
    def test_sourced_appendix_does_not_change_mechanism_or_idea_counts(self):
        self.init()
        baseline = FakeHost(self.dir).run()
        self.assertEqual((baseline["mechanisms"], len(self.state()["ideas"])), (36, 63))
        self.dir = Path(self.tmp.name) / "sourced-run"
        cards = bs.read_cards(FIXTURES / "cards.jsonl")
        cards[0].update(category="peer", source="https://example.org/fact?a=1&b=2", date="2026-08",
                        text='### 1. x\n- **y**\n<script>alert("x")</script>')
        path = Path(self.tmp.name) / "cards.json"
        path.write_text(json.dumps(cards), encoding="utf-8")
        host = FakeHost(self.dir)
        host.cli("init", "--dir", str(self.dir), "--question", "q", "--cards", str(path),
                 "--cards-source", "agent", "--seed", "7", "--lang", "zh")
        done = host.run()
        self.assertEqual((done["mechanisms"], len(self.state()["ideas"])), (36, 63))
        md = Path(done["report"]).read_text(encoding="utf-8")
        self.assertIn("## 材料卡", md)
        appendix = md[md.index("## 材料卡"):]
        self.assertIn("卡片由 agent 整理。", appendix)
        self.assertIn("https://example.org/fact?a=1&amp;b=2", appendix)
        self.assertIn("> ### 1. x", appendix)
        self.assertIn("> - **y**", appendix)
        bs.check_report(md, self.state())
        html = Path(done["report_html"]).read_text(encoding="utf-8")
        self.assertNotIn('<script>alert("x")</script>', html)
        data = json.loads(re.search(r'type="application/json">(.*?)</script>', html, re.S)[1])
        self.assertEqual(data["cards"], cards)
        self.assertEqual(data["counts"]["mechanisms"], 36)
        if not shutil.which("node"):
            self.skipTest("node is not installed; report data and Markdown assertions passed")
        script = html.split("<script>\n", 1)[1].split("</script>", 1)[0]
        check = subprocess.run(["node", "--check"], input=script, text=True, capture_output=True)
        self.assertEqual(check.returncode, 0, check.stderr)
        prelude = ("const localStorage={getItem(){return null;}}; const document={getElementById(){return {textContent:"
                   + json.dumps(json.dumps(data)) + "};}};\n")
        functions = script[:script.index('$("export").onclick')]
        checks = ("console.log(materialCards()); R.cards = []; "
                  "if (materialCards() !== '') throw new Error('empty cards must omit appendix');")
        result = subprocess.run(["node"], input=prelude + functions + checks,
                                text=True, capture_output=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("材料卡", result.stdout)
        self.assertIn("&lt;script&gt;", result.stdout)
        self.assertIn('href="https://example.org/fact?a=1&amp;b=2"', result.stdout)

    def test_no_cards_omits_the_appendix(self):
        self.init(cards=False)
        done = FakeHost(self.dir).run()
        md = Path(done["report"]).read_text(encoding="utf-8")
        self.assertNotIn("## Material cards", md)
        html = Path(done["report_html"]).read_text(encoding="utf-8")
        data = json.loads(re.search(r'type="application/json">(.*?)</script>', html, re.S)[1])
        self.assertEqual(data["cards"], [])


if __name__ == "__main__" and "--record-baseline" in sys.argv:
    import tempfile
    baseline = types.ModuleType("baseline")
    baseline.__file__ = bs.__file__
    code = subprocess.check_output(["git", "show", "70d0614:skills/think-brainstorm/scripts/brainstorm.py"], text=True)
    exec(compile(code, baseline.__file__, "exec"), baseline.__dict__)
    with tempfile.TemporaryDirectory() as temp:
        for name, source in (("jsonl", "cards.jsonl"), ("plain", "cards_plain.txt")):
            prompts = first_prompts(baseline, Path(temp) / name, FIXTURES / source)
            (FIXTURES / f"legacy_{name}_prompts.json").write_text(
                json.dumps(prompts, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
else:
    if __name__ == "__main__":
        unittest.main()
