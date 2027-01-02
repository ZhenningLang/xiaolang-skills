#!/usr/bin/env python3
"""Deterministic UI copy-restraint scanner, linter, ledger, and guardrail CLI.

Standard library only (Python 3.9+). Supports:
  - `scan`        — inventory explanatory UI copy bloat across frontend code & i18n JSON/JS/TS
  - `lint`        — CI-ready deterministic gate (exit 0 clean, exit 1 violations, exit 2 usage/config)
  - `init` / `mark` / `status` / `check` — outside-repo zero-skip cleanup ledger
  - `init-config` — scaffold project `.ui-copy-restraint.json`
  - `snippet`     — output copy-ready AGENTS.md / CLAUDE.md hard-rule block (en / zh)
"""

from __future__ import annotations

import argparse
from bisect import bisect_right
from datetime import datetime, timezone
import fnmatch
import json
import os
from pathlib import Path
import re
import sys
import tempfile
from typing import Any

SOURCE_EXTS = {".tsx", ".jsx", ".ts", ".js", ".mjs", ".cjs", ".html", ".htm", ".vue", ".json"}
JSX_EXTS = {".tsx", ".jsx"}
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
CONFIG_FILENAME = ".ui-copy-restraint.json"
VALID_STATUSES = {"pending", "done", "exempt"}
MAX_SCAN_BYTES = 2 * 1024 * 1024  # 2 MiB guard against accidentally committed minified bundles
MAX_JSON_DEPTH = 64
MAX_JS_OBJECT_DEPTH = 64
MAX_KEY_PATH_LEN = 256

KNOWN_CONFIG_KEYS = {
    "max_cjk_chars",
    "max_latin_chars",
    "exclude",
    "exempt_key_patterns",
    "allowlist_keys",
    "allowlist_files",
    "extra_narration_patterns",
    "extra_chrome_patterns",
    "extra_microcopy_patterns",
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
    r"(?:^|\.)(reports?|articles?|blog|posts?|legal|privacy|terms|methodology|faq)(?:\.|\[|$)",
    r"(?:^|\.)(tooltip|popover|hovercard|help|disclosure)(?:\.|\[|$)",
]

# Metadata containers whose entire subtrees are skipped in JSON
SKIP_CONTAINER_KEYS = {"_meta", "$schema"}
# Scalar-only technical keys skipped when their value is a primitive string (nested subtrees still scanned)
SKIP_SCALAR_KEYS = {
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
    "type",
    "method",
    "variant",
    "size",
    "display",
    "position",
    "role",
    "name",
    "key",
    "format",
    "encoding",
    "contentType",
}

EXPLANATION_SLOT_RE = re.compile(
    r"(?:(?:^|[._-])(?:subtitle|subhead|desc|description|caption|note|footnote|hint|helper|helpertext|"
    r"disclaimer|summary|eyebrow|kicker|intro|lead|blurb|tagline)(?:$|[._-])|"
    r"(?<=[a-z])(?:Subtitle|Subhead|Desc|Description|Caption|Note|Footnote|Hint|Helper|HelperText|"
    r"Disclaimer|Summary|Eyebrow|Kicker|Intro|Lead|Blurb|Tagline)(?:$|[._-]|[A-Z]))"
)
EXPLANATION_SLOT_CI_RE = re.compile(
    r"(?:^|[._-])(subtitle|subhead|desc|description|caption|note|footnote|hint|helper|helpertext|"
    r"disclaimer|summary|eyebrow|kicker|intro|lead|blurb|tagline)(?:$|[._-])",
    re.IGNORECASE,
)

INLINE_IGNORE_RE = re.compile(r"ui-copy-restraint-ignore\s*:\s*([^\r\n]*)")
COMMENT_OPEN_BEFORE_IGNORE_RE = re.compile(r"(?://|/\*|\{\s*/\*|<!--)\s*$")
TS_GENERIC_ARROW_RE = re.compile(r"[A-Za-z_$][A-Za-z0-9_$]*\s*(?:,|\bextends\b)")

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
            r"\bclick\s+(?:on\s+)?(?:(?:any|a|an|the|each)\s+)?"
            r"(?:(?:bar|row|card|item|cell|chart|point|column|tab|system|model)s?\s+)?"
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
        re.compile(r"(?:回到[^，。；\n]{0,12}(?:首页|总览页|总览|列表|基准)|点击这里|试一试)"),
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

# Matches weighted composite formulas like `50% Search + 50% Data` or `50% 检索（...）+ 50% 分类`,
# requiring a word/CJK label between the first `%` and `+` so KPI delta badges (`85% (+5%)`, `92% · +3%`) never false-positive.
FORMULA_CHAIN_RE = re.compile(r"\d+%\s*[A-Za-z\u3400-\u9fff][^\n.]{0,44}\+\s*\d+%")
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
DISCLOSURE_COMPONENT_TAGS = {"Popover", "Tooltip", "HoverCard"}
DISCLOSURE_HTML_TAGS = {"details", "article"}
DISCLOSURE_ATTR_HINT_RE = re.compile(
    r"""role\s*=\s*["']tooltip["']|\b(?:help|info)-?popover\b|\btooltip-?content\b""",
    re.IGNORECASE,
)
RAW_SKIP_TAGS = {"script", "style"}
TEXT_CONTAINER_TAGS = {
    "p",
    "small",
    "figcaption",
    "span",
    "button",
    "a",
    "h1",
    "h2",
    "h3",
    "h4",
    "h5",
    "h6",
    "li",
    "label",
    "td",
    "th",
    "dt",
    "dd",
}
BLOCK_CHILD_TAGS = {
    "div",
    "section",
    "article",
    "main",
    "header",
    "footer",
    "nav",
    "aside",
    "table",
    "thead",
    "tbody",
    "tr",
    "ul",
    "ol",
    "form",
    "fieldset",
}
COPY_ATTR_RE = re.compile(
    r"""\b(subtitle|description|caption|helperText|footnote|placeholder|aria-label|label|hint|note|eyebrow|kicker)\s*=\s*(?:"([^"\n]+)"|'([^'\n]+)')""",
    re.IGNORECASE,
)
CLASS_ATTR_RE = re.compile(r"""\bclass(?:Name)?\s*=\s*(?:"([^"]*)"|'([^']*)')""", re.IGNORECASE)
TAG_NAME_RE = re.compile(r"[A-Za-z][A-Za-z0-9_.:-]*")
TECHNICAL_VALUE_RE = re.compile(r"^(?:#[0-9a-fA-F]{3,8}|[0-9]+(?:\.[0-9]+)?(?:px|rem|em|vh|vw|ms|s)?|[a-z0-9_:/.-]+)$")

ALL_BUCKETS = (
    "ui_narration",
    "redundant_chrome",
    "over_budget_ui_copy",
    "copy_slot_bloat",
    "microcopy_friction",
)
TRACKED_BUCKETS = ("ui_narration", "redundant_chrome", "over_budget_ui_copy", "copy_slot_bloat")
DEFAULT_BLOCKING_BUCKETS = ("ui_narration", "redundant_chrome", "over_budget_ui_copy")


def _is_explanation_slot(name: str) -> bool:
    return bool(EXPLANATION_SLOT_CI_RE.search(name) or EXPLANATION_SLOT_RE.search(name))


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _normalize_rel_path(raw: str) -> str:
    rel = raw.replace("\\", "/").strip()
    while rel.startswith("./"):
        rel = rel[2:]
    return rel.lstrip("/")


def _is_inside_git_repo(path: Path) -> bool:
    cur = path.resolve()
    for candidate in (cur, *cur.parents):
        if (candidate / ".git").exists():
            return True
    return False


def _newline_offsets(text: str) -> list[int]:
    return [idx for idx, ch in enumerate(text) if ch == "\n"]


def _offset_to_line(nl_offsets: list[int], offset: int) -> int:
    return bisect_right(nl_offsets, offset - 1) + 1


def _reject_json_constant(val: str) -> Any:
    raise ValueError(f"non-standard JSON constant `{val}`")


def _compile_extra_patterns(items: Any, field_name: str) -> list[tuple[str, re.Pattern[str], str]]:
    if items is None:
        return []
    if not isinstance(items, list):
        raise ValueError(f"config field `{field_name}` must be a list")
    compiled: list[tuple[str, re.Pattern[str], str]] = []
    for idx, entry in enumerate(items):
        if not isinstance(entry, dict) or not isinstance(entry.get("pattern"), str):
            raise ValueError(f"config field `{field_name}[{idx}]` must be an object with string `pattern`")
        raw_pat = entry["pattern"]
        if not raw_pat.strip():
            raise ValueError(f"config field `{field_name}[{idx}]` has an empty `pattern`")
        rule_id = str(entry.get("id") or f"{field_name}-{idx + 1}")
        hint = str(entry.get("hint") or "Remove or shorten UI copy matching project custom rule.")
        try:
            pat = re.compile(raw_pat, re.IGNORECASE)
        except re.error as exc:
            raise ValueError(f"invalid regex in `{field_name}[{idx}]` ({rule_id}): {exc}") from exc
        compiled.append((rule_id, pat, hint))
    return compiled


