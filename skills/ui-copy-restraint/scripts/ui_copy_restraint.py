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
CONFIG_FILENAME = ".ui-copy-restraint.json"
VALID_STATUSES = {"pending", "done", "exempt"}
MAX_SCAN_BYTES = 2 * 1024 * 1024  # 2 MiB guard against accidentally committed minified bundles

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

INLINE_IGNORE_RE = re.compile(r"ui-copy-restraint-ignore\s*:\s*([^\r\n]*)")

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
DISCLOSURE_OPEN_RE = re.compile(
    r"<(?P<tag>Popover|Tooltip|HoverCard|details|article)\b(?P<attrs>[^>]*)>"
    r"|<(?P<divtag>div|section|aside|span)\b(?P<divattrs>[^>]*(?:role\s*=\s*[\"']tooltip[\"']|(?:help|info)-?popover|tooltip-?content)[^>]*)>",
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
TRACKED_BUCKETS = ("ui_narration", "redundant_chrome", "over_budget_ui_copy", "copy_slot_bloat")
DEFAULT_BLOCKING_BUCKETS = ("ui_narration", "redundant_chrome", "over_budget_ui_copy")


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _normalize_rel_path(raw: str) -> str:
    rel = raw.replace("\\", "/")
    while rel.startswith("./"):
        rel = rel[2:]
    return rel.lstrip("/")


def _is_inside_git_repo(path: Path) -> bool:
    cur = path.resolve()
    for candidate in (cur, *cur.parents):
        if (candidate / ".git").exists():
            return True
    return False


def _compile_extra_patterns(items: Any, field_name: str) -> list[tuple[str, re.Pattern[str], str]]:
    if items is None:
        return []
    if not isinstance(items, list):
        raise ValueError(f"config field `{field_name}` must be a list")
    compiled: list[tuple[str, re.Pattern[str], str]] = []
    for idx, entry in enumerate(items):
        if not isinstance(entry, dict) or not isinstance(entry.get("pattern"), str):
            raise ValueError(f"config field `{field_name}[{idx}]` must be an object with string `pattern`")
        rule_id = str(entry.get("id") or f"{field_name}-{idx + 1}")
        hint = str(entry.get("hint") or "Remove or shorten UI copy matching project custom rule.")
        try:
            pat = re.compile(entry["pattern"], re.IGNORECASE)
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
        raw = json.loads(resolved.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError(f"failed to read config {resolved}: {exc}") from exc
    if not isinstance(raw, dict):
        raise ValueError(f"config {resolved} must be a JSON object")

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

    # Validate exempt_key_patterns regexes upfront
    for pat in cfg["exempt_key_patterns"]:
        try:
            re.compile(pat, re.IGNORECASE)
        except re.error as exc:
            raise ValueError(f"invalid regex in `exempt_key_patterns` ({pat}): {exc}") from exc

    return cfg


def _extract_inline_ignored_lines(raw_text: str) -> set[int]:
    """Return 1-based line numbers exempted by `ui-copy-restraint-ignore: <non-empty reason>`."""
    ignored: set[int] = set()
    for idx, line in enumerate(raw_text.splitlines(), start=1):
        m = INLINE_IGNORE_RE.search(line)
        if not m:
            continue
        reason = m.group(1)
        # Strip closing comment delimiters so empty `{/* ui-copy-restraint-ignore: */}` is rejected
        reason = re.sub(r"(?:\*/\s*\}|\*/|-->)\s*$", "", reason).strip()
        if reason:
            ignored.add(idx)
            ignored.add(idx + 1)
    return ignored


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
    """Mask disclosure/editorial regions (Popover, Tooltip, HoverCard, details, article, role=tooltip) preserving newlines."""
    chars = list(text)
    n = len(text)
    pos = 0
    while pos < n:
        m = DISCLOSURE_OPEN_RE.search(text, pos)
        if not m:
            break
        tag = m.group("tag") or m.group("divtag")
        attrs = m.group("attrs") if m.group("tag") is not None else (m.group("divattrs") or "")
        if attrs.rstrip().endswith("/"):
            pos = m.end()
            continue
        start = m.start()
        depth = 1
        cursor = m.end()
        tag_re = re.compile(rf"<(/?){re.escape(tag)}\b([^>]*)>", re.IGNORECASE)
        end_pos = n
        while depth > 0:
            tm = tag_re.search(text, cursor)
            if not tm:
                end_pos = n
                break
            is_close = tm.group(1) == "/"
            is_self = tm.group(2).rstrip().endswith("/")
            if is_close:
                depth -= 1
            elif not is_self:
                depth += 1
            cursor = tm.end()
            if depth == 0:
                end_pos = tm.end()
        for idx in range(start, end_pos):
            if chars[idx] != "\n":
                chars[idx] = " "
        pos = end_pos
    return "".join(chars)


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
    allowlist_keys: set[str],
    max_cjk_chars: int,
    max_latin_chars: int,
    narration_patterns: list[tuple[str, re.Pattern[str], str]],
    chrome_patterns: list[tuple[str, re.Pattern[str], str]],
    microcopy_patterns: list[tuple[str, re.Pattern[str], str]],
) -> str | None:
    try:
        data = json.loads(raw_text)
    except (json.JSONDecodeError, RecursionError) as exc:
        return f"invalid JSON: {exc}"

    raw_lines = raw_text.splitlines()
    for full_key, leaf_key, val in _walk_json_strings(data):
        if _is_exempt_key(full_key, exempt_key_res, allowlist_keys):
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
) -> None:
    ignored_lines = _extract_inline_ignored_lines(raw_text)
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
            if line in ignored_lines:
                continue
            is_expl = bool(EXPLANATION_SLOT_RE.search(cls) or tag.lower() in {"p", "small", "figcaption"})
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
                ignored_lines=ignored_lines,
                buckets=buckets,
                seen=seen,
                max_cjk_chars=max_cjk_chars,
                max_latin_chars=max_latin_chars,
                narration_patterns=narration_patterns,
                chrome_patterns=chrome_patterns,
                microcopy_patterns=microcopy_patterns,
            )
            if line not in ignored_lines and attr_name.lower() in {"subtitle", "description"} and val.strip():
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
                        val.strip(),
                        "Delete subtitle/description prop directly above tabs/filters; controls explain themselves.",
                    )

    if ext in CODE_EXTS:
        for m in JS_PROP_RE.finditer(masked):
            prop_key = m.group(1) or m.group(2) or ""
            val = m.group(3) if m.group(3) is not None else (m.group(4) or "")
            if not prop_key or prop_key in SKIP_JSON_KEYS or _is_exempt_key(prop_key, exempt_key_res, allowlist_keys):
                continue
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
                ignored_lines=ignored_lines,
                buckets=buckets,
                seen=seen,
                max_cjk_chars=max_cjk_chars,
                max_latin_chars=max_latin_chars,
                narration_patterns=narration_patterns,
                chrome_patterns=chrome_patterns,
                microcopy_patterns=microcopy_patterns,
                key=prop_key,
            )


