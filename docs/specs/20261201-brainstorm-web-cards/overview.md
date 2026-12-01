Audience:   P3 实现 agent
Scope:      think-brainstorm 补「联网取材」：取材步骤、卡片可选出处字段、确认页与报告显示出处、新思考方法「同行动作」 / Non-scope: 让出点子的子代理联网、改变已测流程的提示词与分配
State:      approved
Genre:      G-SPEC
Code-Root:  /Users/zhenninglang/Projects/xiaolang-skills-web-cards
Prefixes:   U-DEC, U-BEH, U-CTR, U-ACC, U-NG, U-SPK, U-DIAG, U-DEP

# brainstorm-web-cards · G-SPEC 机器版 spec

Planned at: 70d0614 · 2026-12-01

## 术语表

- U-DEC: 待决策
- U-BEH: 有意行为变化
- U-CTR: 既有契约与回归红线
- U-ACC: 验收承诺
- U-NG: non-goals
- U-SPK: 翻车假设与 spike
- U-DIAG: 根因与现状诊断
- U-DEP: 新增依赖
- 材料卡（card）：一条短的、自足的事实或观察，`{"id","text"}`，每个出点子子代理随机拿一半。
- 思考方法（method）：`methods/library.jsonl` 一行，指定子代理从哪里起步。

## TL;DR

在确认页之前加一个正式的「取材」步骤：主代理按四类（市场与规模、同行动作、已有研究或先例、反例与失败）派联网调研子代理，每条事实切一张卡并带出处链接与日期；卡片格式增加可选字段 `category`/`source`/`date`，确认页与报告显示出处；新增思考方法 `peer-moves`。出点子的子代理仍不联网，看到的卡片内容与以前完全一样（只有 id 和 text）。

## 现状诊断

[U-DIAG-1] 技能本身不禁止用网上材料，只禁止出点子子代理自己搜（`skills/think-brainstorm/scripts/brainstorm.py:47` 的 TOOL_RULE；`skills/think-brainstorm/SKILL.md:85`）。外部信息只能经主代理切卡进入，SKILL.md 步骤 3 没有规定取什么、怎么切、要不要出处。2026-12-01 Ordo 两轮头脑风暴实录：主代理从一份 14KB 的外部调研里切了 13 张卡，只有 1 张讲同行动作；同一问题的对照工作流因显式查了同行，产出里频繁对标竞品。

[U-DIAG-2] 卡片格式被三处严格卡死为只有 `id`、`text`：`skills/think-brainstorm/scripts/brainstorm.py:136`（read_cards）、`skills/think-brainstorm/scripts/review.py:130`（确认答案校验）、`skills/think-brainstorm/scripts/review_page.html:230` 与 `:412`（页面状态与提交只取 id、text）。`read_methods`（`skills/think-brainstorm/scripts/brainstorm.py:151`）复用 read_cards，所以方法文件也是同一严格度。确认页卡片只能改、删，不能加（`skills/think-brainstorm/scripts/review_page.html:300`）。报告只显示每个点子用了哪些卡片 id（`skills/think-brainstorm/scripts/brainstorm.py:1012`），卡片正文只在 `review/confirmed.html` 里。

## 既有契约与回归红线

[U-CTR-1] 出点子子代理的工具规则不变：`TOOL_RULE`（`skills/think-brainstorm/scripts/brainstorm.py:47`）一字不改，子代理仍禁止搜索、浏览、跑命令。

[U-CTR-2] 旧格式卡片（只有 id、text 的 .jsonl/.json，或纯文本按空行切）行为不变：解析结果、随机分配（seed 相同则分配相同）、生成提示词逐字节相同。

[U-CTR-3] 方法文件仍严格只允许 `id`、`text` 两个键；`--methods <file>` 给方法加 `source` 之类的键照旧报错。

[U-CTR-4] 默认勾选的四个已测方法（analogy、reverse、person、resources）与其英文文本不变；`tests/test_review.py` 的 `test_the_four_default_methods_match_the_measured_texts` 继续通过。

