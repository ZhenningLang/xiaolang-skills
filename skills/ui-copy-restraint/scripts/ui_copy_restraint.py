#!/usr/bin/env python3
"""Deterministic UI copy-restraint scanner, linter, ledger, and guardrail CLI.

Standard library only (Python 3.9+). Supports:
  - `scan`        — inventory explanatory UI copy bloat across frontend code & i18n JSON/TS
  - `lint`        — CI-ready deterministic gate (exit 0 clean, exit 1 violations, exit 2 usage/config)
  - `init` / `mark` / `status` / `check` — outside-repo zero-skip cleanup ledger
  - `init-config` — scaffold project `.ui-copy-restraint.json`
  - `snippet`     — output copy-ready AGENTS.md / CLAUDE.md hard-rule block (en / zh)
"""

from __future__ import annotations

import argparse
import fnmatch
import json
from pathlib import Path
import re
import sys
from typing import Any

SOURCE_EXTS = {".tsx", ".jsx", ".ts", ".js", ".mjs", ".cjs", ".html", ".htm", ".vue", ".json"}
TEMPLATE_EXTS = {".tsx", ".jsx", ".html", ".htm", ".vue"}
CODE_EXTS = {".tsx", ".jsx", ".ts", ".js", ".mjs", ".cjs", ".vue"}
IGNORED_DIRS = {
    "node_modules",
    "dist",
    "build",
    ".next",
    ".nuxt",
    "coverage",
    "__tests__",
    ".git",
    "vendor",
    ".cache",
}
IGNORED_JSON_NAMES = {
    "package.json",
    "package-lock.json",
    "tsconfig.json",
    "jsconfig.json",
    "manifest.json",
    "marketplace.json",
    "composer.json",
    ".ui-copy-restraint.json",
    "ledger.json",
}
TEST_FILE_RE = re.compile(r"\.(test|spec)\.[cm]?[jt]sx?$|^test_.*\.py$", re.IGNORECASE)
TSCONFIG_RE = re.compile(r"^tsconfig\..*\.json$", re.IGNORECASE)

DEFAULT_EDITORIAL_EXCLUDES = [
    "docs/*",
    "*/docs/*",
    "articles/*",
    "*/articles/*",
    "blog/*",
    "*/blog/*",
    "posts/*",
    "*/posts/*",
    "reports/*",
    "*/reports/*",
    "legal/*",
    "*/legal/*",
    "privacy/*",
    "*/privacy/*",
    "terms/*",
    "*/terms/*",
    "methodology/*",
    "*/methodology/*",
    "*reports*.json",
    "*articles*.json",
    "*blog*.json",
    "*legal*.json",
]

DEFAULT_EXEMPT_KEY_PATTERNS = [
    r"(?:^|\.)(reports?|articles?|blog|posts?|legal|privacy|terms|methodology|faq)(?:\.|$)",
    r"(?:^|\.)(tooltip|popover|hovercard|help|disclosure)(?:\.|$)",
]

SKIP_JSON_KEYS = {
    "_meta",
    "$schema",
    "schema",
    "version",
    "locale",
    "lang",
    "language",
    "id",
    "slug",
    "href",
    "url",
    "src",
    "path",
    "icon",
    "color",
    "className",
    "class",
}

EXPLANATION_SLOT_RE = re.compile(
    r"(?:^|[._-])(subtitle|subhead|desc|description|caption|note|footnote|hint|helper|helpertext|"
    r"disclaimer|summary|eyebrow|kicker|intro|lead|blurb|tagline)(?:$|[._-])",
    re.IGNORECASE,
)

