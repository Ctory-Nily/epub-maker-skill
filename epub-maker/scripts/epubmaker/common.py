"""epub-restyle: mechanical scaffolding for the user's EPUB template.

Commands:
  inspect-epub   read a Chinese EPUB and write plan.json + report.md
  inspect-loose  read loose title/author/txt/images and write plan.json + report.md
  confirm        record the user's actual reply for pages/images/extras/naming
  name           preview the output path, then record the user's reply for it
  build          build the templated EPUB (only after all confirmations are recorded)
  verify         verify text identity, links and package structure

Only the Python standard library is required.  The script never rewrites prose:
it copies source text nodes, changes paragraph markup/classes and renames images.
"""

from __future__ import annotations

import argparse

import datetime as _dt

import hashlib

import html

import json

import os

import posixpath

import re

import shutil

import subprocess

import sys

import tempfile

import unicodedata

import uuid

import zipfile

from pathlib import Path

import xml.etree.ElementTree as ET

def local(tag):
    return tag.rsplit("}", 1)[-1]

def clean_ws(s):
    """Collapse only ASCII whitespace; U+3000 (full-width space) is text."""
    return _ASCII_WS.sub(" ", s or "").strip(" \t\r\n\f\v")

_SYMBOL_RULES_CACHE = None

def _is_cjk_char(ch):
    return bool(ch) and (0x3400 <= ord(ch) <= 0x9FFF or 0xF900 <= ord(ch) <= 0xFAFF
                         or 0x3040 <= ord(ch) <= 0x30FF)

def load_symbol_rules():
    """Load the user-editable symbol rule list from config/symbol-rules.json."""
    global _SYMBOL_RULES_CACHE
    if _SYMBOL_RULES_CACHE is None:
        path = Path(__file__).resolve().parents[2] / "config" / "symbol-rules.json"
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            rules = data.get("rules", [])
            if not isinstance(rules, list):
                raise ValueError("rules must be a list")
            _SYMBOL_RULES_CACHE = [r for r in rules if isinstance(r, dict) and r.get("char")]
        except Exception as exc:
            raise PlanError("invalid symbol-rules.json: %s" % exc)
    return _SYMBOL_RULES_CACHE

def apply_symbol_rules(text):
    """Apply only the symbols in the user-editable list; never touch ordinary
    Chinese punctuation. Unknown/context-unsure characters remain unchanged."""
    text = text or ""
    by_char = {}
    for r in load_symbol_rules():
        by_char.setdefault(r["char"], []).append(r)
    out = []
    for i, ch in enumerate(text):
        rules = by_char.get(ch)
        if not rules:
            out.append(ch)
            continue
        prev = text[i - 1] if i else ""
        nxt = text[i + 1] if i + 1 < len(text) else ""
        changed = None
        for r in rules:
            if r.get("action") == "keep":
                continue
            for case in (r.get("replace") or [{"when": r.get("when", "always"), "with": r.get("replacement")}]):
                when = case.get("when", "always")
                ok = (when == "always" or (when == "between_cjk" and _is_cjk_char(prev) and _is_cjk_char(nxt))
                      or (when == "between_digits" and prev.isdigit() and nxt.isdigit()))
                if ok and case.get("with"):
                    changed = case["with"]
                    break
            if changed is not None:
                break
        out.append(changed if changed is not None else ch)
    return "".join(out)

def normalize_body_text(text):
    """Clean layout-only noise in body/afterword text without changing words.

    Full-width digits and ASCII letters become their ordinary ASCII forms,
    leading layout whitespace is removed for summary text. Section/afterword
    text uses normalize_section_text (v13), which keeps all but two leading
    U+3000 indent characters.
    """
    return (text or "").translate(_FULLWIDTH_ALNUM).lstrip(" \u3000").rstrip(" ")