[U-CTR-5] 报告的机制数、点子数校验（脚本拒绝写出计数不符的报告）不变；新增的材料卡附录不参与这两个计数。

## 有意行为变化

[U-BEH-1] 卡片可带三个可选键：`category`（封闭枚举 `market` | `peer` | `prior` | `failure` | `other`）、`source`（以 `http://` 或 `https://` 开头、≤2000 字符、无空白的链接）、`date`（`YYYY`、`YYYY-MM` 或 `YYYY-MM-DD`）。出现其它键、枚举外的值、非 http(s) 链接（如 `javascript:`）或格式不对的日期时，read_cards 报错并指出第几张卡、哪个键。read_cards 增加参数区分卡片与方法，方法路径保持 U-CTR-3。

[U-BEH-2] 生成提示词里的 `Assigned cards:` 只放每张卡的 `id` 与 `text`，可选键不进提示词（满足 U-CTR-2）。取材步骤要求把日期同时写进卡片正文（例「2026-08：LTK 上线品牌端 agent」），子代理才能看到时间。

[U-BEH-3] 确认页每张卡在 id 旁显示类别标签（有 category 时）和出处链接（有 source 时，`target="_blank" rel="noopener noreferrer"`，链接文本显示域名，日期附后）；正文仍可改、可删，改过正文的卡显示「已改」标记；新增「添加卡片」按钮，新卡有正文框和一个可选的链接框，id 由页面按 `u01`、`u02` … 取未占用的值。提交时保留每张卡的可选键（改过正文的卡保留原出处）；确认答案校验（`review.py`）按 U-BEH-1 的同一规则校验可选键，校验逻辑复用 brainstorm.py 的单卡校验函数，不另写一份。 校验函数统一抛 ValueError，read_cards 把它转成 RunError（CLI 报错形态不变），review.py 直接用 ValueError（HTTP 返回 400、不写确认文件）；集合级的重复 id 检查保留在两处原位。草稿没有卡片、用户在页面上加了卡时，提交的 cards_source 为 user，review.py 接受「草稿为 null、答案有卡且为 user」这一种变化。新卡 id 从已有 id 集合里找第一个空缺的 `uNN`（已有 u01、u03 时取 u02）。

[U-BEH-4] report.html 与 report.md 末尾新增「材料卡」附录（与现有折叠区风格一致）：逐张列出 id、类别、正文、出处链接与日期；没有卡片时不出这一节。卡片由 agent 整理时，附录开头沿用现有「卡片由 agent 整理」那句。 附录正文要转义（HTML）并按行缩进或引用（md），保证卡片正文里像 `### 1.` 或 `- **…**` 的行不会被报告计数校验（`skills/think-brainstorm/scripts/brainstorm.py:1079`）误算为机制或点子。

[U-BEH-5] `methods/library.jsonl` 新增一行 `peer-moves`，英文指令文本为：「First list concrete moves that other companies in this field or next to it have made: from the cards where they give any, otherwise from what you know, and name the company each time. Every idea must copy one such move into this situation, do its opposite, or do what those companies cannot do here; say which move it starts from.」`methods/i18n/en.json` 加名字「Peer moves」，`methods/i18n/zh.json` 加名字「同行动作」和中文翻译。文本里「otherwise from what you know」一句按 [U-DEC-2] 的裁决保留或删去。