UI_NARRATION_PATTERNS: list[tuple[str, re.Pattern[str], str]] = [
    (
        "zh-click-narration",
        re.compile(r"点击[^，。；\n]{0,18}(?:查看|看|展开|切换|了解|进入)"),
        "Delete click narration; make interactive affordances self-evident.",
    ),
    (
        "zh-switch-narration",
        re.compile(r"(?:可(?:直接)?切换|支持[^，。；\n]{0,14}切换)"),
        "Delete tab/filter narration; visible controls already show available switches.",
    ),
    (
        "zh-overview-filler",
        re.compile(r"(?:柱状图|折线图|图表|表格|数据|榜单)一览"),
        "Delete redundant chart/table overview label.",
    ),
    (
        "zh-following-filler",
        re.compile(r"(?:以下为|如下所示)"),
        "Delete filler lead-in phrase.",
    ),
    (
        "en-click-narration",
        re.compile(
            r"\bclick\s+(?:any\s+|a\s+|the\s+|on\s+|bars?\s+|rows?\s+|cards?\s+|items?\s+|cells?\s+)?"
            r"to\s+(?:view|see|open|inspect|explore|drill|switch)\b",
            re.IGNORECASE,
        ),
        "Delete click narration; let hover/cursor affordance speak for itself.",
    ),
    (
        "en-switch-narration",
        re.compile(r"\b(?:(?:you\s+can\s+)?switch\s+between|toggle\s+between)\b", re.IGNORECASE),
        "Delete switch narration; visible tabs/pills already list the options.",
    ),
    (
        "en-overview-filler",
        re.compile(r"\b(?:bar\s+chart|line\s+chart|chart|table|visual)\s+overview\b", re.IGNORECASE),
        "Delete redundant chart/table overview label.",
    ),
    (
        "en-hover-narration",
        re.compile(r"\bhover\s+(?:over|on)\s+[^.,;\n]{0,30}\bto\s+(?:view|see)\b", re.IGNORECASE),
        "Delete hover narration.",
    ),
    (
        "en-use-tabs-narration",
        re.compile(r"\buse\s+(?:the\s+)?tabs?\s+(?:below|above)\b", re.IGNORECASE),
        "Delete control narration.",
    ),
]

REDUNDANT_CHROME_PATTERNS: list[tuple[str, re.Pattern[str], str]] = [
    (
        "zh-higher-is-better",
        re.compile(r"越高越好"),
        "Remove default-intuition 'higher is better' label (keep only counter-intuitive '越低越好').",
    ),
    (
        "zh-participating-systems",
        re.compile(r"参评(?:系统|模型)"),
        "Remove obvious entity column header.",
    ),
    (
        "zh-realtime-synthesis",
        re.compile(r"实时合成"),
        "Remove decorative synthesis eyebrow copy.",
    ),
    (
        "en-higher-is-better",
        re.compile(r"\bhigher\s+is\s+better\b", re.IGNORECASE),
        "Remove default-intuition 'Higher is better' label (keep only counter-intuitive 'Lower is better').",
    ),
    (
        "en-participating-systems",
        re.compile(r"\bparticipating\s+(?:systems|models)\b", re.IGNORECASE),
        "Remove obvious entity column header.",
    ),
    (
        "en-realtime-synthesis",
        re.compile(r"\breal-?time\s+synthesis\b", re.IGNORECASE),
        "Remove decorative synthesis eyebrow copy.",
    ),
]

MICROCOPY_FRICTION_PATTERNS: list[tuple[str, re.Pattern[str], str]] = [
    (
        "zh-demonstrative-bloat",
        re.compile(r"(?:这个[^，。；\n]{1,12}(?:不存在|还没有|未找到)|没有找到这个)"),
        "Strip redundant demonstrative/subject (e.g. '这个基准不存在' -> '基准不存在').",
    ),
    (
        "zh-wordy-button",
        re.compile(r"(?:回到[^，。；\n]{1,12}(?:首页|总览|总览页|列表|基准)|点击这里|试一试)"),
        "Keep only the core action verb (e.g. '返回').",
    ),
    (
        "en-demonstrative-bloat",
        re.compile(r"\b(?:this\s+\w+\s+does\s+not\s+exist|there\s+are\s+currently\s+no)\b", re.IGNORECASE),
        "Compress to terse neutral state (e.g. 'Not found' / 'No runs yet').",
    ),
    (
        "en-wordy-button",
        re.compile(r"\b(?:click\s+here\s+to|go\s+back\s+to)\b", re.IGNORECASE),
        "Keep only the core action verb (e.g. 'Back').",
    ),
]

FORMULA_CHAIN_RE = re.compile(r"\d+%[^.\n]{1,40}\+\s*\d+%")
CJK_RE = re.compile(r"[\u3400-\u9fff\uf900-\ufaff]")
TRAILING_DOT_SKIP_RE = re.compile(r"(?:\.\.\.|…|\b(?:e\.g|i\.e|etc|vs|v\d+(?:\.\d+)?)\.$)", re.IGNORECASE)
SENTENCE_BREAK_RE = re.compile(r"(?:[。！？；]|(?:\.\s+|;\s+))")