def _load_config(src_root: Path, config_path: Path | None) -> dict[str, Any]:
    resolved: Path | None = None
    if config_path is not None:
        resolved = config_path.resolve()
        if not resolved.is_file():
            raise FileNotFoundError(f"config file not found: {resolved}")
    else:
        for candidate in (src_root / CONFIG_FILENAME, src_root.parent / CONFIG_FILENAME):
            if candidate.is_file():
                resolved = candidate
                break

    cfg: dict[str, Any] = {
        "config_path": str(resolved) if resolved else None,
        "max_cjk_chars": 42,
        "max_latin_chars": 110,
        "exclude": [],
        "exempt_key_patterns": [],
        "allowlist_keys": set(),
        "allowlist_files": [],
        "extra_narration_patterns": [],
        "extra_chrome_patterns": [],
        "extra_microcopy_patterns": [],
    }
    if resolved is None:
        return cfg

    try:
        raw = json.loads(resolved.read_text(encoding="utf-8"), parse_constant=_reject_json_constant)
    except (OSError, UnicodeDecodeError, json.JSONDecodeError, ValueError, RecursionError) as exc:
        raise ValueError(f"failed to read config {resolved}: {exc}") from exc
    if not isinstance(raw, dict):
        raise ValueError(f"config {resolved} must be a JSON object")

    unknown_keys = sorted(set(raw.keys()) - KNOWN_CONFIG_KEYS)
    if unknown_keys:
        raise ValueError(f"unknown config key(s) in {resolved}: {', '.join(unknown_keys)}")

    for int_field in ("max_cjk_chars", "max_latin_chars"):
        if int_field in raw:
            val = raw[int_field]
            if not isinstance(val, int) or isinstance(val, bool) or val <= 0:
                raise ValueError(f"config `{int_field}` must be a positive integer")
            cfg[int_field] = val

    for list_field in ("exclude", "exempt_key_patterns", "allowlist_files"):
        if list_field in raw:
            val = raw[list_field]
            if not isinstance(val, list) or not all(isinstance(x, str) for x in val):
                raise ValueError(f"config `{list_field}` must be a list of strings")
            cfg[list_field] = list(val)

    if "allowlist_keys" in raw:
        val = raw["allowlist_keys"]
        if not isinstance(val, list) or not all(isinstance(x, str) for x in val):
            raise ValueError("config `allowlist_keys` must be a list of strings")
        cfg["allowlist_keys"] = set(val)

    for pat_field in ("extra_narration_patterns", "extra_chrome_patterns", "extra_microcopy_patterns"):
        cfg[pat_field] = _compile_extra_patterns(raw.get(pat_field), pat_field)

    for pat in cfg["exempt_key_patterns"]:
        if not pat.strip():
            raise ValueError("config `exempt_key_patterns` cannot contain empty patterns")
        try:
            re.compile(pat, re.IGNORECASE)
        except re.error as exc:
            raise ValueError(f"invalid regex in `exempt_key_patterns` ({pat}): {exc}") from exc

    return cfg


def _extract_inline_ignored_lines(raw_text: str) -> set[int]:
    """Return 1-based line numbers exempted by `ui-copy-restraint-ignore: <non-empty reason>`.

    Standalone comment lines exempt that line and the immediately following line (`idx + 1`).
    Same-line trailing comments exempt ONLY that line (`idx`), never spilling onto the next line.
    """
    ignored: set[int] = set()
    for idx, line in enumerate(raw_text.splitlines(), start=1):
        m = INLINE_IGNORE_RE.search(line)
        if not m:
            continue
        reason = re.sub(r"(?:\*/\s*\}|\*/|-->)\s*$", "", m.group(1)).strip()
        if not reason:
            continue
        prefix = line[: m.start()]
        before_comment = COMMENT_OPEN_BEFORE_IGNORE_RE.sub("", prefix).strip()
        ignored.add(idx)
        if not before_comment:
            ignored.add(idx + 1)
    return ignored


def _strip_html_comments_preserve_lines(text: str) -> str:
    """Linear-time HTML `<!-- ... -->` comment stripper preserving newlines."""
    out: list[str] = []
    n = len(text)
    i = 0
    while i < n:
        pos = text.find("<!--", i)
        if pos == -1:
            out.append(text[i:])
            break
        out.append(text[i:pos])
        end = text.find("-->", pos + 4)
        if end == -1:
            out.append(re.sub(r"[^\n]", " ", text[pos:]))
            break
        out.append(re.sub(r"[^\n]", " ", text[pos : end + 3]))
        i = end + 3
    return "".join(out)


def _strip_js_comments_preserve_lines(text: str) -> str:
    """Linear-time JS/TS comment stripper preserving newlines and string literals.

    Single- and double-quoted JS strings cannot span unescaped newlines, so quote state
    resets cleanly on unescaped newlines (protecting against stray apostrophes).
    """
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
            elif ch == "\n" and in_quote in ("'", '"'):
                in_quote = None
            i += 1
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


def _strip_and_index_jsx(text: str) -> tuple[str, str, dict[int, int]]:
    """Linear-time JSX/TSX comment stripper + context-aware `{...}` brace matcher.

    Returns `(code_clean, markup_clean, brace_match)`:
    - `code_clean`: comments stripped, JS string literals intact (for object-literal extraction).
    - `markup_clean`: comments AND JS code/expression string literals masked (preserving newlines),
      while JSX tag attribute strings remain intact, so `_scan_markup_tokens` never parses `<tag`
      inside JS string literals.
    - Uses per-scope JSX element counts (`scope_counts[-1]`) so closing-tag recovery never scans
      across expression frame boundaries (`O(1)` skip when unmatched in current scope).
    - Strips `//` and `/* ... */` comments inside multiline JSX opening tags and skips TSX generic
      arrow functions (`<T,>`, `<T extends ...>`).
    """
    code_out: list[str] = []
    markup_out: list[str] = []
    brace_match: dict[int, int] = {}
    n = len(text)
    i = 0
    in_quote: str | None = None
    quote_in_code = False

    # Frame: (kind, payload)
    #   ("code", open_brace_pos_or_None)
    #   ("jsx_elem", tag_name_str)
    #   ("jsx_expr", open_brace_pos)
    #   ("tag_expr", open_brace_pos)
    #   ("jsx_tag", (is_close_bool, tag_name_str))
    frames: list[tuple[str, Any]] = [("code", None)]
    # Scope-local tag counts for contiguous top jsx_elem frames (reset per non-jsx_elem scope)
    scope_counts: list[dict[str, int]] = [{}]

    def _top() -> str:
        return frames[-1][0]

    def _emit(ch_or_str: str, mask_markup: bool = False) -> None:
        code_out.append(ch_or_str)
        if mask_markup:
            markup_out.append(re.sub(r"[^\n]", " ", ch_or_str) if len(ch_or_str) > 1 else ("\n" if ch_or_str == "\n" else " "))
        else:
            markup_out.append(ch_or_str)

    def _push_scope(kind: str, payload: Any) -> None:
        frames.append((kind, payload))
        scope_counts.append({})

    def _push_jsx_elem(tag_name: str) -> None:
        frames.append(("jsx_elem", tag_name))
        cur = scope_counts[-1]
        cur[tag_name] = cur.get(tag_name, 0) + 1

    def _pop_frame() -> tuple[str, Any]:
        kind, payload = frames.pop()
        if kind == "jsx_elem":
            cur = scope_counts[-1]
            cur[payload] = cur.get(payload, 1) - 1
            if cur[payload] <= 0:
                cur.pop(payload, None)
        elif kind in ("code", "jsx_expr", "tag_expr"):
            if len(scope_counts) > 1:
                scope_counts.pop()
        return kind, payload

    def _prev_non_ws_char(idx: int) -> str:
        k = idx - 1
        while k >= 0 and text[k].isspace():
            k -= 1
        return text[k] if k >= 0 else ""

    def _peek_tag_name(pos: int) -> str:
        m = TAG_NAME_RE.match(text, pos)
        return m.group(0) if m else ""

    while i < n:
        ch = text[i]
        ctx = _top()

        if in_quote is not None:
            if ch == "\\" and i + 1 < n:
                pair = text[i : i + 2]
                _emit(pair, mask_markup=quote_in_code)
                i += 2
                continue
            _emit(ch, mask_markup=quote_in_code)
            if ch == in_quote:
                in_quote = None
                quote_in_code = False
            elif ch == "\n" and in_quote in ("'", '"') and ctx != "jsx_tag":
                in_quote = None
                quote_in_code = False
            i += 1
            continue

        if ctx == "jsx_elem":
            if ch == "{":
                _push_scope("jsx_expr", i)
                _emit(ch)
                i += 1
                continue
            if ch == "<":
                nxt = text[i + 1] if i + 1 < n else ""
                if nxt == "/":
                    frames.append(("jsx_tag", (True, _peek_tag_name(i + 2))))
                    _emit(ch)
                    i += 1
                    continue
                if nxt.isalpha() or nxt == ">":
                    frames.append(("jsx_tag", (False, _peek_tag_name(i + 1))))
                    _emit(ch)
                    i += 1
                    continue
            _emit(ch)
            i += 1
            continue

        if ctx == "jsx_tag":
            is_close_tag, tag_name = frames[-1][1]
            if not is_close_tag and text.startswith("/*", i):
                end = text.find("*/", i + 2)
                if end == -1:
                    blank = re.sub(r"[^\n]", " ", text[i:])
                    _emit(blank)
                    break
                blank = re.sub(r"[^\n]", " ", text[i : end + 2])
                _emit(blank)
                i = end + 2
                continue
            if not is_close_tag and text.startswith("//", i):
                prev = text[i - 1] if i > 0 else ""
                if prev != ":":
                    end = text.find("\n", i + 2)
                    if end == -1:
                        _emit(" " * (n - i))
                        break
                    _emit(" " * (end - i))
                    i = end
                    continue
            if not is_close_tag and ch in ('"', "'", "`"):
                in_quote = ch
                quote_in_code = False
                _emit(ch)
                i += 1
                continue
            if not is_close_tag and ch == "{":
                _push_scope("tag_expr", i)
                _emit(ch)
                i += 1
                continue
            if ch == ">":
                self_closing = (not is_close_tag) and _prev_non_ws_char(i) == "/"
                _pop_frame()  # pop jsx_tag
                if is_close_tag:
                    # O(1) scope-local check: tag_name is in scope_counts[-1] iff present in top contiguous jsx_elem frames
                    if scope_counts[-1].get(tag_name, 0) > 0:
                        while len(frames) > 1 and frames[-1][0] == "jsx_elem":
                            _, popped_name = _pop_frame()
                            if popped_name == tag_name:
                                break
                elif not self_closing:
                    _push_jsx_elem(tag_name)
                _emit(ch)
                i += 1
                continue
            _emit(ch)
            i += 1
            continue

        # Code, jsx_expr, or tag_expr context
        if text.startswith("/*", i):
            end = text.find("*/", i + 2)
            if end == -1:
                _emit(re.sub(r"[^\n]", " ", text[i:]))
                break
            _emit(re.sub(r"[^\n]", " ", text[i : end + 2]))
            i = end + 2
            continue

        if text.startswith("//", i):
            prev = text[i - 1] if i > 0 else ""
            if prev != ":":
                end = text.find("\n", i + 2)
                if end == -1:
                    _emit(" " * (n - i))
                    break
                _emit(" " * (end - i))
                i = end
                continue

        if ch in ('"', "'", "`"):
            in_quote = ch
            quote_in_code = True
            _emit(ch, mask_markup=True)
            i += 1
            continue

        if ch == "{":
            _push_scope("code", i)
            _emit(ch)
            i += 1
            continue

        if ch == "}":
            if len(frames) > 1 and frames[-1][0] in ("code", "jsx_expr", "tag_expr"):
                _, open_pos = _pop_frame()
                if isinstance(open_pos, int):
                    brace_match[open_pos] = i
            _emit(ch)
            i += 1
            continue

        if ch == "<":
            prev = text[i - 1] if i > 0 else " "
            nxt = text[i + 1] if i + 1 < n else ""
            if not (prev.isalnum() or prev in ("_", "$")):
                if nxt == ">":
                    frames.append(("jsx_tag", (False, "")))
                elif nxt.isalpha() and not TS_GENERIC_ARROW_RE.match(text, i + 1):
                    frames.append(("jsx_tag", (False, _peek_tag_name(i + 1))))
                elif nxt == "/" and len(frames) > 1:
                    frames.append(("jsx_tag", (True, _peek_tag_name(i + 2))))

        _emit(ch)
        i += 1

    return "".join(code_out), "".join(markup_out), brace_match