def normalize_section_text(text):
    """Strip at most two leading spaces and all trailing full-width spaces."""
    text = apply_symbol_rules((text or "").translate(_FULLWIDTH_ALNUM)).rstrip(" \u3000")
    n = 0
    while n < 2 and n < len(text) and text[n] == "\u3000":
        n += 1
    return text[n:]

def strip_section_indent(text):
    """Remove at most two leading U+3000 without any other text changes."""
    n = 0
    while n < 2 and n < len(text or "") and text[n] == "\u3000":
        n += 1
    return (text or "")[n:]

def normalize_summary_text(text):
    """Apply the approved mechanical cleanup to summary paragraphs."""
    paragraphs = []
    for line in re.split(r"\r?\n", text or ""):
        cleaned = normalize_body_text(line)
        if cleaned:
            paragraphs.append(cleaned)
    return "\n".join(paragraphs)

def normalize_contents_markup(markup):
    """Clean visible text nodes in contents; preserve every tag and attribute.

    Leading U+3000 is removed and full-width ASCII letters/digits become their
    ASCII forms.  Interior U+3000 is kept so contents labels use the same
    full-width title spacing as the generated heading and NCX.
    """
    parts = re.split(r"(<[^>]+>)", markup or "")
    in_anchor = False
    anchor_text_seen = False
    for i in range(0, len(parts), 2):
        # A contents prototype may split a title into text slots with <br/>
        # or styled <span> elements.  A U+3000 that begins the second slot is
        # still interior title spacing, not indentation of the contents list.
        # Only clean the first text slot of each anchor this way.
        if i and re.match(r"<a\b", parts[i - 1] or "", flags=re.I):
            in_anchor = True
            anchor_text_seen = False
        raw = html.unescape(parts[i])
        if not (in_anchor and anchor_text_seen):
            m = re.match(r"[ \t\r\n\f\v\u3000]*", raw)
            if m:
                raw = m.group(0).replace("\u3000", "") + raw[m.end():]
        raw = raw.translate(_FULLWIDTH_ALNUM)
        parts[i] = esc_text(raw)
        if in_anchor and raw.strip(" \t\r\n\f\v\u3000"):
            anchor_text_seen = True
        if i + 1 < len(parts) and re.match(r"</a\s*>", parts[i + 1] or "", flags=re.I):
            in_anchor = False
    return "".join(parts)

def _unwrap_unclassed_spans(markup):
    """Remove layout-only <span> tags without class, but keep classed spans.

    A classed span may match a CSS effect in the template; its markup is not
    silently dropped. A future per-item confirmation workflow can propose
    explicit edits for those spans.
    """
    parts = re.split(r"(<[^>]+>)", markup or "")
    keep_stack = []
    out = []
    for part in parts:
        m = re.match(r"<(/?)\s*span\b([^>]*)>$", part, flags=re.I | re.S)
        if m:
            closing, attrs = m.group(1), m.group(2)
            if closing:
                keep = keep_stack.pop() if keep_stack else False
            else:
                keep = bool(re.search(r"\bclass\s*=", attrs, flags=re.I))
                keep_stack.append(keep)
            if keep:
                out.append(part)
        else:
            out.append(part)
    return "".join(out)

def normalize_body_inline_html(markup):
    """Unwrap unclassed span tags and normalize text nodes; keep classed spans."""
    markup = _unwrap_unclassed_spans(markup or "")
    parts = re.split(r"(<[^>]+>)", markup)
    texts = []
    for i, part in enumerate(parts):
        if part.startswith("<") and part.endswith(">"):
            continue
        if not part:
            continue
        # inline_html escapes &, < and >. Decode first so entities such as
        # &amp; keep their literal meaning while we rewrite visible text.
        plain = apply_symbol_rules(html.unescape(part).translate(_FULLWIDTH_ALNUM))
        texts.append(i)
        parts[i] = plain
    if texts:
        parts[texts[0]] = strip_section_indent(parts[texts[0]])
        parts[texts[-1]] = parts[texts[-1]].rstrip(" ")
    return "".join(esc_text(p) if i in texts else p for i, p in enumerate(parts))