SUBTITLE_CLASS_RE = re.compile(
    r"\b(?:card-?subtitle|chart-?subtitle|section-?subtitle|subtitle|subhead|"
    r"card-?desc(?:ription)?|chart-?desc(?:ription)?|section-?desc(?:ription)?|"
    r"helper-?text|hint-?text)\b",
    re.IGNORECASE,
)
TAB_CONTROL_RE = re.compile(
    r'role\s*=\s*["\']tablist["\']|\b(?:TabsList|SegmentedControl|tab-?bar|slice-?tabs|mode-?tabs|filter-?pills)\b',
    re.IGNORECASE,
)
EYEBROW_CLASS_RE = re.compile(r"\b(?:eyebrow|kicker|pill|badge|chip)\b", re.IGNORECASE)
EYEBROW_FILLER_RE = re.compile(
    r"(?:一览|实时合成|柱状图|折线图|\boverview\b|\breal-?time\b|\bsynthesis\b|\bbar\s+chart\b|\blive\s+view\b)",
    re.IGNORECASE,
)
FOOTNOTE_CLASS_RE = re.compile(
    r"\b(?:footnote|card-?note|chart-?note|data-?note|methodology-?note|disclaimer|caveat)\b",
    re.IGNORECASE,
)
DISCLOSURE_TAG_RE = re.compile(
    r"<(Popover|Tooltip|HoverCard|details|article)\b[^>]*>[\s\S]*?</\1>",
    re.IGNORECASE,
)
COPY_ATTR_RE = re.compile(
    r"""\b(subtitle|description|caption|helperText|footnote|placeholder|aria-label|label|hint|note|eyebrow|kicker)\s*=\s*(?:"([^"\n]+)"|'([^'\n]+)')""",
    re.IGNORECASE,
)
TAG_TEXT_RE = re.compile(
    r"<(?P<tag>[A-Za-z][A-Za-z0-9_-]*)(?P<attrs>[^>]*)>(?P<text>[^<>]+)</(?P=tag)>",
    re.DOTALL,
)
CLASS_ATTR_RE = re.compile(r"""\bclass(?:Name)?\s*=\s*(?:"([^"]*)"|'([^']*)')""", re.IGNORECASE)
JS_PROP_RE = re.compile(
    r"""(?:["']([A-Za-z0-9_.-]+)["']|\b(subtitle|subhead|description|desc|caption|note|footnote|hint|helper|helperText|disclaimer|summary|eyebrow|kicker|label|emptyText|backLabel)\b)\s*:\s*(?:"([^"\n\\]*(?:\\.[^"\n\\]*)*)"|'([^'\n\\]*(?:\\.[^'\n\\]*)*)')"""
)

ALL_BUCKETS = (
    "ui_narration",
    "redundant_chrome",
    "over_budget_ui_copy",
    "copy_slot_bloat",
    "microcopy_friction",
)
DEFAULT_BLOCKING_BUCKETS = ("ui_narration", "redundant_chrome", "over_budget_ui_copy")


def _strip_comments_preserve_lines(text: str, is_markup: bool = False) -> str:
    """Linear-time comment stripper that preserves newlines and string literals."""
    out: list[str] = []
    n = len(text)
    i = 0
    in_quote: str | None = None

    while i < n:
        ch = text[i]
        if in_quote is not None:
            out.append(ch)
            if ch == "\\" and i + 1 < n:
                out.append(text[i + 1])
                i += 2
                continue
            if ch == in_quote:
                in_quote = None
            i += 1
            continue

        if is_markup and text.startswith("<!--", i):
            end = text.find("-->", i + 4)
            if end == -1:
                out.append(re.sub(r"[^\n]", " ", text[i:]))
                break
            out.append(re.sub(r"[^\n]", " ", text[i : end + 3]))
            i = end + 3
            continue

        if text.startswith("/*", i):
            end = text.find("*/", i + 2)
            if end == -1:
                out.append(re.sub(r"[^\n]", " ", text[i:]))
                break
            out.append(re.sub(r"[^\n]", " ", text[i : end + 2]))
            i = end + 2
            continue

        if text.startswith("//", i):
            # Avoid stripping protocol URLs in raw HTML text (e.g., https://...)
            prev = text[i - 1] if i > 0 else ""
            if prev != ":":
                end = text.find("\n", i + 2)
                if end == -1:
                    out.append(" " * (n - i))
                    break
                out.append(" " * (end - i))
                i = end
                continue

        if ch in ('"', "'", "`"):
            in_quote = ch
        out.append(ch)
        i += 1

    return "".join(out)