[U-BEH-6] SKILL.md 步骤 3 之前新增「取材」步骤（正文要点）：用户没给材料或材料明显不够时，主代理按四类各派一个可以联网的调研子代理（类别与 `category` 对应：market、peer、prior、failure）；每个子代理返回带出处链接和日期的短事实，主代理逐条切成卡（一条事实一张卡，正文写日期，`source`、`date`、`category` 填全），没有出处的事实不做成卡；`--cards-source agent`。说明这一步只产材料、不产点子；给出一段可直接派发的调研简报模板（问题、类别、每类条数上限 8、出处要求、不要写点子）。SKILL.md 的卡片格式说明（「A row has exactly the keys `id` and `text`」）改为列出可选键。 同步改当前说明：SKILL.md 元数据 version 从 1.0 升到 1.1（仓库 `AGENTS.md:5` 要求行为变更升版本）；SKILL.md 与两份 README 里描述「四个默认、十八个方法」的当前用法改成「十九个方法，四个已测默认，有同行卡时同行动作也默认勾上」，历史实验仍写十八个；SKILL.md 的子代理规则段写明联网只给取材子代理，出点子等子代理的规则不变。

[U-BEH-7] 确认页方法默认勾选按 [U-DEC-1] 的裁决处理。「与已测设置的差异」不能再拿默认勾选集合做基准（改动前 review_page.html 的 defaults() 同时被 deviations() 用作已测基准，第五个方法被自动勾上后差异提示会消失——spec review 第 1 轮 B1 实测）：草稿里每个方法项另带 `measured`（仅已测四个为 true），deviations() 以 measured 集合为基准，default 只决定初始勾选。于是勾着 peer-moves 一定列出方法差异；只选回已测四个不列方法差异。

## 待决策

[U-DEC-1] 卡片里有「同行动作」类卡时，「同行动作」方法要不要在确认页默认勾上。 裁决（owner 2026-12-01）：有同行类卡（任一卡 category=peer）就默认勾上；确认页照常标出不在已测设置内；没有同行卡时默认仍是已测四个。

[U-DEC-2] 没有同行类卡片时，「同行动作」方法让子代理凭自己知道的同行做法发散（可能记错或过时），还是只认卡片里的同行事实。 裁决（owner 2026-12-01）：允许凭记忆，但必须点名公司和动作；U-BEH-5 文本保留「otherwise from what you know」。

## 边界

[U-NG-1] 不让出点子、改写、分组、整理的子代理联网；联网只发生在取材子代理里。

[U-NG-2] 脚本不负责派取材子代理、不调用任何网络接口；取材是 SKILL.md 里主代理的步骤，宿主自己的联网工具执行。

[U-NG-3] 不改卡片分配算法（不保证同行类卡片一定分到某个子代理），不改 STATE_VERSION。

[U-NG-4] 不重跑 README 第 4 部分的测量；只在 README 标明未测量。

## 场景化推演

| Scenario | Actor / Context | Step-by-step path | System touchpoints | Exposed issue | Requirement / Contract |
|---|---|---|---|---|---|
| 无材料的业务发散 | 主代理；用户只给一句「公司转型 AI 做什么」 | 取材步骤派 4 个调研子代理 → 收回 30 条带链接事实 → 切成 `cards.jsonl` → `review` → 确认页显示类别与链接，用户删 2 张、加 1 张 → `init --from-review` → 子代理提示词 → 报告附录 | SKILL.md 取材步骤；read_cards；review.py 草稿与校验；review_page.html；generation_prompt；render_report | 新卡没有出处，旧卡改了正文后出处是否还对 | U-BEH-3（新卡出处可选、改正文保留出处）、U-BEH-2、U-BEH-4 |
| 旧格式回归 | 老用户；纯文本材料文件 | `review --cards notes.txt --cards-source user` → 确认 → init → next | read_cards 纯文本分支；generation_prompt | 提示词若带上空的可选键会改变已测提示词 | U-CTR-2，U-BEH-2 |
| 恶意链接 | 取材子代理抓到的页面里藏 `javascript:` 链接，或卡片文件被手改 | `review --cards bad.jsonl` | read_cards 校验；确认页渲染 | 链接若原样进页面可在用户点击时执行脚本 | U-BEH-1 拒绝非 http(s)；U-BEH-3 渲染只用校验后的值并转义 |

## 方案