def normalize_separator_inline_html(markup):
    """Clean a separator paragraph without changing its ornamental symbols.

    Unlike ordinary prose (which keeps all but two leading U+3000), separator
    indentation is layout-only: its outer full-width spaces are all removed.
    Spaces between symbols inside the ornament itself are left intact.
    """
    normalized = normalize_body_inline_html(markup or "")
    parts = re.split(r"(<[^>]+>)", normalized)
    texts = [i for i in range(0, len(parts), 2) if parts[i]]
    if texts:
        parts[texts[0]] = parts[texts[0]].lstrip(" \u3000")
        parts[texts[-1]] = parts[texts[-1]].rstrip(" \u3000")
    return "".join(parts)

def normalize_body_blocks(blocks):
    """Return copies of body blocks with the v8 layout cleanup applied."""
    result = []
    for b in blocks:
        kind = b.get("kind")
        if kind == "image":
            result.append(dict(b))
            continue
        nb = dict(b)
        if kind in ("heading", "para", "subhead", "footnote_def"):
            if kind == "para":
                separator = is_separator_block(b)
                nb["_is_separator"] = separator
                nb["_literal_para"] = not separator
                if separator:
                    # Strip layout indentation/padding, not the ornament's
                    # intentional spacing between symbols.
                    if "text" in b:
                        nb["text"] = normalize_section_text(b.get("text", "")).strip(" \u3000")
                    if "html" in b:
                        nb["html"] = normalize_separator_inline_html(b.get("html") or "")
                    result.append(nb)
                    continue
            if "text" in b:
                nb["text"] = normalize_section_text(b.get("text", ""))
            if "html" in b:
                nb["html"] = normalize_body_inline_html(b.get("html") or "")
        result.append(nb)
    return result

def fullwidth_space_groups(blocks):
    """Group contiguous ordinary paragraphs with leftover U+3000 by source file."""
    groups = []
    current = None
    for index, b in enumerate(blocks):
        if b.get("kind") not in ("para", "footnote_def") or (b.get("kind") == "para" and is_separator_block(b)):
            current = None
            continue
        raw = b.get("text") or b.get("html") or ""
        plain = html.unescape(re.sub(r"<[^>]+>", "", raw))
        if "\u3000\u3000" not in plain:
            current = None
            continue
        source = b.get("_source") or "(来源文件未记录；请核对该段来源)"
        if current is None or current["source"] != source:
            current = {"source": source, "paragraphs": []}
            groups.append(current)
        current["paragraphs"].append({"block_index": index, "text": plain, "line": b.get("_line")})
    return groups

def drop_blank_after_pius1(lines):
    """Remove generated blank paragraphs immediately following a pius1 title."""
    out = []
    for line in lines:
        if out and _PIUS1_LINE_RE.match(out[-1]) and _BLANK_BR_LINE_RE.match(line):
            continue
        out.append(line)
    return out

def drop_blank_around_headings(lines):
    """Final-stage cleanup: no blank-body paragraph immediately touching a
    p.pius1 heading or a Postscript h4 title. Multiple blank runs are removed.
    b.biaoti1/b.biaoti2 are separators, not headings, and stay untouched."""
    def is_title(line):
        return bool(_PIUS1_LINE_RE.match(line or "")
                    or re.match(r"^\s*<h4(?:\s[^>]*)?>.*</h4>\s*$", line or "", re.S))
    out = list(lines)
    drop = set()
    for i, line in enumerate(out):
        if not is_title(line):
            continue
        j = i - 1
        while j >= 0 and _BLANK_BR_LINE_RE.match(out[j]):
            drop.add(j)
            j -= 1
        j = i + 1
        while j < len(out) and _BLANK_BR_LINE_RE.match(out[j]):
            drop.add(j)
            j += 1
    return [line for i, line in enumerate(out) if i not in drop]