def _mask_disclosure_regions(text: str) -> str:
    """Replace content inside Popover/Tooltip/HoverCard/details/article with spaces, preserving newlines."""
    return DISCLOSURE_TAG_RE.sub(lambda m: re.sub(r"[^\n]", " ", m.group(0)), text)


def _line_number_at(text: str, offset: int) -> int:
    return text.count("\n", 0, offset) + 1


def _normalize_whitespace(raw: str) -> str:
    return re.sub(r"\s+", " ", raw).strip()


def _matches_any_glob(rel_posix: str, patterns: list[str]) -> bool:
    name = Path(rel_posix).name
    for pat in patterns:
        if fnmatch.fnmatch(rel_posix, pat) or fnmatch.fnmatch(name, pat):
            return True
    return False


def _is_exempt_key(key: str, patterns: list[re.Pattern[str]]) -> bool:
    return any(p.search(key) for p in patterns)


def _has_cjk(text: str) -> bool:
    return bool(CJK_RE.search(text))


def _check_over_budget(
    text: str,
    slot_name: str,
    max_cjk_chars: int,
    max_latin_chars: int,
    is_explanation_slot: bool,
) -> tuple[bool, str]:
    clean = _normalize_whitespace(text)
    if not clean:
        return False, ""

    if FORMULA_CHAIN_RE.search(clean):
        return True, "Move formula/weighting breakdown into a `?` popover or methodology page."

    has_cjk = _has_cjk(clean)
    length = len(clean)
    if has_cjk and length > max_cjk_chars:
        return (
            True,
            f"UI copy is {length} chars (budget <= {max_cjk_chars} CJK chars); delete DOM slot or relocate to `?` popover.",
        )
    if not has_cjk and length > max_latin_chars:
        return (
            True,
            f"UI copy is {length} chars (budget <= {max_latin_chars} Latin chars); delete DOM slot or relocate to `?` popover.",
        )

    if is_explanation_slot:
        parts = [p.strip() for p in SENTENCE_BREAK_RE.split(clean) if p.strip()]
        if len(parts) >= 2 and length >= (28 if has_cjk else 65):
            return (
                True,
                f"Multi-sentence explanation in `{slot_name}` slot; keep at most one concise phrase or move to `?` popover.",
            )

    return False, ""


def _check_trailing_period(text: str) -> bool:
    clean = _normalize_whitespace(text)
    if not clean or len(clean) < 2:
        return False
    if not (clean.endswith("。") or clean.endswith(".")):
        return False
    if TRAILING_DOT_SKIP_RE.search(clean):
        return False
    has_cjk = _has_cjk(clean)
    if has_cjk and len(clean) > 30:
        return False
    if not has_cjk and len(clean) > 75:
        return False
    inner = clean[:-1].strip()
    # Skip multi-sentence prose; target standalone UI labels, buttons, empty/error states
    if SENTENCE_BREAK_RE.search(inner):
        return False
    return True


def _record_finding(
    buckets: dict[str, list[dict[str, Any]]],
    seen: set[tuple[str, str, int, str, str]],
    bucket: str,
    rel: str,
    line: int,
    rule: str,
    snippet: str,
    hint: str,
    key: str | None = None,
) -> None:
    dedup_key = (bucket, rel, line, rule, key or "")
    if dedup_key in seen:
        return
    seen.add(dedup_key)
    entry: dict[str, Any] = {
        "file": rel,
        "line": line,
        "rule": rule,
        "snippet": snippet[:160],
        "hint": hint,
    }
    if key is not None:
        entry["key"] = key
    buckets[bucket].append(entry)