def _find_tag_end(
    text: str,
    start: int,
    *,
    is_jsx: bool,
    brace_match: dict[int, int] | None = None,
    dead_after_brace: set[int] | None = None,
) -> tuple[int, bool]:
    """Amortized linear-time tag header end finder starting at `<`.

    - Only enters quoted attribute mode when a quote immediately follows `=` (plus optional spaces),
      so stray English apostrophes inside prose (`<avg on user's run`) never trap the scanner.
    - Supports multiline quoted attributes and O(1) JSX `{...}` jumps via `brace_match`.
    - Memoizes failed post-brace suffixes in `dead_after_brace` so no suffix is ever rescanned.
    Returns `(end_index_or_-1, hit_unclosed_quote_eof)`.
    """
    n = len(text)
    i = start + 1
    in_quote: str | None = None
    prev_non_ws = ""
    jumped_closes: list[int] = []

    while i < n:
        ch = text[i]
        if in_quote is not None:
            if ch == "\\" and i + 1 < n:
                i += 2
                continue
            if ch == in_quote:
                in_quote = None
                prev_non_ws = ch
            i += 1
            continue

        if ch in ('"', "'") and prev_non_ws == "=":
            in_quote = ch
            i += 1
            continue

        if is_jsx and ch == "{":
            if brace_match is None:
                return -1, False
            close_pos = brace_match.get(i)
            if close_pos is None or (dead_after_brace is not None and close_pos in dead_after_brace):
                return -1, False
            jumped_closes.append(close_pos)
            prev_non_ws = "}"
            i = close_pos + 1
            continue

        if ch == ">":
            return i, False
        if ch == "<":
            if dead_after_brace is not None and jumped_closes:
                dead_after_brace.add(jumped_closes[-1])
            return -1, False
        if not ch.isspace():
            prev_non_ws = ch
        i += 1

    if dead_after_brace is not None and jumped_closes:
        dead_after_brace.add(jumped_closes[-1])
    return -1, (in_quote is not None)


def _is_disclosure_open(tag: str, attrs: str, prev_char: str) -> bool:
    """Check whether `<tag attrs>` opens a disclosure/editorial region (never TS generics)."""
    if prev_char.isalnum() or prev_char in ("_", "$"):
        return False
    if tag in DISCLOSURE_COMPONENT_TAGS or tag in DISCLOSURE_HTML_TAGS:
        return True
    if tag.lower() in {"div", "section", "aside", "span"} and DISCLOSURE_ATTR_HINT_RE.search(attrs):
        return True
    return False


def _scan_markup_tokens(
    text: str,
    is_jsx: bool,
    *,
    brace_match: dict[int, int] | None = None,
    nl_offsets: list[int] | None = None,
) -> tuple[list[dict[str, Any]], list[tuple[int, int]], str | None]:
    """Linear-time markup tokenizer and balanced disclosure/raw-block scanner.

    Returns `(elements_outside_disclosure, disclosure_byte_spans, parse_error_or_None)`.
    """
    n = len(text)
    events: list[dict[str, Any]] = []
    no_close_raw: set[str] = set()
    dead_after_brace: set[int] = set()
    parse_error: str | None = None
    i = 0

    while i < n:
        pos = text.find("<", i)
        if pos == -1 or pos + 1 >= n:
            break

        nxt = text[pos + 1]
        if nxt == "/":
            m_close = TAG_NAME_RE.match(text, pos + 2)
            if not m_close:
                i = pos + 2
                continue
            j = m_close.end()
            while j < n and text[j].isspace():
                j += 1
            if j < n and text[j] == ">":
                events.append(
                    {
                        "kind": "close",
                        "tag": m_close.group(0),
                        "start": pos,
                        "end": j + 1,
                    }
                )
                i = j + 1
            else:
                i = pos + 2
            continue

        if not nxt.isalpha():
            i = pos + 1
            continue

        prev_char = text[pos - 1] if pos > 0 else " "
        if is_jsx and (prev_char.isalnum() or prev_char in ("_", "$")):
            i = pos + 1
            continue

        m_name = TAG_NAME_RE.match(text, pos + 1)
        if not m_name:
            i = pos + 1
            continue
        tag = m_name.group(0)
        tag_end, hit_quote_eof = _find_tag_end(
            text,
            pos,
            is_jsx=is_jsx,
            brace_match=brace_match,
            dead_after_brace=dead_after_brace,
        )
        if tag_end == -1:
            if hit_quote_eof:
                line_no = _offset_to_line(nl_offsets, pos) if nl_offsets is not None else 1
                parse_error = f"unterminated attribute quote near line {line_no}"
                break
            i = pos + 1
            continue

        raw_attrs = text[m_name.end() : tag_end]
        is_self_closing = raw_attrs.rstrip().endswith("/")
        attrs = raw_attrs.rstrip()[:-1] if is_self_closing else raw_attrs
        tag_lower = tag.lower()

        if not is_self_closing and tag_lower in RAW_SKIP_TAGS:
            if tag_lower in no_close_raw:
                i = tag_end + 1
                continue
            close_pat = re.compile(rf"</{re.escape(tag)}\s*>", re.IGNORECASE)
            cm = close_pat.search(text, tag_end + 1)
            if cm:
                i = cm.end()
            else:
                no_close_raw.add(tag_lower)
                i = tag_end + 1
            continue

        events.append(
            {
                "kind": "open",
                "tag": tag,
                "attrs": attrs,
                "self_closing": is_self_closing,
                "disclosure": _is_disclosure_open(tag, attrs, prev_char),
                "start": pos,
                "end": tag_end + 1,
            }
        )
        i = tag_end + 1

    # O(E) balanced open/close matching via tag-keyed stacks (including self-closing disclosure components)
    num_ev = len(events)
    match_close: dict[int, int] = {}
    open_stacks: dict[str, list[int]] = {}
    disc_delta = [0] * (num_ev + 1)
    disclosure_spans: list[tuple[int, int]] = []
    matched_disc_open: set[int] = set()
    matched_disc_close: set[int] = set()

    for idx, ev in enumerate(events):
        key = ev["tag"].lower() if ev["tag"].islower() else ev["tag"]
        if ev["kind"] == "open":
            if ev["self_closing"]:
                if ev["disclosure"]:
                    disc_delta[idx] += 1
                    disc_delta[idx + 1] -= 1
                    disclosure_spans.append((ev["start"], ev["end"]))
            else:
                open_stacks.setdefault(key, []).append(idx)
        else:
            st = open_stacks.get(key)
            if not st and key != ev["tag"].lower():
                st = open_stacks.get(ev["tag"].lower())
            if st:
                open_idx = st.pop()
                match_close[open_idx] = idx
                if events[open_idx]["disclosure"]:
                    disc_delta[open_idx] += 1
                    disc_delta[idx + 1] -= 1
                    disclosure_spans.append((events[open_idx]["start"], ev["end"]))
                    matched_disc_open.add(open_idx)
                    matched_disc_close.add(idx)

    in_disclosure = [False] * num_ev
    running = 0
    for idx in range(num_ev):
        running += disc_delta[idx]
        in_disclosure[idx] = running > 0

    elements: list[dict[str, Any]] = []
    for idx, ev in enumerate(events):
        if ev["kind"] != "open" or in_disclosure[idx]:
            continue
        direct_text = ""
        elem_end = ev["end"]
        close_idx = match_close.get(idx)
        if close_idx is not None:
            close_ev = events[close_idx]
            elem_end = close_ev["end"]
            if close_idx == idx + 1:
                direct_text = text[ev["end"] : close_ev["start"]]
            else:
                cls = _extract_class_value(ev["attrs"])
                wants_inline = (
                    ev["tag"].lower() in TEXT_CONTAINER_TAGS
                    or bool(SUBTITLE_CLASS_RE.search(cls))
                    or bool(EYEBROW_CLASS_RE.search(cls))
                    or bool(FOOTNOTE_CLASS_RE.search(cls))
                )
                if wants_inline and (close_idx - idx) <= 32:
                    has_block_child = any(
                        events[k]["kind"] == "open" and events[k]["tag"].lower() in BLOCK_CHILD_TAGS
                        for k in range(idx + 1, close_idx)
                    )
                    if not has_block_child:
                        parts: list[str] = []
                        cursor = ev["end"]
                        gap_disc = 0
                        for k in range(idx + 1, close_idx):
                            if gap_disc == 0:
                                parts.append(text[cursor : events[k]["start"]])
                            if k in matched_disc_open:
                                gap_disc += 1
                            elif k in matched_disc_close and gap_disc > 0:
                                gap_disc -= 1
                            cursor = events[k]["end"]
                        if gap_disc == 0:
                            parts.append(text[cursor : close_ev["start"]])
                        direct_text = " ".join(p.strip() for p in parts if p.strip())

        elements.append(
            {
                "tag": ev["tag"],
                "attrs": ev["attrs"],
                "text": direct_text,
                "start": ev["start"],
                "end": elem_end,
            }
        )

    return elements, disclosure_spans, parse_error


def _mask_byte_spans_preserve_lines(text: str, spans: list[tuple[int, int]]) -> str:
    if not spans:
        return text
    merged: list[tuple[int, int]] = []
    for s, e in sorted(spans):
        if merged and s <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(merged[-1][1], e))
        else:
            merged.append((s, e))
    chars = list(text)
    for s, e in merged:
        for idx in range(s, min(e, len(chars))):
            if chars[idx] != "\n":
                chars[idx] = " "
    return "".join(chars)


VUE_TOP_TOKEN_RE = re.compile(r"<!--|<(template|script|style)(?=[\s/>])", re.IGNORECASE)
VUE_NESTED_TMPL_TOKEN_RE = re.compile(r"<!--|<(/?)template(?=[\s/>])", re.IGNORECASE)