def normalize_separator_spacing(lines):
    """Give every classed separator exactly one blank line above and below.

    Source blank paragraphs and the renderer's own surrounding blanks may
    accumulate around a separator.  Collapse that run without touching
    ordinary paragraph spacing elsewhere in the page.
    """
    out = []
    i = 0
    while i < len(lines):
        line = lines[i]
        if _SEPARATOR_LINE_RE.match(line or ""):
            while out and _BLANK_BR_LINE_RE.match(out[-1]):
                out.pop()
            out.append("    <p><br /></p>")
            out.append(line)
            out.append("    <p><br /></p>")
            i += 1
            while i < len(lines) and _BLANK_BR_LINE_RE.match(lines[i]):
                i += 1
            continue
        out.append(line)
        i += 1
    return out

def compact_css(text):
    """Remove empty lines (and trailing whitespace) without changing CSS rules."""
    text = (text or "").replace("\r\n", "\n").replace("\r", "\n")
    return "\n".join(line.rstrip() for line in text.split("\n") if line.strip()).strip("\n") + "\n"

def compact_xhtml_markup(text):
    """Collapse runs of blank lines between tags to one; never alter text lines."""
    text = (text or "").replace("\r\n", "\n").replace("\r", "\n")
    text = _XHTML_EXTRA_BLANKS_RE.sub(lambda m: "\n\n" + m.group(1), text)
    return text.rstrip("\n") + "\n"

def heading_fallback_confirmed(plan):
    record = (plan.get("confirmations") or {}).get(HEADING_FALLBACK_TOPIC)
    return isinstance(record, dict) and bool(str(record.get("user_said") or "").strip())

def esc_text(s):
    return (s or "").replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")

_AMP_ENTITY_RE = re.compile(r"&(?:#[0-9]+|#x[0-9A-Fa-f]+|[A-Za-z][A-Za-z0-9]+);")

def normalize_xml_ampersands(text):
    """v18: emit ASCII & and fullwidth ＆ as &amp; in serialized output.

    Existing character references are kept as-is so a second pass is a no-op.
    This is a serialization rule: XML parsers expose both spellings as "&".
    """
    s = (text or "").replace("＆", "&amp;")
    out = []
    pos = 0
    for m in _AMP_ENTITY_RE.finditer(s):
        out.append(re.sub(r"&(?!#(?:[0-9]+|x[0-9A-Fa-f]+);)", "&amp;", s[pos:m.start()]))
        out.append(m.group(0))
        pos = m.end()
    out.append(re.sub(r"&(?!#(?:[0-9]+|x[0-9A-Fa-f]+);)", "&amp;", s[pos:]))
    return "".join(out)

def esc_attr(s):
    return html.escape(_CTRL.sub("", s or ""), quote=True)

def esc_value(s):
    return html.escape(_CTRL.sub("", s or ""), quote=False)

def linkify_html(markup):
    """Turn bare http(s) URLs in already-escaped inline XHTML into anchors.

    Text nodes outside an existing <a> are linked; existing anchors, markup
    and the visible characters (including trailing punctuation) are kept.
    """
    parts = re.split(r"(<[^>]+>)", markup or "")
    anchor_depth = 0
    out = []
    for part in parts:
        if part.startswith("<"):
            tag = part.lower()
            if re.match(r"<a(?:\s|>)", tag):
                anchor_depth += 1
            elif re.match(r"</a\s*>", tag) and anchor_depth:
                anchor_depth -= 1
            out.append(part)
            continue
        if anchor_depth or "http" not in part.lower():
            out.append(part)
            continue

        def repl(m):
            url, tail = m.group(0), ""
            while url and url[-1] in _URL_TAIL:
                tail = url[-1] + tail
                url = url[:-1]
            if not url or url.lower().endswith("://"):
                return m.group(0)
            return '<a href="%s">%s</a>%s' % (url, url, tail)

        out.append(_URL_RE.sub(repl, part))
    return "".join(out)