def _evaluate_text(
    *,
    text: str,
    rel: str,
    line: int,
    slot_name: str,
    is_explanation_slot: bool,
    exempt_budget: bool,
    buckets: dict[str, list[dict[str, Any]]],
    seen: set[tuple[str, str, int, str, str]],
    max_cjk_chars: int,
    max_latin_chars: int,
    key: str | None = None,
) -> None:
    clean = _normalize_whitespace(text)
    if not clean:
        return
    # Skip pure template expressions or URLs
    if re.fullmatch(r"\{[^{}]+\}", clean) or clean.startswith(("http://", "https://", "/", "./", "../")):
        return

    for rule_id, pat, hint in UI_NARRATION_PATTERNS:
        if pat.search(clean):
            _record_finding(buckets, seen, "ui_narration", rel, line, rule_id, clean, hint, key=key)

    for rule_id, pat, hint in REDUNDANT_CHROME_PATTERNS:
        if pat.search(clean):
            _record_finding(buckets, seen, "redundant_chrome", rel, line, rule_id, clean, hint, key=key)

    if not exempt_budget:
        over, hint = _check_over_budget(clean, slot_name, max_cjk_chars, max_latin_chars, is_explanation_slot)
        if over:
            _record_finding(buckets, seen, "over_budget_ui_copy", rel, line, "over-budget-ui-copy", clean, hint, key=key)

    for rule_id, pat, hint in MICROCOPY_FRICTION_PATTERNS:
        if pat.search(clean):
            _record_finding(buckets, seen, "microcopy_friction", rel, line, rule_id, clean, hint, key=key)

    if not exempt_budget and _check_trailing_period(clean):
        _record_finding(
            buckets,
            seen,
            "microcopy_friction",
            rel,
            line,
            "trailing-period",
            clean,
            "Drop trailing period on standalone UI labels, buttons, and short status lines.",
            key=key,
        )


def _find_json_key_line(raw_lines: list[str], leaf_key: str, value_snippet: str) -> int:
    quoted_key = json.dumps(leaf_key, ensure_ascii=False)
    snippet_prefix = value_snippet[:24]
    fallback = 1
    for idx, line in enumerate(raw_lines, start=1):
        if quoted_key in line:
            if fallback == 1:
                fallback = idx
            if not snippet_prefix or snippet_prefix in line:
                return idx
    return fallback


def _walk_json_strings(
    obj: Any,
    prefix: str = "",
    depth: int = 0,
    max_depth: int = 64,
) -> list[tuple[str, str, str]]:
    if depth > max_depth:
        return []
    out: list[tuple[str, str, str]] = []
    if isinstance(obj, dict):
        # Support {"_meta": {...}, "strings": {...}} i18n envelope cleanly
        if depth == 0 and isinstance(obj.get("strings"), dict) and "_meta" in obj:
            return _walk_json_strings(obj["strings"], "", depth + 1, max_depth)
        for k, v in obj.items():
            if not isinstance(k, str) or k in SKIP_JSON_KEYS:
                continue
            full_key = f"{prefix}.{k}" if prefix else k
            if isinstance(v, str):
                out.append((full_key, k, v))
            elif isinstance(v, (dict, list)):
                out.extend(_walk_json_strings(v, full_key, depth + 1, max_depth))
    elif isinstance(obj, list):
        for idx, item in enumerate(obj):
            full_key = f"{prefix}[{idx}]"
            if isinstance(item, str):
                out.append((full_key, str(idx), item))
            elif isinstance(item, (dict, list)):
                out.extend(_walk_json_strings(item, full_key, depth + 1, max_depth))
    return out


def _scan_json_file(
    rel: str,
    raw_text: str,
    buckets: dict[str, list[dict[str, Any]]],
    seen: set[tuple[str, str, int, str, str]],
    exempt_key_res: list[re.Pattern[str]],
    max_cjk_chars: int,
    max_latin_chars: int,
) -> str | None:
    try:
        data = json.loads(raw_text)
    except (json.JSONDecodeError, RecursionError) as exc:
        return f"invalid JSON: {exc}"

    raw_lines = raw_text.splitlines()
    for full_key, leaf_key, val in _walk_json_strings(data):
        if _is_exempt_key(full_key, exempt_key_res):
            continue
        line = _find_json_key_line(raw_lines, leaf_key, val)
        is_expl = bool(EXPLANATION_SLOT_RE.search(full_key))
        _evaluate_text(
            text=val,
            rel=rel,
            line=line,
            slot_name=full_key,
            is_explanation_slot=is_expl,
            exempt_budget=False,
            buckets=buckets,
            seen=seen,
            max_cjk_chars=max_cjk_chars,
            max_latin_chars=max_latin_chars,
            key=full_key,
        )
    return None


