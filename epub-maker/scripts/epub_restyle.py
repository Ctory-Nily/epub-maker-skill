#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""epub-restyle: mechanical scaffolding for the user's EPUB template.

Commands:
  inspect-epub   read a Chinese EPUB and write plan.json + report.md
  inspect-loose  read loose title/author/txt/images and write plan.json + report.md
  confirm        record the user's actual reply for pages/images/extras/naming
  name           preview the output path, then record the user's reply for it
  build          build the templated EPUB (only after all confirmations are recorded)
  verify         verify text identity, links and package structure
  japanese       record whether the user has a Japanese original; scan its body only
  style-edits    propose text-only layout edits (line break / bold / superscript / uppercase)
  confirm-style  record the user's confirmation for each proposed style edit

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

SKILL_DIR = Path(__file__).resolve().parent.parent
ASSETS = SKILL_DIR / "assets"
XHTML_LANG = "zh-CN"
EPUB_NS = "http://www.idpf.org/2007/ops"
XLINK_NS = "http://www.w3.org/1999/xlink"
IMAGE_EXTS = (".jpg", ".jpeg", ".png", ".gif", ".webp", ".svg", ".bmp")
WORKDIR_MARKER_NAME = ".epub-maker-workdir.json"
VERIFY_REPORT_NAME = "verify-report.json"
FONT_HELP_TEXT = (
    "本技能不自动识别、选择或下载字体。请用户自己提供原字体文件（放到 fonts_dir）；"
    "用户可用 LikeFont（https://www.likefont.com/）辅助识别、"
    "超级字体整合包 XZ（https://pan.acgrip.com/?dir=%E8%B6%85%E7%BA%A7%E5%AD%97%E4%BD%93%E6%95%B4%E5%90%88%E5%8C%85%20XZ）下载查找，"
    "但须自行确认授权；脚本只校验并裁剪用户提供的字体。"
)
USER_CONFIRMATION_TOPICS = {
    "pages": "页面识别、正文顺序，以及制作信息/简介/副封面的去留",
    "images": "封面及每张图片的角色、顺序和未使用图",
    "extras": "后记/特典的内容、去留，以及是否追加特典",
    "naming": "作者、书名、卷号与命名选项（台版/日翻、简/繁、自制标签）",
    "japanese": "是否有日文原档、原档路径，以及是否对照正文样式（没有则明确回答没有）",
}
# Optional topic: only required when a section has no heading in the source.
HEADING_FALLBACK_TOPIC = "heading_fallback"
OPTIONAL_CONFIRMATION_TOPICS = {
    HEADING_FALLBACK_TOPIC: "源正文没有小标题时，是否允许生成小标题并移除其后的空白段落",
}

# ---------------------------------------------------------------------------
# small utilities
# ---------------------------------------------------------------------------

_ASCII_WS = re.compile(r"[ \t\r\n\f\v]+")
_CTRL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f]")


def local(tag):
    return tag.rsplit("}", 1)[-1]


def clean_ws(s):
    """Collapse only ASCII whitespace; U+3000 (full-width space) is text."""
    return _ASCII_WS.sub(" ", s or "").strip(" \t\r\n\f\v")


_FULLWIDTH_ALNUM = str.maketrans(
    {chr(0xFF10 + i): chr(0x30 + i) for i in range(10)}
    | {chr(0xFF41 + i): chr(0x61 + i) for i in range(26)}
    | {chr(0xFF21 + i): chr(0x41 + i) for i in range(26)}
)
_SPAN_TAG_RE = re.compile(r"</?span\b[^>]*>", re.I)
_BLANK_BR_HTML_RE = re.compile(r"<br\s*/?>", re.I)


def normalize_body_text(text):
    """Clean layout-only noise in body/afterword text without changing words.

    Full-width digits and ASCII letters become their ordinary ASCII forms,
    U+3000 becomes an ordinary space, and outer spaces are removed.
    """
    return (text or "").translate(_FULLWIDTH_ALNUM).replace("\u3000", " ").strip(" ")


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

    Leading U+3000 is removed, remaining U+3000 becomes an ASCII space, and
    full-width ASCII letters/digits become their ASCII forms.
    """
    parts = re.split(r"(<[^>]+>)", markup or "")
    for i in range(0, len(parts), 2):
        raw = html.unescape(parts[i])
        m = re.match(r"[ \t\r\n\f\v\u3000]*", raw)
        if m:
            raw = m.group(0).replace("\u3000", "") + raw[m.end():]
        raw = raw.translate(_FULLWIDTH_ALNUM).replace("\u3000", " ")
        parts[i] = esc_text(raw)
    return "".join(parts)


def normalize_body_inline_html(markup):
    """Unwrap span tags and normalize text nodes; keep all other inline markup."""
    markup = _SPAN_TAG_RE.sub("", markup or "")
    parts = re.split(r"(<[^>]+>)", markup)
    texts = []
    for i, part in enumerate(parts):
        if part.startswith("<") and part.endswith(">"):
            continue
        if not part:
            continue
        # inline_html escapes &, < and >. Decode first so entities such as
        # &amp; keep their literal meaning while we rewrite visible text.
        plain = html.unescape(part).translate(_FULLWIDTH_ALNUM).replace("\u3000", " ")
        texts.append(i)
        parts[i] = plain
    if texts:
        parts[texts[0]] = parts[texts[0]].lstrip(" ")
        parts[texts[-1]] = parts[texts[-1]].rstrip(" ")
    return "".join(esc_text(p) if i in texts else p for i, p in enumerate(parts))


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
            if kind == "para" and is_separator_block(b):
                # Preserve the template's decorative star/diamond separator
                # and its intentional full-width spacing.
                result.append(nb)
                continue
            if "text" in b:
                nb["text"] = normalize_body_text(b.get("text", ""))
            if "html" in b:
                nb["html"] = normalize_body_inline_html(b.get("html") or "")
        result.append(nb)
    return result


_PIUS1_LINE_RE = re.compile(r'^\s*<p class="pius1">.*</p>\s*$', re.S)
_BLANK_BR_LINE_RE = re.compile(r'^\s*<p(?:\s[^>]*)?>\s*(?:<br\s*/?>\s*)+\s*</p>\s*$', re.I | re.S)


def drop_blank_after_pius1(lines):
    """Remove generated blank paragraphs immediately following a pius1 title."""
    out = []
    for line in lines:
        if out and _PIUS1_LINE_RE.match(out[-1]) and _BLANK_BR_LINE_RE.match(line):
            continue
        out.append(line)
    return out


def compact_css(text):
    """Remove empty lines (and trailing whitespace) without changing CSS rules."""
    text = (text or "").replace("\r\n", "\n").replace("\r", "\n")
    return "\n".join(line.rstrip() for line in text.split("\n") if line.strip()).strip("\n") + "\n"


_XHTML_EXTRA_BLANKS_RE = re.compile(r"(?<=>)[ \t]*\n(?:[ \t]*\n)+([ \t]*)(?=<)")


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


def esc_attr(s):
    return html.escape(_CTRL.sub("", s or ""), quote=True)


def esc_value(s):
    return html.escape(_CTRL.sub("", s or ""), quote=False)


_URL_RE = re.compile(r"https?://[^\s<>\"']+", re.I)
_URL_TAIL = ".,;:!?)]}，。；：！？、）】》」』…"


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


_MSG_NOTICE_HINTS = (
    "本书所用素材", "本書所用素材", "如果喜欢本书", "如果喜歡本書",
    "任何对本书", "任何對本書", "下载后请", "下載後請", "建议使用", "建議使用",
)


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


_STRONG_SEPARATOR_CHARS = set(
    "＊*✱✲✳✴✵✶✷✸✹✺✻✼✽❇✿❀★☆✦✧✩✪✫✬✭✮✯✰⋆"
    "◇◆◈◉●○◎◍❖※❦❧☙♡♥♠♣♦♪♫＃＠@")
_LIGHT_SEPARATOR_CHARS = set("…⋯‥·•・･-—–―─━＝=~〜～_＿.．+＋")


def is_separator_block(block):
    """A paragraph made only of ornamental symbols, whatever symbol it uses.

    Explicit source classes win. A single strong ornament (※, ◆, ★…) is enough;
    lighter dots/dashes/ellipses need at least three visible characters so that
    ordinary dialogue such as a standalone `……` is not treated as a divider.
    """
    if block.get("kind") != "para":
        return False
    cls = block.get("orig_class") or ""
    if re.search(r"(?i)(asterisk|separator|divider|ornament|dinkus|scene[-_ ]?break)", cls):
        return True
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


def is_title_only_message(blocks, title):
    """A colophon candidate whose whole body is just one book-title line."""
    paras = [b for b in blocks
             if b.get("kind") not in ("image", "heading", "footnote_def")
             and clean_ws(b.get("text", ""))]
    return len(paras) == 1 and bool(title) and canonical(paras[0]["text"]) == canonical(title)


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


# ---------------------------------------------------------------------------
# source access
# ---------------------------------------------------------------------------

class Source:
    def __init__(self, path):
        self.path = Path(path)
        if self.path.is_dir():
            self.zf = None
            root = self.path.resolve()
            self._names = set()
            for p in root.rglob("*"):
                if p.is_file():
                    self._names.add(p.relative_to(root).as_posix())
        else:
            self.zf = zipfile.ZipFile(self.path)
            self._names = set(n for n in self.zf.namelist() if not n.endswith("/"))
        self._names_lower = {n.lower(): n for n in self._names}

    def actual_name(self, name):
        return self._names_lower.get((name or "").lower())

    def has(self, name):
        return (name or "").lower() in self._names_lower

    def read(self, name):
        real = self.actual_name(name)
        if real is None:
            raise FileNotFoundError(name)
        if self.zf is not None:
            return self.zf.read(real)
        return (self.path / real).read_bytes()

    def names(self):
        return list(self._names)

    def close(self):
        if self.zf is not None:
            self.zf.close()


# ---------------------------------------------------------------------------
# OPF / TOC reading
# ---------------------------------------------------------------------------

def find_opf(src):
    if src.has("META-INF/container.xml"):
        root = parse_xml(src.read("META-INF/container.xml"))
        for el in root.iter():
            if local(el.tag) == "rootfile":
                fp = el.get("full-path")
                if fp:
                    return fp
    cands = sorted(n for n in src.names() if n.lower().endswith(".opf"))
    if not cands:
        raise ValueError("No OPF package found in %s" % src.path)
    return cands[0]


def read_package(src):
    opf_path = find_opf(src)
    root = parse_xml(src.read(opf_path))
    base = posixpath.dirname(opf_path)
    metadata_el = first_child(root, "metadata")
    manifest_el = first_child(root, "manifest")
    spine_el = first_child(root, "spine")
    guide_el = first_child(root, "guide")
    md = {"title": "", "creators": [], "language": "", "description": "",
          "identifier": "", "date": "", "publisher": "", "subjects": [],
          "source": "", "rights": ""}
    if metadata_el is not None:
        for c in list(metadata_el):
            name = local(c.tag)
            text = clean_ws("".join(c.itertext()))
            if name == "title" and not md["title"]:
                md["title"] = text
            elif name == "creator" and text:
                md["creators"].append(text)
            elif name == "language" and not md["language"]:
                md["language"] = text
            elif name == "description" and not md["description"]:
                md["description"] = "".join(c.itertext()).strip()
            elif name == "identifier" and text:
                if c.get("id") and c.get("id") == root.get("unique-identifier"):
                    md["identifier"] = text
                elif not md["identifier"] and text.startswith("urn:uuid:"):
                    md["identifier"] = text
                elif not md["identifier"]:
                    md["identifier"] = text
            elif name == "date" and not md["date"]:
                md["date"] = text
            elif name == "publisher" and not md["publisher"]:
                md["publisher"] = text
            elif name == "subject" and text:
                md["subjects"].append(text)
            elif name == "source" and not md["source"]:
                md["source"] = text
            elif name == "rights" and not md["rights"]:
                md["rights"] = text
    md["creator"] = md["creators"][0] if md["creators"] else ""

    meta_pairs = []
    if metadata_el is not None:
        for c in list(metadata_el):
            if local(c.tag) == "meta":
                meta_pairs.append({"name": c.get("name", ""), "content": c.get("content", ""),
                                   "property": c.get("property", ""), "text": clean_ws("".join(c.itertext()))})

    manifest = []
    if manifest_el is not None:
        for it in child_elems(manifest_el, "item"):
            href = it.get("href", "")
            resolved, _ = split_href(base, href)
            manifest.append({
                "id": it.get("id", ""), "href": resolved, "raw_href": href,
                "media_type": it.get("media-type", ""),
                "properties": (it.get("properties", "") or "").split(),
            })
    by_id = {m["id"]: m for m in manifest}

    spine = []
    if spine_el is not None:
        for ref in child_elems(spine_el, "itemref"):
            it = by_id.get(ref.get("idref", ""))
            if it:
                spine.append({"idref": ref.get("idref"), "path": it["href"],
                              "linear": ref.get("linear", "yes") != "no"})

    guide = []
    if guide_el is not None:
        for r in child_elems(guide_el, "reference"):
            p, _ = split_href(base, r.get("href", ""))
            guide.append({"type": r.get("type", ""), "href": p, "title": r.get("title", "")})

    return {"opf_path": opf_path, "base": base, "root": root, "md": md, "meta": meta_pairs,
            "manifest": manifest, "manifest_by_id": by_id, "spine": spine, "guide": guide}


def parse_toc(src, pkg):
    """Return [{'label','path','fragment'}] in document order."""
    entries = []
    nav_item = next((m for m in pkg["manifest"] if "nav" in m["properties"]), None)
    if nav_item and src.has(nav_item["href"]):
        try:
            root = parse_xml(src.read(nav_item["href"]))
            navs = [el for el in root.iter() if local(el.tag) == "nav"]
            target = None
            for n in navs:
                typ = n.get("{%s}type" % EPUB_NS) or n.get("type") or ""
                if "toc" in typ.split():
                    target = n
                    break
            if target is None and navs:
                target = navs[0]
            if target is not None:
                base = posixpath.dirname(nav_item["href"])
                for a in target.iter():
                    if local(a.tag) != "a":
                        continue
                    href = a.get("href")
                    if not href:
                        continue
                    path, frag = split_href(base, href)
                    entries.append({"label": clean_ws("".join(a.itertext())), "path": path, "fragment": frag})
        except Exception:
            entries = []
    if not entries:
        ncx = next((m for m in pkg["manifest"] if m["media_type"] == "application/x-dtbncx+xml" or ext_of(m["href"]) == ".ncx"), None)
        if ncx and src.has(ncx["href"]):
            try:
                root = parse_xml(src.read(ncx["href"]))
                base = posixpath.dirname(ncx["href"])
                for np in root.iter():
                    if local(np.tag).lower() != "navpoint":
                        continue
                    label = ""
                    for d in np.iter():
                        if local(d.tag).lower() == "navlabel":
                            label = clean_ws("".join(d.itertext()))
                            break
                    src_el = None
                    for c in list(np):
                        if local(c.tag).lower() == "content":
                            src_el = c
                            break
                    if src_el is not None and src_el.get("src"):
                        path, frag = split_href(base, src_el.get("src"))
                        entries.append({"label": label, "path": path, "fragment": frag})
            except Exception:
                pass
    return entries


# ---------------------------------------------------------------------------
# XHTML -> template blocks
# ---------------------------------------------------------------------------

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


def epub_type_tokens(el):
    """Values of both `epub:type` (namespaced) and plain `epub:type`/`type`."""
    out = set()
    if el is None:
        return out
    for k, v in el.attrib.items():
        kl = local(k)
        if kl == "type" or kl == "role":
            out.update((v or "").split())
    return out


def is_footnote_ref(el):
    if local(el.tag) != "a":
        return False
    tokens = epub_type_tokens(el)
    return bool(tokens & {"noteref", "doc-noteref"})


def is_footnote_def(el):
    tokens = epub_type_tokens(el)
    return bool(tokens & {"footnote", "endnote", "rearnote", "doc-footnote", "doc-endnote"})


def text_without_noterefs(el):
    """Visible text of el, excluding the marker label inside noteref anchors."""
    out = [el.text or ""]
    for c in list(el):
        if not is_footnote_ref(c):
            out.append(text_without_noterefs(c))
        out.append(c.tail or "")
    return "".join(out)


def footnote_inner_html(el):
    """Inner markup of a footnote definition without its wrapper paragraphs."""
    paragraphs = [c for c in list(el) if local(c.tag) == "p"]
    if paragraphs and all(local(c.tag) in ("p", "br") for c in list(el) if isinstance(c.tag, str)):
        return "<br/>".join(x for x in (inline_html(p) for p in paragraphs) if x)
    return inline_html(el)


def inline_html(el):
    """Serialize the inline content of an element (images are emitted separately)."""
    out = []
    if el.text:
        out.append(esc_text(clean_ws(el.text)))
    for c in list(el):
        tag = local(c.tag)
        if is_footnote_ref(c):
            target = (c.get("href") or "").strip()
            if target.startswith("#"):
                target = target[1:]
            label = inline_html(c)
            if target:
                out.append(_NOTE_REF_TOKEN + target + "\u241f" + label + _NOTE_REF_END)
            else:
                out.append(label)
            if c.tail:
                out.append(esc_text(clean_ws(c.tail)))
            continue
        if tag not in _SKIP_INLINE:
            if tag == "br":
                out.append("<br/>")
            else:
                attrs = []
                for k, v in c.attrib.items():
                    kl = local(k)
                    if kl in _KEEP_ATTRS:
                        if k.startswith("{") and kl in ("lang",):
                            continue
                        attrs.append(' %s="%s"' % (kl, esc_attr(v)))
                inner = inline_html(c)
                out.append("<%s%s>%s</%s>" % (tag, "".join(attrs), inner, tag))
        if c.tail:
            out.append(esc_text(clean_ws(c.tail)))
    return "".join(out).strip(" \t\r\n")


def find_image_refs(el):
    refs = []
    for x in el.iter():
        t = local(x.tag)
        if t == "img":
            src = x.get("src")
        elif t == "image":
            src = x.get("{%s}href" % XLINK_NS) or x.get("href")
        else:
            continue
        if src:
            refs.append(src)
    return refs


def resolve_image(doc_path, src):
    if not src or src.startswith(("data:", "http:", "https:", "//")):
        return None
    base = posixpath.dirname(doc_path)
    p, _ = split_href(base, src)
    return p


def extract_blocks(data, doc_path):
    """Extract a source XHTML document into template-neutral blocks.

    block = {'kind': 'heading'|'para'|'image', 'text': plain text,
             'html': inline XHTML, 'orig_class': src class} or {'kind':'image','src':...}
    """
    root = parse_xml(data)
    body = None
    for el in root.iter():
        if local(el.tag) == "body":
            body = el
            break
    if body is None:
        return []
    blocks = []

    def add_images(el):
        for src in find_image_refs(el):
            p = resolve_image(doc_path, src)
            if p:
                blocks.append({"kind": "image", "src": p})

    def add_text_block(el, tag):
        inner = inline_html(el)
        text = clean_ws(text_without_noterefs(el))
        if inner.strip() or text:
            kind = "heading" if tag in ("h1", "h2", "h3", "h4", "h5", "h6") else "para"
            b = {"kind": kind, "text": text, "html": inner, "orig_class": el.get("class", "")}
            if kind == "heading":
                b["level"] = int(tag[1])
            blocks.append(b)
        add_images(el)

    def has_block_desc(el):
        for x in el.iter():
            if x is el:
                continue
            t = local(x.tag)
            if t in BLOCK_TAGS or t in ("div", "section", "article", "main", "blockquote",
                                        "figure", "figcaption", "header", "footer", "aside",
                                        "ul", "ol", "dl", "table", "center"):
                return True
        return False

    def walk(el):
        for c in list(el):
            t = local(c.tag)
            if is_footnote_def(c):
                fid = c.get("id") or ""
                text = clean_ws("".join(c.itertext()))
                inner = footnote_inner_html(c)
                blocks.append({"kind": "footnote_def", "id": fid, "text": text,
                               "html": inner})
            elif t in BLOCK_TAGS:
                add_text_block(c, t)
            elif t in ("img", "image"):
                add_images(c)
            elif t in ("br", "hr", "script", "style", "title", "meta", "link", "head"):
                continue
            elif t in CONTAINER_TAGS:
                if has_block_desc(c):
                    walk(c)
                else:
                    inner = inline_html(c)
                    text = clean_ws(text_without_noterefs(c))
                    if inner.strip() or text:
                        blocks.append({"kind": "para", "text": text, "html": inner,
                                       "orig_class": c.get("class", "")})
                    add_images(c)
            else:
                # unknown inline-level wrapper
                if has_block_desc(c):
                    walk(c)
                else:
                    inner = inline_html(c)
                    text = clean_ws(text_without_noterefs(c))
                    if inner.strip() or text:
                        blocks.append({"kind": "para", "text": text, "html": inner,
                                       "orig_class": c.get("class", "")})
                    add_images(c)

    walk(body)
    return blocks


def blocks_text(blocks):
    return "".join(b.get("text", "") for b in blocks if b.get("kind") != "image")


def canonical(text):
    return re.sub(r"\s+", "", text or "")


# ---------------------------------------------------------------------------
# inspect-epub
# ---------------------------------------------------------------------------

FRONT_LABEL_TOKENS = [
    "封面", "扉页", "书名页", "版权", "目录", "内容简介", "内容提要", "作品简介", "作者简介",
    "制作信息", "制作人员", "制作组", "致谢", "credits", "copyright", "titlepage",
    "title page", "contents", "table of contents",
]
POSTSCRIPT_RE = re.compile(r"^\s*(后记|後記|postscript|afterword|あとがき|作者的话|作者的話)\s*$", re.I)


def is_front_label(label, path):
    lab = (label or "").strip().lower()
    if lab:
        for tok in FRONT_LABEL_TOKENS:
            if tok in lab:
                return True
    stem = Path(path).stem.lower()
    for tok in ("copyright", "titlepage", "title-page", "credits", "toc", "nav", "cover"):
        if stem == tok or stem.startswith(tok + "_") or stem.startswith(tok + "-"):
            return True
    return False


def is_postscript_label(label):
    return bool(POSTSCRIPT_RE.match((label or "").strip()))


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


def _front_title_key(value):
    """Normalize a short page title for summary / colophon recognition."""
    s = re.sub(r"\s+", "", str(value or "")).lower()
    return s.strip("【】[]「」『』《》〈〉()（）:：-—_·•")


def front_doc_role(label, blocks):
    """Return 'summary' or 'message' for a source preface page, by its actual wording.

    File names are unreliable, so the TOC label and the first few non-image
    blocks (usually the page heading) are checked.  A whole chapter whose
    first paragraph merely mentions one of these words is not matched.
    """
    seen = []
    if label:
        seen.append(label)
    for b in blocks:
        if b.get("kind") != "image":
            seen.append(b.get("text", ""))
        if len(seen) >= 4:
            break
    for raw in seen:
        key = _front_title_key(raw)
        if key in SUMMARY_TITLES:
            return "summary"
        if key in MESSAGE_TITLES:
            return "message"
    return None


def write_json(path, obj):
    Path(path).write_text(json.dumps(obj, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def write_workdir_marker(workdir):
    """Mark a directory created by inspect-*, so cleanup can never target arbitrary folders."""
    write_json(Path(workdir) / WORKDIR_MARKER_NAME,
               {"format": "epub-maker-workdir", "version": 1, "plan": "plan.json"})


def _sha256_file(path):
    digest = hashlib.sha256()
    with Path(path).open("rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _with_font_help(lines):
    """Put the two user-provided font lookup hints right below each font reminder."""
    result = []
    for line in lines:
        result.append(line)
        if line.startswith("6. 所有字体由用户提供") or line.startswith("- **字体**："):
            result.append("   " + FONT_HELP_TEXT)
    return result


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
        if "japanese" in missing:
            hint += (" For japanese, ask whether the user has a Japanese original (and its path if yes), "
                     "then run: japanese <plan> --user-said \"<the user's actual reply>\" "
                     "(add --path <Japanese EPUB> only when the user gave one).")
        message = (
            "missing user confirmations: %s. Show report.md and the picture previews to the user, "
            "ask for their actual reply and end the turn. Only after they reply run: "
            "confirm <plan> <topics> --user-said \"<the user's actual reply>\" for pages/images/extras/naming."
            % ", ".join(missing)
        )
        message += hint + " Never fill confirmations with your own question, a guess, or an invented quote."
        raise PlanError(message)


def record_user_confirmations(plan_path, topics, user_said):
    """Record the user's verbatim reply for the topics that reply actually covered."""
    plan_path = Path(plan_path).resolve()
    reply = _user_reply(user_said)
    allowed_topics = set(USER_CONFIRMATION_TOPICS) | set(OPTIONAL_CONFIRMATION_TOPICS)
    unknown = [topic for topic in topics if topic not in allowed_topics]
    if unknown or not topics:
        raise PlanError("confirmation topics must be one or more of: "
                        + ", ".join(allowed_topics))
    if "japanese" in topics:
        raise PlanError("use the dedicated japanese command to record the answer and any source path: "
                        "japanese <plan> --user-said \"<the user's actual reply>\" "
                        "(add --path <Japanese EPUB> only if the user gave one); "
                        "the generic confirm cannot record the Japanese-original decision")
    plan = json.loads(plan_path.read_text(encoding="utf-8"))
    records = plan.setdefault("confirmations", empty_confirmations())
    if not isinstance(records, dict):
        raise PlanError("plan.confirmations must be an object")
    for topic in topics:
        records[topic] = {"user_said": reply}
    write_json(plan_path, plan)
    print("USER CONFIRMATION RECORDED: " + ", ".join(topics))