def message_rule_text(block):
    """True for a source separator line made only of dash/box-drawing chars."""
    if block.get("kind") not in ("para", "subhead"):
        return False
    t = re.sub(r"\s+", "", block.get("text", ""))
    return len(t) >= 3 and bool(re.fullmatch(r"[─━—–\-_=＝═]+", t))

def message_is_disclaimer(block):
    """Recognize the trailing legal/reading-tip block of a colophon page."""
    if block.get("kind") not in ("para", "subhead"):
        return False
    t = re.sub(r"\s+", "", block.get("text", ""))
    return any(hint in t for hint in _MSG_NOTICE_HINTS)

def message_is_red_notice(block):
    t = re.sub(r"\s+", "", block.get("text", ""))
    return t.startswith("禁止未") and ("转载" in t or "轉載" in t) and ("资源" in t or "資源" in t)

def is_separator_block(block):
    """A paragraph made only of ornamental symbols, whatever symbol it uses.

    Explicit source classes win. A single strong ornament (※, ◆, ★…) is enough;
    lighter dots/dashes/ellipses need at least three visible characters so that
    ordinary dialogue such as a standalone `……` is not treated as a divider.
    """
    if block.get("kind") != "para":
        return False
    # normalize_body_blocks records the verdict made on the ORIGINAL text.
    # Its later whitespace cleanup removes the leading 　 that protected an
    # indented narrative line such as "　　──……"; never re-classify the
    # already-normalized copy as an ornament-only divider.
    if block.get("_literal_para") or block.get("_is_separator"):
        return bool(block.get("_is_separator"))
    cls = block.get("orig_class") or ""
    if re.search(r"(?i)(asterisk|separator|divider|ornament|dinkus|scene[-_ ]?break|\bbiaoti(?:1|2)\b)", cls):
        return True
    # v14: an indented paragraph that happens to consist only of dash/ellipsis
    # marks is an ordinary narrative line (for example "　　──……"), not a
    # scene divider. Keep the explicit-class path above for real dividers.
    if str(block.get("text") or "").startswith((" ", "\u3000", "\t")):
        return False
    text = re.sub(r"\s+", "", block.get("text", ""))
    if not text:
        return False
    if all(ch in _STRONG_SEPARATOR_CHARS or unicodedata.category(ch) == "So" for ch in text):
        return True
    if len(text) >= 3 and all(
            ch in _STRONG_SEPARATOR_CHARS or ch in _LIGHT_SEPARATOR_CHARS
            or unicodedata.category(ch) == "So" for ch in text):
        return True
    return False

def parse_xml(data):
    """Parse XHTML/XML bytes, repairing a few common HTML named entities."""
    try:
        return ET.fromstring(data)
    except ET.ParseError:
        text = data.decode("utf-8", "replace") if isinstance(data, bytes) else data
        named = {
            "nbsp": "160", "mdash": "8212", "ndash": "8211", "hellip": "8230",
            "ldquo": "8220", "rdquo": "8221", "lsquo": "8216", "rsquo": "8217",
            "middot": "183", "times": "215", "copy": "169", "reg": "174",
            "zwj": "8205", "zwnj": "8204", "ensp": "8194", "emsp": "8195",
            "thinsp": "8201",
        }

        def _rep(m):
            return "&" + ("#" + named.get(m.group(1), "32")) + ";"

        # Only replace entities that are not already numeric/XML built-ins.
        text = re.sub(r"&([A-Za-z][A-Za-z0-9]+);", lambda m: _rep(m) if m.group(1) in named else m.group(0), text)
        return ET.fromstring(text.encode("utf-8"))

def child_elems(el, name=None):
    return [c for c in list(el) if name is None or local(c.tag) == name]

def first_child(el, name):
    for c in list(el):
        if local(c.tag) == name:
            return c
    return None