def _extract_class_value(attrs: str) -> str:
    m = CLASS_ATTR_RE.search(attrs)
    if not m:
        return ""
    return m.group(1) if m.group(1) is not None else (m.group(2) or "")


def _scan_template_and_code_file(
    rel: str,
    ext: str,
    raw_text: str,
    buckets: dict[str, list[dict[str, Any]]],
    seen: set[tuple[str, str, int, str, str]],
    exempt_key_res: list[re.Pattern[str]],
    max_cjk_chars: int,
    max_latin_chars: int,
) -> None:
    is_markup = ext in TEMPLATE_EXTS
    no_comments = _strip_comments_preserve_lines(raw_text, is_markup=is_markup)
    masked = _mask_disclosure_regions(no_comments) if is_markup else no_comments
    masked_lines = masked.splitlines()

    if is_markup:
        for m in TAG_TEXT_RE.finditer(masked):
            tag = m.group("tag")
            attrs = m.group("attrs")
            text = _normalize_whitespace(m.group("text"))
            if not text:
                continue
            cls = _extract_class_value(attrs)
            line = _line_number_at(masked, m.start())
            is_expl = bool(
                EXPLANATION_SLOT_RE.search(cls)
                or tag.lower() in {"p", "small", "figcaption"}
            )
            _evaluate_text(
                text=text,
                rel=rel,
                line=line,
                slot_name=f"<{tag}>",
                is_explanation_slot=is_expl,
                exempt_budget=False,
                buckets=buckets,
                seen=seen,
                max_cjk_chars=max_cjk_chars,
                max_latin_chars=max_latin_chars,
            )

            # Structural slot bloat checks
            if EYEBROW_CLASS_RE.search(cls) and EYEBROW_FILLER_RE.search(text):
                _record_finding(
                    buckets,
                    seen,
                    "copy_slot_bloat",
                    rel,
                    line,
                    "decorative-eyebrow-pill",
                    text,
                    "Delete decorative eyebrow/pill slot above card or chart title.",
                )

            if FOOTNOTE_CLASS_RE.search(cls):
                _record_finding(
                    buckets,
                    seen,
                    "copy_slot_bloat",
                    rel,
                    line,
                    "exposed-card-footnote",
                    text,
                    "Remove exposed footnote from card DOM or move into a `?` popover / methodology link.",
                )

            if SUBTITLE_CLASS_RE.search(cls):
                end_line = _line_number_at(masked, m.end())
                window = "\n".join(masked_lines[end_line : min(len(masked_lines), end_line + 8)])
                if TAB_CONTROL_RE.search(window) or window.lower().count("<button") >= 2:
                    _record_finding(
                        buckets,
                        seen,
                        "copy_slot_bloat",
                        rel,
                        line,
                        "subtitle-above-tabs",
                        text,
                        "Delete subtitle slot directly above tabs/filters; the controls already explain themselves.",
                    )

        for m in COPY_ATTR_RE.finditer(masked):
            attr_name = m.group(1)
            val = m.group(2) if m.group(2) is not None else (m.group(3) or "")
            line = _line_number_at(masked, m.start())
            is_expl = bool(EXPLANATION_SLOT_RE.search(attr_name))
            _evaluate_text(
                text=val,
                rel=rel,
                line=line,
                slot_name=attr_name,
                is_explanation_slot=is_expl,
                exempt_budget=False,
                buckets=buckets,
                seen=seen,
                max_cjk_chars=max_cjk_chars,
                max_latin_chars=max_latin_chars,
            )

    if ext in CODE_EXTS:
        for m in JS_PROP_RE.finditer(masked):
            prop_key = m.group(1) or m.group(2) or ""
            val = m.group(3) if m.group(3) is not None else (m.group(4) or "")
            if not prop_key or prop_key in SKIP_JSON_KEYS or _is_exempt_key(prop_key, exempt_key_res):
                continue
            # Require either a known copy prop or dotted i18n key
            if m.group(1) is not None and "." not in prop_key and not EXPLANATION_SLOT_RE.search(prop_key):
                continue
            line = _line_number_at(masked, m.start())
            is_expl = bool(EXPLANATION_SLOT_RE.search(prop_key))
            _evaluate_text(
                text=val,
                rel=rel,
                line=line,
                slot_name=prop_key,
                is_explanation_slot=is_expl,
                exempt_budget=False,
                buckets=buckets,
                seen=seen,
                max_cjk_chars=max_cjk_chars,
                max_latin_chars=max_latin_chars,
                key=prop_key,
            )