def _extract_vue_sections(raw_text: str, nl_offsets: list[int]) -> tuple[str, str, str | None]:
    """Strictly linear-time Vue SFC section extractor preserving exact line numbers.

    Uses single alternation regexes (never double-scanning comments and tags separately) and
    handles HTML comments, self-closing tags, nested `<template>`, unclosed tags, and
    unterminated attribute quotes without quadratic scans or infinite loops.
    """
    n = len(raw_text)
    tmpl_chars = ["\n" if ch == "\n" else " " for ch in raw_text]
    script_chars = ["\n" if ch == "\n" else " " for ch in raw_text]
    parse_error: str | None = None

    pos = 0
    while pos < n:
        m = VUE_TOP_TOKEN_RE.search(raw_text, pos)
        if m is None:
            break
        if m.group(0) == "<!--":
            c_end = raw_text.find("-->", m.end())
            pos = (c_end + 3) if c_end != -1 else n
            continue

        kind = m.group(1).lower()
        tag_end, hit_quote_eof = _find_tag_end(raw_text, m.start(), is_jsx=False)
        if tag_end == -1:
            if hit_quote_eof:
                parse_error = f"unterminated attribute quote near line {_offset_to_line(nl_offsets, m.start())}"
                break
            pos = m.end()
            continue

        raw_attrs = raw_text[m.end() : tag_end]
        if raw_attrs.rstrip().endswith("/"):
            pos = tag_end + 1
            continue

        body_start = tag_end + 1
        if kind == "template":
            depth = 1
            cur = body_start
            body_end = n
            next_pos = n
            while cur < n and depth > 0:
                tm = VUE_NESTED_TMPL_TOKEN_RE.search(raw_text, cur)
                if tm is None:
                    body_end = n
                    next_pos = n
                    break
                if tm.group(0) == "<!--":
                    ic_end = raw_text.find("-->", tm.end())
                    cur = (ic_end + 3) if ic_end != -1 else n
                    continue
                if tm.group(1) == "/":
                    close_gt = raw_text.find(">", tm.end())
                    if close_gt == -1:
                        body_end = n
                        next_pos = n
                        break
                    depth -= 1
                    cur = close_gt + 1
                    if depth == 0:
                        body_end = tm.start()
                        next_pos = close_gt + 1
                        break
                else:
                    sub_end, sub_quote_eof = _find_tag_end(raw_text, tm.start(), is_jsx=False)
                    if sub_end == -1:
                        if sub_quote_eof:
                            parse_error = (
                                f"unterminated attribute quote near line {_offset_to_line(nl_offsets, tm.start())}"
                            )
                            body_end = tm.start()
                            next_pos = n
                            break
                        cur = tm.end()
                        continue
                    sub_attrs = raw_text[tm.end() : sub_end]
                    if not sub_attrs.rstrip().endswith("/"):
                        depth += 1
                    cur = sub_end + 1
            for k in range(body_start, body_end):
                tmpl_chars[k] = raw_text[k]
            pos = next_pos
        else:
            close_re = re.compile(rf"</{kind}\s*>", re.IGNORECASE)
            cm = close_re.search(raw_text, body_start)
            body_end = cm.start() if cm else n
            pos = cm.end() if cm else n
            if kind == "script":
                for k in range(body_start, body_end):
                    script_chars[k] = raw_text[k]

    return "".join(tmpl_chars), "".join(script_chars), parse_error


def _decode_js_string(raw_inner: str) -> str:
    """Decode common JS string escape sequences safely."""
    return (
        raw_inner.replace(r"\"", '"')
        .replace(r"\'", "'")
        .replace(r"\n", " ")
        .replace(r"\t", " ")
        .replace(r"\\", "\\")
    )


def _extract_js_object_strings(code_text: str, nl_offsets: list[int]) -> tuple[list[tuple[str, str, int]], str | None]:
    """Linear-time, bounded-memory JS/TS object-literal string extractor preserving dotted key paths.

    - Preserves parent prefixes across nested objects AND arrays (`faq: [{ answer: "..." }]` -> `faq[0].answer`).
    - Caches path prefixes on the container stack and aborts fail-closed if nesting exceeds
      `MAX_JS_OBJECT_DEPTH` (64), matching JSON depth enforcement.
    """
    n = len(code_text)
    i = 0
    results: list[tuple[str, str, int]] = []
    containers: list[list[Any]] = []
    pending_key: str | None = None
    expecting_value = False
    ident_re = re.compile(r"[A-Za-z_$][A-Za-z0-9_$]*")

    def _join_prefix(base: str, seg: str | None) -> str:
        if not seg:
            return base
        joined = f"{base}.{seg}" if base else seg
        return joined[:MAX_KEY_PATH_LEN]

    def _current_prefix() -> str:
        return containers[-1][1] if containers else ""

    while i < n:
        ch = code_text[i]
        if ch.isspace():
            i += 1
            continue

        if ch in ('"', "'", "`"):
            quote = ch
            str_start = i
            j = i + 1
            has_template_expr = False
            while j < n:
                c = code_text[j]
                if c == "\\" and j + 1 < n:
                    j += 2
                    continue
                if quote == "`" and c == "$" and j + 1 < n and code_text[j + 1] == "{":
                    has_template_expr = True
                if c == quote:
                    break
                if c == "\n" and quote in ("'", '"'):
                    break
                j += 1
            if j >= n or code_text[j] != quote:
                i = j + 1
                pending_key = None
                expecting_value = False
                continue

            raw_val = code_text[str_start + 1 : j]
            after = j + 1
            while after < n and code_text[after].isspace():
                after += 1

            if expecting_value and pending_key is not None:
                if not has_template_expr:
                    val = _decode_js_string(raw_val)
                    full_key = _join_prefix(_current_prefix(), pending_key)
                    results.append((full_key, val, _offset_to_line(nl_offsets, str_start)))
                pending_key = None
                expecting_value = False
                i = j + 1
                continue

            if containers and containers[-1][0] == "arr" and not (after < n and code_text[after] == ":"):
                arr_frame = containers[-1]
                arr_idx = arr_frame[2]
                arr_frame[2] = arr_idx + 1
                if not has_template_expr and arr_frame[1]:
                    val = _decode_js_string(raw_val)
                    full_key = f"{arr_frame[1]}[{arr_idx}]"[:MAX_KEY_PATH_LEN]
                    results.append((full_key, val, _offset_to_line(nl_offsets, str_start)))
                i = j + 1
                continue

            if after < n and code_text[after] == ":" and not has_template_expr:
                pending_key = _decode_js_string(raw_val)
                expecting_value = True
                i = after + 1
                continue

            pending_key = None
            expecting_value = False
            i = j + 1
            continue

        if ch == "{":
            if len(containers) >= MAX_JS_OBJECT_DEPTH:
                return [], f"JS/TS object nesting exceeds max depth {MAX_JS_OBJECT_DEPTH}"
            base = _current_prefix()
            if expecting_value and pending_key is not None:
                next_prefix = _join_prefix(base, pending_key)
            elif containers and containers[-1][0] == "arr":
                arr_frame = containers[-1]
                arr_idx = arr_frame[2]
                arr_frame[2] = arr_idx + 1
                next_prefix = f"{arr_frame[1]}[{arr_idx}]"[:MAX_KEY_PATH_LEN] if arr_frame[1] else ""
            else:
                next_prefix = base
            containers.append(["obj", next_prefix, 0])
            pending_key = None
            expecting_value = False
            i += 1
            continue

        if ch == "[":
            if len(containers) >= MAX_JS_OBJECT_DEPTH:
                return [], f"JS/TS object nesting exceeds max depth {MAX_JS_OBJECT_DEPTH}"
            base = _current_prefix()
            if expecting_value and pending_key is not None:
                next_prefix = _join_prefix(base, pending_key)
            else:
                next_prefix = base
            containers.append(["arr", next_prefix, 0])
            pending_key = None
            expecting_value = False
            i += 1
            continue

        if ch == "}":
            if containers and containers[-1][0] == "obj":
                containers.pop()
            pending_key = None
            expecting_value = False
            i += 1
            continue

        if ch == "]":
            if containers and containers[-1][0] == "arr":
                containers.pop()
            pending_key = None
            expecting_value = False
            i += 1
            continue

        if ch in (",", ";", "(", ")"):
            pending_key = None
            expecting_value = False
            i += 1
            continue

        m_id = ident_re.match(code_text, i)
        if m_id:
            ident = m_id.group(0)
            after = m_id.end()
            while after < n and code_text[after].isspace():
                after += 1
            if not expecting_value and after < n and code_text[after] == ":" and containers and containers[-1][0] == "obj":
                pending_key = ident
                expecting_value = True
                i = after + 1
                continue
            pending_key = None
            expecting_value = False
            i = m_id.end()
            continue

        pending_key = None
        expecting_value = False
        i += 1

    return results, None


def _normalize_whitespace(raw: str) -> str:
    return re.sub(r"\s+", " ", raw).strip()


def _matches_any_glob(rel_posix: str, patterns: list[str]) -> bool:
    name = Path(rel_posix).name
    for pat in patterns:
        if fnmatch.fnmatch(rel_posix, pat) or fnmatch.fnmatch(name, pat):
            return True
    return False


def _is_exempt_key(key: str, patterns: list[re.Pattern[str]], allowlist_keys: set[str]) -> bool:
    if key in allowlist_keys:
        return True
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
    ignored_lines: set[int],
    buckets: dict[str, list[dict[str, Any]]],
    seen: set[tuple[str, str, int, str, str]],
    max_cjk_chars: int,
    max_latin_chars: int,
    narration_patterns: list[tuple[str, re.Pattern[str], str]],
    chrome_patterns: list[tuple[str, re.Pattern[str], str]],
    microcopy_patterns: list[tuple[str, re.Pattern[str], str]],
    key: str | None = None,
) -> None:
    if line in ignored_lines:
        return
    clean = _normalize_whitespace(text)
    if not clean:
        return
    if re.fullmatch(r"\{[^{}]+\}", clean) or clean.startswith(("http://", "https://", "/", "./", "../")):
        return

    for rule_id, pat, hint in narration_patterns:
        if pat.search(clean):
            _record_finding(buckets, seen, "ui_narration", rel, line, rule_id, clean, hint, key=key)

    for rule_id, pat, hint in chrome_patterns:
        if pat.search(clean):
            _record_finding(buckets, seen, "redundant_chrome", rel, line, rule_id, clean, hint, key=key)

    if not exempt_budget:
        over, hint = _check_over_budget(clean, slot_name, max_cjk_chars, max_latin_chars, is_explanation_slot)
        if over:
            _record_finding(buckets, seen, "over_budget_ui_copy", rel, line, "over-budget-ui-copy", clean, hint, key=key)

    for rule_id, pat, hint in microcopy_patterns:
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