def split_href(base_dir, href):
    """Return (resolved posix path, fragment) for a relative href."""
    href = (href or "").strip()
    frag = ""
    if "#" in href:
        href, frag = href.split("#", 1)
    href = href.split("?", 1)[0]
    from urllib.parse import unquote
    href = unquote(href)
    if not href:
        return None, frag
    joined = posixpath.normpath(posixpath.join(base_dir, href))
    if joined.startswith("./"):
        joined = joined[2:]
    return joined, frag

def ext_of(path):
    return posixpath.splitext(path)[1].lower()

def image_ext(path):
    e = ext_of(path)
    if e == ".jpeg":
        e = ".jpg"
    if e not in (".jpg", ".png", ".gif", ".webp", ".svg", ".bmp"):
        e = ".jpg"
    return e

def media_type_for(path):
    e = ext_of(path)
    return {
        ".xhtml": "application/xhtml+xml", ".html": "application/xhtml+xml",
        ".css": "text/css", ".jpg": "image/jpeg", ".jpeg": "image/jpeg",
        ".png": "image/png", ".gif": "image/gif", ".svg": "image/svg+xml",
        ".webp": "image/webp", ".ttf": "font/ttf", ".otf": "font/otf",
        ".woff": "font/woff", ".woff2": "font/woff2", ".ncx": "application/x-dtbncx+xml",
    }.get(e, "application/octet-stream")

class PlanError(ValueError):
    """The plan has not been confirmed, or cannot be built safely."""

def empty_confirmations():
    """Per-topic user replies are recorded only after the user actually answers."""
    return {topic: None for topic in USER_CONFIRMATION_TOPICS}

def _user_reply(user_said):
    reply = str(user_said or "").strip()
    if not reply:
        raise PlanError("the user's actual reply is required for --user-said; "
                        "do not quote your own question or invent a reply")
    return reply

def missing_user_confirmations(plan):
    records = plan.get("confirmations")
    if not isinstance(records, dict):
        return list(USER_CONFIRMATION_TOPICS)
    missing = []
    for topic in USER_CONFIRMATION_TOPICS:
        record = records.get(topic)
        if not isinstance(record, dict) or not str(record.get("user_said") or "").strip():
            missing.append(topic)
    return missing

def require_user_confirmations(plan):
    missing = missing_user_confirmations(plan)
    if missing:
        hint = ""
        message = (
            "missing user confirmations: %s. Show report.md and the picture previews to the user, "
            "ask for their actual reply and end the turn. Only after they reply run: "
            "confirm <plan> <topics> --user-said \"<the user's actual reply>\" for pages/images/extras/naming/publisher plus optional condition topics when applicable."
            % ", ".join(missing)
        )
        message += hint + " Never fill confirmations with your own question, a guess, or an invented quote."
        raise PlanError(message)

def resolve_against(path, base):
    if not path:
        return path
    p = Path(path)
    if not p.is_absolute():
        p = Path(base) / p
    return str(p.resolve())

SKILL_DIR = Path(__file__).resolve().parent.parent.parent

ASSETS = SKILL_DIR / "assets"

DATA_ROOT_NAME = "_epub-maker-data"

def default_workdir(kind, hint=""):
    """Default work directory under the current conversation workspace."""
    slug = re.sub(r'[\\/:*?"<>|\s]+', "_", str(hint or "task")).strip("._")[:48] or "task"
    stamp = _dt.datetime.now().strftime("%Y%m%d-%H%M%S")
    return Path.cwd() / DATA_ROOT_NAME / kind / (stamp + "-" + slug)

XHTML_LANG = "zh-CN"

EPUB_NS = "http://www.idpf.org/2007/ops"

XLINK_NS = "http://www.w3.org/1999/xlink"

IMAGE_EXTS = (".jpg", ".jpeg", ".png", ".gif", ".webp", ".svg", ".bmp")

WORKDIR_MARKER_NAME = ".epub-maker-workdir.json"

VERIFY_REPORT_NAME = "verify-report.json"