def _iter_target_files(src_root: Path, extra_i18n: list[Path], excludes: list[str]) -> list[tuple[Path, str]]:
    found: dict[Path, str] = {}

    def _collect(root: Path, base_for_rel: Path, prefix: str = "") -> None:
        if root.is_file():
            rel = prefix or root.name
            if not _matches_any_glob(rel, excludes):
                found[root.resolve()] = rel
            return
        for path in sorted(root.rglob("*")):
            if not path.is_file():
                continue
            rel_parts = path.relative_to(root).parts
            if any(part in IGNORED_DIRS for part in rel_parts):
                continue
            ext = path.suffix.lower()
            if ext not in SOURCE_EXTS:
                continue
            if TEST_FILE_RE.search(path.name):
                continue
            if ext == ".json" and (path.name in IGNORED_JSON_NAMES or TSCONFIG_RE.match(path.name)):
                continue
            rel_posix = path.relative_to(base_for_rel).as_posix() if path.is_relative_to(base_for_rel) else (
                f"{prefix}/{path.relative_to(root).as_posix()}" if prefix else path.relative_to(root).as_posix()
            )
            if _matches_any_glob(rel_posix, excludes):
                continue
            found[path.resolve()] = rel_posix

    _collect(src_root, src_root)
    for extra in extra_i18n:
        p = extra.resolve()
        if not p.exists():
            raise FileNotFoundError(f"i18n path not found: {p}")
        _collect(p, src_root, prefix=f"@i18n/{p.name}")

    return sorted(found.items(), key=lambda kv: kv[1])


def scan_source(
    src_dir: Path,
    *,
    extra_i18n: list[Path] | None = None,
    excludes: list[str] | None = None,
    max_cjk_chars: int = 42,
    max_latin_chars: int = 110,
) -> dict[str, Any]:
    src_root = src_dir.resolve()
    if not src_root.is_dir():
        raise FileNotFoundError(f"source directory not found: {src_root}")

    effective_excludes = [*DEFAULT_EDITORIAL_EXCLUDES, *(excludes or [])]
    exempt_key_res = [re.compile(p, re.IGNORECASE) for p in DEFAULT_EXEMPT_KEY_PATTERNS]

    buckets: dict[str, list[dict[str, Any]]] = {b: [] for b in ALL_BUCKETS}
    seen: set[tuple[str, str, int, str, str]] = set()
    unreadable_files: list[dict[str, str]] = []
    scanned_files = 0

    for path, rel in _iter_target_files(src_root, extra_i18n or [], effective_excludes):
        try:
            raw_text = path.read_text(encoding="utf-8", errors="replace")
        except OSError as exc:
            unreadable_files.append({"file": rel, "error": str(exc)})
            continue

        scanned_files += 1
        ext = path.suffix.lower()
        if ext == ".json":
            err = _scan_json_file(
                rel,
                raw_text,
                buckets,
                seen,
                exempt_key_res,
                max_cjk_chars,
                max_latin_chars,
            )
            if err is not None:
                unreadable_files.append({"file": rel, "error": err})
        else:
            _scan_template_and_code_file(
                rel,
                ext,
                raw_text,
                buckets,
                seen,
                exempt_key_res,
                max_cjk_chars,
                max_latin_chars,
            )

    unique_files_by_bucket = {k: sorted({item["file"] for item in v}) for k, v in buckets.items()}
    return {
        "src": str(src_root),
        "scanned_files": scanned_files,
        "unreadable_files": unreadable_files,
        "counts": {k: len(v) for k, v in buckets.items()},
        "unique_file_counts": {k: len(v) for k, v in unique_files_by_bucket.items()},
        "files_by_bucket": unique_files_by_bucket,
        "findings": buckets,
    }


def _active_blocking_buckets(strict_slots: bool, strict_microcopy: bool) -> tuple[str, ...]:
    active = list(DEFAULT_BLOCKING_BUCKETS)
    if strict_slots:
        active.append("copy_slot_bloat")
    if strict_microcopy:
        active.append("microcopy_friction")
    return tuple(active)