def _strip_wrapping_brackets(value):
    s = str(value or "").strip()
    for left, right in (("[", "]"), ("【", "】")):
        if s.startswith(left) and s.endswith(right) and left not in s[1:-1] and right not in s[1:-1]:
            s = s[1:-1].strip()
    return s


def _filename_part(value, field):
    s = _CTRL.sub("", str(value or "")).strip()
    s = re.sub(r'[<>:"/\\|?*]', "_", s)
    s = re.sub(r"[\r\n\t]+", " ", s)
    s = s.strip().rstrip(". ")
    if not s:
        raise PlanError("naming.%s is empty after removing characters not allowed in filenames" % field)
    return s


def compose_epub_filename(naming):
    """Compose the confirmed naming pattern and append the -DSH制作 suffix."""
    if not isinstance(naming, dict):
        raise PlanError("naming must be an object")
    missing = [k for k in ("author", "title", "volume", "edition", "script")
               if naming.get(k) is None or not str(naming.get(k)).strip()]
    if missing:
        raise PlanError("naming is missing: " + ", ".join(missing))
    if not isinstance(naming.get("self_made"), bool) or not isinstance(naming.get("bonus"), bool):
        raise PlanError("naming.self_made and naming.bonus must be booleans")
    edition = str(naming["edition"]).strip()
    script = str(naming["script"]).strip()
    if edition not in ("日翻", "台版"):
        raise PlanError("naming.edition must be 日翻 or 台版")
    if script not in ("简", "繁"):
        raise PlanError("naming.script must be 简 or 繁")
    volume_raw = unicodedata.normalize("NFKC", str(naming["volume"]).strip())
    if not re.fullmatch(r"\d{1,4}", volume_raw):
        raise PlanError("naming.volume must be digits, e.g. 03")
    volume = "%02d" % int(volume_raw) if int(volume_raw) < 100 else str(int(volume_raw))
    label_raw = str(naming.get("label") or "").strip()
    self_made = naming["self_made"]
    if not self_made and label_raw:
        raise PlanError("naming.label must be empty when self_made is false")
    author = _filename_part(_strip_wrapping_brackets(naming["author"]), "author")
    title = _filename_part(naming["title"], "title")
    bonus = "[追加特典]" if naming["bonus"] else ""
    if self_made:
        if label_raw:
            label = _filename_part(label_raw, "label")
            result = "[%s] %s %s [自制] [%s] (%s~%s) %s" % (author, title, volume, script, edition, label, bonus)
        else:
            # The user may ask for the [自制] mark without a source label.
            result = "[%s] %s %s [自制] [%s] (%s) %s" % (author, title, volume, script, edition, bonus)
    else:
        result = "[%s] %s %s [%s] (%s) %s" % (author, title, volume, script, edition, bonus)
    return re.sub(r" +", " ", result).strip() + " -DSH制作.epub"


def propose_naming(title, creators):
    """Prefill naming fields for the agent to confirm with the user."""
    author = _strip_wrapping_brackets(creators[0]) if creators else ""
    clean_title = re.sub(r"\s+", " ", str(title or "")).strip()
    volume = ""
    m = re.search(r"(?:\s+|[-_—–]\s*)(?:第\s*)?([0-9０-９]{1,3})\s*(?:卷|册|冊|集)?\s*$", clean_title)
    if m:
        volume = unicodedata.normalize("NFKC", m.group(1)).zfill(2)
        clean_title = clean_title[:m.start()].rstrip(" -_—–")
    return {"author": author, "title": clean_title, "volume": volume,
            "edition": "", "script": "", "self_made": False, "label": "", "bonus": False}


def display_title_from_naming(naming):
    """The one book title shared by dc:title, NCX docTitle and the filename."""
    title = str((naming or {}).get("title") or "").strip()
    volume = str((naming or {}).get("volume") or "").strip()
    return " ".join(x for x in (title, volume) if x)


def sync_metadata_from_naming(plan):
    """Keep OPF title/creator and the template metadata aligned with naming."""
    naming = plan.get("naming") or {}
    md = plan.setdefault("metadata", {})
    if naming.get("title"):
        md["title"] = display_title_from_naming(naming)
    if naming.get("author"):
        md["creator"] = naming["author"]
        md["creators"] = [naming["author"]]
    md["language"] = XHTML_LANG
    md["subjects"] = ["轻小说"]
    md["rights"] = "制作者：DSH"
    return md


def validate_naming(plan):
    naming = plan.get("naming")
    compose_epub_filename(naming)
    ebook_present = plan.get("ebook") not in (None, "omit")
    if naming["bonus"] != ebook_present:
        raise PlanError("naming.bonus must be %s because the Ebook page is %s"
                        % (str(ebook_present).lower(), "present" if ebook_present else "absent"))
    return naming


def set_output_name(plan_path, output_dir=None, user_said=None):
    """Preview the filename, or record the user's reply for a path already previewed.

    Showing a newly composed path and confirming it cannot happen in one call:
    the user must see FILENAME/OUTPUT before replying.
    """
    plan_path = Path(plan_path).resolve()
    plan = json.loads(plan_path.read_text(encoding="utf-8"))
    if output_dir and user_said is not None:
        raise PlanError("preview the filename first: run name --dir without --user-said, "
                        "show FILENAME/OUTPUT to the user, stop and wait for their reply; "
                        "then run name --user-said \"<their actual reply>\" without --dir")
    if user_said is not None:
        reply = _user_reply(user_said)
        if not plan.get("output") or not plan.get("output_dir"):
            raise PlanError("no filename preview exists: run name --dir first, "
                            "show FILENAME/OUTPUT to the user, wait for their reply, "
                            "then run name --user-said \"<their actual reply>\"")
    validate_naming(plan)
    sync_metadata_from_naming(plan)
    chosen_dir = output_dir or plan.get("output_dir")
    if not chosen_dir:
        raise PlanError("no output directory: pass --dir <directory chosen by the user>")
    if output_dir:
        out_dir = Path(output_dir).expanduser().resolve()
    else:
        out_dir = Path(resolve_against(chosen_dir, plan_path.parent)).resolve()
    if out_dir.exists() and not out_dir.is_dir():
        raise PlanError("output_dir exists but is not a directory: %s" % out_dir)
    name = compose_epub_filename(plan["naming"])
    out_path = (out_dir / name).resolve()
    if user_said is not None:
        if Path(resolve_against(plan["output"], plan_path.parent)).resolve() != out_path:
            plan["output_confirmed"] = False
            plan.pop("output_confirmation", None)
            write_json(plan_path, plan)
            raise PlanError("the filename changed since the preview; "
                            "run name --dir to show the new path and wait for a new user confirmation")
        plan["output_dir"] = str(out_dir)
        plan["output"] = str(out_path)
        plan["output_confirmed"] = True
        plan["output_confirmation"] = {"user_said": reply, "output": str(out_path), "filename": name}
        write_json(plan_path, plan)
        print("FILENAME: " + name)
        print("OUTPUT: " + plan["output"])
        print("OUTPUT CONFIRMED: yes (user reply recorded)")
        return plan
    plan["output_dir"] = str(out_dir)
    plan["output"] = str(out_path.resolve())
    plan["output_confirmed"] = False
    plan.pop("output_confirmation", None)
    write_json(plan_path, plan)
    print("FILENAME: " + name)
    print("OUTPUT: " + plan["output"])
    print("OUTPUT CONFIRMED: no -- show FILENAME and OUTPUT to the user, STOP and wait for their reply; "
          "then run name plan.json --user-said \"<their actual reply>\"")
    return plan


def confirmed_output_path(plan, plan_dir):
    """Return the confirmed output path; refuses to guess a filename or directory."""
    require_user_confirmations(plan)
    require_japanese_decision(plan)
    approved_style_edits(plan)
    state = plan.get("template_confirmations") or {}
    title_rec = state.get("title_mode")
    if plan.get("title_xhtml") != "omit" and (
            not isinstance(title_rec, dict)
            or not str(title_rec.get("user_said") or "").strip()
            or not str(title_rec.get("value") or "").strip()):
        raise PlanError("missing user title decision: title_mode; ask the user whether the title page should "
                        "use the template layout (changing only its text), and confirm every title/subtitle/"
                        "volume/author/illustrator string before running template-title with their actual reply")
    if plan.get("template_clone"):
        font_rec = state.get("font_policy")
        if not isinstance(font_rec, dict) or not str(font_rec.get("user_said") or "").strip() or not str(font_rec.get("value") or "").strip():
            raise PlanError("missing user template decision: font_policy; ask the user which supplied fonts "
                            "to use, then run template-font with their actual reply")
    validate_naming(plan)
    if plan.get("output_confirmed") is not True:
        raise PlanError("output is not confirmed; set naming, run name --dir, ask the user to confirm, "
                        "then run name --user-said \"<the user's actual reply>\" before build")
    if not plan.get("output_dir") or not plan.get("output"):
        raise PlanError("output path is missing; run name --dir first, wait for the user's reply, "
                        "then run name --user-said")
    out_dir = Path(resolve_against(plan["output_dir"], plan_dir))
    expected = (out_dir / compose_epub_filename(plan["naming"])).resolve()
    out_path = Path(resolve_against(plan["output"], plan_dir))
    if out_path != expected:
        raise PlanError("plan.output does not match naming/output_dir; rerun name and confirm again: " + str(expected))
    record = plan.get("output_confirmation")
    if (not isinstance(record, dict) or not str(record.get("user_said") or "").strip()
            or record.get("output") != plan.get("output")
            or record.get("filename") != compose_epub_filename(plan["naming"])):
        raise PlanError("output path was not confirmed by the user: missing or stale output_confirmation record. "
                        "Run name --dir, show FILENAME/OUTPUT to the user, wait for their actual reply, "
                        "then run name --user-said \"<their actual reply>\"")
    if plan.get("mode", "epub") == "epub" and plan.get("source"):
        if out_path == Path(resolve_against(plan["source"], plan_dir)).resolve():
            raise PlanError("refusing to overwrite the source EPUB: " + str(out_path))
    return out_path


# ---------------------------------------------------------------------------
# Optional Japanese original: record the answer, inspect its body only, and
# let the user approve each proposed style change to the Chinese text.
# ---------------------------------------------------------------------------

STYLE_EDIT_TYPES = ("linebreak", "bold", "superscript", "uppercase")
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


def _ja_toc_is_body(entry):
    """True for a Japanese body chapter entry, false for front/back matter."""
    label = clean_ws(entry.get("label", ""))
    stem = Path(entry.get("path", "")).stem.lower()
    if not label or JA_BACK_LABEL_RE.match(label):
        return False
    if any(tok in stem for tok in ("cover", "titlepage", "title-page", "toc", "nav",
                                   "afterword", "postscript", "colophon")):
        return False
    return bool(JA_BODY_LABEL_RE.search(label))


def _ja_is_backmatter_heading(blocks):
    """Spot an afterword/author page by visible heading or first text, not filename."""
    for b in blocks[:5]:
        if b.get("kind") in ("heading", "subhead", "para"):
            if JA_BACK_LABEL_RE.match(clean_ws(b.get("text", ""))):
                return True
    return False


def _ja_visible_text(el):
    """Visible text of an inline element, dropping ruby pronunciation (rt/rp)."""
    out = []
    if local(el.tag) not in ("rt", "rp") and el.text:
        out.append(el.text)
    for c in list(el):
        if local(c.tag) not in ("rt", "rp"):
            out.append(_ja_visible_text(c))
        if c.tail:
            out.append(c.tail)
    return "".join(out)


def _ja_inline_signals(block_html, paragraph_text):
    """Find explicit linebreak/bold/superscript/uppercase markup in one paragraph."""
    found = []
    for match in re.finditer(r"<br\b[^>]*>", block_html or "", re.I):
        before_html, after_html = block_html[:match.start()], block_html[match.end():]
        before = clean_ws(re.sub(r"<[^>]+>", "", before_html))[-24:]
        after = clean_ws(re.sub(r"<[^>]+>", "", after_html))[:24]
        found.append({"type": "linebreak", "context": paragraph_text,
                      "before": before, "after": after})
    if not block_html or "<" not in block_html:
        return found
    try:
        wrapper = ET.fromstring("<ji-root>" + block_html + "</ji-root>")
    except Exception:
        return found

    def walk(el, inherited):
        tag = local(el.tag).lower()
        if tag in ("rt", "rp"):
            return
        classes = set(str(el.get("class") or "").lower().split())
        style = str(el.get("style") or "").lower()
        types = set()
        if (tag in ("b", "strong") or any("bold" in c or c == "strong" for c in classes)
                or re.search(r"font-weight\s*:\s*(?:bold|[6-9]00)\b", style)):
            types.add("bold")
        if (tag == "sup" or any(c in ("sup", "superscript", "super") for c in classes)
                or re.search(r"vertical-align\s*:\s*super\b", style)):
            types.add("superscript")
        if (any(c in ("upper", "uppercase", "text-uppercase") for c in classes)
                or re.search(r"text-transform\s*:\s*uppercase\b", style)):
            types.add("uppercase")
        for kind in sorted(types - inherited):
            text = clean_ws(_ja_visible_text(el))
            if text:
                found.append({"type": kind, "text": text, "context": paragraph_text})
        for c in list(el):
            walk(c, inherited | types)

    for child in list(wrapper):
        walk(child, set())
    return found


def _japanese_inspect_source(source_path):
    """Read a Japanese EPUB's TOC/spine and return body-only style signals."""
    src = Source(source_path)
    pkg = read_package(src)
    toc = parse_toc(src, pkg)
    spine = []
    for ent in pkg["spine"]:
        if ent["linear"] and ent["path"].lower().endswith((".xhtml", ".html", ".htm")):
            if ent["path"] not in spine:
                spine.append(ent["path"])
    body_toc = [e for e in toc if _ja_toc_is_body(e)]
    warnings = []
    sections = []
    signals = []
    unsupported = {"ruby": 0, "tcy": 0, "emphasis": 0, "blank_paragraphs": 0}
    scan_errors = []
    if not body_toc:
        return {"source": str(source_path), "title": pkg["md"].get("title", ""),
                "body_sections": [], "signals": [], "warnings": ["cannot identify a chapter from the Japanese TOC"]}
    toc_map = {}
    for e in body_toc:
        toc_map.setdefault(e["path"], e["label"])
    start_path = next((e["path"] for e in body_toc if e["path"] in spine), None)
    if start_path is None:
        return {"source": str(source_path), "title": pkg["md"].get("title", ""),
                "body_sections": [], "signals": [], "warnings": ["Japanese body TOC pages are not in the spine"]}
    current = None
    in_body = False
    for path in spine:
        if path == start_path:
            in_body = True
        if not in_body:
            continue
        try:
            blocks = extract_blocks(src.read(path), path)
        except Exception as e:
            scan_errors.append("%s: %s" % (path, e))
            continue
        if current is not None and (_ja_is_backmatter_heading(blocks)
                                    or any(tok in Path(path).stem.lower() for tok in JA_BACK_PATH_TOKENS)):
            break
        label = toc_map.get(path)
        if label and (current is None or current["label"] != label):
            current = {"index": len(sections), "label": label, "pages": [], "signals": 0, "blocks": 0}
            sections.append(current)
        if current is None:
            continue
        current["pages"].append(path)
        for bi, b in enumerate(blocks):
            current["blocks"] += 1
            if b.get("kind") != "para":
                continue
            text = b.get("text", "")
            html = b.get("html", "")
            if text.strip():
                for sg in _ja_inline_signals(html, text):
                    sid = "J%04d" % (len(signals) + 1)
                    signal = {"id": sid, "page": path, "block": bi}
                    signal.update(sg)
                    signals.append(signal)
                    current["signals"] += 1
                unsupported["ruby"] += len(re.findall(r"<ruby\b", html, re.I))
                classes = re.findall(r'class="([^"]*)"', html, re.I)
                for cls in classes:
                    toks = set(cls.lower().split())
                    if "tcy" in toks:
                        unsupported["tcy"] += 1
                    if any("sesame" in t or "emphasis" in t for t in toks):
                        unsupported["emphasis"] += 1
            elif re.fullmatch(r"<br\s*/?>", html.strip(), re.I):
                # Japanese books often use an empty paragraph as paragraph spacing.
                # It is not an inline line break at a character offset in Chinese.
                unsupported["blank_paragraphs"] += 1
    src.close()
    if not sections:
        warnings.append("no Japanese body pages were collected; check this source manually")
    if scan_errors:
        warnings.extend("page scan skipped: " + x for x in scan_errors)
    # Report-only block counts (not part of the JSON used for mapping).
    for s in sections:
        s.pop("blocks", None)
    return {"source": str(source_path), "title": pkg["md"].get("title", ""),
            "scope": "only Japanese main-body paragraphs; front/back matter and images are not compared",
            "body_sections": sections, "signals": signals,
            "unsupported_counts": unsupported, "warnings": warnings}


def _japanese_report(data):
    lines = ["# 日文原档正文样式报告（仅作对照参考）", "",
             "- 原档：%s" % data.get("source", ""),
             "- 范围：只识别正文段落里的显式样式。封面、彩页、目录、后记、版权、作者介绍及图片不在对照范围。",
             "- 原则：以下只是日文侧的候选线索，不会自动改动中文；必须逐项定位到中文段落，提出拟改并请用户确认。", ""]
    lines += ["## 识别到的日文正文", "", "| 组 | 日文标题 | 页数 | 可对照样式数 |", "|---|---|---:|---:|"]
    for s in data.get("body_sections", []):
        lines.append("| %d | %s | %d | %d |" % (s["index"], s["label"].replace("|", "\\|"),
                                               len(s["pages"]), s["signals"]))
    signals = data.get("signals", [])
    lines += ["", "## 可对照的显式样式（%d 条）" % len(signals), ""]
    if not signals:
        lines += ["正文中没有发现可在中文里安全复现的换行、加粗、上标或大写标记。",
                  "**不要为了“版面一致”凭空加粗、造换行或改动文字。** 可正常使用现有顺序与段落分隔。", ""]
    else:
        lines += ["这些是日文证据，不是中文修改清单；中文的段落、句序可能不同，需要按语义位置准确对应后再提议。", ""]
        for s in signals:
            lines.append("### %s · %s · %s · block %s" % (s["id"], s["type"], s["page"], s["block"]))
            if s["type"] == "linebreak":
                lines.append("- 换行前：「%s」；换行后：「%s」" % (s.get("before", ""), s.get("after", "")))
            else:
                lines.append("- 日文标记文字：%s" % s.get("text", ""))
            lines.append("- 所在一段（仅供定位）：%s" % s.get("context", ""))
            lines.append("")
    unsupported = data.get("unsupported_counts") or {}
    if any(unsupported.values()):
        lines += ["## 日文专有标记（不自动转嫁）", "",
                  "- 假名注音 ruby：%d；纵中横 tcy：%d；强调点 emphasis：%d。" % (
                      unsupported.get("ruby", 0), unsupported.get("tcy", 0), unsupported.get("emphasis", 0)),
                  "- 独立空段落 %d 个（<p><br/></p>）：这类只是原文的段落留白，不当作句中换行候选，也不自动插入中文。" % (
                      unsupported.get("blank_paragraphs", 0)),
                  "- 这些属于日文注音/日文排版本身，不能翻译或改写中文正文。若用户明确要求某种中文替代，仍须单独提议、逐项确认。", ""]
    if data.get("warnings"):
        lines += ["## 需人工注意", ""] + ["- " + w for w in data["warnings"]] + [""]
    lines += ["## 下一步", "",
              "1. 把候选逐条映射到 plan.json 的正文（`sections[编号]`、`blocks[编号]`）；定位不到就跳过并说明，宁缺毋滥。",
              "2. 写 `style-edits.json` 并运行 `style-edits <plan.json> style-edits.json`。每项都要有 `section`（0 起）、`block`（0 起，含图片/标题的展开块索引）、`type`、目标位置、`reason` 和非空 `ja_ref`。",
              "   - linebreak：`offset`（在该中文段正文的第几个字符前插入 `<br/>`，0 < offset < 字数）",
              "   - bold / superscript / uppercase：`start`、`end`（Python 切片，选中要套样式的文字）",
              "3. **逐项展示**定稿的：原中文短句 + 日文依据 + 改后样子，问用户同意哪些；不得替用户确认。",
              "4. 只给用户明确同意的编号运行 `confirm-style <plan.json> E001 E002 --decision approve --user-said \"<用户原话>\"`；不同意的逐项用 `--decision reject`，也可用 `all` 表示所有待确认项。用户原话必须真实。",
              "5. 只有全部候选都有确认记录，build 才会应用同意项；未确认、已改动、目标失效都会被拒绝。", ""]
    return "\n".join(lines)


def configure_japanese(plan_path, source=None, user_said=None):
    """Record the user's answer about having a Japanese original (and its path)."""
    plan_path = Path(plan_path).resolve()
    reply = _user_reply(user_said)
    plan = json.loads(plan_path.read_text(encoding="utf-8"))
    if source:
        sp = Path(source).expanduser().resolve()
        if not sp.exists():
            raise PlanError("Japanese original not found: %s" % sp)
        jp = {"decision": "yes", "source": str(sp), "user_said": reply, "edits": []}
    else:
        jp = {"decision": "none", "source": None, "user_said": reply, "edits": []}
    plan["japanese"] = jp
    records = plan.setdefault("confirmations", empty_confirmations())
    records["japanese"] = {"user_said": reply}
    write_json(plan_path, plan)
    if source:
        print("JAPANESE ORIGINAL: YES -> " + jp["source"])
    else:
        print("JAPANESE ORIGINAL: NO (user reply recorded)")
    print("USER CONFIRMATION RECORDED: japanese -- now run inspect-japanese <plan> to read its body-only style report")
    return plan


def require_japanese_decision(plan):
    """Return the recorded Japanese original path, or None when the user has none."""
    record = (plan.get("confirmations") or {}).get("japanese")
    jp = plan.get("japanese")
    if not isinstance(record, dict) or not str(record.get("user_said") or "").strip():
        missing_user_confirmations(plan)
        raise PlanError("missing user confirmation for japanese: ask whether the user has the Japanese original")
    if not isinstance(jp, dict) or not str(jp.get("user_said") or "").strip():
        raise PlanError("japanese answer is not recorded: run japanese <plan> --user-said \"<user's actual reply>\" "
                        "(add --path <Japanese EPUB> only if the user gave one); never use the generic confirm for this decision")
    if jp.get("user_said") != record.get("user_said"):
        raise PlanError("japanese answer changed since it was recorded; run japanese again with the user's actual reply")
    if jp.get("decision") == "none":
        if jp.get("edits"):
            raise PlanError("style edits exist but the recorded Japanese answer is none")
        return None
    if jp.get("decision") != "yes" or not jp.get("source"):
        raise PlanError("japanese.decision must be yes with a source path, or none")
    sp = Path(jp["source"])
    if not sp.exists():
        raise PlanError("Japanese original not found: %s" % sp)
    return sp