FONT_HELP_TEXT = (
    "本技能不自动识别、选择或下载字体。请用户自己提供原字体文件（放到 fonts_dir）；"
    "默认整份嵌入所提供字体；只有用户明确要求并用 --subset-fonts 构建时才做子集化。"
)

USER_CONFIRMATION_TOPICS = {
    "pages": "页面识别、正文顺序，以及制作信息/简介/副封面的去留",
    "images": "封面及每张图片的角色、顺序和未使用图",
    "extras": "extra_images 每张额外小图的保留、用途或不用",
    "naming": "作者、书名、卷号、可选小标题与命名选项（台版/日翻、简/繁、自制标签、追加特典）",
    "publisher": "content.opf 的 dc:publisher 应填写的内容；有模板时先问是否沿用模板的出版社",
}

HEADING_FALLBACK_TOPIC = "heading_fallback"

OPTIONAL_CONFIRMATION_TOPICS = {
    HEADING_FALLBACK_TOPIC: "源正文没有小标题时，是否允许生成小标题并移除其后的空白段落",
    "trailing_divider_naming": "正文末尾的隔页没有后续 Section 时，确认其 Divider 编号/命名方式",
    "whitespace_layout": "正文普通段落剩余连续多个全角空格的排版方式（先展示给用户确认）",
    "separator_style": "正文隔断符确认；一本书只能使用用户选定的一个 biaoti1/biaoti2 样式",
}

_ASCII_WS = re.compile(r"[ \t\r\n\f\v]+")

_CTRL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f]")

_FULLWIDTH_ALNUM = str.maketrans(
    {chr(0xFF10 + i): chr(0x30 + i) for i in range(10)}
    | {chr(0xFF41 + i): chr(0x61 + i) for i in range(26)}
    | {chr(0xFF21 + i): chr(0x41 + i) for i in range(26)}
)

_SPAN_TAG_RE = re.compile(r"</?span\b[^>]*>", re.I)

_BLANK_BR_HTML_RE = re.compile(r"<br\s*/?>", re.I)

_PIUS1_LINE_RE = re.compile(r'^\s*<p class="pius1">.*</p>\s*$', re.S)

_SEPARATOR_LINE_RE = re.compile(r'^\s*<p\b[^>]*\bclass="[^"]*\bbiaoti(?:1|2)\b[^"]*"[^>]*>.*</p>\s*$', re.S)

_BLANK_BR_LINE_RE = re.compile(r'^\s*<p(?:\s[^>]*)?>\s*(?:<br\s*/?>\s*)+\s*</p>\s*$', re.I | re.S)

_XHTML_EXTRA_BLANKS_RE = re.compile(r"(?<=>)[ \t]*\n(?:[ \t]*\n)+([ \t]*)(?=<)")

_URL_RE = re.compile(r"https?://[^\s<>\"']+", re.I)

_URL_TAIL = ".,;:!?)]}，。；：！？、）】》」』…"

_MSG_NOTICE_HINTS = (
    "本书所用素材", "本書所用素材", "如果喜欢本书", "如果喜歡本書",
    "任何对本书", "任何對本書", "下载后请", "下載後請", "建议使用", "建議使用",
)

_STRONG_SEPARATOR_CHARS = set(
    "＊*✱✲✳✴✵✶✷✸✹✺✻✼✽❇✿❀★☆✦✧✩✪✫✬✭✮✯✰⋆"
    "◇◆◈◉●○◎◍❖※❦❧☙♡♥♠♣♦♪♫＃＠@")

_LIGHT_SEPARATOR_CHARS = set("…⋯‥·•・･-—–―─━＝=~〜～_＿.．+＋")

BLOCK_TAGS = {"p", "h1", "h2", "h3", "h4", "h5", "h6"}

CONTAINER_TAGS = {"div", "section", "article", "main", "blockquote", "figure", "figcaption",
                  "header", "footer", "aside", "li", "ul", "ol", "dl", "dt", "dd", "table",
                  "tbody", "thead", "tfoot", "tr", "td", "th", "body", "center"}