def cmd_scan(args: argparse.Namespace) -> int:
    try:
        report = scan_source(
            Path(args.src),
            extra_i18n=[Path(p) for p in (args.i18n or [])],
            excludes=args.exclude or [],
        )
    except (FileNotFoundError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    if args.json:
        print(json.dumps(report, indent=2, ensure_ascii=False))
        return 0

    print(f"Scanned {report['scanned_files']} files under {report['src']}")
    if report["unreadable_files"]:
        print(f"  {'unreadable_files':<24} {len(report['unreadable_files']):>4} file(s)")
    for bucket in ALL_BUCKETS:
        print(
            f"  {bucket:<24} {report['counts'][bucket]:>4} hits across "
            f"{report['unique_file_counts'][bucket]:>3} files"
        )
    for bucket in ALL_BUCKETS:
        findings = report["findings"][bucket]
        if findings:
            print(f"\n[{bucket}] ({len(findings)} hits)")
            for item in findings:
                loc = f"{item['file']}:{item['line']}"
                if item.get("key"):
                    loc += f" ({item['key']})"
                print(f"  - {loc} [{item['rule']}] {item['snippet']}")
    return 0


def cmd_lint(args: argparse.Namespace) -> int:
    try:
        report = scan_source(
            Path(args.src),
            extra_i18n=[Path(p) for p in (args.i18n or [])],
            excludes=args.exclude or [],
        )
    except (FileNotFoundError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    blocking_buckets = _active_blocking_buckets(args.strict_slots, args.strict_microcopy)
    blocking_findings = [
        {**item, "bucket": b}
        for b in blocking_buckets
        for item in report["findings"][b]
    ]
    report["blocking_buckets"] = list(blocking_buckets)
    report["blocking_count"] = len(blocking_findings)
    report["blocking_findings"] = blocking_findings

    failed = bool(blocking_findings or report["unreadable_files"])
    if args.json:
        print(json.dumps(report, indent=2, ensure_ascii=False))
        return 1 if failed else 0

    if not failed:
        print(f"PASS ui-copy-restraint lint ({report['scanned_files']} files scanned, 0 blocking hits)")
        return 0

    print(
        f"FAIL ui-copy-restraint lint ({len(blocking_findings)} blocking hit(s), "
        f"{len(report['unreadable_files'])} unreadable file(s))"
    )
    for bad in report["unreadable_files"]:
        print(f"  [unreadable] {bad['file']}: {bad['error']}")
    for item in blocking_findings:
        loc = f"{item['file']}:{item['line']}"
        if item.get("key"):
            loc += f" ({item['key']})"
        print(f"  [{item['bucket']}/{item['rule']}] {loc}: {item['snippet']}")
        print(f"    -> {item['hint']}")
    return 1


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Deterministic UI copy-restraint scanner and gate CLI.")
    sub = parser.add_subparsers(dest="command", required=True)

    p_scan = sub.add_parser("scan", help="Scan frontend source and i18n files for UI copy bloat.")
    p_scan.add_argument("src", help="Frontend source directory to scan.")
    p_scan.add_argument("--i18n", action="append", default=[], help="Additional i18n file or directory.")
    p_scan.add_argument("--exclude", action="append", default=[], help="Glob pattern to exclude.")
    p_scan.add_argument("--json", action="store_true", help="Output machine-readable JSON.")
    p_scan.set_defaults(func=cmd_scan)

    p_lint = sub.add_parser("lint", help="Fail with exit code 1 if blocking UI copy bloat is found.")
    p_lint.add_argument("src", help="Frontend source directory to lint.")
    p_lint.add_argument("--i18n", action="append", default=[], help="Additional i18n file or directory.")
    p_lint.add_argument("--exclude", action="append", default=[], help="Glob pattern to exclude.")
    p_lint.add_argument("--strict-slots", action="store_true", help="Treat copy_slot_bloat as blocking.")
    p_lint.add_argument("--strict-microcopy", action="store_true", help="Treat microcopy_friction as blocking.")
    p_lint.add_argument("--json", action="store_true", help="Output machine-readable JSON.")
    p_lint.set_defaults(func=cmd_lint)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    sys.exit(main())