JSON_TOKEN_RE = re.compile(
    r'\s*(?:(?P<str>"(?:\\.|[^"\\])*")|(?P<punct>[{}\[\]:,])|(?P<other>true|false|null|-?\d+(?:\.\d+)?(?:[eE][+-]?\d+)?))'
)


class _JsonDepthExceeded(Exception):
    pass


def _extract_json_strings_with_lines(raw_text: str) -> tuple[list[tuple[str, str, int]], str | None]:
    """Single-pass O(N) strict RFC-8259 JSON string extractor with bounded key paths and hard depth abort."""
    try:
        parsed = json.loads(raw_text, parse_constant=_reject_json_constant)
    except (json.JSONDecodeError, ValueError, RecursionError) as exc:
        return [], f"invalid JSON: {exc}"

    has_meta_strings_envelope = isinstance(parsed, dict) and "_meta" in parsed and isinstance(parsed.get("strings"), dict)
    nl_offsets = _newline_offsets(raw_text)
    tokens: list[tuple[str, str, int]] = []
    for m in JSON_TOKEN_RE.finditer(raw_text):
        if m.group("str") is not None:
            tokens.append(("str", m.group("str"), m.start("str")))
        elif m.group("punct") is not None:
            tokens.append(("punct", m.group("punct"), m.start("punct")))
        else:
            tokens.append(("other", m.group("other"), m.start("other")))

    out: list[tuple[str, str, int]] = []
    pos = 0
    total = len(tokens)

    def _parse_value(prefix: str, leaf_key: str, depth: int, skip_subtree: bool) -> None:
        nonlocal pos
        if depth > MAX_JSON_DEPTH:
            raise _JsonDepthExceeded()
        if pos >= total:
            return
        kind, val, offset = tokens[pos]
        if kind == "str":
            pos += 1
            if not skip_subtree and leaf_key not in SKIP_SCALAR_KEYS:
                decoded = json.loads(val)
                out.append((prefix, decoded, _offset_to_line(nl_offsets, offset)))
            return
        if kind == "other":
            pos += 1
            return
        if kind == "punct" and val == "{":
            pos += 1
            while pos < total:
                if tokens[pos][0] == "punct" and tokens[pos][1] == "}":
                    pos += 1
                    return
                if tokens[pos][0] != "str":
                    pos += 1
                    continue
                k = json.loads(tokens[pos][1])
                pos += 1
                if pos < total and tokens[pos][1] == ":":
                    pos += 1
                child_skip = skip_subtree or (k in SKIP_CONTAINER_KEYS)
                if child_skip:
                    child_prefix = ""
                elif depth == 0 and has_meta_strings_envelope and k == "strings":
                    child_prefix = ""
                else:
                    child_prefix = (f"{prefix}.{k}" if prefix else k)[:MAX_KEY_PATH_LEN]
                _parse_value(child_prefix, k, depth + 1, child_skip)
                if pos < total and tokens[pos][1] == ",":
                    pos += 1
            return
        if kind == "punct" and val == "[":
            pos += 1
            idx = 0
            while pos < total:
                if tokens[pos][0] == "punct" and tokens[pos][1] == "]":
                    pos += 1
                    return
                child_prefix = "" if skip_subtree else f"{prefix}[{idx}]"[:MAX_KEY_PATH_LEN]
                _parse_value(child_prefix, str(idx), depth + 1, skip_subtree)
                idx += 1
                if pos < total and tokens[pos][1] == ",":
                    pos += 1
            return
        pos += 1

    try:
        _parse_value("", "", 0, False)
    except _JsonDepthExceeded:
        return [], f"JSON nesting exceeds max depth {MAX_JSON_DEPTH}"
    return out, None


def _scan_json_file(
    rel: str,
    raw_text: str,
    buckets: dict[str, list[dict[str, Any]]],
    seen: set[tuple[str, str, int, str, str]],
    exempt_key_res: list[re.Pattern[str]],
    allowlist_keys: set[str],
    max_cjk_chars: int,
    max_latin_chars: int,
    narration_patterns: list[tuple[str, re.Pattern[str], str]],
    chrome_patterns: list[tuple[str, re.Pattern[str], str]],
    microcopy_patterns: list[tuple[str, re.Pattern[str], str]],
) -> str | None:
    items, err = _extract_json_strings_with_lines(raw_text)
    if err is not None:
        return err

    for full_key, val, line in items:
        if _is_exempt_key(full_key, exempt_key_res, allowlist_keys):
            continue
        is_expl = _is_explanation_slot(full_key)
        _evaluate_text(
            text=val,
            rel=rel,
            line=line,
            slot_name=full_key,
            is_explanation_slot=is_expl,
            exempt_budget=False,
            ignored_lines=set(),
            buckets=buckets,
            seen=seen,
            max_cjk_chars=max_cjk_chars,
            max_latin_chars=max_latin_chars,
            narration_patterns=narration_patterns,
            chrome_patterns=chrome_patterns,
            microcopy_patterns=microcopy_patterns,
            key=full_key,
        )
    return None


def _extract_class_value(attrs: str) -> str:
    m = CLASS_ATTR_RE.search(attrs)
    if not m:
        return ""
    return m.group(1) if m.group(1) is not None else (m.group(2) or "")


def _is_likely_ui_js_string(full_key: str, leaf_key: str, val: str) -> bool:
    clean = _normalize_whitespace(val)
    if not clean:
        return False
    if leaf_key in SKIP_SCALAR_KEYS or leaf_key in SKIP_CONTAINER_KEYS:
        return False
    if _is_explanation_slot(full_key) or "." in full_key or "[" in full_key:
        return not bool(TECHNICAL_VALUE_RE.fullmatch(clean))
    if _has_cjk(clean) or " " in clean:
        return True
    return False


def _scan_template_and_code_file(
    rel: str,
    ext: str,
    raw_text: str,
    buckets: dict[str, list[dict[str, Any]]],
    seen: set[tuple[str, str, int, str, str]],
    exempt_key_res: list[re.Pattern[str]],
    allowlist_keys: set[str],
    max_cjk_chars: int,
    max_latin_chars: int,
    narration_patterns: list[tuple[str, re.Pattern[str], str]],
    chrome_patterns: list[tuple[str, re.Pattern[str], str]],
    microcopy_patterns: list[tuple[str, re.Pattern[str], str]],
) -> str | None:
    ignored_lines = _extract_inline_ignored_lines(raw_text)
    nl_offsets = _newline_offsets(raw_text)

    markup_text: str | None = None
    code_text: str | None = None
    jsx_braces: dict[int, int] | None = None
    parse_error: str | None = None
    is_jsx = ext in JSX_EXTS

    if ext in {".html", ".htm"}:
        markup_text = _strip_html_comments_preserve_lines(raw_text)
    elif ext == ".vue":
        tmpl_raw, script_raw, vue_err = _extract_vue_sections(raw_text, nl_offsets)
        if vue_err is not None:
            parse_error = vue_err
        markup_text = _strip_html_comments_preserve_lines(tmpl_raw)
        code_text = _strip_js_comments_preserve_lines(script_raw)
    elif ext in JSX_EXTS:
        code_clean, markup_clean, jsx_braces = _strip_and_index_jsx(raw_text)
        markup_text = markup_clean
        code_text = code_clean
    elif ext in CODE_EXTS:
        code_text = _strip_js_comments_preserve_lines(raw_text)

    disclosure_spans: list[tuple[int, int]] = []
    if markup_text is not None:
        markup_lines = markup_text.splitlines()
        tab_window_cache: dict[int, bool] = {}

        def _has_tabs_below(end_line: int) -> bool:
            cached = tab_window_cache.get(end_line)
            if cached is not None:
                return cached
            window = "\n".join(markup_lines[end_line : min(len(markup_lines), end_line + 8)])
            hit = bool(TAB_CONTROL_RE.search(window) or window.lower().count("<button") >= 2)
            tab_window_cache[end_line] = hit
            return hit

        elements, disclosure_spans, markup_err = _scan_markup_tokens(
            markup_text,
            is_jsx=is_jsx,
            brace_match=jsx_braces,
            nl_offsets=nl_offsets,
        )
        if markup_err is not None and parse_error is None:
            parse_error = markup_err

        for elem in elements:
            tag = elem["tag"]
            attrs = elem["attrs"]
            cls = _extract_class_value(attrs)
            line = _offset_to_line(nl_offsets, elem["start"])
            text = _normalize_whitespace(elem["text"])

            if text and line not in ignored_lines:
                is_expl = bool(_is_explanation_slot(cls) or tag.lower() in {"p", "small", "figcaption"})
                _evaluate_text(
                    text=text,
                    rel=rel,
                    line=line,
                    slot_name=f"<{tag}>",
                    is_explanation_slot=is_expl,
                    exempt_budget=False,
                    ignored_lines=ignored_lines,
                    buckets=buckets,
                    seen=seen,
                    max_cjk_chars=max_cjk_chars,
                    max_latin_chars=max_latin_chars,
                    narration_patterns=narration_patterns,
                    chrome_patterns=chrome_patterns,
                    microcopy_patterns=microcopy_patterns,
                )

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
                    end_line = _offset_to_line(nl_offsets, elem["end"])
                    if _has_tabs_below(end_line):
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

            for m_attr in COPY_ATTR_RE.finditer(attrs):
                attr_name = m_attr.group(1)
                val = m_attr.group(2) if m_attr.group(2) is not None else (m_attr.group(3) or "")
                attr_line = _offset_to_line(nl_offsets, elem["start"] + len(tag) + 1 + m_attr.start())
                is_expl = _is_explanation_slot(attr_name)
                _evaluate_text(
                    text=val,
                    rel=rel,
                    line=attr_line,
                    slot_name=attr_name,
                    is_explanation_slot=is_expl,
                    exempt_budget=False,
                    ignored_lines=ignored_lines,
                    buckets=buckets,
                    seen=seen,
                    max_cjk_chars=max_cjk_chars,
                    max_latin_chars=max_latin_chars,
                    narration_patterns=narration_patterns,
                    chrome_patterns=chrome_patterns,
                    microcopy_patterns=microcopy_patterns,
                )
                if attr_line not in ignored_lines and attr_name.lower() in {"subtitle", "description"} and val.strip():
                    end_line = _offset_to_line(nl_offsets, elem["end"])
                    if _has_tabs_below(end_line):
                        _record_finding(
                            buckets,
                            seen,
                            "copy_slot_bloat",
                            rel,
                            attr_line,
                            "subtitle-above-tabs",
                            val.strip(),
                            "Delete subtitle/description prop directly above tabs/filters; controls explain themselves.",
                        )

    if code_text is not None:
        if is_jsx and disclosure_spans:
            code_text = _mask_byte_spans_preserve_lines(code_text, disclosure_spans)
        js_items, js_err = _extract_js_object_strings(code_text, nl_offsets)
        if js_err is not None and parse_error is None:
            parse_error = js_err
        for full_key, val, line in js_items:
            leaf_key = full_key.rsplit(".", 1)[-1].split("[", 1)[0]
            if _is_exempt_key(full_key, exempt_key_res, allowlist_keys):
                continue
            if not _is_likely_ui_js_string(full_key, leaf_key, val):
                continue
            is_expl = _is_explanation_slot(full_key)
            _evaluate_text(
                text=val,
                rel=rel,
                line=line,
                slot_name=full_key,
                is_explanation_slot=is_expl,
                exempt_budget=False,
                ignored_lines=ignored_lines,
                buckets=buckets,
                seen=seen,
                max_cjk_chars=max_cjk_chars,
                max_latin_chars=max_latin_chars,
                narration_patterns=narration_patterns,
                chrome_patterns=chrome_patterns,
                microcopy_patterns=microcopy_patterns,
                key=full_key,
            )

    return parse_error