推荐 A：可选键 + 取材写进 SKILL.md + 新方法。被否 B：给出点子子代理开搜索——几十个子代理搜同一问题会拿到同一批热门结果，点子被拉向同一处（与技能要测的发散度相反），成本按子代理数成倍增加，网页内容直接进入出点子上下文有注入风险，且已有测量全部失效。被否 C：脚本内置取材（自己调搜索接口）——技能只依赖 Python 标准库与宿主子代理，接搜索接口要密钥与网络依赖，宿主自带的联网子代理已经够用。

## 新增依赖

[U-DEP-1] 无新增依赖：校验用标准库 `re`、`urllib.parse`；页面用已有的原生 HTML/JS。

## 现成方案

- 单卡校验 — 停在第 2 级：复用并扩展 `read_cards` 的循环体，抽成 `validate_card(card, number, *, extra_keys)`，review.py 的答案校验调用它（替换 `skills/think-brainstorm/scripts/review.py:130` 的手写判断）。
- 链接校验 — 停在第 3 级：`urllib.parse.urlsplit` 取 scheme，`re.fullmatch` 判日期。
- 页面链接与转义 — 停在第 2 级：复用页面已有的 `esc()`。
- 新增依赖：无。

## 调用入口与并发

- 全部调用入口：`read_cards` 被 `skills/think-brainstorm/scripts/brainstorm.py:151`（read_methods）、`skills/think-brainstorm/scripts/brainstorm.py:864`（init）、`skills/think-brainstorm/scripts/review.py:82`（review 草稿）调用；仓库其它目录的调用以 `grep -rn "read_cards" . --include=*.py` 结果为准（含 `evals/`、`tools/` 下的评测工具），全部入口在改动后都要跑通。
- 同时被调用时：纯函数、只读文件，无共享状态，各自独立。

## 改动范围

- 可改：`skills/think-brainstorm/scripts/brainstorm.py`、`skills/think-brainstorm/scripts/review.py`、`skills/think-brainstorm/scripts/review_page.html`、`skills/think-brainstorm/scripts/report_page.html`、`skills/think-brainstorm/methods/library.jsonl`、`skills/think-brainstorm/methods/i18n/en.json`、`skills/think-brainstorm/methods/i18n/zh.json`、`skills/think-brainstorm/SKILL.md`、`skills/think-brainstorm/README.md`、`skills/think-brainstorm/README.zh.md`、`skills/think-brainstorm/tests/`（含 fixtures）。
- 看着相关但别碰：`TOOL_RULE` 文本 — U-CTR-1；四个已测方法的文本 — U-CTR-4；`evals/` 下的评测与测量数据 — U-NG-4，改了会让已有测量对不上；分配函数 `allocate`/`assignments_for` — U-NG-3。

## 翻车假设

[U-SPK-1] If 评测工具（`evals/`、`tools/`）依赖 read_cards 对多余键报错或依赖提示词里卡片对象的完整形状, 加可选键后评测结果会悄悄变化。处置：已验证——2026-12-01 grep 全仓：技能目录外只有 `evals/brainstorm/e2e.py:61` 从提示词的 `Assigned cards:` 段取每张卡的 `id`，`evals/brainstorm/prompts.py:36` 是评测自带的提示词副本，都不受可选键影响；没有别处调用 read_cards。U-CTR-2 的逐字节测试继续兜底。

[U-SPK-2] If 用户在确认页改了某张卡的正文、事实已不再是出处所说, 出处链接会给错的事实背书。处置：接受风险——页面在改过正文的卡旁显示「已改」标记，报告附录照样列出处，由用户负责。

## 验收承诺

[U-ACC-1] 旧格式回归：用 `tests/fixtures/cards.jsonl` 与一个纯文本卡片文件各跑一次 `init` + 首个 `next`，生成的提示词文件与改动前逐字节一致（测试里固定 seed 对比快照）。

[U-ACC-2] 可选键解析：带全部三个可选键的卡片被接受并保存在 state 里；`category: "x"`、`source: "javascript:alert(1)"`、`source: "ftp://a"`、`date: "2026/08"`、未知键 `url` 各报一条指名卡号与键名的错误；方法文件带 `source` 键仍报错。