def _iter_target_files(src_root: Path, extra_i18n: list[Path], excludes: list[str]) -> list[tuple[Path, str]]:
    found: dict[Path, str] = {}

    def _collect(root: Path, base_for_rel: Path, prefix: str = "") -> None:
        if root.is_file():
            rel = _normalize_rel_path(prefix or root.name)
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
    used_rels = set(found.values())
    for idx, extra in enumerate(extra_i18n, start=1):
        p = extra.resolve()
        if not p.exists():
            raise FileNotFoundError(f"i18n path not found: {p}")
        if p.is_relative_to(src_root):
            _collect(p, src_root)
            continue
        parent_tag = p.parent.name if p.parent.name else f"extra{idx}"
        base_prefix = f"@i18n/{parent_tag}/{p.name}" if p.is_file() else f"@i18n/{p.name}"
        if base_prefix in used_rels:
            base_prefix = f"@i18n/{idx}-{parent_tag}/{p.name}"
        _collect(p, src_root, prefix=base_prefix)
        used_rels.update(found.values())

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

    for path, rel in _iter_target_files(src_root, extra_i18n or [], effective_excludes):
        try:
            size = path.stat().st_size
        except OSError as exc:
            unreadable_files.append({"file": rel, "error": str(exc)})
            continue
        if size > MAX_SCAN_BYTES:
            skipped_large_files.append(rel)
            continue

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
            _scan_template_and_code_file(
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

    unique_files_by_bucket = {k: sorted({item["file"] for item in v}) for k, v in buckets.items()}
    return {
        "src": str(src_root),
        "config": cfg["config_path"],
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
        data = json.loads(lp.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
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
            config_path=Path(args.config) if args.config else None,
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


def cmd_init(args: argparse.Namespace) -> int:
    run_dir = Path(args.dir).resolve()
    if not args.allow_in_repo and _is_inside_git_repo(run_dir):
        print(
            f"error: run-dir {run_dir} is inside a git repository; pick a path outside the repo "
            "(for example /tmp/ui-copy-restraint-<slug>) or pass --allow-in-repo",
            file=sys.stderr,
        )
        return 2

    try:
        report = scan_source(
            Path(args.src),
            extra_i18n=[Path(p) for p in (args.i18n or [])],
            excludes=args.exclude or [],
            config_path=Path(args.config) if args.config else None,
        )
    except (FileNotFoundError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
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
        "created_at": now,
        "updated_at": now,
        "baseline_counts": report["counts"],
        "files": files_map,
    }
    _save_ledger(run_dir, ledger)
    print(f"Initialized ledger at {_ledger_path(run_dir)} ({len(files_map)} tracked file(s), mode={args.mode})")
    return 0


def cmd_mark(args: argparse.Namespace) -> int:
    run_dir = Path(args.dir).resolve()
    try:
        ledger = _load_ledger(run_dir)
    except (FileNotFoundError, ValueError) as exc:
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
        entry["status"] = args.status
        if note or args.status != "exempt":
            entry["note"] = note
        entry["updated_at"] = _utc_now()

    ledger["updated_at"] = _utc_now()
    _save_ledger(run_dir, ledger)
    print(f"Marked {rel} -> {args.status}" + (f" ({note})" if note else ""))
    return 0


def cmd_status(args: argparse.Namespace) -> int:
    run_dir = Path(args.dir).resolve()
    try:
        ledger = _load_ledger(run_dir)
    except (FileNotFoundError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    summary = {"pending": 0, "done": 0, "exempt": 0, "invalid": 0}
    files_map: dict[str, Any] = ledger["files"]
    for entry in files_map.values():
        st = entry.get("status") if isinstance(entry, dict) else None
        if st in summary:
            summary[st] += 1
        else:
            summary["invalid"] += 1
    summary["total"] = len(files_map)

    if args.json:
        print(json.dumps({"mode": ledger.get("mode"), "summary": summary, "files": files_map}, indent=2, ensure_ascii=False))
        return 0

    print(
        f"Ledger ({ledger.get('mode', 'strip')}): total={summary['total']} "
        f"done={summary['done']} exempt={summary['exempt']} pending={summary['pending']}"
    )
    for rel, entry in sorted(files_map.items()):
        st = entry.get("status", "invalid")
        note = entry.get("note", "")
        suffix = f" — {note}" if note else ""
        print(f"  [{st:<7}] {rel}{suffix}")
    return 0


def cmd_check(args: argparse.Namespace) -> int:
    run_dir = Path(args.dir).resolve()
    try:
        ledger = _load_ledger(run_dir)
        report = scan_source(
            Path(args.src),
            extra_i18n=[Path(p) for p in (args.i18n or [])],
            excludes=args.exclude or [],
            config_path=Path(args.config) if args.config else None,
        )
    except (FileNotFoundError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    failures: list[str] = []
    if report["unreadable_files"]:
        bad = ", ".join(u["file"] for u in report["unreadable_files"])
        failures.append(f"unreadable files: {bad}")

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
        failures.append(f"unresolved hits in {rel}: {', '.join(hits[:5])}" + (f" (+{len(hits) - 5} more)" if len(hits) > 5 else ""))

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
            r"(?:^|\.)(methodology|tooltip|popover|help)(?:\.|$)",
        ],
        "allowlist_keys": [],
        "allowlist_files": [],
        "extra_narration_patterns": [],
        "extra_chrome_patterns": [],
        "extra_microcopy_patterns": [],
    }
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(starter, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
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