def inspect_japanese(plan_path):
    plan_path = Path(plan_path).resolve()
    plan = json.loads(plan_path.read_text(encoding="utf-8"))
    sp = require_japanese_decision(plan)
    if sp is None:
        print("JAPANESE ORIGINAL: none recorded; no Japanese comparison is performed.")
        return None
    data = _japanese_inspect_source(sp)
    outdir = plan_path.parent
    write_json(outdir / "japanese-signals.json", data)
    report = _japanese_report(data)
    (outdir / "japanese-report.md").write_text(report, encoding="utf-8")
    counts = {}
    for s in data.get("signals", []):
        counts[s["type"]] = counts.get(s["type"], 0) + 1
    print("JAPANESE INSPECT OK: " + report.splitlines()[0])
    print("body groups: %d; body pages: %d; style signals: %s" % (
        len(data.get("body_sections", [])),
        sum(len(x["pages"]) for x in data.get("body_sections", [])),
        ", ".join("%s=%d" % (k, counts.get(k, 0)) for k in STYLE_EDIT_TYPES)))
    print("Report: " + str(outdir / "japanese-report.md"))
    print("STOP: show the candidate evidence to the user. Do not change the Chinese text without the user's "
          "confirmation of each proposed edit; style-edits only proposes.")
    return data


def _style_target_blocks(plan, plan_dir, section_index):
    """Blocks in the same flattened order as build_from_plan, for edit targeting."""
    specs = [s for s in plan.get("sections", []) if isinstance(s, dict) and not s.get("omit")]
    if not 0 <= section_index < len(specs):
        raise PlanError("style edit section index out of range: %d (0-based among non-omitted sections)" % section_index)
    s = specs[section_index]
    if plan.get("mode", "epub") == "loose":
        blocks = load_blocks_for(s, plan_dir)
        return normalize_body_blocks(blocks if blocks is not None else s.get("blocks", []))
    src = Source(resolve_against(plan["source"], plan_dir))
    try:
        blocks = []
        for it in s.get("items", []):
            if it.get("type") == "image":
                blocks.append({"kind": "image", "src": it.get("source")})
            elif it.get("type") == "text":
                blocks.extend(extract_blocks(src.read(it["source"]), it["source"]))
            elif it.get("type") == "blocks":
                blocks.extend(it.get("blocks", []))
        return normalize_body_blocks(blocks)
    finally:
        src.close()


def _style_target(plan, plan_dir, section_index, block_index, cache):
    key = (section_index,)
    if key not in cache:
        cache[key] = _style_target_blocks(plan, plan_dir, section_index)
    blocks = cache[key]
    if not 0 <= block_index < len(blocks):
        raise PlanError("style edit block index out of range: sections[%d] block %d (0-based)"
                        % (section_index, block_index))
    b = blocks[block_index]
    if b.get("kind") != "para":
        raise PlanError("style edit target must be a paragraph (kind=para): sections[%d] block %d is %s"
                        % (section_index, block_index, b.get("kind")))
    text = b.get("text", "")
    if not text.strip():
        raise PlanError("style edit target paragraph is empty: sections[%d] block %d" % (section_index, block_index))
    if b.get("html") != esc_text(text):
        raise PlanError("style edit target contains inline markup; only plain paragraphs are supported: "
                        "sections[%d] block %d" % (section_index, block_index))
    return text