def _walk_source_files(
    root: Path,
    base_for_rel: Path,
    excludes: list[str],
    walk_errors: list[dict[str, str]],
    prefix: str = "",
) -> list[Path]:
    """Prune IGNORED_DIRS and excluded directories before descending; record remaining read errors."""
    results: list[Path] = []

    def _rel_for(path: Path) -> str:
        if path.is_relative_to(base_for_rel):
            return _normalize_rel_path(path.relative_to(base_for_rel).as_posix()) or "."
        if path.is_relative_to(root):
            sub = path.relative_to(root).as_posix()
            if sub == ".":
                return _normalize_rel_path(prefix or root.name)
            return _normalize_rel_path(f"{prefix}/{sub}" if prefix else sub)
        return _normalize_rel_path(prefix or str(path))

    def _is_dir_excluded(dir_rel: str) -> bool:
        if dir_rel == ".":
            return False
        return _matches_any_glob(dir_rel, excludes) or _matches_any_glob(f"{dir_rel}/", excludes)

    def _on_error(exc: OSError) -> None:
        raw_path = Path(exc.filename) if exc.filename else root
        rel = _rel_for(raw_path)
        if _is_dir_excluded(rel):
            return
        walk_errors.append({"file": rel, "error": str(exc)})

    for dirpath, dirnames, filenames in os.walk(root, onerror=_on_error):
        dp = Path(dirpath)
        kept_dirs: list[str] = []
        for d in sorted(dirnames):
            if d in IGNORED_DIRS:
                continue
            d_rel = _rel_for(dp / d)
            if _is_dir_excluded(d_rel):
                continue
            kept_dirs.append(d)
        dirnames[:] = kept_dirs
        for fname in sorted(filenames):
            results.append(dp / fname)
    return results


def _iter_target_files(
    src_root: Path,
    extra_i18n: list[Path],
    excludes: list[str],
    walk_errors: list[dict[str, str]],
) -> list[tuple[Path, str]]:
    found: dict[Path, str] = {}
    used_prefixes: set[str] = set()

    def _collect(root: Path, base_for_rel: Path, prefix: str = "", explicit_file: bool = False) -> None:
        if root.is_file():
            ext = root.suffix.lower()
            if ext not in SOURCE_EXTS:
                if explicit_file:
                    raise ValueError(
                        f"unsupported --i18n file extension '{ext or '<none>'}' for {root} "
                        f"(supported: {', '.join(sorted(SOURCE_EXTS))})"
                    )
                return
            if root.is_relative_to(base_for_rel):
                rel = _normalize_rel_path(root.relative_to(base_for_rel).as_posix())
            else:
                rel = _normalize_rel_path(prefix or root.name)
            if not _matches_any_glob(rel, excludes):
                found[root.resolve()] = rel
            return

        for path in _walk_source_files(root, base_for_rel, excludes, walk_errors, prefix=prefix):
            ext = path.suffix.lower()
            if ext not in SOURCE_EXTS:
                continue
            if TEST_FILE_RE.search(path.name):
                continue
            if ext == ".json" and (path.name in IGNORED_JSON_NAMES or TSCONFIG_RE.match(path.name)):
                continue
            if path.is_relative_to(base_for_rel):
                rel_posix = path.relative_to(base_for_rel).as_posix()
            else:
                rel_posix = (
                    f"{prefix}/{path.relative_to(root).as_posix()}"
                    if prefix
                    else path.relative_to(root).as_posix()
                )
            rel_posix = _normalize_rel_path(rel_posix)
            if _matches_any_glob(rel_posix, excludes):
                continue
            found[path.resolve()] = rel_posix

    _collect(src_root, src_root)
    resolved_extras = sorted((p.resolve() for p in extra_i18n), key=lambda x: str(x))
    for idx, p in enumerate(resolved_extras, start=1):
        if not p.exists():
            raise FileNotFoundError(f"i18n path not found: {p}")
        if p.is_relative_to(src_root):
            _collect(p, src_root, explicit_file=p.is_file())
            continue
        parent_tag = p.parent.name if p.parent.name else f"extra{idx}"
        base_prefix = f"@i18n/{parent_tag}/{p.name}"
        if base_prefix in used_prefixes:
            base_prefix = f"@i18n/{idx}-{parent_tag}/{p.name}"
        used_prefixes.add(base_prefix)
        _collect(p, src_root, prefix=base_prefix, explicit_file=p.is_file())

    return sorted(found.items(), key=lambda kv: kv[1])


def scan_source(
    src_dir: Path,
    *,
    extra_i18n: list[Path] | None = None,
    excludes: list[str] | None = None,
    config_path: Path | None = None,
) -> dict[str, Any]:
    src_root = src_dir.resolve()
    if not src_root.is_dir():
        raise FileNotFoundError(f"source directory not found: {src_root}")

    cfg = _load_config(src_root, config_path)
    effective_excludes = [
        *DEFAULT_EDITORIAL_EXCLUDES,
        *cfg["exclude"],
        *cfg["allowlist_files"],
        *(excludes or []),
    ]
    exempt_key_res = [
        re.compile(p, re.IGNORECASE)
        for p in (*DEFAULT_EXEMPT_KEY_PATTERNS, *cfg["exempt_key_patterns"])
    ]
    allowlist_keys: set[str] = cfg["allowlist_keys"]
    max_cjk_chars: int = cfg["max_cjk_chars"]
    max_latin_chars: int = cfg["max_latin_chars"]
    narration_patterns = [*UI_NARRATION_PATTERNS, *cfg["extra_narration_patterns"]]
    chrome_patterns = [*REDUNDANT_CHROME_PATTERNS, *cfg["extra_chrome_patterns"]]
    microcopy_patterns = [*MICROCOPY_FRICTION_PATTERNS, *cfg["extra_microcopy_patterns"]]

    buckets: dict[str, list[dict[str, Any]]] = {b: [] for b in ALL_BUCKETS}
    seen: set[tuple[str, str, int, str, str]] = set()
    unreadable_files: list[dict[str, str]] = []
    skipped_large_files: list[str] = []
    scanned_files = 0

    for path, rel in _iter_target_files(src_root, extra_i18n or [], effective_excludes, unreadable_files):
        try:
            size = path.stat().st_size
        except OSError as exc:
            unreadable_files.append({"file": rel, "error": str(exc)})
            continue
        if size > MAX_SCAN_BYTES:
            skipped_large_files.append(rel)
            continue

        try:
            raw_text = path.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError) as exc:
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
                allowlist_keys,
                max_cjk_chars,
                max_latin_chars,
                narration_patterns,
                chrome_patterns,
                microcopy_patterns,
            )
            if err is not None:
                unreadable_files.append({"file": rel, "error": err})
        else:
            err = _scan_template_and_code_file(
                rel,
                ext,
                raw_text,
                buckets,
                seen,
                exempt_key_res,
                allowlist_keys,
                max_cjk_chars,
                max_latin_chars,
                narration_patterns,
                chrome_patterns,
                microcopy_patterns,
            )
            if err is not None:
                unreadable_files.append({"file": rel, "error": err})

    unique_files_by_bucket = {k: sorted({item["file"] for item in v}) for k, v in buckets.items()}
    return {
        "src": str(src_root),
        "config": cfg["config_path"],
        "i18n": sorted(str(Path(p).resolve()) for p in (extra_i18n or [])),
        "exclude": sorted(excludes or []),
        "scanned_files": scanned_files,
        "skipped_large_files": skipped_large_files,
        "unreadable_files": unreadable_files,
        "counts": {k: len(v) for k, v in buckets.items()},
        "unique_file_counts": {k: len(v) for k, v in unique_files_by_bucket.items()},
        "files_by_bucket": unique_files_by_bucket,
        "findings": buckets,
    }


def _ledger_path(run_dir: Path) -> Path:
    return run_dir / "ledger.json"


def _load_ledger(run_dir: Path) -> dict[str, Any]:
    lp = _ledger_path(run_dir)
    if not lp.is_file():
        raise FileNotFoundError(f"ledger not found: {lp} (run `init` first)")
    try:
        data = json.loads(lp.read_text(encoding="utf-8"), parse_constant=_reject_json_constant)
    except (OSError, UnicodeDecodeError, json.JSONDecodeError, ValueError, RecursionError) as exc:
        raise ValueError(f"corrupt ledger JSON at {lp}: {exc}") from exc
    if not isinstance(data, dict) or not isinstance(data.get("files"), dict):
        raise ValueError(f"invalid ledger structure at {lp}: expected JSON object with 'files' map")
    return data