_SKIP_INLINE = {"img", "image", "svg"}

_KEEP_ATTRS = {"id", "class", "style", "title", "lang", "dir", "href", "src", "alt",
               "colspan", "rowspan"}

_NOTE_REF_TOKEN = "\ue000RESTYLE_NOTE_REF:"

_NOTE_REF_END = "\ue001"

_NOTE_REF_RE = re.compile("\ue000RESTYLE_NOTE_REF:(.*?)\u241f(.*?)\ue001", re.S)

FRONT_LABEL_TOKENS = [
    "封面", "扉页", "书名页", "版权", "目录", "内容简介", "内容提要", "作品简介", "作者简介",
    "制作信息", "制作人员", "制作组", "致谢", "credits", "copyright", "titlepage",
    "title page", "contents", "table of contents",
]

POSTSCRIPT_RE = re.compile(r"^\s*(后记|後記|postscript|afterword|あとがき|作者的话|作者的話)\s*$", re.I)

SUMMARY_TITLES = {
    "简介", "簡介", "简介页", "簡介頁", "内容简介", "內容簡介", "内容提要", "內容提要",
    "作品简介", "作品簡介", "故事简介", "故事簡介", "书籍简介", "書籍簡介",
    "本书简介", "本書簡介", "剧情简介", "劇情簡介",
}

MESSAGE_TITLES = {
    "制作信息", "製作信息", "制作信息页", "製作信息頁", "制作人员", "製作人員",
    "制作人员名单", "製作人員名單", "制作组", "製作組", "制作团队", "製作團隊",
    "制作成员", "製作成員", "credits",
}


STYLE_TAG_OPEN = {
    "bold": '<span class="bold">',
    "superscript": "<sup>",
    "uppercase": '<span class="upper">',
}

STYLE_TAG_CLOSE = {"bold": "</span>", "superscript": "</sup>", "uppercase": "</span>"}

JA_BODY_LABEL_RE = re.compile(
    r"(?:第\s*[0-9０-９一二三四五六七八九十百〇零]{1,5}\s*[章話回部幕]|"
    r"プロローグ|エピローグ|序章|終章|番外|幕間|短編|書き下ろし|書き下し|"
    r"interlude|prologue|epilogue|chapter)", re.I)

JA_BACK_LABEL_RE = re.compile(
    r"^(?:あとがき|後書き|後書|後記|まえがき|前書き|序文|謝辞|著者|作者|"
    r"イラスト(?:レーター)?|挿絵|ファンレター|奥付|目次|著者紹介|作者紹介|"
    r"afterword|postscript|colophon|about the author|notice|特典)", re.I)

JA_BACK_PATH_TOKENS = ("afterword", "postscript", "colophon", "author-note", "about-author")

BIG_HEAD_RE = re.compile(
    r"^(?:第\s*[0-9零一二三四五六七八九十百千万两〇]+\s*(?:章|回|卷|部|篇|集|节|话|幕)|"
    r"序章|序言|序幕|楔子|引子|终章|尾声|终幕|后记|後記|番外|特典|附录|附錄|"
    r"Chapter\s+[0-9IVXLCDM]+|Prologue|Epilogue|Afterword)\b", re.I)

SMALL_HEAD_RE = re.compile(r"^(?:[（(][0-9一二三四五六七八九十]+[）)]|[一二三四五六七八九十]+[、．.]|\d{1,2}[、．.])\s*\S")

CONTAINER_XML = ('<?xml version="1.0" encoding="UTF-8"?>\n'
                 '<container version="1.0" xmlns="urn:oasis:names:tc:opendocument:xmlns:container">\n'
                 '    <rootfiles>\n'
                 '        <rootfile full-path="OEBPS/content.opf" media-type="application/oebps-package+xml"/>\n'
                 '   </rootfiles>\n'
                 '</container>\n')