def _style_edit_fingerprint(edit):
    basis = {k: edit.get(k) for k in ("section", "block", "type", "offset", "start", "end",
                                      "original", "target_sha256", "ja_ref")}
    raw = json.dumps(basis, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _style_edits_conflict(a, b):
    """Whether two proposed edits touch the same paragraph characters."""
    if a.get("section") != b.get("section") or a.get("block") != b.get("block"):
        return False

    def is_break(edit):
        return edit.get("type") == "linebreak"

    if is_break(a) and is_break(b):
        return a["offset"] == b["offset"]
    if is_break(a) or is_break(b):
        point, span = (a, b) if is_break(a) else (b, a)
        return span["start"] <= point["offset"] <= span["end"]
    return a["start"] < b["end"] and b["start"] < a["end"]


def _style_edit_validated(edit, section_index, block_index, text):
    """Check one raw edit definition against a Chinese paragraph and return display details."""
    typ = edit.get("type")
    if typ not in STYLE_EDIT_TYPES:
        raise PlanError("style edit type must be one of: " + ", ".join(STYLE_EDIT_TYPES))
    if not str(edit.get("reason") or "").strip() or not str(edit.get("ja_ref") or "").strip():
        raise PlanError("each style edit needs nonempty reason (why) and ja_ref (the Japanese evidence)")
    details = {"original": None, "before": None, "after": None}
    def _int_field(name):
        v = edit.get(name)
        if isinstance(v, bool) or not isinstance(v, int):
            raise PlanError("style edit %s must be an integer offset into the target Chinese paragraph" % name)
        return v
    if typ == "linebreak":
        off = _int_field("offset")
        if not 0 < off < len(text):
            raise PlanError("linebreak offset must satisfy 0 < offset < paragraph length (%d); got %d" % (len(text), off))
        details["before"] = text[max(0, off - 24):off]
        details["after"] = text[off:off + 24]
    else:
        start, end = _int_field("start"), _int_field("end")
        if not (0 <= start < end <= len(text)):
            raise PlanError("style edit range must satisfy 0 <= start < end <= paragraph length (%d); got %s..%s"
                            % (len(text), start, end))
        details["original"] = text[start:end]
    return details


def propose_style_edits(plan_path, edits_path):
    """Validate a proposed list of text-only layout edits and store it as pending."""
    plan_path = Path(plan_path).resolve()
    plan = json.loads(plan_path.read_text(encoding="utf-8"))
    sp = require_japanese_decision(plan)
    if sp is None:
        raise PlanError("the recorded Japanese answer is none; no style comparison can be proposed")
    raw = json.loads(Path(edits_path).read_text(encoding="utf-8"))
    if isinstance(raw, dict):
        raw = raw.get("edits")
    if not isinstance(raw, list):
        raise PlanError("style edits file must be a JSON list, or {edits: [...]}")
    out = []
    cache = {}
    spans_by_target = {}
    breaks_by_target = set()
    for i, e in enumerate(raw):
        if not isinstance(e, dict):
            raise PlanError("style edit #%d must be an object" % (i + 1))
        sec, blk = e.get("section"), e.get("block")
        if any(isinstance(v, bool) or not isinstance(v, int) for v in (sec, blk)):
            raise PlanError("style edit #%d needs integer section and block indices" % (i + 1))
        try:
            text = _style_target(plan, plan_path.parent, sec, blk, cache)
            details = _style_edit_validated(e, sec, blk, text)
        except PlanError as ex:
            raise PlanError("style edit #%d: %s" % (i + 1, ex))
        own = {"id": "E%03d" % (i + 1), "section": sec, "block": blk, "type": e["type"],
               "reason": str(e["reason"]).strip(), "ja_ref": str(e["ja_ref"]).strip(),
               "target_sha256": hashlib.sha256(text.encode("utf-8")).hexdigest(),
               "status": "pending"}
        if e["type"] == "linebreak":
            own["offset"] = e["offset"]
            own.update({k: details[k] for k in ("before", "after")})
            key = (sec, blk, e["offset"])
            if key in breaks_by_target:
                raise PlanError("style edit #%d duplicates a linebreak at the same offset" % (i + 1))
            breaks_by_target.add(key)
        else:
            own["start"], own["end"] = e["start"], e["end"]
            own["original"] = details["original"]
            spans_by_target.setdefault((sec, blk), []).append((e["start"], e["end"], own["id"]))
        own["fingerprint"] = _style_edit_fingerprint(own)
        out.append(own)
    for (sec, blk), spans in spans_by_target.items():
        spans.sort()
        for a, b in zip(spans, spans[1:]):
            if b[0] < a[1]:
                raise PlanError("style edits %s and %s overlap in sections[%d] block %d; propose non-overlapping ranges"
                                % (a[2], b[2], sec, blk))
    existing = (plan.get("japanese") or {}).get("edits") or []
    for old in existing:
        for new in out:
            if _style_edits_conflict(old, new):
                raise PlanError("style edit %s overlaps existing %s in sections[%s] block %s; the existing "
                                "proposal and any confirmation were not changed. Propose a non-overlapping target "
                                "or keep the existing proposal." % (new["id"], old.get("id", "?"),
                                                                    new["section"], new["block"]))
    # Replacing the proposal always invalidates all older confirmations.
    plan.setdefault("japanese", {})["edits"] = out
    write_json(plan_path, plan)
    print("STYLE EDITS PROPOSED: %d pending; none applied yet." % len(out))
    for e in out:
        if e["type"] == "linebreak":
            print("  %s linebreak sections[%d] block %d offset %d: before『%s』after『%s』 | reason: %s | ja_ref: %s"
                  % (e["id"], e["section"], e["block"], e["offset"], e["before"], e["after"], e["reason"], e["ja_ref"]))
        else:
            print("  %s %s sections[%d] block %d [%d:%d]『%s』 | reason: %s | ja_ref: %s"
                  % (e["id"], e["type"], e["section"], e["block"], e["start"], e["end"], e["original"], e["reason"], e["ja_ref"]))
    print("STOP: show every proposed original/change and reason to the user; ask which ones they approve. "
          "Do not run confirm-style or build until they actually reply.")
    return out


def confirm_style_edits(plan_path, edit_ids, decision, user_said):
    """Record the user's explicit approve/reject reply for proposed edits."""
    if decision not in ("approve", "reject"):
        raise PlanError("--decision must be approve or reject")
    plan_path = Path(plan_path).resolve()
    reply = _user_reply(user_said)
    plan = json.loads(plan_path.read_text(encoding="utf-8"))
    edits = (plan.get("japanese") or {}).get("edits") or []
    if not edits:
        raise PlanError("no style edits are proposed; run style-edits first")
    if edit_ids == ["all"]:
        selected = [e for e in edits if e.get("status") == "pending"]
        if not selected:
            raise PlanError("no pending style edits to confirm")
    else:
        by_id = {e["id"]: e for e in edits}
        selected = []
        for eid in edit_ids:
            if eid not in by_id:
                raise PlanError("unknown style edit id: %s" % eid)
            if by_id[eid].get("status") != "pending":
                raise PlanError("style edit %s was already recorded; rerun style-edits if the proposal changed" % eid)
            selected.append(by_id[eid])
    for e in selected:
        if e.get("fingerprint") != _style_edit_fingerprint(e):
            raise PlanError("style edit %s changed after proposal; rerun style-edits and ask again" % e["id"])
        e["status"] = "approved" if decision == "approve" else "rejected"
        e["confirmation"] = {"user_said": reply, "decision": decision, "fingerprint": e["fingerprint"]}
    write_json(plan_path, plan)
    print("STYLE CONFIRMATION RECORDED: " + ", ".join("%s=%s" % (e["id"], e["status"]) for e in selected))
    print("Only edits marked approved are applied by build.")
    return selected


def approved_style_edits(plan):
    """Validate confirmations/fingerprints and return approved edits only."""
    jp = plan.get("japanese") or {}
    edits = jp.get("edits") or []
    if not isinstance(edits, list):
        raise PlanError("japanese.edits must be a list")
    if edits and jp.get("decision") != "yes":
        raise PlanError("japanese.edits exist but japanese.decision is not yes")
    pending = []
    approved = []
    for e in edits:
        if e.get("status") not in ("approved", "rejected"):
            pending.append(e.get("id", "?"))
            continue
        fp = _style_edit_fingerprint(e)
        rec = e.get("confirmation") or {}
        if (e.get("fingerprint") != fp or rec.get("fingerprint") != fp
                or not str(rec.get("user_said") or "").strip()
                or rec.get("decision") not in ("approve", "reject")
                or (e.get("status") == "approved") != (rec.get("decision") == "approve")):
            raise PlanError("style edit %s confirmation is stale or malformed; show it again and reconfirm" % e.get("id"))
        if e.get("status") == "approved":
            approved.append(e)
    if pending:
        raise PlanError("style edits not confirmed by the user: %s. Show the original, change and reason to the user; "
                        "run confirm-style <plan> <EDIT_IDS> --decision approve|reject --user-said \"<their actual reply>\" "
                        "before build. Do not confirm on the user's behalf." % ", ".join(map(str, pending)))
    return approved


def _markup_with_breaks(text, breaks, start, end):
    out = []
    for i in range(start, end):
        if i in breaks:
            out.append("<br/>")
        out.append(esc_text(text[i]))
    return "".join(out)


def apply_style_edits_to_blocks(blocks, edits, section_index):
    """Apply only approved edits to paragraph html; prose and block.text stay intact."""
    if not edits:
        return blocks
    grouped = {}
    for e in edits:
        grouped.setdefault(e["block"], []).append(e)
    for bi, be in grouped.items():
        if not 0 <= bi < len(blocks):
            raise PlanError("approved style edit target vanished: sections[%d] block %d" % (section_index, bi))
        b = blocks[bi]
        text = b.get("text", "")
        if b.get("kind") != "para" or b.get("html") != esc_text(text):
            raise PlanError("approved style edit target is no longer a plain paragraph: sections[%d] block %d" % (section_index, bi))
        if any(hashlib.sha256(text.encode("utf-8")).hexdigest() != e.get("target_sha256") for e in be):
            raise PlanError("Chinese paragraph changed after style confirmation: sections[%d] block %d; rerun style-edits and ask again" % (section_index, bi))
        spans = sorted((e for e in be if e["type"] != "linebreak"), key=lambda x: x["start"])
        breaks = {e["offset"] for e in be if e["type"] == "linebreak"}
        for e in be:
            _style_edit_validated(e, section_index, bi, text)
        for a, b in zip(spans, spans[1:]):
            if b["start"] < a["end"]:
                raise PlanError("approved style edit ranges overlap: sections[%d] block %d" % (section_index, bi))
        out = []
        pos = 0
        for e in spans:
            out.append(_markup_with_breaks(text, breaks, pos, e["start"]))
            inner = _markup_with_breaks(text, breaks, e["start"], e["end"])
            out.append(STYLE_TAG_OPEN[e["type"]] + inner + STYLE_TAG_CLOSE[e["type"]])
            pos = e["end"]
        out.append(_markup_with_breaks(text, breaks, pos, len(text)))
        b["html"] = "".join(out)
    return blocks


def inspect_epub(source, workdir):
    workdir = Path(workdir)
    workdir.mkdir(parents=True, exist_ok=True)
    src = Source(source)
    pkg = read_package(src)
    md = pkg["md"]
    toc = parse_toc(src, pkg)
    nav_paths = {m["href"] for m in pkg["manifest"] if "nav" in m["properties"] and m["href"]}

    docs = {}
    spine_paths = []
    for ent in pkg["spine"]:
        if not ent["linear"]:
            continue
        p = ent["path"]
        if p in spine_paths:
            continue
        spine_paths.append(p)
        if not p.lower().endswith((".xhtml", ".html", ".htm")):
            docs[p] = {"error": "not an XHTML spine item", "blocks": [], "has_text": False}
            continue
        try:
            blocks = extract_blocks(src.read(p), p)
            text = blocks_text(blocks)
            docs[p] = {"blocks": blocks, "has_text": bool(text.strip()), "text": text, "error": None}
        except Exception as e:
            docs[p] = {"error": "%s: %s" % (type(e).__name__, e), "blocks": [], "has_text": False, "text": ""}

    label_by_path = {}
    for e in toc:
        if e.get("path") and e["label"]:
            label_by_path.setdefault(e["path"], e["label"])

    # ---- cover candidate -------------------------------------------------
    cover_img = None
    cover_reason = ""
    for m in pkg["manifest"]:
        if "cover-image" in m["properties"]:
            cover_img = m["href"]
            cover_reason = "manifest properties=cover-image"
            break
    if not cover_img:
        for meta in pkg["meta"]:
            if meta.get("name", "").lower() == "cover" and meta.get("content"):
                val = meta["content"]
                m = pkg["manifest_by_id"].get(val)
                if m:
                    cover_img = m["href"]
                    cover_reason = "OPF <meta name='cover'>"
                    break
                for mm in pkg["manifest"]:
                    if mm["href"] and posixpath.basename(mm["href"]).lower() == val.lower():
                        cover_img = mm["href"]
                        cover_reason = "OPF <meta name='cover'>"
                        break
                if cover_img:
                    break
    if not cover_img:
        for g in pkg["guide"]:
            if g["type"] == "cover" and g["href"] in docs:
                for b in docs[g["href"]]["blocks"]:
                    if b["kind"] == "image":
                        cover_img = b["src"]
                        cover_reason = "guide cover xhtml's first image"
                        break
            if cover_img:
                break
    if not cover_img and spine_paths:
        first = docs.get(spine_paths[0])
        if first and not first.get("has_text") and first.get("blocks"):
            for b in first["blocks"]:
                if b["kind"] == "image":
                    cover_img = b["src"]
                    cover_reason = "first spine image"
                    break
    cover_doc = None
    if cover_img:
        for p in spine_paths:
            if any(b["kind"] == "image" and b.get("src") == cover_img for b in docs.get(p, {}).get("blocks", [])):
                cover_doc = p
                break

    # ---- group spine -----------------------------------------------------
    # Pure image pages are recorded with their spine neighbours, never merged
    # into a chapter behind the user's back.  Their role (彩页 / 隔页 / 插图)
    # is a confirmation decision, not something a filename can tell us.
    groups, image_only_pages = [], []
    skipped, errors = [], []
    message_source = None
    summary_source = None
    message_title_only = False

    def group_new(label, kind):
        return {"title": label, "kind": kind, "items": [], "paths": []}

    for p in spine_paths:
        if p == cover_doc or p in nav_paths:
            continue
        d = docs.get(p)
        if d is None:
            continue
        if d.get("error"):
            errors.append("%s: %s" % (p, d["error"]))
            continue
        blocks = d["blocks"]
        if not d.get("has_text"):
            imgs = [b["src"] for b in blocks if b.get("kind") == "image"]
            if imgs:
                image_only_pages.append({"doc": p, "images": imgs})
            continue
        heading = next((b["text"] for b in blocks if b.get("kind") == "heading" and b.get("text")), "")
        label = label_by_path.get(p) or heading or Path(p).stem
        role = front_doc_role(label, blocks)
        if role == "message":
            if message_source is None:
                message_source = p
                message_title_only = is_title_only_message(blocks, md["title"])
                skipped.append({"path": p, "label": label, "reason": "源书制作信息页 → message.xhtml（内容原样重排）"})
            else:
                skipped.append({"path": p, "label": label, "reason": "重复的制作信息页（只取第一处，需确认）"})
            continue
        if role == "summary":
            if summary_source is None:
                summary_source = p
                skipped.append({"path": p, "label": label, "reason": "源书简介页 → summary.xhtml（内容原样重排）"})
            else:
                skipped.append({"path": p, "label": label, "reason": "重复的简介页（只取第一处，需确认）"})
            continue
        if is_front_label(label, p):
            skipped.append({"path": p, "label": label, "reason": "front-matter-like"})
            continue
        is_post = is_postscript_label(label)
        grp = group_new(label, "postscript" if is_post else "section")
        groups.append(grp)
        grp["items"].append({"type": "text", "source": p})
        grp["paths"].append(p)

    # ---- build sections + postscript ------------------------------------
    sections = []
    postscript = None
    for g in groups:
        if g["kind"] == "postscript":
            if postscript is None:
                postscript = {"title": g["title"] or "后记", "items": g["items"]}
            else:
                postscript["items"].extend(g["items"])
        else:
            sections.append({"title": g["title"], "items": g["items"]})

    # ---- image candidates: report only, wait for the user's decision -------
    def doc_label(p):
        d = docs.get(p, {})
        heading = next((b["text"] for b in d.get("blocks", [])
                        if b.get("kind") == "heading" and b.get("text")), "")
        return label_by_path.get(p) or heading or Path(p).stem

    section_index_by_path = {}
    for i, s in enumerate(sections):
        for it in s["items"]:
            if it.get("type") == "text":
                section_index_by_path[it["source"]] = i
    postscript_paths = set()
    if postscript:
        for it in postscript["items"]:
            if it.get("type") == "text":
                postscript_paths.add(it["source"])

    def placement_slot(path):
        if path in section_index_by_path:
            return section_index_by_path[path]
        if path in postscript_paths:
            return len(sections)  # before Postscript, after the last section
        return None

    text_positions = [i for i, p in enumerate(spine_paths)
                      if p != cover_doc and p not in nav_paths
                      and docs.get(p, {}).get("has_text") and not docs[p].get("error")]
    front_images, trailing_images, between_images = [], [], []
    for rec in image_only_pages:
        pos = spine_paths.index(rec["doc"])
        prev_positions = [i for i in text_positions if i < pos]
        next_positions = [i for i in text_positions if i > pos]
        prev = spine_paths[max(prev_positions)] if prev_positions else None
        nxt = spine_paths[min(next_positions)] if next_positions else None
        if prev is None:
            front_images.extend(rec["images"])
            continue
        if nxt is None:
            trailing_images.extend(rec["images"])
            continue
        for img in rec["images"]:
            between_images.append({
                "source": img,
                "doc": rec["doc"],
                "after": prev,
                "after_title": doc_label(prev),
                "after_section": placement_slot(prev),
                "before": nxt,
                "before_title": doc_label(nxt),
                "before_section": placement_slot(nxt),
            })

    inline_image_candidates = []
    for p in spine_paths:
        d = docs.get(p, {})
        if p == cover_doc or p in nav_paths or not d.get("has_text"):
            continue
        for b in d.get("blocks", []):
            if b.get("kind") == "image":
                inline_image_candidates.append({
                    "source": b["src"], "doc": p, "title": doc_label(p),
                    "section": placement_slot(p),
                })

    if summary_source:
        # Keep the actual source paragraphs, not dc:description, and leave the
        # heading to the template.  One source page is the book's only intro.
        summary_paras = [b.get("text", "").strip() for b in docs[summary_source]["blocks"]
                         if b.get("kind") not in ("image", "heading") and b.get("text", "").strip()]
        summary_plan = {"text": "\n".join(summary_paras), "source": summary_source}
    else:
        summary_plan = {"text": md["description"]} if md["description"] else "blank"
    message_plan = {"items": [{"type": "text", "source": message_source}]} if message_source else {}

    # ---- preview images --------------------------------------------------
    imgdir = workdir / "images"
    imgdir.mkdir(parents=True, exist_ok=True)
    preview = {}
    all_images = [m for m in pkg["manifest"] if m["media_type"].startswith("image/") or ext_of(m["href"]) in (".jpg", ".jpeg", ".png", ".gif", ".webp", ".svg")]
    for m in all_images:
        if not m["href"] or not src.has(m["href"]):
            continue
        src_b = src.read(m["href"])
        # verify that the item really exists and is a file
        from urllib.parse import unquote
        base = Path(m["href"]).name
        dest = imgdir / base
        dest.write_bytes(src_b)
        preview[m["href"]] = "images/" + base

    # Images the skeleton will not include automatically.  None are dropped
    # silently: every extra image (item.png, decorations, unused color pages,
    # trailing art ...) needs an explicit keep/drop decision in the plan.
    auto_used_sources = {cover_img} if cover_img else set()
    for p in list(section_index_by_path) + list(postscript_paths):
        auto_used_sources.update(b["src"] for b in docs.get(p, {}).get("blocks", []) if b.get("kind") == "image")
    extra_image_candidates = []
    seen_extra = set()
    for m in all_images:
        href = m["href"]
        if href in auto_used_sources or href in seen_extra:
            continue
        seen_extra.add(href)
        extra_image_candidates.append({"source": href, "preview": preview.get(href, "")})

    # ---- metadata for plan ----------------------------------------------
    meta_out = {
        "title": md["title"] or Path(source).stem,
        "creator": md["creator"],
        "creators": md["creators"],
        "language": md["language"] or XHTML_LANG,
        "identifier": md["identifier"],
        "date": md["date"],
        "publisher": md["publisher"],
        "subjects": md["subjects"],
        "source": md["source"],
        "rights": md["rights"],
        "description": md["description"],
    }
    naming = propose_naming(meta_out["title"], meta_out["creators"])
    plan_metadata = sync_metadata_from_naming({"naming": naming, "metadata": meta_out})

    fonts_dir = workdir / "fonts"
    fonts_dir.mkdir(exist_ok=True)
    plan = {
        "mode": "epub",
        "source": str(Path(source).resolve()),
        "output": None,
        "output_dir": None,
        "output_confirmed": False,
        "confirmations": empty_confirmations(),
        "naming": naming,
        "metadata": plan_metadata,
        "cover": cover_img or "blank",
        "extra_images": [{"source": it["source"], "keep": None} for it in extra_image_candidates],
        "illustrations": [],
        "dividers": [],
        "sections": sections,
        "postscript": postscript if postscript else None,
        "ebook": None,
        "message": message_plan,
        "summary": summary_plan,
        "items": [],
        "fonts_dir": str(fonts_dir.resolve()),
        "title_xhtml": "",
        "candidates": {
            "cover_reason": cover_reason,
            "front_images": front_images,
            "between_images": between_images,
            "trailing_images": trailing_images,
            "inline_images": inline_image_candidates,
            "message_title_only": message_title_only,
            "unused_footnote_definitions": [
                {"doc": p, "id": b.get("id", "")}
                for p in spine_paths for b in docs.get(p, {}).get("blocks", [])
                if b.get("kind") == "footnote_def"],
            "skipped": skipped,
            "toc": toc,
            "all_images": [{"source": m["href"], "preview": preview.get(m["href"], "")}
                           for m in all_images if m["href"] in preview],
            "preview_map": preview,
        },
    }
    write_json(workdir / "plan.json", plan)

    # ---- report ----------------------------------------------------------
    lines = []
    a = lines.append
    a("# EPUB 检查报告")
    a("")
    a("- 源文件：`%s`" % plan["source"])
    a("- 书名：%s" % (md["title"] or "（未找到）"))
    a("- 作者：%s" % ("、".join(md["creators"]) or "（未找到）"))
    a("- 语言：%s" % (md["language"] or "（未找到）"))
    if summary_source:
        a("- 简介页：已从源书 `%s` 识别到并收入 `summary.xhtml`（段落原样，套用模板样式）；请对照检查没有漏段。" % summary_source)
    else:
        a("- 简介（dc:description）：%s" % ("已取得，共 %d 字符；简介页会按换行套用模板的普通段落样式" % len(md["description"]) if md["description"] else "**没有** —— 已生成空白骨架，必须问用户填什么或是否删除；同时提醒用户：原书目录可能是一张图片（可单独成页 contents-illus.xhtml，点击目录先到那里，再到文字 contents.xhtml）"))
    if message_source:
        a("- 制作信息页：已从源书 `%s` 识别到，内容原样套用 message.xhtml 模板；请对照检查没有漏行、链接可点。" % message_source)
        if message_title_only:
            a("- ⚠ **制作信息候选的正文仅一行，且这一行与书名相同**。不能直接套用：必须向用户确认这页是不是制作信息页、这一行是否保留；用户答复前不要把message落进成品。")
    else:
        a("- 制作信息页：**没有识别到**；已生成空白骨架，必须向用户要内容或确认删除。")
    a("- 封面候选：`%s`（来源：%s）" % (cover_img or "无", cover_reason or "未识别"))
    a("- 图片角色：**脚本只记录位置，不替用户决定是彩页、隔页还是正文插图**；必须先看图并让用户逐项确认。见下文。")
    a("- 成品文件名与存放目录：**尚未确定**。完成内容检查并得到用户回复后，运行 `name <plan.json> --dir <用户指定的目录>` 让脚本给出文件名，把 `FILENAME:`/`OUTPUT:` 发给用户并**再次停下来等确认**；收到实际回复后才运行 `name <plan.json> --user-said \"<用户实际回复原话>\"`。不要把默认名、你的提问或自己的推荐语当作用户已确认。")
    a("")
    a("## Spine 扫描")
    a("")
    a("| # | spine 文件 | 类型 | TOC 标签/标题 | 文字数 | 图片数 | 处理 |")
    a("|---|---|---|---|---|---|---|")
    for i, p in enumerate(spine_paths, 1):
        d = docs.get(p, {})
        if p == cover_doc:
            action = "封面来源"
        elif p in nav_paths:
            action = "导航（不要）"
        elif d.get("error"):
            action = "解析失败"
        elif p == message_source:
            action = "制作信息页 → message.xhtml（内容原样重排）"
        elif p == summary_source:
            action = "简介页 → summary.xhtml（内容原样重排）"
        elif not d.get("has_text"):
            action = "纯图片页（角色待确认）" if any(b["kind"] == "image" for b in d.get("blocks", [])) else "空页"
        elif any(g.get("paths") and p in g["paths"] for g in groups):
            action = "章节条目" if any(p in (s.get("items") and [it.get("source") for it in s["items"]]) for s in sections) else "后记"
        else:
            skip = next((s.get("reason", "") for s in skipped if s["path"] == p), "已跳过（front matter 样式）")
            action = skip
        a("| %d | `%s` | %s | %s | %d | %d | %s |" % (
            i, p, ("文本" if d.get("has_text") else ("图片" if d.get("blocks") else "?")),
            label_by_path.get(p, "")[:60],
            len(d.get("text", "")), sum(1 for b in d.get("blocks", []) if b.get("kind") == "image"),
            action))
    a("")
    if errors:
        a("### 解析错误（必须先手工处理）")
        for e in errors:
            a("- " + e)
        a("")
    a("## 自动识别出的正文 Sections（写进 plan.json，请确认）")
    a("")
    for i, s in enumerate(sections):
        a("%d. **%s** ← %s" % (i, s["title"], " + ".join(
            ([it["source"] for it in s["items"] if it["type"] == "text"]))))
        imgs = [it["source"] for it in s["items"] if it["type"] == "image"]
        if imgs:
            a("   - 合并进来的图片：%s" % "、".join("`%s`" % x for x in imgs))
    if not sections:
        a("（没有识别出任何章节）")
    a("")
    a("- 后记（自动识别）：%s" % (("有：`%s`" % postscript["title"]) if postscript else "**没有** —— 将按骨架生成空白 Postscript.xhtml，问用户填什么或是否删除"))
    a("- 特典：**脚本不会自行决定**。默认 `ebook: null`（不生成）。必须问用户有没有特典；有才在 plan 里补上。")
    a("")
    a("## 图片角色候选（必须由用户确认，脚本不会替用户定角色）")
    a("")
    a("脚本只按 spine 和源文件位置列出候选；看彩色/黑白、图片里的章节标题和图后仍要问用户。用户确认后：")
    a("- **彩页** → 按顺序写进 `illustrations`（脚本命名 co1.jpg…，生成独立 illusN.xhtml）。")
    a("- **章节隔页** → 写进 `dividers`，每项 `{\"source\": \"图片路径\", \"before_section\": 0}`；会独立成 `DividerNNN.xhtml`，**不合并进文章**。如果用户确认目录里的这一章从这张隔页开始，再加 `\"starts_chapter\": true`；这样 contents.xhtml 和 toc.ncx 的章条目直接指向 DividerNNN.xhtml，未标记的隔页不进目录。")
    a("- **正文插图** → 若是纯图片页，请把 `{\"type\": \"image\", \"source\": \"图片路径\"}` 手动加到对应 `sections[i].items` 里合适的位置；原文件里已有位置的文中插图默认随原文保留。")
    a("- **确实不用** → 什么都不填。build 只打包 plan 实际用到的图片，并在构建结果/verify 里提醒没有用上的图片。")
    a("")
    if front_images:
        a("### 正文前的纯图片页（候选：彩页、封面替代或不用）")
        for x in front_images:
            a("- `%s` → 预览 `%s`" % (x, preview.get(x, "")))
        a("")
    if between_images:
        a("### `candidates.between_images`：夹在文字页之间的纯图片页（候选：章节隔页 / 正文插图 / 彩页 / 不用）")
        for c in between_images:
            a("- `%s`（源文件 `%s`）：位于「%s」之后、「%s」之前；after_section=%s，before_section=%s → 预览 `%s`" % (
                c["source"], c["doc"], c["after_title"], c["before_title"],
                c["after_section"], c["before_section"], preview.get(c["source"], "")))
        a("  以上 before_section 只是紧邻的正文 section 序号，填入 `dividers` 前仍需用户确认这是**隔页**；若是正文插图，按上文手动放进对应章节 items。")
        a("")
    if inline_image_candidates:
        a("### 正文文件内已有的图片（候选：正文插图 / 藏在这一页里的章节隔页）")
        for c in inline_image_candidates:
            a("- `%s`（源文件 `%s`，section=%s）→ 预览 `%s`" % (
                c["source"], c["doc"], c["section"], preview.get(c["source"], "")))
        a("  文中插图保持默认；如果用户指出其中某张其实是**隔页**，把它的 source 和 before_section 写进 `dividers`，build 会将它从正文里取出并生成独立隔页。")
        a("")
    if trailing_images:
        a("### 末尾的纯图片页（候选：特典插图 / 彩页 / 不用）")
        for x in trailing_images:
            a("- `%s` → 预览 `%s`" % (x, preview.get(x, "")))
        a("")
    if extra_image_candidates:
        a("### 其他需要逐张确认去留的图片（例如 item.png、装饰图、未在正文中直接引用的图片）")
        a("这些图片不会被自动丢弃或自动保留。请连同预览向用户逐张确认；不要自行决定：")
        for it in extra_image_candidates:
            a("- `%s` → 预览 `%s`" % (it["source"], it["preview"]))
        a("")
        a("在 `plan.json` 的 `extra_images` 每项填 `keep: true`（同时用 `name` 指定保留后的文件名，如 `item.png`；可自行改名）或 `keep: false`。任一 `keep` 为 null 时 `build` 会拒绝。需要被正文/标题/CSS 引用的保留图请在对应 XHTML/CSS 中引用该 `name`。")
        a("")
    visible_skipped = [s for s in skipped if s["path"] not in (message_source, summary_source)]
    if visible_skipped:
        a("## 已跳过的文本页（如果不是 front matter，请手工加回 plan）")
        for s in visible_skipped:
            a("- `%s`（标签：%s）" % (s["path"], s["label"]))
        a("")
    a("## 全部图片（预览在 `images/` 下）")
    a("")
    for it in plan["candidates"]["all_images"]:
        a("- `%s`" % it["source"])
    a("")
    a("## 下一步（agent 必须做）")
    a("")
    a("### 强制停靠点：检查完成不等于用户确认")
    a("")
    a("上面全部是脚本给的候选，`plan.json` 是未确认的草案（`confirmations` 全是 null）。")
    a("**现在就用提问工具或消息把待确认清单交给用户，然后结束本轮。收到用户的实际回复之前：**")
    a("- 不得改 `plan.json`、`blocks/*.json` 或 `title_xhtml` 去按你的猜测定案；")
    a("- 不得运行 `name --user-said` 或 `build`；")
    a("- 用户最初只给了输入文件或存放目录，不是对页面识别、图片角色、命名选项或成品文件名的确认；")
    a("- 不得替用户回答、把沉默/未反对当确认，或把你的提问写成用户原话。")
    a("")
    a("1. 打开 `images/` 预览并给用户看封面和**每一类纯图片候选**，逐张/分组请用户确认是彩页、隔页、正文插图还是不用。收到回复后才填 `illustrations` / `dividers` / `sections[].items`/什么都不填。拿不准必须问用户，不许自行归入章节或当成彩页。")
    a("2. 请用户确认 sections、识别的制作信息页和简介页是否正确；`message`/`summary` 已是原书文字重排的结果，只需检查有没有漏段或漏行，不要改写。")
    a("3. 制作信息已自动取源书；若未识别到，问用户要**制作信息**（作者、插画、翻译、润色、图源、嵌字、美工；没给的字段不要写）后再填 `message`。有源页时不要另编。")
    a("4. 问用户**有没有特典**。没有 → `ebook` 保持 null；有 → 填 `{\"title\": \"…\", \"items\": [...]}` 或 `\"blank\"`。")
    a("5. **询问日文原档**：有没有日文原版 EPUB？有就请用户给出原档路径，并说明只会对照正文的换行/加粗/上标/大写等样式，不翻译、不改字，且每处改动都会先问用户。得到实际回复后运行 `japanese <plan> --user-said \"<原话>\"`；有原档再加 `--path \"<路径>\"`。随后 `inspect-japanese <plan>` 只读正文证据。仅记录在 `plan.japanese`，不得用 generic `confirm japanese` 跳过路径记录。")
    a("6. 所有字体由用户提供：把用户给的字体文件放进 `%s`（现在为空）。槽位约定：`title1.ttf`、封面出现第二种字体时的 `title2.ttf`，以及识别出的任意 `title3.ttf`…都用于 `title.xhtml`（构建时自动在 style.css 加 @font-face/.titleN 类，并裁剪到封面页文字）；`illus1.ttf` 用于除 title 外的正文/标题/简介/制作信息/目录/后记（CSS 已定义）。若书籍有特殊小标题等需要其他正文样式的字体，问用户**是否需要、用哪个字体文件、用在哪里**，并放入 `illus2.ttf`、`illus3.ttf`…，构建会自动添加对应字体类；由用户决定的 XHTML 样式使用它。**不要自行使用或推断任何其他字体**。" % fonts_dir.resolve())
    a("7. 检查 `summary`：若已识别到源书简介页，会保留其段落（去掉标题）；若没有识别到，dc:description 只会填入纯文本，没有描述则是 `blank` 空白骨架——请让用户确认内容来源和去留。")
    a("8. `title.xhtml` 必须手工制作：看封面图上的文字样式，设计后把 XHTML 文件路径填入 `title_xhtml`。不填则成品里是空白骨架。")
    a("9. **只有收到用户回复后**，才把用户对每类事项的**实际回复原话**记录到 `confirmations`（不要记录自己的提问或猜测）。")
    a("")
    a("   ```powershell")
    a("   python scripts/epub_restyle.py confirm \"%s\" pages images extras naming --user-said \"<用户实际回复原话>\"" % (workdir / "plan.json"))
    a("   ```")
    a("")
    a("   用户只答了其中几类就只记录那几类，其余保持 null 并继续等用户回答。")
    a("10. `title.xhtml` 完成后才询问命名选项与存放目录；改 `plan.json` 的 `naming`，先运行 `name <plan> --dir <目录>` 得到候选文件名，把 `FILENAME:` / `OUTPUT:` 原样发给用户，**再次停下来等确认**，之后才运行 `name <plan> --user-said \"<用户实际回复原话>\"`。换目录或改命名后必须重新预览、重新确认。")
    a("11. 确认记录完整后才运行 `python scripts/epub_restyle.py build <workdir>/plan.json`，再运行 `verify`。缺任何确认（包括 `japanese` 或尚待 `confirm-style` 的正文样式项）时 `build` 会拒绝并说明缺少什么；不得手写/伪造记录绕过。")
    a("")
    a("说明：`postscript`/`summary` 为 null 或 `\"blank\"` 时会生成**空白骨架页**；要删掉那一页请把对应字段改成 `\"omit\"`。`message` 为 `null` 或 `\"omit\"` 也可删掉该页；`{}` 是空白骨架。模板自带 `note.png` 会自动打包，注释图标始终可显示。")
    (workdir / "report.md").write_text("\n".join(_with_font_help(lines)) + "\n", encoding="utf-8")
    src.close()
    write_workdir_marker(workdir)
    return plan


# ---------------------------------------------------------------------------
# inspect-loose
# ---------------------------------------------------------------------------

BIG_HEAD_RE = re.compile(
    r"^(?:第\s*[0-9零一二三四五六七八九十百千万两〇]+\s*(?:章|回|卷|部|篇|集|节|话|幕)|"
    r"序章|序言|序幕|楔子|引子|终章|尾声|终幕|后记|後記|番外|特典|附录|附錄|"
    r"Chapter\s+[0-9IVXLCDM]+|Prologue|Epilogue|Afterword)\b", re.I)
SMALL_HEAD_RE = re.compile(r"^(?:[（(][0-9一二三四五六七八九十]+[）)]|[一二三四五六七八九十]+[、．.]|\d{1,2}[、．.])\s*\S")


def decode_text(data):
    if data.startswith(b"\xff\xfe") or data.startswith(b"\xfe\xff"):
        return data.decode("utf-16")
    for enc in ("utf-8-sig", "gb18030", "big5"):
        try:
            return data.decode(enc)
        except UnicodeDecodeError:
            continue
    return data.decode("utf-8", "replace")


def detect_heading(line, prev_blank, next_blank):
    """Return 'big', 'small' or None for a stripped non-empty line."""
    m = re.match(r"^(#{1,6})\s+(.*\S)\s*$", line)
    if m:
        return "big" if len(m.group(1)) == 1 else "small"
    if BIG_HEAD_RE.match(line) and len(line) <= 60:
        return "big"
    if SMALL_HEAD_RE.match(line) and len(line) <= 40 and not line.endswith(("。", "！", "？", "…", "」", "』")):
        return "small"
    # conservative short standalone line between blank lines, no sentence punctuation
    if (prev_blank and next_blank and len(line) <= 18 and
            not re.search(r"[。！？…」』”\"'，,；;：:、.!?]", line) and
            not line.startswith(("「", "『", "“", "\""))):
        return "small"
    return None


def inspect_loose(title, author, text_files, images_dir, fonts_dir, workdir, summary=None):
    workdir = Path(workdir)
    workdir.mkdir(parents=True, exist_ok=True)
    files = [Path(x) for x in text_files]
    blocks = []
    heading_report = []
    for f in files:
        raw = f.read_bytes()
        text = decode_text(raw)
        lines = text.splitlines()
        for i, ln in enumerate(lines):
            raw = ln.strip(" \t\u3000")
            if not raw:
                continue
            prev_blank = i == 0 or not lines[i - 1].strip(" \t\u3000\r\n")
            next_blank = i == len(lines) - 1 or not lines[i + 1].strip(" \t\u3000\r\n")
            # detect on the raw line so markdown heading markers are seen, then
            # strip the markers from the text that will be shown.
            kind = detect_heading(raw, prev_blank, next_blank)
            md = re.match(r"^#{1,6}\s+(.*\S)\s*$", raw)
            s = md.group(1) if md else raw
            if kind == "big":
                blocks.append({"kind": "heading", "level": 1, "text": s, "html": esc_text(s)})
                heading_report.append(("大标题（章）", f.name, i + 1, s))
            elif kind == "small":
                blocks.append({"kind": "subhead", "text": s, "html": esc_text(s)})
                heading_report.append(("小标题", f.name, i + 1, s))
            else:
                blocks.append({"kind": "para", "text": s, "html": esc_text(s)})

    # group by big heading
    sections_blocks = []
    cur = None
    for b in blocks:
        if b["kind"] == "heading":
            if cur is not None:
                sections_blocks.append(cur)
            cur = {"title": b["text"], "blocks": [b]}
        else:
            if cur is None:
                cur = {"title": "（正文）", "blocks": []}
            cur["blocks"].append(b)
    if cur is not None:
        sections_blocks.append(cur)

    # pull out a trailing postscript section if the heading says so
    post = None
    if sections_blocks and is_postscript_label(sections_blocks[-1]["title"]):
        post = sections_blocks.pop()
    if not sections_blocks:
        sections_blocks = [{"title": "（正文）", "blocks": []}]

    bdir = workdir / "blocks"
    bdir.mkdir(parents=True, exist_ok=True)
    sections = []
    for i, s in enumerate(sections_blocks):
        rel = "blocks/Section%03d.json" % i
        write_json(workdir / rel, s["blocks"])
        sections.append({"title": s["title"], "blocks_file": rel})

    plan = {
        "mode": "loose",
        "source": {"title": title, "author": author,
                   "text_files": [str(f.resolve()) for f in files],
                   "images_dir": str(Path(images_dir).resolve()) if images_dir else "",
                   "fonts_dir": str(Path(fonts_dir).resolve()) if fonts_dir else ""},
        "output": None,
        "output_dir": None,
        "output_confirmed": False,
        "confirmations": empty_confirmations(),
        "naming": propose_naming(title, [author] if author else []),
        "metadata": {"title": title, "creator": author, "creators": [author] if author else [],
                     "language": XHTML_LANG, "identifier": "", "date": "", "publisher": "",
                     "subjects": [], "source": "", "rights": "", "description": summary or ""},
        "cover": "auto",
        "illustrations": "auto",
        "sections": sections,
        "postscript": None,
        "ebook": None,
        "message": {},
        "summary": {"text": summary} if summary else "blank",
        "items": [],
        "fonts_dir": str((workdir / "fonts").resolve()),
        "title_xhtml": "",
        "loose_images_dir": str((workdir / "images").resolve()),
        "candidates": {"front_images": [], "all_images": []},
    }
    if post is not None:
        rel = "blocks/Postscript.json"
        write_json(workdir / rel, post["blocks"])
        plan["postscript"] = {"title": post["title"], "blocks_file": rel}

    # stage loose images unchanged (never rename, never place them in the text)
    idir = workdir / "images"
    idir.mkdir(parents=True, exist_ok=True)
    copied = []
    if images_dir and Path(images_dir).resolve() != idir.resolve():
        for p in sorted(Path(images_dir).iterdir()):
            if p.is_file():
                dest = idir / p.name
                if p.resolve() != dest.resolve():
                    shutil.copy2(p, dest)
                copied.append(p.name)
    img_names = sorted(p.name for p in idir.iterdir() if p.is_file())
    plan["candidates"]["all_images"] = img_names

    # fonts are never auto-created/copied from the template; only user-provided files
    fdir = workdir / "fonts"
    fdir.mkdir(exist_ok=True)
    if fonts_dir and Path(fonts_dir).is_dir() and Path(fonts_dir).resolve() != fdir.resolve():
        for p in Path(fonts_dir).iterdir():
            if p.is_file():
                shutil.copy2(p, fdir / p.name)
    if fonts_dir and Path(fonts_dir).resolve() == fdir.resolve():
        plan["fonts_dir"] = str(fdir.resolve())
    else:
        plan["fonts_dir"] = str(fdir.resolve())

    write_json(workdir / "plan.json", plan)

    lines = []
    a = lines.append
    a("# 散件（无原书）检查报告")
    a("")
    a("- 书名：%s" % title)
    a("- 作者：%s" % (author or "（未提供）"))
    a("- 正文 txt：%s" % "、".join("`%s`" % f for f in files))
    a("- 处理方式：脚本识别出的大标题 = 章节（`pius1`），小标题 = 文内小标题（`biaoti2`），其余行 = 段落。")
    a("")
    a("## 脚本识别出的标题（需要让用户确认！）")
    a("| 类型 | 文件 | 行号 | 文字 |")
    a("|---|---|---|---|")
    for kind, fn, ln, tx in heading_report:
        a("| %s | %s | %d | %s |" % (kind, fn, ln, tx.replace("|", "\\|")))
    a("")
    a("若识别错了：改 `blocks/*.json` 里对应条目的 `kind`（`heading`=章标题，`subhead`=小标题，`para`=普通段落），或直接改 `plan.json` 的 `sections`。")
    a("")
    a("## 章节拆分")
    for i, s in enumerate(sections):
        a("- Section%03d.xhtml ← %s" % (i, s["title"]))
    a("- 后记：%s" % ("识别到 `%s` → Postscript.xhtml" % post["title"] if post else "**没识别到**；会生成空白骨架，问用户填什么或删除"))
    a("")
    a("## 图片（原样复制，脚本未改名、未插入正文）")
    a("")
    a("目录：`%s`" % idir.resolve())
    for n in img_names:
        a("- `%s`" % n)
    a("")
    a("**必须提醒用户自己改名**：封面 `cover.jpg`；彩插 `co1.jpg`…；章节隔页 `divider01.jpg`…；正文图片 `001.jpg`…（按用户要放的位置自己编号）；小图 `item01.png`…。模板的 `note.png` 每本固定原样带入，**不需要用户准备、改名或替换**。")
    a("改完名后（用户自己改，脚本不改）把 `cover` / `illustrations` 保持 `auto` 即可：脚本按 `cover.*`、`co数字.*` 找封面和彩插页。正文插图位置由用户指定；得到位置确认后，在对应 `blocks/*.json` 的段落之间插入 `{\"kind\":\"image\",\"src\":\"001.jpg\"}`（文件名用用户改名后的），构建时会按该顺序放进正文，例如 `001`、`002`。")
    a("")
    a("## 还需向用户确认 / 填写")
    a("")
    a("### 强制停靠点：检查完成不等于用户确认")
    a("")
    a("上面全是脚本候选，`plan.json` 的 `confirmations` 全是 null。**现在就用提问工具或消息把待确认清单交给用户，然后结束本轮。收到用户实际回复之前：**")
    a("- 不得改 `plan.json`、`blocks/*.json` 或 `title_xhtml` 去按你的猜测定案；")
    a("- 不得运行 `name --user-said` 或 `build`；")
    a("- 用户最初只给了输入文件或存放目录，不是确认；不得替用户回答、把沉默当确认，或把你的提问写成用户原话。")
    a("")
    a("- **制作信息**：作者、插画、翻译、润色、图源、嵌字、美工；没提供的不写。填入 `plan.json` → `message`。")
    a("- **有没有特典**：默认 `ebook: null` 不生成；有才加。")
    a("- **简介**：散件默认 `summary: \"blank\"` 空白骨架；有文本就填 `{\"text\": \"…\"}`，不要给文字加样式。")
    a("- **日文原档**：先问用户有没有日文原版及路径；只对照正文的换行/加粗/上标/大写等样式，每次改动都先确认，不翻译不改字。实际回复用 `japanese <plan> --user-said` 记录，有原档加 `--path`，然后 `inspect-japanese`。")
    a("- **字体**：把用户给的字体放进 `%s`。`title1.ttf`/`title2.ttf`/任意 `title3.ttf`…都用于副封面，构建自动补 @font-face/.titleN；`illus1.ttf` 用于其余正文页的标题/文字。需要额外小标题等样式字体时，问用户**是否需要、用哪个、用在哪**，再导入 `illus2.ttf`、`illus3.ttf`…（脚本自动加类，使用位置由用户决定）。不要自行提供或推断字体。" % fdir.resolve())
    a("- **title.xhtml**：看封面文字风格手工设计，把文件路径填入 `title_xhtml`。")
    a("- **成品文件名与存放目录**：必须用户确认。收到用户对内容和命名选项的回复后，运行 `name <plan.json> --dir <用户指定的目录>`，把 `FILENAME:`/`OUTPUT:` 发给用户并**再次停下来等确认**；收到实际回复后才运行 `name <plan.json> --user-said \"<用户实际回复原话>\"`。确认前 build 会拒绝。")
    a("")
    a("收到用户实际回复后，才把原话记录到 `confirmations`：")
    a("")
    a("```powershell")
    a("python scripts/epub_restyle.py confirm \"%s\" pages images extras naming --user-said \"<用户实际回复原话>\"" % (workdir / "plan.json"))
    a("```")
    a("")
    a("用户只答了其中几类就只记录那几类，其余保持 null 并继续等用户回答。全部确认并完成标题页后才预览 `name --dir ...`，等用户确认路径后再 `name --user-said ...`，最后才 `build`、`verify`。")
    a("")
    (workdir / "report.md").write_text("\n".join(_with_font_help(lines)) + "\n", encoding="utf-8")
    write_workdir_marker(workdir)
    return plan


# ---------------------------------------------------------------------------
# XHTML template
# ---------------------------------------------------------------------------

def wrap_xhtml(body):
    return ('<?xml version="1.0" encoding="utf-8"?>\n'
            '<!DOCTYPE html PUBLIC "-//W3C//DTD XHTML 1.1//EN"\n'
            '  "http://www.w3.org/TR/xhtml11/DTD/xhtml11.dtd">\n\n'
            '<html xmlns="http://www.w3.org/1999/xhtml" xml:lang="%s" xmlns:epub="http://www.idpf.org/2007/ops" xmlns:xml="http://www.w3.org/XML/1998/namespace">\n'
            '<head>\n'
            '  <link href="../Styles/style.css" rel="stylesheet" type="text/css"/>\n\n'
            '  <title></title>\n'
            '</head>\n\n'
            '<body>\n%s\n</body>\n</html>\n') % (XHTML_LANG, body)


def page_comment(text):
    return "    <!-- %s -->" % text.replace("--", "—")


COVER_BLANK_BODY = ('  <div class="cover illus">\n'
                    + page_comment("封面空白骨架：源书没有可用的封面图。请向用户确认封面，或把 plan.cover 设为 omit。")
                    + '\n  </div>')

TITLE_BLANK_BODY = ('  <div class="center illus1" style="margin: 3em 1em 0 2em;">\n'
                    + page_comment("副封面空白骨架：请查看 cover 图的文字样式后手工设计本页（可用 tilh/emNN/title1/title2/tcoN/boxN/rotateN 等类和用户提供的字体），再把 XHTML 文件路径填入 plan.title_xhtml。")
                    + '\n  </div>')

MESSAGE_BLANK_BODY = ('  <div>\n'
                      '    <h4 class="illus1">制作信息</h4>\n'
                      + page_comment("制作信息空白骨架：向用户确认要写的字段（作者、插画、翻译、润色、图源、嵌字、美工；没提供的不写），或把 plan.message 设为 null / omit 删除本页。")
                      + '\n  </div>')

SUMMARY_BLANK_BODY = ('  <div>\n'
                      '    <h4 class="illus1">简介</h4>\n'
                      + page_comment("简介空白骨架：源书没有简介。向用户确认这里写什么，或把 plan.summary 设为 omit 删除本页。")
                      + '\n  </div>')

POSTSCRIPT_BLANK_BODY = ('  <div>\n'
                        '    <h4 class="illus1">后记</h4>\n'
                        + page_comment("后记空白骨架：源书没有后记。向用户确认写什么，或把 plan.postscript 设为 omit 删除本页。")
                        + '\n  </div>')

EBOOK_BLANK_BODY = ('  <div>\n'
                    '    <h4 class="illus1">特典</h4>\n'
                    + page_comment("特典空白骨架：用户确认有特典但还没有内容。填入内容，或把 plan.ebook 设为 null 不生成。")
                    + '\n  </div>')

CONTAINER_XML = ('<?xml version="1.0" encoding="UTF-8"?>\n'
                 '<container version="1.0" xmlns="urn:oasis:names:tc:opendocument:xmlns:container">\n'
                 '    <rootfiles>\n'
                 '        <rootfile full-path="OEBPS/content.opf" media-type="application/oebps-package+xml"/>\n'
                 '   </rootfiles>\n'
                 '</container>\n')


# ---------------------------------------------------------------------------
# build
# ---------------------------------------------------------------------------

def resolve_against(path, base):
    if not path:
        return path
    p = Path(path)
    if not p.is_absolute():
        p = Path(base) / p
    return str(p.resolve())


def is_blank_spec(spec):
    return spec is None or spec == "blank" or (isinstance(spec, dict) and not spec.get("items") and not spec.get("blocks_file") and (spec.get("blank") or not spec.get("title")))


def load_blocks_for(spec, base_dir):
    """Return blocks list for a loose-mode sections/postscript spec."""
    if not isinstance(spec, dict) or not spec.get("blocks_file"):
        return None
    p = Path(resolve_against(spec["blocks_file"], base_dir))
    return json.loads(p.read_text(encoding="utf-8"))


def referenced_image_names(pages):
    """Images actually referenced by the final XHTML pages (not by the source)."""
    refs = set()
    for fn, data in pages.items():
        try:
            root = parse_xml(data)
        except Exception as e:
            raise PlanError("cannot parse generated page %s while checking images: %s" % (fn, e))
        for el in root.iter():
            for attr, value in el.attrib.items():
                if attr.rsplit("}", 1)[-1] not in ("src", "href"):
                    continue
                v = (value or "").strip()
                if not v or v.startswith(("http:", "https:", "mailto:", "data:", "#")):
                    continue
                p, _frag = split_href("OEBPS/Text", v)
                if p and p.startswith("OEBPS/Images/"):
                    name = p[len("OEBPS/Images/"):]
                    if name:
                        refs.add(name)
    return refs


def font_usage(pages, fonts, css_text):
    """Characters actually styled by each supplied slot font.

    A supplied font is normally exposed by a class of the same name
    (`.illus1`, `.pius1`, `.title2`, ...). Walk each XHTML tree carrying the
    nearest declared font-family so nested title lines are not counted for
    the outer illus1 wrapper. Single-class rules in the finished book's CSS
    and inline font-family declarations are honoured as well.
    """
    imports = {}
    names = {}
    for fn in fonts:
        if re.fullmatch(r"(title|illus)\d+\.(?:ttf|otf|woff2?|ttc)", fn, re.I):
            imports[Path(fn).stem.lower()] = fn
            names[fn] = set()
    # Class token -> (source-order rank, font file name).
    class_font = {}
    for rank, rule in enumerate(re.finditer(r"([^{}]+)\{([^{}]*)\}", css_text or "")):
        selectors, body = rule.group(1), rule.group(2)
        if "@font-face" in selectors:
            continue
        decl = re.findall(r"font-family\s*:\s*([^;]+)", re.sub(r"/\*.*?\*/", "", body, flags=re.S), re.I)
        if not decl:
            continue
        family = decl[-1].split(",")[0].strip().strip("\"'").lower()
        fn = imports.get(family)
        if not fn:
            continue
        for sel in selectors.split(","):
            sel = sel.strip()
            # Simple `.cls` / `tag.cls` rules apply to an element itself.
            # Complex descendant selectors are left to the explicit slot
            # classes on the chosen element.
            if re.search(r"[\s>+~]", sel) or not re.fullmatch(r"[A-Za-z0-9_-]*(?:\.[A-Za-z_][\w-]+)+", sel):
                continue
            for token in re.findall(r"\.([A-Za-z_][\w-]*)", sel):
                old = class_font.get(token)
                if old is None or old[0] <= rank:
                    class_font[token] = (rank, fn)

    def declared(style):
        m = re.search(r"font-family\s*:\s*([^;]+)", style or "", re.I)
        if not m:
            return False, None
        family = m.group(1).split(",")[0].strip().strip("\"'").lower()
        # An explicit other family (e.g. DK-SYMBOL) overrides inherited text;
        # those glyphs are not requested from the supplied slot font.
        return True, imports.get(family)

    def walk(el, inherited=None):
        cur = inherited
        via_class = None
        for token in (el.attrib.get("class") or "").split():
            hit = class_font.get(token)
            if hit and (via_class is None or hit[0] > via_class[0]):
                via_class = hit
        if via_class:
            cur = via_class[1]
        is_declared, via_style = declared(el.attrib.get("style"))
        if is_declared:
            cur = via_style
        if el.text and cur in names:
            names[cur].update(ch for ch in el.text if not ch.isspace())
        for child in el:
            walk(child, cur)
            if child.tail and cur in names:
                names[cur].update(ch for ch in child.tail if not ch.isspace())

    for fn, raw in pages.items():
        if fn.lower().endswith((".xhtml", ".html", ".htm")):
            walk(parse_xml(raw))
    return names


def subset_title_fonts(fonts, pages, css_text="", scratch_dir=None):
    """Subset every supplied titleN/illusN font to its actually used text.

    Uses the installed `pyftsubset` command (via `python -m fontTools.subset`),
    keeping only characters assigned to that slot by the finished XHTML/CSS.
    Only the output EPUB copy is changed, never the user's font source files.
    A missing fontTools is installed once; every failure is returned in the
    report and build refuses to publish an unpruned/malformed font as success.
    """
    from io import BytesIO

    report = {"available": False, "command": sys.executable + " -m fontTools.subset",
              "subsetted": [], "kept_full": [], "errors": [], "missing_glyphs": {}}

    def module_available():
        try:
            __import__("fontTools.subset")
            __import__("fontTools.ttLib")
            return True
        except Exception:
            return False

    if not module_available():
        install = subprocess.run([sys.executable, "-m", "pip", "install", "fonttools"],
                                 capture_output=True, text=True, encoding="utf-8", errors="replace")
        report["install_output"] = (install.stdout or "") + (install.stderr or "")
        if install.returncode != 0 or not module_available():
            report["errors"].append(
                "fontTools/pyftsubset is unavailable; automatic 'pip install fonttools' failed: %s"
                % report["install_output"].strip()[-1000:])
            return report
        report["installed_fonttools"] = True
    from fontTools.ttLib import TTFont
    report["available"] = True

    usages = font_usage(pages, fonts, css_text)
    report["characters_by_font"] = {fn: len(chars) for fn, chars in sorted(usages.items())}
    ordered = sorted(fonts, key=lambda n: (0 if n.lower().startswith("title") else 1, n))
    for fn in ordered:
        m = re.fullmatch(r"(title|illus)(\d+)\.(?:ttf|otf|woff2?|ttc)", fn, re.I)
        if not m:
            # A user may provide an unrelated extra font through extra_css;
            # leave it untouched and leave its usage to that CSS.
            continue
        kind = m.group(1).lower()
        chars = usages.get(fn, set())
        original_size = len(fonts[fn])
        try:
            with TTFont(BytesIO(fonts[fn])) as font:
                cmap = font.getBestCmap() or {}
                family = font["name"].getDebugName(1) if "name" in font else None
                style = font["name"].getDebugName(2) if "name" in font else None
                missing = sorted((c for c in chars if ord(c) not in cmap), key=ord)
                if missing:
                    report["missing_glyphs"][fn] = "".join(missing)
                    report["errors"].append(
                        "%s is missing %d character(s) used with this font: %s. "
                        "Ask the user for a font with these glyphs (do not delete source text)."
                        % (fn, len(missing), "".join(missing)[:300]))
                    continue
                if not chars:
                    report["errors"].append("%s has no assigned characters in the finished book; "
                                            "assign the font to its elements (e.g. class \"%s\") or remove the unused font"
                                            % (fn, Path(fn).stem))
                    continue
            # Keep scratch files next to the work plan: the host temp directory
            # is not writable for every DSH sandbox profile. A plain mkdir is
            # used (rather than TemporaryDirectory's 0700 mode), since the
            # Windows sandbox can reject writes in the latter.
            base = Path(scratch_dir) if scratch_dir is not None else Path(tempfile.gettempdir())
            base.mkdir(parents=True, exist_ok=True)
            td = base / ("epub-restyle-font-" + uuid.uuid4().hex[:12])
            td.mkdir()
            try:
                inp = td / fn
                out = td / ("subset-" + fn)
                inp.write_bytes(fonts[fn])
                cmd = [sys.executable, "-m", "fontTools.subset", str(inp),
                       "--text=" + "".join(sorted(chars)), "--output-file=" + str(out)]
                cp = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
                if cp.returncode != 0 or not out.is_file() or not out.read_bytes():
                    report["errors"].append("%s: pyftsubset failed (exit %d): %s" % (
                        fn, cp.returncode, ((cp.stderr or "") + (cp.stdout or "")).strip()[-1500:]))
                    continue
                data = out.read_bytes()
            finally:
                shutil.rmtree(td, ignore_errors=True)
            fonts[fn] = data
            report["subsetted"].append({
                "file": fn, "original_name": family, "style": style, "scope": kind,
                "original_bytes": original_size, "subset_bytes": len(data),
                "characters_kept": len(chars),
            })
        except Exception as e:
            report["errors"].append("%s: %s" % (fn, e))
    return report


def relabel_anchor_preserving_markup(body, label):
    """Put a new contents label into an anchor without dropping its inner tags.

    Finished volumes often split a chapter title across <span>s with colour
    classes (and sometimes a <br/>).  Re-serialising the anchor to plain text
    would silently erase those styles.  Fill the existing non-whitespace text
    slots left-to-right (extra characters go into the last slot) and leave all
    tags, attributes and surrounding whitespace byte-for-byte unchanged.
    """
    tokens = re.split(r"(<[^>]+>)", body)
    slots = []
    for i in range(0, len(tokens), 2):
        raw = tokens[i]
        if not raw:
            continue
        text = html.unescape(raw)
        core = text.strip()
        if not core:
            continue
        lead = text[:len(text) - len(text.lstrip())]
        trail = text[len(text.rstrip()):]
        slots.append((i, lead, trail, core))
    if not slots:
        return esc_text(label)
    remaining = label
    for n, (i, lead, trail, core) in enumerate(slots):
        if n == len(slots) - 1:
            chunk, remaining = remaining, ""
        else:
            take = min(len(core), len(remaining))
            chunk, remaining = remaining[:take], remaining[take:]
        tokens[i] = esc_text(lead + chunk + trail)
    return "".join(tokens)


def build_from_plan(plan_path, subset_fonts=False):
    plan_path = Path(plan_path).resolve()
    plan_dir = plan_path.parent
    plan = json.loads(plan_path.read_text(encoding="utf-8"))
    plan["metadata"] = dict(plan.get("metadata") or {})
    sync_metadata_from_naming(plan)
    mode = plan.get("mode", "epub")
    out_path = confirmed_output_path(plan, plan_dir)
    approved_style = approved_style_edits(plan)
    style_by_section = {}
    for e in approved_style:
        style_by_section.setdefault(e["section"], []).append(e)
    src = None
    if mode == "epub":
        src = Source(resolve_against(plan["source"], plan_dir))
    out_path.parent.mkdir(parents=True, exist_ok=True)

    files = {}          # zip name -> bytes
    images = {}         # Images basename -> bytes
    image_sources = {}  # (epub mode) Images basename -> source archive member
    source_images = sorted(n for n in src.names() if ext_of(n) in IMAGE_EXTS) if src else []
    loose_available_images = []
    fonts = {}          # Fonts basename -> bytes
    pages = {}          # Text basename -> bytes
    page_order = []     # list of (kind, meta)
    blank_pages = []
    font_warnings = []
    notes = []
    extra_kept_names = []

    files["mimetype"] = b"application/epub+zip"
    files["META-INF/container.xml"] = CONTAINER_XML.encode("utf-8")
    files["OEBPS/Styles/style.css"] = (ASSETS / "style.css").read_bytes()

    # ---- images ---------------------------------------------------------
    def have_image(name):
        return (name or "") in images

    cover_name = None
    cover_spec = plan.get("cover")
    cover_choices = None

    images_dir = None
    if mode == "loose":
        images_dir = Path(resolve_against(plan.get("loose_images_dir") or plan["source"].get("images_dir", ""), plan_dir))
        if images_dir and images_dir.is_dir():
            for p in sorted(images_dir.iterdir()):
                if p.is_file() and ext_of(p.name) in IMAGE_EXTS:
                    images[p.name] = p.read_bytes()
        loose_available_images = sorted(images)

    if mode == "loose":
        # auto: fixed names after the user renamed the images themselves
        auto = plan.get("cover", "auto") == "auto"
        if auto:
            cand = None
            for n in sorted(images):
                if posixpath.splitext(n)[0].lower() == "cover":
                    cand = n
                    break
            cover_name = cand
        elif cover_spec and cover_spec not in ("blank", "omit", None):
            cover_name = Path(cover_spec).name
            if not have_image(cover_name):
                raise FileNotFoundError("cover image missing in loose images: %s" % cover_name)
    else:
        if cover_spec and cover_spec not in ("blank", "omit"):
            cname = "cover" + image_ext(cover_spec)
            images[cname] = src.read(cover_spec)
            image_sources[cname] = src.actual_name(cover_spec) or cover_spec
            cover_name = cname

    # Extra (non-automatic) source images are never dropped or kept silently.
    # New inspections create plan.extra_images with keep=null entries.
    extra_records = plan.get("extra_images")
    if extra_records is not None and mode == "epub":
        if not isinstance(extra_records, list):
            raise PlanError("extra_images must be a list of {source, keep, name?} records")
        pending_extra = []
        for rec in extra_records:
            if not isinstance(rec, dict) or not rec.get("source"):
                raise PlanError("each extra_images record needs source, keep=true/false, and name when keep=true")
            src_name = rec["source"]
            keep = rec.get("keep")
            if keep is None:
                pending_extra.append(src_name)
                continue
            if not isinstance(keep, bool):
                raise PlanError("extra_images keep must be true or false: %s" % src_name)
            if keep is False:
                continue
            name = str(rec.get("name") or "").strip()
            if (not name or name != Path(name).name or "/" in name or "\\" in name
                    or not re.fullmatch(r"[A-Za-z0-9_.\-]+\.(?:jpg|jpeg|png|gif|webp|svg)", name, re.I)):
                raise PlanError("extra image kept but has no valid basename name: %s (use name like 'item.png')" % src_name)
            if name == "note.png":
                raise PlanError("note.png is fixed by the skill template and cannot be replaced by an extra source image")
            if name in images:
                raise PlanError("extra image name conflicts with an already used output image: %s" % name)
            if name.lower().startswith("cover."):
                raise PlanError("extra image cannot take the cover filename: %s" % name)
            images[name] = src.read(src_name)
            image_sources[name] = src.actual_name(src_name) or src_name
            extra_kept_names.append(name)
        if pending_extra:
            raise PlanError("ask the user to keep or drop each extra source image before build: "
                            + ", ".join(pending_extra))

    # ---- fonts ----------------------------------------------------------
    fonts_dir = plan.get("fonts_dir")
    if fonts_dir:
        fdp = Path(resolve_against(fonts_dir, plan_dir))
        if fdp.is_dir():
            for p in sorted(fdp.iterdir()):
                if p.is_file() and p.suffix.lower() in (".ttf", ".otf", ".woff", ".woff2", ".ttc"):
                    fonts[p.name] = p.read_bytes()
    # stylesheet @font-face references
    base_css_text = files["OEBPS/Styles/style.css"].decode("utf-8")
    css_text = base_css_text
    tc = plan.get("template_clone") or {}
    template_css_info = None
    template_css_path = None
    if tc.get("css_file"):
        tp = Path(resolve_against(tc["css_file"], plan_dir))
        if not tp.is_file():
            raise PlanError("template css file not found: %s" % tc["css_file"])
        template_css_path = tp.resolve()
        template_text = tp.read_text(encoding="utf-8").rstrip()
        # A finished-volume reference is authoritative for styling. Do not
        # append the skill's bundled CSS on top of it (or let that base
        # override template rules). Per-book extra_css and auto font-face
        # declarations are appended below only when needed.
        css_text = template_text + "\n"
        template_css_info = {"file": str(tp), "sources": tc.get("css_sources", []),
                             "order": "finished-volume CSS only, auto font faces, extra_css"}
        notes.append("using finished-volume template CSS (%d source files); bundled style.css not appended"
                     % len(tc.get("css_sources", [])))
    extra_css = plan.get("extra_css") or plan.get("title_css")
    if extra_css:
        ecpath = Path(resolve_against(extra_css, plan_dir))
        if not ecpath.is_file():
            raise PlanError("extra_css file not found: %s" % extra_css)
        extra_text = ecpath.read_text(encoding="utf-8")
        if not extra_text.strip():
            notes.append("extra_css is empty: %s" % extra_css)
        # Legacy plans stored the imported finished-volume CSS in extra_css.
        # Do not append it twice or let it override the base template.
        if template_css_path is None or ecpath.resolve() != template_css_path:
            css_text = (css_text.rstrip() + "\n\n/* ==== per-book extra styles (extra_css) ==== */\n"
                        + extra_text.strip() + "\n")
    # Any user-supplied titleN.ttf / illusN.ttf gets its own font-face and
    # class.  This covers a title3.ttf found on the title page or extra
    # reading fonts such as illus2.ttf without editing the reference CSS.
    auto_font_classes = []
    for fn in sorted(fonts):
        m = re.fullmatch(r"(title|illus)(\d+)\.(?:ttf|otf|woff2?|ttc)", fn, re.I)
        if not m:
            continue
        if re.search(r"url\([^)]*" + re.escape(fn) + r"[^)]*\)", css_text, re.I):
            continue
        family = m.group(1).lower() + str(int(m.group(2)))
        css_text = (css_text.rstrip() + "\n\n/* 用户字体槽位: %s */\n"
                    "@font-face{\n"
                    '    font-family: "%s";\n'
                    "    src: url(../Fonts/%s);\n"
                    "}\n."
                    "%s{\n    font-family: %s;\n}\n" % (fn, family, fn, family, family))
        auto_font_classes.append({"file": fn, "class": family})
    css_text = compact_css(css_text)
    files["OEBPS/Styles/style.css"] = css_text.encode("utf-8")
    required_fonts = sorted(set(re.findall(r"\.\./Fonts/([^)\"'\s]+)", css_text)))
    for fn in re.findall(r"url\([^)]*Fonts/([^)]+)\)", css_text):
        fn = fn.strip("\"' ")
        if fn and fn not in required_fonts:
            required_fonts.append(fn)
    if not fonts:
        font_warnings.append("no user fonts found; put fonts in fonts_dir: " + str(fonts_dir))
    else:
        for req in required_fonts:
            if req not in fonts:
                font_warnings.append("missing font referenced by style.css: " + req)
    if not fonts:
        font_warnings_with_missing = list(required_fonts)
        font_warnings = ["no user fonts provided (required by style.css: %s); fonts are supplied by the user, never by the skill" % ", ".join(required_fonts)]
    else:
        font_warnings_with_missing = [req for req in required_fonts if req not in fonts]

    # ---- standalone divider pages chosen by the user ---------------------
    sections_plan = plan.get("sections", []) or []
    built_section_total = sum(
        1 for s in sections_plan if isinstance(s, dict) and not s.get("omit"))
    dc_plan = plan.get("dividers", []) or []
    if not isinstance(dc_plan, list):
        raise PlanError("dividers must be a list of {source, before_section}")
    divider_infos = []
    divider_sources = set()
    chapter_start = {}
    for i, d in enumerate(dc_plan):
        if not isinstance(d, dict):
            raise PlanError("dividers[%d] must be an object {source, before_section}" % i)
        srcp = d.get("source") or d.get("src")
        slot = d.get("before_section")
        if not srcp:
            raise PlanError("dividers[%d] has no source" % i)
        if isinstance(slot, bool) or not isinstance(slot, int):
            raise PlanError("dividers[%d].before_section must be a 0-based section number" % i)
        if not 0 <= slot <= built_section_total:
            raise PlanError("dividers[%d].before_section=%d is out of range (0..%d)" % (
                i, slot, built_section_total))
        starts_chapter = d.get("starts_chapter", False)
        if not isinstance(starts_chapter, bool):
            raise PlanError("dividers[%d].starts_chapter must be true or false" % i)
        if starts_chapter and slot >= built_section_total:
            raise PlanError("dividers[%d].starts_chapter must point to a section that follows it" % i)
        if srcp in divider_sources:
            raise PlanError("the same image was selected as a divider twice: %s" % srcp)
        if mode == "epub":
            name = "divider%02d%s" % (i + 1, image_ext(srcp))
            images[name] = src.read(srcp)
            image_sources[name] = src.actual_name(srcp) or srcp
        else:
            name = Path(srcp).name
            if name not in images:
                raise FileNotFoundError("divider missing in loose images: %s" % srcp)
            divider_sources.add(name)
        divider_sources.add(srcp)
        info = {"source": srcp, "name": name, "file": "Divider%03d.xhtml" % (i + 1),
                "slot": slot, "alt": "divider%d" % (i + 1), "starts_chapter": starts_chapter}
        if starts_chapter:
            if slot in chapter_start:
                raise PlanError("more than one divider is marked starts_chapter for section %d" % slot)
            chapter_start[slot] = info
        divider_infos.append(info)
        pages[info["file"]] = wrap_xhtml(
            '  <div class="illus duokan-image-single"><img alt="%s" src="../Images/%s"/></div>' % (
                info["alt"], esc_attr(name)))

    # ---- helpers to render blocks ---------------------------------------
    inline_images = {}   # source path -> output basename
    inline_order = []

    def register_inline(srcpath, bytes_extra=None):
        if srcpath in inline_images:
            return inline_images[srcpath]
        if mode == "loose":
            # loose mode: the user has already renamed the image; keep that name
            name = Path(srcpath).name
            if name not in images:
                raise FileNotFoundError("loose inline image missing in images dir: %s" % srcpath)
            inline_images[srcpath] = name
            return name
        n = len(inline_order) + 1
        name = "%03d%s" % (n, image_ext("x" + ext_of(srcpath) if ext_of(srcpath) else ".jpg"))
        if bytes_extra is not None:
            images[name] = bytes_extra
        else:
            images[name] = src.read(srcpath)
        image_sources[name] = src.actual_name(srcpath) or srcpath
        inline_images[srcpath] = name
        inline_order.append(srcpath)
        return name

    def image_block(name, alt=None):
        alt = alt or posixpath.splitext(name)[0]
        return '    <div class="illus duokan-image-single"><img alt="%s" src="../Images/%s"/></div>' % (esc_attr(alt), esc_attr(name))

    def render_blocks(blocks, heading_style, skip_images=None):
        """heading_style: 'section' (first heading pius1, later biaoti2) or 'back' (first heading h4.illus1)."""
        out = []
        first_heading = [True]
        skip_images = skip_images or set()
        note_defs = {}
        for b in blocks:
            if b.get("kind") == "footnote_def":
                fid = b.get("id") or ""
                if not fid:
                    raise PlanError("footnote definition has no id: %r" % (b.get("text", "")[:40],))
                if fid in note_defs:
                    raise PlanError("duplicate footnote definition id in one section: %s" % fid)
                note_defs[fid] = b
        note_numbers = {}
        note_order = []
        note_ref_ids = {}
        reference_count = [0]
        flushed_notes = [0]

        def render_inner(inner):
            inner = linkify_html(inner)
            # EPUB2 frequently wraps the noteref in its own <sup>; the
            # generated anchor already contains the superscripted icon.
            inner = re.sub(r"<sup>\s*(" + _NOTE_REF_RE.pattern + r")\s*</sup>", r"\1", inner, flags=re.S)

            def replace_ref(m):
                target = m.group(1)
                if target not in note_defs:
                    raise PlanError("footnote reference points to missing definition %r; ask the user, do not guess" % target)
                if target not in note_numbers:
                    note_numbers[target] = len(note_order) + 1
                    note_order.append(target)
                n = note_numbers[target]
                # One footnote may be cited more than once. Every citation
                # needs a distinct anchor id, while all of them can jump to
                # the same aside. The aside returns to the first citation.
                reference_count[0] += 1
                ref_id = reference_count[0]
                note_ref_ids.setdefault(target, ref_id)
                return ('<a class="duokan-footnote" epub:type="noteref" href="#note%d" '
                        'id="note_ref%d"><sup><img alt="note" class="footnote" '
                        'src="../Images/note.png"/></sup></a>' % (n, ref_id))

            return _NOTE_REF_RE.sub(replace_ref, inner)

        def emit_pending_notes():
            while flushed_notes[0] < len(note_order):
                target = note_order[flushed_notes[0]]
                n = flushed_notes[0] + 1
                ref_id = note_ref_ids[target]
                b = note_defs[target]
                inner = linkify_html(b.get("html", esc_text(b.get("text", ""))))
                out.append(
                    '    <aside epub:type="footnote" id="note%d"><a href="#note_ref%d"></a>'
                    '<ol class="duokan-footnote-content" style="list-style:none">'
                    '<li class="duokan-footnote-item" id="note%d" value="%d">%s</li>'
                    '</ol></aside>' % (n, ref_id, n, n, inner))
                flushed_notes[0] += 1

        def meaningful_after(i):
            saw_blank_break = False
            for b in blocks[i + 1:]:
                kind = b.get("kind")
                if kind == "footnote_def":
                    continue
                if kind == "image" and b.get("src") in skip_images:
                    continue
                if kind in ("para", "subhead") and not clean_ws(b.get("text", "")) and "<img" not in (b.get("html") or ""):
                    if _BLANK_BR_HTML_RE.fullmatch((b.get("html") or "").strip()):
                        saw_blank_break = True
                    continue
                return not saw_blank_break
            return False

        def emit_heading(inner):
            inner = render_inner(inner)
            if heading_style == "back":
                cls = "illus1"
                out.append('    <h4 class="%s">%s</h4>' % (cls, inner))
            else:
                cls = "pius1" if first_heading[0] else "biaoti2"
                out.append('    <p class="%s">%s</p>' % (cls, inner))

        for i, b in enumerate(blocks):
            kind = b.get("kind")
            if kind == "image":
                if b.get("src") in skip_images:
                    continue
                name = register_inline(b["src"])
                out.append(image_block(name))
                if meaningful_after(i):
                    out.append('    <p><br /></p>')
            elif kind == "heading":
                emit_heading(b.get("html", esc_text(b.get("text", ""))))
                first_heading[0] = False
            elif kind == "subhead":
                out.append('    <p class="biaoti2">%s</p>' % render_inner(b.get("html", esc_text(b.get("text", "")))))
            elif kind == "para":
                if is_separator_block(b):
                    out.append('    <p><br /></p>')
                    out.append('    <p class="biaoti1">%s</p>' % linkify_html(b.get("html", esc_text(b.get("text", "")))))
                    out.append('    <p><br /></p>')
                elif _BLANK_BR_HTML_RE.fullmatch((b.get("html") or "").strip()):
                    out.append('    <p><br /></p>')
                else:
                    out.append('    <p>%s</p>' % render_inner(b.get("html", esc_text(b.get("text", "")))))
                emit_pending_notes()
            elif kind == "footnote_def":
                continue
            emit_pending_notes()
        for fid in note_defs:
            if fid not in note_numbers:
                notes.append("footnote definition not referenced anywhere in its section: %s" % fid)
        return out

    def collect_epub_blocks(items):
        """Extract source XHTML items in order into template-neutral blocks."""
        allblocks = []
        for it in items:
            if it["type"] == "image":
                allblocks.append({"kind": "image", "src": it["source"]})
            elif it["type"] == "text":
                data = src.read(it["source"])
                allblocks.extend(extract_blocks(data, it["source"]))
            elif it["type"] == "blocks":
                allblocks.extend(it.get("blocks", []))
        return allblocks

    def render_epub_items(items, heading_style, skip_images=None):
        """Extract source XHTML items in order and render their blocks."""
        return render_blocks(collect_epub_blocks(items), heading_style, skip_images)

    # ---- cover page -----------------------------------------------------
    cover_body = COVER_BLANK_BODY
    if cover_name:
        cover_body = '  <div class="cover illus"><img alt="cover" class="coverborder" src="../Images/%s"/></div>' % esc_attr(cover_name)
    elif cover_spec == "omit":
        pass
    else:
        blank_pages.append(("cover.xhtml", "没有封面图"))
    if cover_spec != "omit":
        pages["cover.xhtml"] = wrap_xhtml(cover_body)
        page_order.append({"file": "cover.xhtml", "kind": "cover"})

    # ---- title page -----------------------------------------------------
    tx = plan.get("title_xhtml")
    if tx != "omit":
        if tx:
            tpath = Path(resolve_against(tx, plan_dir))
            title_text = tpath.read_text(encoding="utf-8")
            if not plan.get("template_clone") and (re.search(r"<style[\s>]", title_text, re.I) or re.search(r"\sstyle\s*=", title_text, re.I)):
                raise PlanError("title_xhtml must use classes from style.css/extra_css, not inline style or a <style> block: %s" % tx)
            pages["title.xhtml"] = title_text
            if not re.search(r"\btitle\d+\b", title_text):
                notes.append("title_xhtml does not use any titleN class (title1/title2/title3...)")
        else:
            pages["title.xhtml"] = wrap_xhtml(TITLE_BLANK_BODY)
            blank_pages.append(("title.xhtml", "副封面需手工设计（按封面文字风格）"))
        page_order.append({"file": "title.xhtml", "kind": "title"})

    # ---- message --------------------------------------------------------
    msg = plan.get("message", {})
    if msg != "omit" and msg is not None:
        msg_rendered = []
        msg_notice = None
        msg_secondary = []
        msg_secondary_rendered = []
        if isinstance(msg, dict) and msg.get("items"):
            # Source colophon page: every paragraph is the original text wrapped
            # in the template's centered .message style. Inline markup (links,
            # emphasis) survives. A dash-only line and the following legal /
            # reading-tip lines mirror the reference page's .em08 footer.
            msg_source_blocks = []
            for b in collect_epub_blocks(msg["items"]):
                kind = b.get("kind")
                if kind == "heading":
                    continue
                if kind == "image":
                    if b.get("src") in divider_sources:
                        continue
                    msg_source_blocks.append(b)
                elif kind in ("para", "subhead"):
                    inner = b.get("html") or esc_text(b.get("text", ""))
                    if not inner.strip():
                        continue
                    msg_source_blocks.append(b)
            split_at = None
            for bi, b in enumerate(msg_source_blocks):
                if message_rule_text(b) or message_is_disclaimer(b):
                    split_at = bi
                    break
            if split_at is None:
                msg_primary, msg_secondary = msg_source_blocks, []
            elif message_rule_text(msg_source_blocks[split_at]):
                msg_primary = msg_source_blocks[:split_at]
                msg_notice = msg_source_blocks[split_at]
                msg_secondary = msg_source_blocks[split_at + 1:]
            else:
                msg_primary = msg_source_blocks[:split_at]
                msg_secondary = msg_source_blocks[split_at:]

            def emit_message_block(b):
                kind = b.get("kind")
                if kind == "image":
                    name = register_inline(b["src"])
                    return "      " + image_block(name).strip()
                inner = linkify_html(b.get("html") or esc_text(b.get("text", "")))
                if message_rule_text(b):
                    return '      <p class="message center">%s</p>' % inner
                if message_is_red_notice(b):
                    return '      <p class="message" style="color: red">%s</p>' % inner
                return '      <p class="message">%s</p>' % inner

            msg_rendered = [emit_message_block(b) for b in msg_primary]
            msg_secondary_rendered = [emit_message_block(b) for b in msg_secondary]
        elif isinstance(msg, dict) and not msg.get("items") and any(
                isinstance(v, (str, int, float)) and str(v).strip() for v in msg.values() if v is not None):
            for k, v in msg.items():
                if v is None or not str(v).strip():
                    continue
                msg_rendered.append('      <p class="message">%s：%s</p>' % (
                    esc_text(str(k)), linkify_html(esc_text(str(v)))))
        if msg_rendered or msg_notice is not None or msg_secondary_rendered:
            parts = ['  <div>', '    <h4 class="illus1">制作信息</h4>']
            if msg_rendered:
                parts += ['    <div class="illus1 center">'] + msg_rendered + ['    </div>']
            if msg_notice is not None:
                parts.append("    " + emit_message_block(msg_notice).strip())
            if msg_secondary_rendered:
                parts += ['    <div class="em08 center">'] + msg_secondary_rendered + ['    </div>']
            parts.append('  </div>')
            pages["message.xhtml"] = wrap_xhtml("\n\n".join(parts))
        else:
            pages["message.xhtml"] = wrap_xhtml(MESSAGE_BLANK_BODY)
            blank_pages.append(("message.xhtml", "制作信息未由用户提供"))
        page_order.append({"file": "message.xhtml", "kind": "message"})

    # ---- summary --------------------------------------------------------
    summ = plan.get("summary", "blank")
    if summ != "omit":
        text = ""
        if isinstance(summ, dict):
            text = summ.get("text") or ""
        elif isinstance(summ, str) and summ not in ("blank", "omit", ""):
            text = summ
        normalized_summary = normalize_summary_text(text)
        if normalized_summary:
            parts = ['  <div>', '    <h4 class="illus1">简介</h4>']
            for para in normalized_summary.split("\n"):
                parts.append('    <p>%s</p>' % linkify_html(esc_text(para)))
            parts.append('  </div>')
            pages["summary.xhtml"] = wrap_xhtml("\n\n".join(parts))
        else:
            pages["summary.xhtml"] = wrap_xhtml(SUMMARY_BLANK_BODY)
            blank_pages.append(("summary.xhtml", "简介为空"))
        page_order.append({"file": "summary.xhtml", "kind": "summary"})

    # ---- illustrations --------------------------------------------------
    illus = plan.get("illustrations", [])
    if mode == "loose" and illus == "auto":
        if images_dir and images_dir.is_dir():
            cand = []
            for n in images:
                m = re.match(r"^co(\d+)\.(jpg|jpeg|png|gif|webp)$", n, re.I)
                if m:
                    cand.append((int(m.group(1)), n))
            illus = [n for _, n in sorted(cand)]
        else:
            illus = []
    if not isinstance(illus, list):
        illus = []
    illus_names = []
    illus_pages = []
    contents_illus_file = None
    for i, item in enumerate(illus):
        output_file = "illus%d.xhtml" % (i + 1)
        contents_nav = False
        if isinstance(item, dict):
            srcp = item.get("source") or item.get("src")
            custom_file = item.get("file")
            if custom_file is not None:
                if (not isinstance(custom_file, str)
                        or not re.fullmatch(r"[A-Za-z][A-Za-z0-9_-]*\.xhtml", custom_file)):
                    raise PlanError("illustrations[%d].file must be a plain safe .xhtml basename: %r"
                                    % (i, custom_file))
                if re.fullmatch(r"(?:illus\d+|Section\d+|Divider\d+|cover|title|message|summary|Postscript|Ebook|contents)\.xhtml",
                                custom_file):
                    raise PlanError("illustrations[%d].file conflicts with a fixed page name: %s"
                                    % (i, custom_file))
                output_file = custom_file
            contents_nav = item.get("contents_nav", False)
            if not isinstance(contents_nav, bool):
                raise PlanError("illustrations[%d].contents_nav must be true or false" % i)
            if contents_nav and custom_file is None:
                # The illustrated contents lead is its own fixed-name page so
                # the 目录 entry can point to it before the text contents page.
                output_file = "contents-illus.xhtml"
        else:
            srcp = item
        if not srcp:
            continue
        if output_file in pages or any(p["file"] == output_file for p in illus_pages):
            raise PlanError("illustration output filename is duplicated or reserved: " + output_file)
        if contents_nav:
            if contents_illus_file is not None:
                raise PlanError("only one illustration may set contents_nav=true")
            contents_illus_file = output_file
        if mode == "epub":
            name = "co%d%s" % (i + 1, image_ext(srcp))
            images[name] = src.read(srcp)
            image_sources[name] = src.actual_name(srcp) or srcp
        else:
            name = Path(srcp).name
            if not have_image(name):
                raise FileNotFoundError("illustration missing in loose images: %s" % name)
        illus_names.append(name)
        illus_pages.append({"file": output_file, "contents_nav": contents_nav})
    for i, (name, meta) in enumerate(zip(illus_names, illus_pages)):
        pages[meta["file"]] = wrap_xhtml(
            '  <div class="illus duokan-image-single"><img alt="co%d" src="../Images/%s"/></div>' % (i + 1, esc_attr(name)))
        entry = {"file": meta["file"], "kind": "illustration"}
        if meta["contents_nav"]:
            entry["contents_nav"] = True
        page_order.append(entry)
    # ---- items (small images etc.) -------------------------------------
    item_names = []
    for n, it in enumerate(plan.get("items", []) or []):
        srcp = it.get("source") or it.get("src")
        if not srcp:
            continue
        if "name" in it and it["name"]:
            name = it["name"]
        else:
            name = "item%02d%s" % (n + 1, image_ext(srcp))
        if mode == "epub":
            images[name] = src.read(srcp)
            image_sources[name] = src.actual_name(srcp) or srcp
            item_names.append(name)
        else:
            pass

    # ---- sections -------------------------------------------------------
    built_sections = []
    section_count = 0
    for s in plan.get("sections", []):
        if not isinstance(s, dict) or s.get("omit"):
            continue
        idx = section_count
        section_count += 1
        title = s.get("title") or ("Section%03d" % idx)
        if mode == "loose":
            blocks = normalize_body_blocks(load_blocks_for(s, plan_dir) or [])
            if blocks is None:
                blocks = s.get("blocks", [])
            if not blocks:
                blocks = normalize_body_blocks(s.get("blocks", []))
            blocks = apply_style_edits_to_blocks(blocks, style_by_section.get(idx, []), idx)
            rendered = render_blocks(blocks, "section", divider_sources)
        else:
            blocks = normalize_body_blocks(collect_epub_blocks(s.get("items", [])))
            blocks = apply_style_edits_to_blocks(blocks, style_by_section.get(idx, []), idx)
            rendered = render_blocks(blocks, "section", divider_sources)
        # heading fallback: if no heading block was rendered, use the TOC/title label
        has_heading = any(('class="pius1"' in x or 'class="biaoti2"' in x) for x in rendered)
        if not has_heading:
            if not heading_fallback_confirmed(plan):
                raise PlanError(
                    "Section%03d (%s) has no source pius1/biaoti2 heading. Do not silently "
                    "insert or merge one: ask the user whether to generate a heading from the "
                    "title and remove the following blank paragraph. After the user replies, "
                    "record it with: confirm <plan> %s --user-said \"<user's actual reply>\""
                    % (idx, title or "(unnamed)", HEADING_FALLBACK_TOPIC))
            if title:
                rendered.insert(0, '    <p class="pius1">%s</p>' % esc_text(title))
        rendered = drop_blank_after_pius1(rendered)
        fname = "Section%03d.xhtml" % idx
        body = "  <div>\n" + "\n\n".join(rendered) + "\n  </div>"
        pages[fname] = wrap_xhtml(body)
        page_order.append({"file": fname, "kind": "section", "title": title})
        built_sections.append({"file": fname, "title": title})
    # ---- postscript -----------------------------------------------------
    built_post = None
    post = plan.get("postscript")
    if post != "omit":
        fname = "Postscript.xhtml"
        title = "后记"
        if isinstance(post, dict) and post.get("title"):
            title = post["title"]
        if isinstance(post, dict) and (post.get("items") or post.get("blocks_file")):
            if mode == "loose":
                blocks = normalize_body_blocks(load_blocks_for(post, plan_dir) or post.get("blocks", []))
                rendered = render_blocks(blocks, "back", divider_sources)
            else:
                blocks = normalize_body_blocks(collect_epub_blocks(post.get("items", [])))
                rendered = render_blocks(blocks, "back", divider_sources)
            has_heading = any("<h4 " in x for x in rendered)
            if not has_heading and title:
                rendered.insert(0, '    <h4 class="illus1">%s</h4>' % esc_text(title))
            pages[fname] = wrap_xhtml("  <div>\n" + "\n\n".join(rendered) + "\n  </div>")
        else:
            pages[fname] = wrap_xhtml(POSTSCRIPT_BLANK_BODY)
            blank_pages.append(("Postscript.xhtml", "后记为空"))
        built_post = {"file": fname, "title": title}
        page_order.append({"file": fname, "kind": "postscript", "title": title})

    # ---- ebook (optional special) ---------------------------------------
    built_ebook = None
    eb = plan.get("ebook")
    if eb not in (None, "omit"):
        fname = "Ebook.xhtml"
        title = "特典"
        if isinstance(eb, dict) and eb.get("title"):
            title = eb["title"]
        if isinstance(eb, dict) and (eb.get("items") or eb.get("blocks_file")):
            if mode == "loose":
                blocks = load_blocks_for(eb, plan_dir) or eb.get("blocks", [])
                rendered = render_blocks(blocks, "back", divider_sources)
            else:
                rendered = render_epub_items(eb.get("items", []), "back", divider_sources)
            has_heading = any("<h4 " in x for x in rendered)
            if not has_heading and title:
                rendered.insert(0, '    <h4 class="illus1">%s</h4>' % esc_text(title))
            pages[fname] = wrap_xhtml("  <div>\n" + "\n\n".join(rendered) + "\n  </div>")
        else:
            pages[fname] = wrap_xhtml(EBOOK_BLANK_BODY)
            blank_pages.append(("Ebook.xhtml", "用户说特典存在但还没有内容"))
        built_ebook = {"file": fname, "title": title}
        page_order.append({"file": fname, "kind": "ebook", "title": title})

    # ---- insert user-confirmed standalone dividers ------------------------
    if divider_infos:
        by_slot = {}
        for info in divider_infos:
            by_slot.setdefault(info["slot"], []).append(info)

        def divider_page(info):
            return {"file": info["file"], "kind": "divider", "title": "章节隔页", "source": info["source"]}

        augmented = []
        sec_i = 0
        for ent in page_order:
            if ent["kind"] == "section":
                for info in by_slot.get(sec_i, []):
                    augmented.append(divider_page(info))
                sec_i += 1
            augmented.append(ent)
        if by_slot.get(built_section_total):
            at = next((i for i, e in enumerate(augmented) if e["kind"] in ("postscript", "ebook")),
                      len(augmented))
            augmented[at:at] = [divider_page(info) for info in by_slot[built_section_total]]
        page_order = augmented

    # ---- contents page --------------------------------------------------
    contents_entries = []
    for idx, s in enumerate(built_sections):
        target = chapter_start.get(idx, {}).get("file", s["file"])
        contents_entries.append((target, s["title"]))
    if built_post:
        contents_entries.append(("Postscript.xhtml", built_post["title"]))

    cloned_contents = False
    tc_contents = tc.get("contents_xhtml") if tc else None
    if tc_contents:
        tp_contents = Path(resolve_against(tc_contents, plan_dir))
        if tp_contents.is_file():
            raw_contents = tp_contents.read_text(encoding="utf-8")
            anchor_re = re.compile(r"<a\b(?P<attrs>[^>]*)>(?P<body>.*?)</a\s*>", re.I | re.S)
            anchors = list(anchor_re.finditer(raw_contents))
            # Each entry is normally <p class="mulu"><a ...>…</a></p>.  Treat a
            # complete entry as the prototype so a different chapter count can
            # also reuse the finished volume's classes/styles (the last entry
            # is repeated when the new volume has more entries).
            slot_matches = [m for m in re.finditer(r"<p\b[^>]*>.*?</p\s*>", raw_contents, re.I | re.S)
                            if anchor_re.search(m.group(0))]

            def rewritten_anchor(am, target, label):
                attrs, n = re.subn(
                    r"(\bhref\s*=\s*)([\"'])(.*?)\2",
                    lambda mm: mm.group(1) + mm.group(2) + esc_attr(target) + mm.group(2),
                    am.group("attrs"), count=1, flags=re.I)
                if n != 1:
                    raise ValueError("contents link has no href")
                return ("<a" + attrs + ">"
                        + relabel_anchor_preserving_markup(am.group("body"), label) + "</a>")

            if slot_matches and len(slot_matches) == len(anchors):
                rebuilt_slots = []
                ok = True
                for i, (target, label) in enumerate(contents_entries):
                    template_slot = slot_matches[i if i < len(slot_matches) else -1].group(0)
                    slot_anchor = anchor_re.search(template_slot)
                    if not slot_anchor:
                        ok = False
                        break
                    try:
                        new_anchor = rewritten_anchor(slot_anchor, target, label)
                    except ValueError:
                        ok = False
                        break
                    rebuilt_slots.append(template_slot[:slot_anchor.start()] + new_anchor + template_slot[slot_anchor.end():])
                if ok:
                    separators = [raw_contents[slot_matches[i].end():slot_matches[i + 1].start()]
                                  for i in range(len(slot_matches) - 1)]
                    if not separators:
                        separators = ["\n\n    "]
                    rebuilt = [raw_contents[:slot_matches[0].start()]]
                    for i, slot in enumerate(rebuilt_slots):
                        if i:
                            rebuilt.append(separators[min(i - 1, len(separators) - 1)])
                        rebuilt.append(slot)
                    rebuilt.append(raw_contents[slot_matches[-1].end():])
                    pages["contents.xhtml"] = normalize_contents_markup("".join(rebuilt))
                    cloned_contents = True
                    notes.append("cloned finished-volume contents page: entry classes/styles/inner markup kept, labels/links replaced (%d entries from %d template prototypes)"
                                 % (len(contents_entries), len(slot_matches)))
            if not cloned_contents and len(anchors) == len(contents_entries) and anchors:
                rebuilt = []
                cursor = 0
                ok = True
                for am, (target, label) in zip(anchors, contents_entries):
                    try:
                        new_anchor = rewritten_anchor(am, target, label)
                    except ValueError:
                        ok = False
                        break
                    rebuilt.append(raw_contents[cursor:am.start()])
                    rebuilt.append(new_anchor)
                    cursor = am.end()
                if ok:
                    rebuilt.append(raw_contents[cursor:])
                    pages["contents.xhtml"] = normalize_contents_markup("".join(rebuilt))
                    cloned_contents = True
                    notes.append("cloned finished-volume contents page: link attributes and inner markup kept, labels/links replaced")
            if not cloned_contents:
                notes.append("template contents page has %d toc links for %d new entries; used default contents markup instead"
                             % (len(anchors), len(contents_entries)))
        else:
            notes.append("template contents clone file is missing; used default contents markup")
    if not cloned_contents:
        cparts = ['  <div class="bold illus1" style="margin: 0;">', '    <p class="contents"><b>Contents</b></p>']
        for target, label in contents_entries:
            cparts.append('    <p class="mulu"><a class="no-d" href="%s">%s</a></p>'
                          % (target, esc_text(normalize_body_text(label))))
        cparts.append("  </div>")
        pages["contents.xhtml"] = normalize_contents_markup(wrap_xhtml("\n".join(cparts)))
    # insert contents before the first divider/section in the spine order
    new_order = []
    for ent in page_order:
        if ent["file"] == "contents.xhtml":
            continue
        if ent["kind"] in ("divider", "section") and not any(x["file"] == "contents.xhtml" for x in new_order):
            new_order.append({"file": "contents.xhtml", "kind": "contents"})
        new_order.append(ent)
    if not any(x["file"] == "contents.xhtml" for x in new_order):
        new_order.append({"file": "contents.xhtml", "kind": "contents"})
    # ensure Postscript and Ebook stay after sections already in page_order order
    page_order = new_order

    # ---- package only the images that are actually referenced -------------
    referenced_images = referenced_image_names(pages)
    referenced_images.update(extra_kept_names)
    # The template's note icon is always part of the book (never renamed).
    images["note.png"] = (ASSETS / "Images" / "note.png").read_bytes()
    referenced_images.add("note.png")
    missing_images = sorted(n for n in referenced_images if n not in images)
    if missing_images:
        raise PlanError("pages reference images that are not in the source/items/loose images: "
                        + ", ".join(missing_images))
    images = {n: b for n, b in images.items() if n in referenced_images}
    if mode == "epub":
        used_source_images = {image_sources[n] for n in images if n in image_sources}
        unused_images = sorted(n for n in source_images if n not in used_source_images)
    else:
        unused_images = sorted(n for n in loose_available_images if n not in images)
    for n in item_names:
        if n in images:
            notes.append("copied small image -> %s" % n)

    # ---- fonts ------------------------------------------------------------
    # Default: embed the user's complete font files unchanged (only the
    # internal EPUB filename is a slot name such as illus1.ttf). Subsetting is
    # an explicit opt-in; never run it or require fontTools by default.
    if subset_fonts:
        font_subsetting = subset_title_fonts(fonts, pages, css_text, scratch_dir=plan_dir)
        if font_subsetting["errors"]:
            for err in font_subsetting["errors"]:
                print("FONT SUBSETTING ERROR: " + err, file=sys.stderr)
            raise PlanError("font subsetting failed; the original supplied fonts were not changed. "
                            "Give these errors to the user, fix/replace the fonts or pyftsubset, then rebuild.")
        font_subsetting["enabled"] = True
        font_subsetting["mode"] = "subset"
    else:
        font_subsetting = {
            "enabled": False,
            "mode": "full",
            "subsetted": [],
            "kept_full": [
                {"file": fn, "bytes": len(data), "reason": "complete font embedded by default"}
                for fn, data in sorted(fonts.items())
            ],
            "errors": [],
            "missing_glyphs": {},
        }

    # ---- output helpers -------------------------------------------------
    def page_media(name):
        return "application/xhtml+xml"

    # ids
    used_ids = set()

    def make_id(base):
        b = re.sub(r"[^A-Za-z0-9_.-]", "_", base)
        if not re.match(r"[A-Za-z_]", b):
            b = "x" + b
        c = b
        i = 2
        while c in used_ids:
            c = "%s_%d" % (b, i)
            i += 1
        used_ids.add(c)
        return c

    manifest = ['    <item id="ncx" href="toc.ncx" media-type="application/x-dtbncx+xml"/>']
    cover_image_id = None
    # fixed order of images in manifest: cover, co*, numbered, note, others sorted
    def img_sort_key(n):
        if n.startswith("cover."):
            return (0, n)
        m = re.match(r"co(\d+)\.", n)
        if m:
            return (1, int(m.group(1)))
        m = re.match(r"\d+\.", n)
        if m:
            return (2, n)
        if n.startswith("note."):
            return (3, n)
        return (4, n)
    for name in sorted(images, key=img_sort_key):
        iid = make_id(name)
        if name == cover_name:
            cover_image_id = iid
        manifest.append('    <item id="%s" href="Images/%s" media-type="%s"/>' % (esc_attr(iid), esc_attr(name), media_type_for(name)))
    for name in sorted(fonts):
        iid = make_id(name)
        manifest.append('    <item id="%s" href="Fonts/%s" media-type="%s"/>' % (esc_attr(iid), esc_attr(name), media_type_for(name)))
    manifest.append('    <item id="style.css" href="Styles/style.css" media-type="text/css"/>')
    for ent in page_order:
        fn = ent["file"]
        iid = make_id(fn)
        ent["id"] = iid
        manifest.append('    <item id="%s" href="Text/%s" media-type="application/xhtml+xml"/>' % (esc_attr(iid), esc_attr(fn)))

    # ---- metadata / OPF ------------------------------------------------
    md = plan.get("metadata", {}) or {}
    title = md.get("title") or "Untitled"
    creators = md.get("creators") or ([md["creator"]] if md.get("creator") else [])
    language = md.get("language") or XHTML_LANG
    if language == "zh":
        language = "zh-CN"
    identifier = md.get("identifier") or ("urn:uuid:%s" % uuid.uuid4())
    date = md.get("date") or _dt.date.today().isoformat()
    desc = md.get("description") or ""
    meta_lines = ['    <dc:identifier id="BookId" opf:scheme="UUID">%s</dc:identifier>' % esc_value(identifier),
                  '    <dc:title>%s</dc:title>' % esc_value(title),
                  '    <dc:language>%s</dc:language>' % esc_value(language)]
    for c in creators:
        meta_lines.append('    <dc:creator opf:role="aut">%s</dc:creator>' % esc_value(c))
    meta_lines.append('    <dc:date opf:event="modification">%s</dc:date>' % esc_value(date))
    if md.get("publisher"):
        meta_lines.append('    <dc:publisher>%s</dc:publisher>' % esc_value(md["publisher"]))
    for s in md.get("subjects", []) or []:
        meta_lines.append('    <dc:subject>%s</dc:subject>' % esc_value(s))
    if md.get("source"):
        meta_lines.append('    <dc:source>%s</dc:source>' % esc_value(md["source"]))
    if md.get("rights"):
        meta_lines.append('    <dc:rights>%s</dc:rights>' % esc_value(md["rights"]))
    if desc:
        meta_lines.append('    <dc:description>%s</dc:description>' % esc_value(desc))
    if cover_image_id:
        meta_lines.append('    <meta name="cover" content="%s"/>' % esc_attr(cover_image_id))

    spine_lines = []
    for ent in page_order:
        attrs = ""
        if ent["kind"] == "cover":
            attrs = ' properties="duokan-page-fullscreen"'
        elif ent["kind"] in ("illustration", "divider"):
            attrs = ' properties="duokan-page-fitwindow"'
        spine_lines.append('    <itemref idref="%s"%s/>' % (esc_attr(ent["id"]), attrs))

    guide_lines = ['    <reference type="cover" title="封面" href="Text/cover.xhtml"/>']
    if contents_illus_file:
        guide_lines.append('    <reference type="toc" title="目录" href="Text/%s"/>'
                           % esc_attr(contents_illus_file))
    opf = ('<?xml version="1.0" encoding="utf-8"?>\n'
           '<package version="2.0" unique-identifier="BookId" xmlns="http://www.idpf.org/2007/opf">\n'
           '  <metadata xmlns:dc="http://purl.org/dc/elements/1.1/" xmlns:opf="http://www.idpf.org/2007/opf">\n'
           + "\n".join(meta_lines) + '\n'
           '  </metadata>\n'
           '  <manifest>\n' + "\n".join(manifest) + '\n  </manifest>\n'
           '  <spine toc="ncx">\n' + "\n".join(spine_lines) + '\n  </spine>\n'
           '  <guide>\n' + "\n".join(guide_lines) + '\n  </guide>\n'
           '</package>\n')
    files["OEBPS/content.opf"] = opf.encode("utf-8")

    # ---- toc.ncx --------------------------------------------------------
    nav = [("封面", "cover.xhtml")]
    if any(e["kind"] == "message" for e in page_order):
        nav.append(("制作信息", "message.xhtml"))
    if any(e["kind"] == "summary" for e in page_order):
        nav.append(("简介", "summary.xhtml"))
    if illus_names:
        nav.append(("彩页", illus_pages[0]["file"]))
    contents_nav_file = contents_illus_file or "contents.xhtml"
    nav.append(("目录", contents_nav_file))
    sec_i = 0
    for e in page_order:
        if e["kind"] == "section":
            nav.append((e["title"], chapter_start.get(sec_i, {}).get("file", e["file"])))
            sec_i += 1
    if built_post:
        nav.append((built_post["title"], built_post["file"]))
    if built_ebook:
        nav.append((built_ebook["title"], built_ebook["file"]))

    ncx = ['<?xml version="1.0" encoding="UTF-8"?>',
           '<!DOCTYPE ncx PUBLIC "-//NISO//DTD ncx 2005-1//EN"',
           '   "http://www.daisy.org/z3986/2005/ncx-2005-1.dtd">',
           '', '<ncx xmlns="http://www.daisy.org/z3986/2005/ncx/" version="2005-1">',
           '  <head>',
           '    <meta name="dtb:uid" content="%s"/>' % esc_attr(identifier),
           '    <meta name="dtb:depth" content="1"/>',
           '    <meta name="dtb:totalPageCount" content="0"/>',
           '    <meta name="dtb:maxPageNumber" content="0"/>',
           '  </head>', '  <docTitle>', '    <text>%s</text>' % esc_value(title), '  </docTitle>', '  <navMap>']
    for i, (label, fn) in enumerate(nav, 1):
        ncx.append('    <navPoint id="navPoint-%d" playOrder="%d">' % (i, i))
        ncx.append('      <navLabel>')
        ncx.append('        <text>%s</text>' % esc_value(label))
        ncx.append('      </navLabel>')
        ncx.append('      <content src="Text/%s"/>' % esc_attr(fn))
        ncx.append('    </navPoint>')
    ncx += ['  </navMap>', '</ncx>', '']
    files["OEBPS/toc.ncx"] = "\n".join(ncx).encode("utf-8")

    for n in sorted(pages):
        page = pages[n]
        if isinstance(page, bytes):
            page = page.decode("utf-8")
        files["OEBPS/Text/" + n] = compact_xhtml_markup(page)
    for n, b in images.items():
        files["OEBPS/Images/" + n] = b
    for n, b in fonts.items():
        files["OEBPS/Fonts/" + n] = b

    # ---- write zip ------------------------------------------------------
    if out_path.exists():
        out_path.unlink()
    with zipfile.ZipFile(out_path, "w") as z:
        zi = zipfile.ZipInfo("mimetype")
        zi.compress_type = zipfile.ZIP_STORED
        z.writestr(zi, b"application/epub+zip")
        for name in sorted(files):
            if name == "mimetype":
                continue
            z.writestr(name, files[name], compress_type=zipfile.ZIP_DEFLATED)
    report = {
        "output": str(out_path),
        "metadata": dict(plan.get("metadata", {}) or {}),
        "pages": [e["file"] for e in page_order],
        "blank_pages": [b[0] for b in blank_pages],
        "blank_reasons": {b[0]: b[1] for b in blank_pages},
        "fonts": sorted(fonts),
        "fonts_required_by_css": required_fonts,
        "fonts_missing": font_warnings_with_missing,
        "font_warnings": font_warnings,
        "font_classes_added": auto_font_classes,
        "font_subsetting": font_subsetting,
        "template_css": template_css_info,
        "extra_images": [{"source": r.get("source"), "keep": r.get("keep"), "name": r.get("name")}
                         for r in (plan.get("extra_images") or [])],
        "style_edits_applied": [e["id"] for e in approved_style],
        "style_edits_rejected": [e["id"] for e in ((plan.get("japanese") or {}).get("edits") or [])
                                 if e.get("status") == "rejected"],
        "inline_images": inline_images,
        "illustrations": illus_names,
        "contents_illustration": contents_nav_file,
        "dividers": [{"file": d["file"], "source": d["source"], "before_section": d["slot"],
                      "starts_chapter": d["starts_chapter"]}
                     for d in divider_infos],
        "cover": cover_name,
        "packaged_images": sorted(images),
        "unused_images": unused_images,
        "notes": notes,
    }
    write_json(plan_dir / "build-report.json", report)
    if src:
        src.close()
    print("BUILD OK:", out_path)
    print("pages (%d): %s" % (len(page_order), ", ".join(e["file"] for e in page_order)))
    if blank_pages:
        print("BLANK SKELETON PAGES (ask the user: fill, or set 'omit' in plan):")
        for fn, why in blank_pages:
            print("  - %s: %s" % (fn, why))
    if unused_images:
        print("UNUSED IMAGES (%d, not packaged; tell the user which were not used):" % len(unused_images))
        for n in unused_images:
            print("  - " + n)
    else:
        print("UNUSED IMAGES: none")
    if font_warnings or font_warnings_with_missing:
        print("FONTS:")
        for w in font_warnings:
            print("  - " + w)
        if fonts and font_warnings_with_missing:
            print("  - missing files referenced by style.css: " + ", ".join(font_warnings_with_missing))
    return report


# ---------------------------------------------------------------------------
# verify
# ---------------------------------------------------------------------------

def verify_from_plan(plan_path):
    plan_path = Path(plan_path).resolve()
    base = plan_path.parent
    plan = json.loads(plan_path.read_text(encoding="utf-8"))
    out_path = Path(resolve_against(plan["output"], base))
    mode = plan.get("mode", "epub")
    errors, warnings = [], []

    def record_verification():
        try:
            digest = _sha256_file(out_path)
            size = out_path.stat().st_size
        except OSError:
            digest = None
            size = None
        record = {
            "format": "epub-maker-verify",
            "status": "PASS" if not errors else "FAIL",
            "output": str(out_path),
            "sha256": digest,
            "size": size,
            "verified_at": _dt.datetime.now().astimezone().isoformat(timespec="seconds"),
            "errors": list(errors),
            "warnings": list(warnings),
        }
        try:
            write_json(base / VERIFY_REPORT_NAME, record)
        except OSError as e:
            print("VERIFY RECORD WARNING: could not write %s: %s" % (base / VERIFY_REPORT_NAME, e))

    try:
        z = zipfile.ZipFile(out_path)
    except Exception as e:
        print("VERIFY FAIL: cannot open output: %s" % e)
        errors.append("cannot open output: %s" % e)
        record_verification()
        return 1
    names = set(n for n in z.namelist() if not n.endswith("/"))
    if "mimetype" not in names:
        errors.append("missing mimetype")
    else:
        infos = z.infolist()
        if infos[0].filename != "mimetype":
            errors.append("mimetype is not first zip entry")
        if z.getinfo("mimetype").compress_type != zipfile.ZIP_STORED:
            errors.append("mimetype must be stored uncompressed")
        if z.read("mimetype") != b"application/epub+zip":
            errors.append("mimetype content wrong")
    for req in ("META-INF/container.xml", "OEBPS/content.opf", "OEBPS/toc.ncx", "OEBPS/Styles/style.css"):
        if req not in names:
            errors.append("missing " + req)

    # all xml parse
    parsed = {}
    for n in sorted(names):
        if n.endswith((".xhtml", ".opf", ".ncx", ".xml")):
            try:
                parsed[n] = parse_xml(z.read(n))
            except Exception as e:
                errors.append("XML parse failed %s: %s" % (n, e))

    opf = parsed.get("OEBPS/content.opf")
    manifest_hrefs = set()
    spine_paths = []
    spine_props = {}
    if opf is not None:
        m_el = first_child(opf, "manifest")
        items = {}
        for it in (child_elems(m_el, "item") if m_el is not None else []):
            href = it.get("href", "")
            manifest_hrefs.add("OEBPS/" + href)
            items[it.get("id")] = "OEBPS/" + href
            if "OEBPS/" + href not in names:
                errors.append("manifest item missing in zip: " + href)
        sp = first_child(opf, "spine")
        for r in (child_elems(sp, "itemref") if sp is not None else []):
            p = items.get(r.get("idref"))
            if not p:
                errors.append("spine idref not in manifest: " + str(r.get("idref")))
            else:
                spine_paths.append(p)
                spine_props[p] = r.get("properties", "")
    # files not in manifest
    for n in sorted(names):
        if n.startswith("OEBPS/") and n not in manifest_hrefs and n not in ("OEBPS/content.opf", "OEBPS/toc.ncx"):
            warnings.append("file exists but not in OPF manifest: " + n)

    # internal links
    for n, root in parsed.items():
        if not n.endswith(".xhtml"):
            continue
        for el in root.iter():
            for attr in ("href", "src"):
                v = el.get(attr)
                if not v or v.startswith(("http:", "https:", "mailto:", "#", "data:")):
                    continue
                p, _frag = split_href(posixpath.dirname(n), v)
                if p and p not in names:
                    errors.append("broken link in %s: %s -> %s" % (n, attr, v))

    # ---- always-present template icon and standalone dividers ------------
    note_path = "OEBPS/Images/note.png"
    if note_path not in names:
        errors.append("missing template footnote icon: " + note_path)
    elif z.read(note_path) != (ASSETS / "Images" / "note.png").read_bytes():
        errors.append("note.png differs from the bundled template icon")

    enabled_for_div = [s for s in plan.get("sections", [])
                       if isinstance(s, dict) and not s.get("omit")]
    div_plan = plan.get("dividers", []) or []
    if not isinstance(div_plan, list):
        errors.append("dividers in plan.json is not a list")
        div_plan = []
    expected_dividers = []
    for i, d in enumerate(div_plan):
        fname = "Divider%03d.xhtml" % (i + 1)
        fpath = "OEBPS/Text/" + fname
        expected_dividers.append(fname)
        if fpath not in names:
            errors.append("missing generated divider " + fname)
            continue
        if fpath not in spine_paths:
            errors.append("divider not in spine: " + fname)
        slot = d.get("before_section") if isinstance(d, dict) else None
        if isinstance(slot, bool) or not isinstance(slot, int):
            errors.append("dividers[%d].before_section is not an integer" % i)
            continue
        if slot < len(enabled_for_div):
            target = "OEBPS/Text/Section%03d.xhtml" % slot
        else:
            target = next((p for p in ("OEBPS/Text/Postscript.xhtml", "OEBPS/Text/Ebook.xhtml")
                           if p in spine_paths), None)
        if target and fpath in spine_paths and target in spine_paths:
            a, b = spine_paths.index(fpath), spine_paths.index(target)
            if a >= b:
                errors.append("%s is not positioned before %s" % (fname, target))
            else:
                # Other dividers may share the slot; no text page may sit between.
                for mid in spine_paths[a + 1:b]:
                    if not posixpath.basename(mid).startswith("Divider"):
                        errors.append("%s is not immediately before %s" % (fname, target))
                        break
    if div_plan and not errors:
        # Confirm the divider is a standalone page, never an empty text section.
        for fn in expected_dividers:
            fp = "OEBPS/Text/" + fn
            if fp in names:
                root = parsed.get(fp)
                if root is not None and any(b.get("kind") != "image" and b.get("text", "").strip()
                                            for b in extract_blocks(z.read(fp), fp)):
                    errors.append("divider should contain only an image: " + fn)

    source = None
    if mode == "epub":
        source = Source(resolve_against(plan["source"], base))

    # ---- illustrations, including an optional illustrated contents lead ----
    illus_plan = plan.get("illustrations") or []
    expected_contents_lead = None
    if not isinstance(illus_plan, list):
        if illus_plan != "auto":
            errors.append("illustrations in plan.json is not a list")
        illus_plan = []
    expected_illus_files = set()
    for i, item in enumerate(illus_plan):
        if isinstance(item, dict):
            isp = item.get("source") or item.get("src")
            explicit_file = item.get("file")
            lead = item.get("contents_nav", False)
            if not isinstance(lead, bool):
                errors.append("illustrations[%d].contents_nav is not true or false" % i)
                lead = False
            fn = explicit_file if explicit_file is not None else (
                "contents-illus.xhtml" if lead else "illus%d.xhtml" % (i + 1))
        else:
            isp, fn, lead, explicit_file = item, "illus%d.xhtml" % (i + 1), False, None
        if not isp:
            if lead:
                errors.append("illustrations[%d] flags contents_nav without a source" % i)
            continue
        if (not isinstance(fn, str) or not re.fullmatch(r"[A-Za-z][A-Za-z0-9_-]*\.xhtml", fn)
                or (explicit_file is not None
                    and (fn in ("cover.xhtml", "title.xhtml", "message.xhtml", "summary.xhtml",
                               "Postscript.xhtml", "Ebook.xhtml", "contents.xhtml")
                         or re.fullmatch(r"(?:illus\d+|Section\d+|Divider\d+)\.xhtml", fn)))):
            errors.append("illustrations[%d] has invalid or reserved output filename: %r" % (i, fn))
            continue
        if fn in expected_illus_files:
            errors.append("illustration output filename is duplicated: " + fn)
        expected_illus_files.add(fn)
        fp = "OEBPS/Text/" + fn
        if fp not in names:
            errors.append("missing generated illustration " + fn)
            continue
        if fp not in spine_paths:
            errors.append("illustration not in spine: " + fn)
        elif "duokan-page-fitwindow" not in spine_props.get(fp, "").split():
            errors.append("illustration lacks duokan-page-fitwindow spine property: " + fn)
        root = parsed.get(fp)
        if root is not None:
            img_srcs = [el.get("src") for el in root.iter() if local(el.tag) == "img"]
            expected_src = "../Images/co%d%s" % (i + 1, image_ext(isp))
            if img_srcs != [expected_src]:
                errors.append("%s should contain exactly one illustration image %s, found %r"
                              % (fn, expected_src, img_srcs))
            if any(b.get("kind") != "image" and b.get("text", "").strip()
                   for b in extract_blocks(z.read(fp), fp)):
                errors.append("illustration page should contain only an image: " + fn)
            packed_name = posixpath.basename(expected_src)
            packed_path = "OEBPS/Images/" + packed_name
            if mode == "epub" and source is not None:
                try:
                    if packed_path in names and z.read(packed_path) != source.read(isp):
                        errors.append("illustration image bytes differ from source: " + packed_name)
                except Exception as e:
                    errors.append("cannot compare illustration image %s with source: %s" % (packed_name, e))
        if lead:
            if expected_contents_lead is not None:
                errors.append("more than one illustration flags contents_nav")
            expected_contents_lead = fp

    if expected_contents_lead is not None:
        contents_fp = "OEBPS/Text/contents.xhtml"
        if contents_fp not in names or contents_fp not in spine_paths:
            errors.append("contents.xhtml missing while an illustration flags contents_nav")
        elif expected_contents_lead in spine_paths:
            idx_lead = spine_paths.index(expected_contents_lead)
            if idx_lead + 1 >= len(spine_paths) or spine_paths[idx_lead + 1] != contents_fp:
                errors.append("contents illustration %s is not immediately before contents.xhtml"
                              % posixpath.basename(expected_contents_lead))
        # Both the NCX 目录 entry and OPF guide toc must open the illustrated lead.
        ncx_root = parsed.get("OEBPS/toc.ncx")
        expected_ncx_src = "Text/" + posixpath.basename(expected_contents_lead)
        toc_entries = []
        if ncx_root is not None:
            for np in ncx_root.iter():
                if local(np.tag) != "navPoint":
                    continue
                lab = next((x for x in np if local(x.tag) == "navLabel"), None)
                dst = next((x for x in np if local(x.tag) == "content"), None)
                if lab is not None and "".join(lab.itertext()).strip() == "目录":
                    toc_entries.append(dst.get("src") if dst is not None else None)
        if toc_entries != [expected_ncx_src]:
            errors.append("NCX 目录 must point to %s (found %r)" % (expected_ncx_src, toc_entries))
        guide_toc = []
        if opf is not None:
            guide = first_child(opf, "guide")
            for ref in (child_elems(guide, "reference") if guide is not None else []):
                if ref.get("type") == "toc":
                    guide_toc.append(ref.get("href"))
        if guide_toc != [expected_ncx_src]:
            errors.append("OPF guide toc must point to %s (found %r)" % (expected_ncx_src, guide_toc))

    # ---- text identity --------------------------------------------------
    def flow_text(blocks):
        return "".join(normalize_body_text(b.get("text", "")) for b in blocks
                       if b.get("kind") not in ("image", "footnote_def"))

    def footnote_texts(blocks):
        return sorted(canonical(normalize_body_text(b.get("text", ""))) for b in blocks
                      if b.get("kind") == "footnote_def")

    def out_blocks(path):
        return extract_blocks(z.read(path), path)

    # Every generated noteref must reach its own aside and back again.
    for n, root in parsed.items():
        if not n.endswith(".xhtml"):
            continue
        ids = {el.get("id") for el in root.iter() if el.get("id")}
        for el in root.iter():
            classes = (el.get("class") or "").split()
            if local(el.tag) == "a" and "duokan-footnote" in classes:
                href = el.get("href") or ""
                if not href.startswith("#") or href[1:] not in ids:
                    errors.append("footnote reference has no matching aside in %s: %s" % (n, href))
            if local(el.tag) == "aside" and is_footnote_def(el):
                fid = el.get("id") or ""
                backlinks = [x.get("href") for x in el.iter() if local(x.tag) == "a"]
                if not fid or not any((x or "").startswith("#") and (x or "")[1:] in ids for x in backlinks):
                    errors.append("footnote aside has no matching backlink in %s: %s" % (n, fid))

    if mode == "epub":
        built_sections = [s for s in plan.get("sections", []) if isinstance(s, dict) and not s.get("omit")]
        for i, s in enumerate(plan.get("sections", [])):
            if not isinstance(s, dict) or s.get("omit"):
                continue
        # map plan section index -> actual filename index is same as builder's (omit skipped)
        idx = 0
        for s in plan.get("sections", []):
            if not isinstance(s, dict) or s.get("omit"):
                continue
            fname = "OEBPS/Text/Section%03d.xhtml" % idx
            idx += 1
            if fname not in names:
                errors.append("missing generated section " + fname)
                continue
            expected_blocks = ""
            expected_defs = []
            for it in s.get("items", []):
                if it.get("type") == "text":
                    sblocks = extract_blocks(source.read(it["source"]), it["source"])
                    expected_blocks += flow_text(sblocks)
                    expected_defs += footnote_texts(sblocks)
            act_blocks = out_blocks(fname)
            actual = flow_text(act_blocks)
            title = s.get("title") or ""
            exp_c = canonical(expected_blocks)
            act_c = canonical(actual)
            if exp_c != act_c:
                if canonical(title) + exp_c == act_c:
                    warnings.append("%s: chapter heading added from title label (not in source body)" % fname)
                else:
                    errors.append("TEXT CHANGED in %s (expected %d chars, got %d chars)" % (fname, len(exp_c), len(act_c)))
            if footnote_texts(act_blocks) != sorted(expected_defs):
                errors.append("FOOTNOTE TEXT CHANGED OR MISSING in %s (expected %d notes, got %d)" % (
                    fname, len(expected_defs), len(footnote_texts(act_blocks))))
        # postscript / ebook
        for key, fname in (("postscript", "OEBPS/Text/Postscript.xhtml"), ("ebook", "OEBPS/Text/Ebook.xhtml")):
            spec = plan.get(key)
            if not isinstance(spec, dict) or not spec.get("items"):
                continue
            if fname not in names:
                errors.append("missing " + fname)
                continue
            exp = ""
            exp_defs = []
            for it in spec["items"]:
                if it.get("type") == "text":
                    sblocks = extract_blocks(source.read(it["source"]), it["source"])
                    exp += flow_text(sblocks)
                    exp_defs += footnote_texts(sblocks)
            act_blocks = out_blocks(fname)
            actual = flow_text(act_blocks)
            if canonical(exp) != canonical(actual):
                if canonical(spec.get("title", "")) + canonical(exp) == canonical(actual):
                    warnings.append("%s: heading added from title label" % fname)
                else:
                    errors.append("TEXT CHANGED in %s" % fname)
            if footnote_texts(act_blocks) != sorted(exp_defs):
                errors.append("FOOTNOTE TEXT CHANGED OR MISSING in %s" % fname)
        # images must be original source bytes
        src_imgs = set()
        for n in source.names():
            if ext_of(n) in (".jpg", ".jpeg", ".png", ".gif", ".webp", ".svg"):
                try:
                    src_imgs.add(hash(source.read(n)) if False else source.read(n))
                except Exception:
                    pass
        for n in names:
            if n.startswith("OEBPS/Images/") and n != "OEBPS/Images/note.png":
                if z.read(n) not in src_imgs:
                    warnings.append("output image bytes not found in source EPUB: " + n)
        # text-bearing spine docs not used
        if source is not None:
            used = set()
            for s in plan.get("sections", []):
                for it in s.get("items", []):
                    if it.get("type") == "text":
                        used.add(it["source"])
            for k in ("postscript", "ebook"):
                sp = plan.get(k)
                if isinstance(sp, dict):
                    for it in sp.get("items", []):
                        if it.get("type") == "text":
                            used.add(it["source"])
            msg_spec = plan.get("message")
            if isinstance(msg_spec, dict) and msg_spec.get("items"):
                for it in msg_spec["items"]:
                    if isinstance(it, dict) and it.get("type") == "text":
                        used.add(it["source"])
            summ_spec = plan.get("summary")
            if isinstance(summ_spec, dict) and summ_spec.get("source"):
                used.add(summ_spec["source"])
            if (isinstance(msg_spec, dict) and msg_spec.get("items")
                    and "OEBPS/Text/message.xhtml" in names):
                exp_msg = ""
                for it in msg_spec["items"]:
                    if isinstance(it, dict) and it.get("type") == "text":
                        for b in extract_blocks(source.read(it["source"]), it["source"]):
                            if b.get("kind") not in ("image", "heading"):
                                exp_msg += b.get("text", "")
                act_msg = "".join(
                    b.get("text", "") for b in out_blocks("OEBPS/Text/message.xhtml")
                    if b.get("kind") not in ("image", "heading"))
                if canonical(exp_msg) != canonical(act_msg):
                    errors.append("TEXT CHANGED in message.xhtml (expected %d chars, got %d chars)" % (
                        len(canonical(exp_msg)), len(canonical(act_msg))))
            pkg = read_package(source)
            for ent in pkg["spine"]:
                p = ent["path"]
                if p in used or not p.lower().endswith((".xhtml", ".html")):
                    continue
                try:
                    blocks = extract_blocks(source.read(p), p)
                except Exception:
                    continue
                if any(b.get("kind") != "image" and b.get("text", "").strip() for b in blocks):
                    # skip known front matter labels
                    warnings.append("source text page not used in output: " + p)
            source.close()
    else:
        # loose: every blocks file text must appear in its output file
        out_idx = 0
        for s in plan.get("sections", []):
            if not isinstance(s, dict) or s.get("omit"):
                continue
            fname = "OEBPS/Text/Section%03d.xhtml" % out_idx
            out_idx += 1
            if fname not in names:
                errors.append("missing generated section " + fname)
                continue
            if s.get("blocks_file"):
                bf = Path(resolve_against(s["blocks_file"], base))
                exp = flow_text(json.loads(bf.read_text(encoding="utf-8")))
                actual = flow_text(out_blocks(fname))
                if canonical(exp) != canonical(actual):
                    if canonical(s.get("title")) + canonical(exp) == canonical(actual):
                        warnings.append("%s: heading added from section title" % fname)
                    else:
                        errors.append("TEXT MISMATCH in loose section %s" % fname)
        # loose: back-matter pages must match their blocks too
        for key, fname in (("postscript", "OEBPS/Text/Postscript.xhtml"), ("ebook", "OEBPS/Text/Ebook.xhtml")):
            spec = plan.get(key)
            if not isinstance(spec, dict) or fname not in names:
                continue
            if spec.get("blocks_file"):
                bf = Path(resolve_against(spec["blocks_file"], base))
                blocks = json.loads(bf.read_text(encoding="utf-8"))
            else:
                blocks = spec.get("blocks", [])
            exp = flow_text(blocks)
            if not exp.strip():
                continue
            actual = flow_text(out_blocks(fname))
            if canonical(exp) != canonical(actual):
                t = canonical(spec.get("title") or ("后记" if key == "postscript" else "特典"))
                if t + canonical(exp) == canonical(actual):
                    warnings.append("%s: heading added from page label" % fname)
                else:
                    errors.append("TEXT MISMATCH in loose %s" % fname)

    # summary text check
    summ = plan.get("summary")
    text = ""
    if isinstance(summ, dict):
        text = summ.get("text") or ""
    elif isinstance(summ, str) and summ not in ("blank", "omit", ""):
        text = summ
    if text.strip() and "OEBPS/Text/summary.xhtml" in names:
        actual = "".join(b.get("text", "") for b in out_blocks("OEBPS/Text/summary.xhtml"))
        if canonical(normalize_summary_text(text)) not in canonical(actual):
            errors.append("summary text not found verbatim in summary.xhtml")

    # fonts referenced by css
    css = z.read("OEBPS/Styles/style.css").decode("utf-8")
    for fn in re.findall(r"url\([^)]*Fonts/([^)]+)\)", css):
        fn = fn.strip("\"' ")
        if "OEBPS/Fonts/" + fn not in names:
            warnings.append("font missing (user must supply): " + fn)

    record_verification()
    print("VERIFY: %s" % ("PASS" if not errors else "FAIL"))
    if errors:
        print("ERRORS (%d):" % len(errors))
        for e in errors:
            print("  - " + e)
    if warnings:
        print("WARNINGS (%d):" % len(warnings))
        for w in warnings:
            print("  - " + w)
    print("pages in spine: %d; zip entries: %d" % (len(spine_paths), len(names)))
    return 0 if not errors else 1


def cleanup_workdir(plan_path, user_said=None, dry_run=False):
    """Remove only a verified epub-maker working directory after explicit user consent."""
    plan_path = Path(plan_path).resolve()
    workdir = plan_path.parent.resolve()
    marker_path = workdir / WORKDIR_MARKER_NAME
    if not marker_path.is_file():
        raise PlanError("refusing cleanup: %s is not a work directory created by inspect-* "
                        "(missing %s)" % (workdir, WORKDIR_MARKER_NAME))
    try:
        marker = json.loads(marker_path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        raise PlanError("refusing cleanup: invalid work-directory marker: %s" % e)
    if (marker.get("format") != "epub-maker-workdir" or marker.get("version") != 1
            or marker.get("plan") != plan_path.name):
        raise PlanError("refusing cleanup: work-directory marker does not match this plan")

    plan = json.loads(plan_path.read_text(encoding="utf-8"))
    out_path = Path(resolve_against(plan["output"], workdir)).resolve()
    try:
        out_path.relative_to(workdir)
        output_inside = True
    except ValueError:
        output_inside = False
    if output_inside:
        raise PlanError("refusing cleanup: the output EPUB is inside the work directory; "
                        "cleanup never deletes the delivered book")

    proof_path = workdir / VERIFY_REPORT_NAME
    if not proof_path.is_file():
        raise PlanError("refusing cleanup: no passing verification record (%s); run verify first" % proof_path)
    try:
        proof = json.loads(proof_path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        raise PlanError("refusing cleanup: invalid verification record: %s" % e)
    if proof.get("status") != "PASS":
        raise PlanError("refusing cleanup: the last verification did not pass")
    if not out_path.is_file():
        raise PlanError("refusing cleanup: output EPUB does not exist: %s" % out_path)
    if proof.get("output") != str(out_path) or proof.get("sha256") != _sha256_file(out_path):
        raise PlanError("refusing cleanup: the output EPUB changed or differs from the verified file; "
                        "run verify again")

    files = sorted((p.resolve() for p in workdir.rglob("*") if p.is_file()),
                   key=lambda p: str(p).casefold())
    file_count = len(files)
    total_bytes = sum(p.stat().st_size for p in files)
    if dry_run:
        print("CLEANUP DRY RUN: would remove %s (%d files, %d bytes)" %
              (workdir, file_count, total_bytes))
        print("CLEANUP IMPACT: 删除后无法回溯本目录里的中间产物（plan.json、blocks、候选图、报告、临时字体/CSS 等）；"
              "如需改版、重建或核对中间步骤，必须重新 inspect 并重新生成。"
              "已交付的成品 EPUB、原书、用户原字体及其他目录不会被删除。")
        print("FILES TO DELETE (%d):" % file_count)
        for item in files:
            print("  " + str(item))
        return
    reply = _user_reply(user_said)
    print("CLEANUP TARGET (deleting): %s" % workdir)
    try:
        shutil.rmtree(workdir)
    except OSError as e:
        raise PlanError("cleanup failed: %s" % e)
    if workdir.exists():
        raise PlanError("cleanup failed: directory still exists: %s" % workdir)
    print("CLEANED: %s (user-said: %s)" % (workdir, reply))


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def main(argv=None):
    raw_argv = list(sys.argv[1:] if argv is None else argv)
    if raw_argv and raw_argv[0] in ("use-template", "template-title", "template-font"):
        from template_clone import main as template_main
        return template_main(raw_argv)
    ap = argparse.ArgumentParser(
        description="epub-maker helper (Python stdlib only)",
        epilog="template commands: use-template, template-title, template-font (see SKILL.md; pass --help after use-template works)",
    )
    sub = ap.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("inspect-epub", help="inspect a Chinese source EPUB -> plan.json + report.md")
    p.add_argument("source")
    p.add_argument("--out", required=True, help="working directory for plan.json / report.md / images")

    p = sub.add_parser("inspect-loose", help="inspect loose title/author/txt/images -> plan.json")
    p.add_argument("--title", required=True)
    p.add_argument("--author", default="")
    p.add_argument("--text", nargs="+", required=True)
    p.add_argument("--images", default="")
    p.add_argument("--fonts", default="")
    p.add_argument("--summary", default=None, help="optional summary text (otherwise blank skeleton)")
    p.add_argument("--out", required=True)

    p = sub.add_parser("confirm", help="record the user's actual reply for the topics it covers")
    p.add_argument("plan")
    p.add_argument("topics", nargs="+",
                   choices=list(USER_CONFIRMATION_TOPICS) + list(OPTIONAL_CONFIRMATION_TOPICS))
    p.add_argument("--user-said", required=True, metavar="REPLY",
                   help="the user's actual reply (not your question or a guess)")

    p = sub.add_parser("name", help="preview the filename, then record the user's reply for it")
    p.add_argument("plan")
    p.add_argument("--dir", dest="output_dir", default=None,
                   help="output directory chosen by the user")
    p.add_argument("--user-said", default=None, metavar="REPLY",
                   help="the user's actual reply after seeing the FILENAME/OUTPUT preview; "
                        "use alone, without --dir")

    p = sub.add_parser("build", help="build the templated EPUB from a confirmed plan.json")
    p.add_argument("plan")
    p.add_argument("--subset-fonts", action="store_true",
                   help="explicit opt-in: remove unused glyphs from output fonts (requires fontTools); "
                        "the default embeds the user's complete font files unchanged")

    p = sub.add_parser("verify", help="verify output against plan.json")
    p.add_argument("plan")

    p = sub.add_parser("cleanup", help="after a passing verify and user consent, delete the marked work directory")
    p.add_argument("plan")
    p.add_argument("--dry-run", action="store_true", help="only show what would be deleted")
    p.add_argument("--user-said", default=None, metavar="REPLY",
                   help="the user's actual reply agreeing to delete this specific work directory")

    p = sub.add_parser("japanese", help="record whether the user has a Japanese original and its path, if given")
    p.add_argument("plan")
    p.add_argument("--path", default=None, help="Japanese original EPUB path given by the user; omit if none")
    p.add_argument("--user-said", required=True, metavar="REPLY",
                   help="the user's actual answer about having a Japanese original")

    p = sub.add_parser("inspect-japanese", help="scan only the Japanese body and report linebreak/bold/sup/uppercase evidence")
    p.add_argument("plan")

    p = sub.add_parser("style-edits", help="propose pending style-only edits to Chinese paragraphs")
    p.add_argument("plan")
    p.add_argument("edits_file")

    p = sub.add_parser("confirm-style", help="record the user's actual reply for proposed style edits")
    p.add_argument("plan")
    p.add_argument("edit_ids", nargs="+", metavar="EDIT_ID", help="E001 E002 ... or all pending edits")
    p.add_argument("--decision", choices=("approve", "reject"), required=True)
    p.add_argument("--user-said", required=True, metavar="REPLY")

    args = ap.parse_args(argv)
    if args.cmd == "inspect-epub":
        inspect_epub(args.source, args.out)
        print("INSPECT OK. STOP BEFORE EDITING: read %s and open the picture previews, then ask the user "
              "to confirm pages/images/extras/naming, and ask whether the user has a Japanese original "
              "(record the actual reply with the japanese command; --path only if they give one). "
              "Do NOT edit plan.json, run name --user-said, or build "
              "until the user replies." % (Path(args.out) / "report.md"))
    elif args.cmd == "inspect-loose":
        inspect_loose(args.title, args.author, args.text, args.images, args.fonts, args.out, summary=args.summary)
        print("INSPECT OK. STOP BEFORE EDITING: read %s and inspect the candidates, then ask the user "
              "to confirm pages/images/extras/naming, and ask whether the user has a Japanese original "
              "(record the actual reply with the japanese command; --path only if they give one). "
              "Do NOT edit plan.json, run name --user-said, or build "
              "until the user replies." % (Path(args.out) / "report.md"))
    elif args.cmd == "confirm":
        try:
            record_user_confirmations(args.plan, args.topics, args.user_said)
        except PlanError as e:
            print("CONFIRM ERROR: " + str(e), file=sys.stderr)
            return 2
    elif args.cmd == "name":
        try:
            set_output_name(args.plan, output_dir=args.output_dir, user_said=args.user_said)
        except PlanError as e:
            print("NAME ERROR: " + str(e), file=sys.stderr)
            return 2
    elif args.cmd == "build":
        try:
            build_from_plan(args.plan, subset_fonts=args.subset_fonts)
        except PlanError as e:
            print("BUILD REFUSED: " + str(e), file=sys.stderr)
            return 2
    elif args.cmd == "verify":
        return verify_from_plan(args.plan)
    elif args.cmd == "cleanup":
        try:
            cleanup_workdir(args.plan, user_said=args.user_said, dry_run=args.dry_run)
        except PlanError as e:
            print("CLEANUP REFUSED: " + str(e), file=sys.stderr)
            return 2
    elif args.cmd == "japanese":
        try:
            configure_japanese(args.plan, source=args.path, user_said=args.user_said)
        except PlanError as e:
            print("JAPANESE ERROR: " + str(e), file=sys.stderr)
            return 2
    elif args.cmd == "inspect-japanese":
        try:
            inspect_japanese(args.plan)
        except PlanError as e:
            print("JAPANESE INSPECT ERROR: " + str(e), file=sys.stderr)
            return 2
    elif args.cmd == "style-edits":
        try:
            propose_style_edits(args.plan, args.edits_file)
        except (PlanError, FileNotFoundError, ValueError) as e:
            print("STYLE EDITS ERROR: " + str(e), file=sys.stderr)
            return 2
    elif args.cmd == "confirm-style":
        try:
            confirm_style_edits(args.plan, args.edit_ids, args.decision, args.user_said)
        except PlanError as e:
            print("CONFIRM STYLE ERROR: " + str(e), file=sys.stderr)
            return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