def _save_ledger(run_dir: Path, data: dict[str, Any]) -> None:
    run_dir.mkdir(parents=True, exist_ok=True)
    lp = _ledger_path(run_dir)
    payload = json.dumps(data, indent=2, ensure_ascii=False) + "\n"
    fd, tmp_name = tempfile.mkstemp(prefix=".ledger-", suffix=".tmp", dir=str(run_dir))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(payload)
        os.replace(tmp_name, lp)
    except Exception:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise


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
            config_path=Path(args.config) if args.config else None,
        )
    except (FileNotFoundError, ValueError, OSError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    if args.json:
        print(json.dumps(report, indent=2, ensure_ascii=False))
        return 0

    print(f"Scanned {report['scanned_files']} files under {report['src']}")
    if report["unreadable_files"]:
        print(f"  {'unreadable_files':<24} {len(report['unreadable_files']):>4} file(s)")
    if report["skipped_large_files"]:
        print(f"  {'skipped_large_files':<24} {len(report['skipped_large_files']):>4} file(s)")
    for bucket in ALL_BUCKETS:
        print(
            f"  {bucket:<24} {report['counts'][bucket]:>4} hits across "
            f"{report['unique_file_counts'][bucket]:>3} files"
        )
    if report["unreadable_files"]:
        print(f"\n[unreadable_files] ({len(report['unreadable_files'])} files)")
        for bad in report["unreadable_files"]:
            print(f"  - {bad['file']}: {bad['error']}")
    if report["skipped_large_files"]:
        print(f"\n[skipped_large_files] ({len(report['skipped_large_files'])} files exceeding {MAX_SCAN_BYTES} bytes)")
        for lf in report["skipped_large_files"]:
            print(f"  - {lf}: exceeds {MAX_SCAN_BYTES}-byte scan limit (exclude explicitly if generated)")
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
            config_path=Path(args.config) if args.config else None,
        )
    except (FileNotFoundError, ValueError, OSError) as exc:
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

    failed = bool(blocking_findings or report["unreadable_files"] or report["skipped_large_files"])
    if args.json:
        print(json.dumps(report, indent=2, ensure_ascii=False))
        return 1 if failed else 0

    if not failed:
        print(f"PASS ui-copy-restraint lint ({report['scanned_files']} files scanned, 0 blocking hits)")
        return 0

    print(
        f"FAIL ui-copy-restraint lint ({len(blocking_findings)} blocking hit(s), "
        f"{len(report['unreadable_files'])} unreadable file(s), "
        f"{len(report['skipped_large_files'])} oversized file(s))"
    )
    for bad in report["unreadable_files"]:
        print(f"  [unreadable] {bad['file']}: {bad['error']}")
    for lf in report["skipped_large_files"]:
        print(f"  [skipped-large] {lf}: exceeds {MAX_SCAN_BYTES}-byte limit (exclude explicitly if generated)")
    for item in blocking_findings:
        loc = f"{item['file']}:{item['line']}"
        if item.get("key"):
            loc += f" ({item['key']})"
        print(f"  [{item['bucket']}/{item['rule']}] {loc}: {item['snippet']}")
        print(f"    -> {item['hint']}")
    return 1