[U-ACC-3] 子代理看不到可选键：带出处的卡片跑 `next` 后，提示词文件里搜不到 `source`、`category`、链接文本。

[U-ACC-4] 确认页：页面数据里带出处的卡显示类别与可点链接（`rel="noopener noreferrer"`）；添加卡片后提交，答案里有新卡（id 不与已有冲突）；改正文后提交，原卡的 `source` 保留；`review.py` 用同一校验拒绝坏链接（HTTP 端到端测试覆盖一次）。

[U-ACC-5] 报告：有带出处卡片的运行，report.md 与 report.html 都有材料卡附录且含链接；无卡片的运行没有这一节；机制数、点子数与改动前一致。

[U-ACC-6] 新方法：`library.jsonl` 共 19 行，`peer-moves` 在 en/zh 两个 i18n 文件里都有名字（zh 有译文）；`init --methods library` 能用它生成提示词，提示词含 U-BEH-5 的英文文本。

[U-ACC-7] 全部既有测试与新增测试通过：`python3 -m unittest discover -s skills/think-brainstorm/tests` 输出 `OK`。

## 实施步骤

```diff
 skills/think-brainstorm/
 ├── SKILL.md                 # +取材步骤，卡片格式说明
 ├── README.md / README.zh.md # +未测量说明
 ├── methods/
 │   ├── library.jsonl        # +peer-moves
 │   └── i18n/{en,zh}.json    # +名字与译文
 ├── scripts/
 │   ├── brainstorm.py        # validate_card、read_cards(kind)、提示词只取 id/text、报告附录
 │   ├── review.py            # 答案校验改调 validate_card；草稿带可选键；默认勾选按 U-DEC-1
 │   ├── review_page.html     # 类别、链接、已改标记、添加卡片
 │   └── report_page.html     # 材料卡附录
 └── tests/
     ├── fixtures/cards_sourced.jsonl   # 新
     ├── test_brainstorm.py             # +解析、提示词快照、附录、新方法
     └── test_review.py                 # +草稿、提交、HTTP 校验
```

```diff
 generation_prompt(state, assignment, ...)
   wrap_data(state["constraints"])
-  wrap_data([card for card in state["cards"] if ...])
+  wrap_data([{"id": c["id"], "text": c["text"]} for c in state["cards"] if ...])
```

验证：`python3 -m unittest discover -s skills/think-brainstorm/tests`；仓库没有 `.github/workflows/`（2026-12-01 查），verify.sh 的 full 档即上面的 unittest 加 `python3 -m unittest discover -s evals/brainstorm/tests`。

```yaml
# spec-contract
checks:
  - "旧格式卡片的生成提示词与改动前逐字节一致"
  - "可选键 category/source/date 按枚举与格式校验，坏值逐条报错，方法文件仍严格"
  - "提示词里没有可选键"
  - "确认页显示类别与链接、可添加卡片、改正文保留出处，review.py 复用同一校验"
  - "报告有材料卡附录，计数不变"
  - "peer-moves 在方法库与两个 i18n 文件里齐全"
  - "unittest 全部 OK"
non_goals:
  - "出点子等子代理联网"
  - "脚本内调用网络"
  - "改分配算法或 STATE_VERSION"
  - "重跑测量"
validation_commands:
  - "python3 -m unittest discover -s skills/think-brainstorm/tests"
locked_decisions:
  - "TOOL_RULE 不变"
  - "提示词只传 id 与 text"
  - "category 为封闭枚举 market/peer/prior/failure/other"
  - "source 只接受 http(s)"
derisk_spikes:
  - type: "2 第三方契约（内部调用方对卡片形状的依赖）"
    question: "evals/ tools/ 是否依赖 read_cards 严格键或提示词卡片形状"
    method: "grep 全部调用方 + 逐字节快照测试"
    status: "verified"
```