def cmd_init(args: argparse.Namespace) -> int:
    run_dir = Path(args.dir).resolve()
    if not args.allow_in_repo and _is_inside_git_repo(run_dir):
        print(
            f"error: run-dir {run_dir} is inside a git repository; pick a path outside the repo "
            "(for example /tmp/ui-copy-restraint-<slug>) or pass --allow-in-repo",
            file=sys.stderr,
        )
        return 2

    lp = _ledger_path(run_dir)
    if lp.exists() and not args.force:
        print(f"error: ledger already exists at {lp} (pass --force to overwrite)", file=sys.stderr)
        return 2

    try:
        report = scan_source(
            Path(args.src),
            extra_i18n=[Path(p) for p in (args.i18n or [])],
            excludes=args.exclude or [],
            config_path=Path(args.config) if args.config else None,
        )
    except (FileNotFoundError, ValueError, OSError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    if report["unreadable_files"] or report["skipped_large_files"]:
        print("error: baseline scan incomplete; fix or exclude unreadable/oversized files before `init`:", file=sys.stderr)
        for bad in report["unreadable_files"]:
            print(f"  [unreadable] {bad['file']}: {bad['error']}", file=sys.stderr)
        for lf in report["skipped_large_files"]:
            print(f"  [skipped-large] {lf}: exceeds {MAX_SCAN_BYTES}-byte limit", file=sys.stderr)
        return 2

    file_buckets: dict[str, list[str]] = {}
    for bucket in TRACKED_BUCKETS:
        for rel in report["files_by_bucket"][bucket]:
            file_buckets.setdefault(rel, []).append(bucket)

    now = _utc_now()
    files_map = {
        rel: {
            "status": "pending",
            "buckets": sorted(b_list),
            "note": "",
            "updated_at": now,
        }
        for rel, b_list in sorted(file_buckets.items())
    }
    ledger = {
        "version": 1,
        "mode": args.mode,
        "src": report["src"],
        "config": report["config"],
        "i18n": report["i18n"],
        "exclude": report["exclude"],
        "created_at": now,
        "updated_at": now,
        "baseline_counts": report["counts"],
        "files": files_map,
    }
    try:
        _save_ledger(run_dir, ledger)
    except OSError as exc:
        print(f"error: failed to write ledger at {lp}: {exc}", file=sys.stderr)
        return 2

    print(f"Initialized ledger at {lp} ({len(files_map)} tracked file(s), mode={args.mode})")
    return 0


def cmd_mark(args: argparse.Namespace) -> int:
    run_dir = Path(args.dir).resolve()
    try:
        ledger = _load_ledger(run_dir)
    except (FileNotFoundError, ValueError, OSError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    if args.status not in VALID_STATUSES:
        print(f"error: invalid status '{args.status}' (expected pending|done|exempt)", file=sys.stderr)
        return 2

    note = (args.note or "").strip()
    if args.status == "exempt" and not note:
        print("error: marking a file `exempt` requires a non-empty --note explaining why", file=sys.stderr)
        return 2

    rel = _normalize_rel_path(args.file)
    if not rel:
        print("error: --file must resolve to a non-empty relative path", file=sys.stderr)
        return 2

    files_map: dict[str, Any] = ledger["files"]
    if rel not in files_map:
        if not args.add:
            print(
                f"error: file '{rel}' is not in ledger (pass --add to register a newly tracked file)",
                file=sys.stderr,
            )
            return 2
        files_map[rel] = {"status": args.status, "buckets": ["manual"], "note": note, "updated_at": _utc_now()}
    else:
        entry = files_map[rel]
        if not isinstance(entry, dict):
            print(f"error: corrupt ledger entry for '{rel}' (expected object)", file=sys.stderr)
            return 2
        entry["status"] = args.status
        if note or args.status != "exempt":
            entry["note"] = note
        entry["updated_at"] = _utc_now()

    ledger["updated_at"] = _utc_now()
    try:
        _save_ledger(run_dir, ledger)
    except OSError as exc:
        print(f"error: failed to save ledger at {_ledger_path(run_dir)}: {exc}", file=sys.stderr)
        return 2

    print(f"Marked {rel} -> {args.status}" + (f" ({note})" if note else ""))
    return 0


def cmd_status(args: argparse.Namespace) -> int:
    run_dir = Path(args.dir).resolve()
    try:
        ledger = _load_ledger(run_dir)
    except (FileNotFoundError, ValueError, OSError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    summary = {"pending": 0, "done": 0, "exempt": 0, "invalid": 0}
    files_map: dict[str, Any] = ledger["files"]
    for entry in files_map.values():
        st = entry.get("status") if isinstance(entry, dict) else None
        if isinstance(st, str) and st in VALID_STATUSES:
            summary[st] += 1
        else:
            summary["invalid"] += 1
    summary["total"] = len(files_map)

    if args.json:
        print(json.dumps({"mode": ledger.get("mode"), "summary": summary, "files": files_map}, indent=2, ensure_ascii=False))
        return 0

    print(
        f"Ledger ({ledger.get('mode', 'strip')}): total={summary['total']} "
        f"done={summary['done']} exempt={summary['exempt']} pending={summary['pending']} invalid={summary['invalid']}"
    )
    for rel, entry in sorted(files_map.items()):
        if not isinstance(entry, dict):
            print(f"  [invalid] {rel} — corrupt entry")
            continue
        raw_st = entry.get("status")
        st = raw_st if isinstance(raw_st, str) and raw_st in VALID_STATUSES else "invalid"
        note = str(entry.get("note") or "")
        suffix = f" — {note}" if note else ""
        print(f"  [{st:<7}] {rel}{suffix}")
    return 0


def _validate_ledger_scope_metadata(ledger: dict[str, Any], lp: Path) -> None:
    if not isinstance(ledger.get("src"), str) or not ledger["src"].strip():
        raise ValueError(f"corrupt ledger metadata at {lp}: missing non-empty `src`")
    if "config" not in ledger or (ledger["config"] is not None and not isinstance(ledger["config"], str)):
        raise ValueError(f"corrupt ledger metadata at {lp}: missing or invalid `config`")
    for list_key in ("i18n", "exclude"):
        val = ledger.get(list_key)
        if not isinstance(val, list) or not all(isinstance(x, str) for x in val):
            raise ValueError(f"corrupt ledger metadata at {lp}: missing or invalid `{list_key}` list")


def cmd_check(args: argparse.Namespace) -> int:
    run_dir = Path(args.dir).resolve()
    try:
        ledger = _load_ledger(run_dir)
        _validate_ledger_scope_metadata(ledger, _ledger_path(run_dir))
        report = scan_source(
            Path(args.src),
            extra_i18n=[Path(p) for p in (args.i18n or [])],
            excludes=args.exclude or [],
            config_path=Path(args.config) if args.config else None,
        )
    except (FileNotFoundError, ValueError, OSError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    scope_mismatches: list[str] = []
    if report["src"] != ledger["src"]:
        scope_mismatches.append(f"--src ({report['src']} != ledger {ledger['src']})")
    if ledger["config"] is not None and report["config"] != ledger["config"]:
        scope_mismatches.append(f"--config ({report['config']} != ledger {ledger['config']})")
    if report["i18n"] != ledger["i18n"]:
        scope_mismatches.append(f"--i18n ({report['i18n']} != ledger {ledger['i18n']})")
    if report["exclude"] != ledger["exclude"]:
        scope_mismatches.append(f"--exclude ({report['exclude']} != ledger {ledger['exclude']})")
    if scope_mismatches:
        print(
            f"error: `check` scope does not match `init` baseline: {'; '.join(scope_mismatches)}",
            file=sys.stderr,
        )
        return 2

    added_config_note = ""
    if ledger["config"] is None and report["config"] is not None:
        added_config_note = f"Note: applying project config added after init ({report['config']})"

    failures: list[str] = []
    for bad in report["unreadable_files"]:
        failures.append(f"unreadable file {bad['file']}: {bad['error']}")
    for lf in report["skipped_large_files"]:
        failures.append(f"oversized file {lf}: exceeds {MAX_SCAN_BYTES}-byte limit (exclude explicitly if generated)")

    files_map: dict[str, Any] = ledger["files"]
    pending: list[str] = []
    invalid: list[str] = []
    missing_exempt_note: list[str] = []
    exempt_files: set[str] = set()

    for rel, entry in sorted(files_map.items()):
        if not isinstance(entry, dict):
            invalid.append(rel)
            continue
        st = entry.get("status")
        if st == "pending":
            pending.append(rel)
        elif st == "exempt":
            exempt_files.add(rel)
            if not str(entry.get("note") or "").strip():
                missing_exempt_note.append(rel)
        elif st != "done":
            invalid.append(rel)

    if pending:
        failures.append(f"pending ledger item(s): {', '.join(pending)}")
    if invalid:
        failures.append(f"invalid ledger item(s): {', '.join(invalid)}")
    if missing_exempt_note:
        failures.append(f"exempt item(s) missing note: {', '.join(missing_exempt_note)}")

    current_tracked_files = {
        rel for bucket in TRACKED_BUCKETS for rel in report["files_by_bucket"][bucket]
    }
    untracked = sorted(current_tracked_files - set(files_map.keys()))
    if untracked:
        failures.append(f"untracked file(s) with copy bloat hits: {', '.join(untracked)}")

    check_buckets = list(TRACKED_BUCKETS)
    if args.strict_microcopy:
        check_buckets.append("microcopy_friction")
    unresolved_by_file: dict[str, list[str]] = {}
    for bucket in check_buckets:
        for item in report["findings"][bucket]:
            rel = item["file"]
            if rel in exempt_files:
                continue
            unresolved_by_file.setdefault(rel, []).append(f"{bucket}/{item['rule']}@L{item['line']}")

    for rel, hits in sorted(unresolved_by_file.items()):
        failures.append(
            f"unresolved hits in {rel}: {', '.join(hits[:5])}"
            + (f" (+{len(hits) - 5} more)" if len(hits) > 5 else "")
        )

    if added_config_note:
        print(added_config_note)
    if failures:
        print(f"FAIL ui-copy-restraint check ({len(failures)} issue(s))")
        for msg in failures:
            print(f"  - {msg}")
        return 1

    print(
        f"PASS ui-copy-restraint check ({len(files_map)} tracked file(s), "
        f"{len(exempt_files)} exempt, 0 unresolved hits)"
    )
    return 0


def cmd_init_config(args: argparse.Namespace) -> int:
    out_path = Path(args.out).resolve()
    if out_path.exists() and not args.force:
        print(f"error: config already exists at {out_path} (pass --force to overwrite)", file=sys.stderr)
        return 2

    starter = {
        "max_cjk_chars": 42,
        "max_latin_chars": 110,
        "exclude": [
            "docs/*",
            "articles/*",
            "*reports*.json",
        ],
        "exempt_key_patterns": [
            r"(?:^|\.)(methodology|tooltip|popover|help)(?:\.|\[|$)",
        ],
        "allowlist_keys": [],
        "allowlist_files": [],
        "extra_narration_patterns": [],
        "extra_chrome_patterns": [],
        "extra_microcopy_patterns": [],
    }
    try:
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(json.dumps(starter, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    except OSError as exc:
        print(f"error: failed to write config at {out_path}: {exc}", file=sys.stderr)
        return 2
    print(f"Wrote starter config to {out_path}")
    return 0


def cmd_snippet(args: argparse.Namespace) -> int:
    verify_cmd = (args.verify_cmd or "").strip()
    if args.lang == "zh":
        lines = [
            "## 界面文案克制",
            "",
            "- **优先删槽位**：卡片与图表默认不放装饰胶囊、副标题、显而易见的列表头（如「参评系统」）和默认直觉方向标签（「越高越好」；仅反直觉的「越低越好」才标）。必须交代的公式或口径收进标题旁 `?` 气泡或链接到方法页。",
            "- **红线 1 — 禁止复述界面**：控件、图表或交互本身已表达的信息禁止写成文字（如「柱状图一览」「点击看详情」「可切换…」紧贴在选项按钮上方）。",
            "- **红线 2 — 删掉仍看得懂就删整个 DOM**：能删的解释文字直接删整个节点与对应多语言键，不缩成一行灰字敷衍。",
            "- **红线 3 — 非文章页不放多行口径/免责说明**：仪表盘、榜单、卡片与表单区域不出现两行以上的解释、公式或路线图声明。",
            "- **短文案纪律**：去掉多余指代和主语，按钮只留动作动词，空状态/报错用中性短语，单句短界面文案末尾不加句号。",
        ]
        if verify_cmd:
            lines.append(f"- **提交前机检**：修改前端或文案后必须运行 `{verify_cmd}` 并通过。")
    else:
        lines = [
            "## UI Copy Restraint",
            "",
            "- **Delete slots before editing words**: Omit decorative eyebrow pills, card subtitles, obvious column labels (e.g., \"Participating systems\"), and default-intuition hints (\"Higher is better\" — only label counter-intuitive \"Lower is better\"). Tuck unavoidable formulas or caveats into a `?` popover beside the title or link to a methodology page.",
            "- **Red Line 1 — Never narrate the UI**: Do not write copy restating what visible controls or charts already show (\"Bar chart overview\", \"Click bar for details\", \"Switch between A, B, C\" right above tabs A/B/C).",
            "- **Red Line 2 — Deletion test**: If removing helper text leaves the screen understandable, delete the entire DOM node and its i18n keys across locales — do not shrink it into faint gray text.",
            "- **Red Line 3 — Surface budget**: Zero multi-line (2+ line) methodology, disclaimer, or roadmap blocks on non-editorial surfaces (dashboards, cards, leaderboards, forms).",
            "- **Microcopy craft**: Strip demonstratives and filler subjects, keep buttons action-only, use terse neutral empty/error states, and drop trailing periods on standalone short UI labels.",
        ]
        if verify_cmd:
            lines.append(f"- **Verify before commit**: Run `{verify_cmd}` after editing UI templates or i18n files.")

    print("\n".join(lines))
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Deterministic UI copy-restraint scanner and gate CLI.")
    sub = parser.add_subparsers(dest="command", required=True)

    def _add_scan_flags(p: argparse.ArgumentParser) -> None:
        p.add_argument("--i18n", action="append", default=[], help="Additional i18n file or directory.")
        p.add_argument("--exclude", action="append", default=[], help="Glob pattern to exclude.")
        p.add_argument("--config", default=None, help="Path to .ui-copy-restraint.json config.")

    p_scan = sub.add_parser("scan", help="Scan frontend source and i18n files for UI copy bloat.")
    p_scan.add_argument("src", help="Frontend source directory to scan.")
    _add_scan_flags(p_scan)
    p_scan.add_argument("--json", action="store_true", help="Output machine-readable JSON.")
    p_scan.set_defaults(func=cmd_scan)

    p_lint = sub.add_parser("lint", help="Fail with exit code 1 if blocking UI copy bloat is found.")
    p_lint.add_argument("src", help="Frontend source directory to lint.")
    _add_scan_flags(p_lint)
    p_lint.add_argument("--strict-slots", action="store_true", help="Treat copy_slot_bloat as blocking.")
    p_lint.add_argument("--strict-microcopy", action="store_true", help="Treat microcopy_friction as blocking.")
    p_lint.add_argument("--json", action="store_true", help="Output machine-readable JSON.")
    p_lint.set_defaults(func=cmd_lint)

    p_init = sub.add_parser("init", help="Initialize outside-repo cleanup ledger from a scan.")
    p_init.add_argument("--dir", required=True, help="Run directory outside the target git repo.")
    p_init.add_argument("--src", required=True, help="Frontend source directory to scan.")
    p_init.add_argument("--mode", choices=("strip", "guard"), default="strip", help="Workflow mode.")
    p_init.add_argument("--allow-in-repo", action="store_true", help="Allow run-dir inside a git repo.")
    p_init.add_argument("--force", action="store_true", help="Overwrite an existing ledger.json.")
    _add_scan_flags(p_init)
    p_init.set_defaults(func=cmd_init)

    p_mark = sub.add_parser("mark", help="Update a file status in ledger.json.")
    p_mark.add_argument("--dir", required=True, help="Run directory containing ledger.json.")
    p_mark.add_argument("--file", required=True, help="Relative file path in ledger.")
    p_mark.add_argument("--status", required=True, choices=("pending", "done", "exempt"), help="Resolution status.")
    p_mark.add_argument("--note", default="", help="Resolution note (required for exempt).")
    p_mark.add_argument("--add", action="store_true", help="Add file to ledger if not already tracked.")
    p_mark.set_defaults(func=cmd_mark)

    p_status = sub.add_parser("status", help="Show ledger progress.")
    p_status.add_argument("--dir", required=True, help="Run directory containing ledger.json.")
    p_status.add_argument("--json", action="store_true", help="Output machine-readable JSON.")
    p_status.set_defaults(func=cmd_status)

    p_check = sub.add_parser("check", help="Enforce zero-skip ledger and blocking copy-restraint gate.")
    p_check.add_argument("--dir", required=True, help="Run directory containing ledger.json.")
    p_check.add_argument("--src", required=True, help="Frontend source directory to re-scan.")
    p_check.add_argument("--strict-microcopy", action="store_true", help="Also fail on microcopy_friction.")
    _add_scan_flags(p_check)
    p_check.set_defaults(func=cmd_check)

    p_cfg = sub.add_parser("init-config", help="Generate starter .ui-copy-restraint.json config.")
    p_cfg.add_argument("--out", required=True, help="Output path for config file.")
    p_cfg.add_argument("--force", action="store_true", help="Overwrite existing config file.")
    p_cfg.set_defaults(func=cmd_init_config)

    p_snip = sub.add_parser("snippet", help="Output copy-ready hard rules block for repo agent instructions.")
    p_snip.add_argument("--format", choices=("agents-md",), default="agents-md", help="Output format.")
    p_snip.add_argument("--lang", choices=("en", "zh"), default="en", help="Language of the rule block.")
    p_snip.add_argument("--verify-cmd", default="", help="Optional lint/verify command to include in the block.")
    p_snip.set_defaults(func=cmd_snippet)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    sys.exit(main())
