"""Inspect and resolve CSS shared between a template's stylesheets and pages.

Only structural conflicts are reported: the same scope, selector list and longhand
property have different effective values.  This is deliberately conservative;
it does not try to emulate the complete CSS cascade (shorthand overlap, selector
specificity between different selectors, inline attributes, etc.).
"""
from __future__ import annotations

from dataclasses import dataclass
import re

from .common import PlanError


_NESTED_AT_RULES = {
    "media", "supports", "layer", "container", "document", "-moz-document",
    "scope", "starting-style",
}


@dataclass(frozen=True)
class _Declaration:
    context: tuple
    selectors: tuple
    prop: str
    value: str
    display_value: str
    important: bool
    start: int
    end: int


def extract_style_blocks(raw):
    """Return (XHTML without <style> blocks, [(css_text, style_tag_count_1based)])."""
    blocks = []
    style_re = re.compile(r"(?is)<style\b[^>]*>(.*?)</style\s*>")

    def take(match):
        css = match.group(1).strip()
        cdata = re.fullmatch(r"<!\[CDATA\[(.*?)\]\]>", css, flags=re.S)
        if cdata:
            css = cdata.group(1)
        if css.strip():
            blocks.append(css.strip())
        return ""

    cleaned = style_re.sub(take, raw or "")
    return cleaned, blocks


def _mask_comments(text):
    """Replace CSS comments with spaces while keeping offsets unchanged."""
    return re.sub(r"/\*.*?\*/", lambda m: " " * len(m.group(0)), text or "", flags=re.S)


def _strip_comments(text):
    return _mask_comments(text)


def _collapse_ws(text):
    return re.sub(r"\s+", " ", text).strip()


def _scope_key(text):
    return _collapse_ws(_strip_comments(text)).lower()


def _selector_key(text):
    sel = _collapse_ws(_strip_comments(text))
    return re.sub(r"\s*([>+~])\s*", r"\1", sel)


def _split_top_level(text, delimiter):
    parts, start, quote, escaped = [], 0, None, False
    parens = brackets = 0
    for i, c in enumerate(text):
        if quote:
            if escaped:
                escaped = False
            elif c == "\\":
                escaped = True
            elif c == quote:
                quote = None
            continue
        if c in "'\"":
            quote = c
        elif c == "(":
            parens += 1
        elif c == ")":
            parens = max(0, parens - 1)
        elif c == "[":
            brackets += 1
        elif c == "]":
            brackets = max(0, brackets - 1)
        elif c == delimiter and not parens and not brackets:
            parts.append(text[start:i])
            start = i + 1
    parts.append(text[start:])
    return parts


def _selector_list(header):
    values = [_selector_key(p) for p in _split_top_level(header, ",")]
    return tuple(sorted({v for v in values if v}))


def _find_rule_delimiter(masked, start):
    quote = None
    escaped = False
    parens = brackets = 0
    for i in range(start, len(masked)):
        c = masked[i]
        if quote:
            if escaped:
                escaped = False
            elif c == "\\":
                escaped = True
            elif c == quote:
                quote = None
            continue
        if c in "'\"":
            quote = c
        elif c == "(":
            parens += 1
        elif c == ")":
            parens = max(0, parens - 1)
        elif c == "[":
            brackets += 1
        elif c == "]":
            brackets = max(0, brackets - 1)
        elif not parens and not brackets and c in "{;":
            return i, c
    return None, None


def _matching_brace(masked, opening):
    depth = 0
    quote = None
    escaped = False
    for i in range(opening, len(masked)):
        c = masked[i]
        if quote:
            if escaped:
                escaped = False
            elif c == "\\":
                escaped = True
            elif c == quote:
                quote = None
            continue
        if c in "'\"":
            quote = c
        elif c == "{":
            depth += 1
        elif c == "}":
            depth -= 1
            if depth == 0:
                return i
    raise PlanError("无法解析模板 CSS：花括号不配对（从位置 %d 开始）" % opening)


def _next_declaration_end(masked, start):
    """Index of the next top-level semicolon, or None for the final segment."""
    quote = None
    escaped = False
    parens = brackets = 0
    for i in range(start, len(masked)):
        c = masked[i]
        if quote:
            if escaped:
                escaped = False
            elif c == "\\":
                escaped = True
            elif c == quote:
                quote = None
            continue
        if c in "'\"":
            quote = c
        elif c == "(":
            parens += 1
        elif c == ")":
            parens = max(0, parens - 1)
        elif c == "[":
            brackets += 1
        elif c == "]":
            brackets = max(0, brackets - 1)
        elif c == ";" and not parens and not brackets:
            return i
    return None


def _first_top_level_colon(masked):
    quote = None
    escaped = False
    parens = brackets = 0
    for i, c in enumerate(masked):
        if quote:
            if escaped:
                escaped = False
            elif c == "\\":
                escaped = True
            elif c == quote:
                quote = None
            continue
        if c in "'\"":
            quote = c
        elif c == "(":
            parens += 1
        elif c == ")":
            parens = max(0, parens - 1)
        elif c == "[":
            brackets += 1
        elif c == "]":
            brackets = max(0, brackets - 1)
        elif c == ":" and not parens and not brackets:
            return i
        elif c == "{" and not parens and not brackets:
            return None
    return None


def _value_key(value):
    value = _collapse_ws(_strip_comments(value)).lower()
    value = re.sub(r"\s*([,:/()])\s*", r"\1", value)
    return value


def _declarations(text):
    """Walk style rules (including inside conditional at-rules)."""
    masked = _mask_comments(text)
    found = []

    def walk(start, end, context):
        i = start
        while i < end:
            while i < end and (masked[i].isspace() or masked[i] == ";"):
                i += 1
            if i >= end:
                break
            header_start = i
            opening, kind = _find_rule_delimiter(masked, i)
            if opening is None or opening >= end:
                break
            if kind == ";":
                i = opening + 1
                continue
            header = masked[header_start:opening].strip()
            closing = _matching_brace(masked, opening)
            if closing > end:
                raise PlanError("无法解析模板 CSS：规则超出其作用域")
            body_start = opening + 1
            if header.startswith("@"):
                name = re.match(r"@([-\w]+)", header)
                name = name.group(1).lower() if name else ""
                if name in _NESTED_AT_RULES:
                    walk(body_start, closing, context + (_scope_key(header),))
            else:
                selectors = _selector_list(header)
                if selectors:
                    parse_declarations(body_start, closing, context, selectors)
            i = closing + 1

    def parse_declarations(start, end, context, selectors):
        raw = text[start:end]
        body_masked = _mask_comments(raw)
        pos = 0
        while pos < len(body_masked):
            semi = _next_declaration_end(body_masked, pos)
            stop = len(body_masked) if semi is None else semi
            piece_masked = body_masked[pos:stop]
            colon = _first_top_level_colon(piece_masked)
            if colon is not None:
                prop = piece_masked[:colon].strip().lower()
                if re.fullmatch(r"(?:--[a-z0-9_-]+|[a-z_][a-z0-9_-]*|-webkit-[a-z0-9-]+|-epub-[a-z0-9-]+|-moz-[a-z0-9-]+|-ms-[a-z0-9-]+)", prop):
                    value_raw = raw[pos + colon + 1:stop].strip()
                    value_clean = _strip_comments(value_raw).strip()
                    important = bool(re.search(r"!\s*important\s*$", value_clean, re.I))
                    if important:
                        value_clean = re.sub(r"!\s*important\s*$", "", value_clean, flags=re.I).rstrip()
                    value_key = _value_key(value_clean)
                    if value_key:
                        decl = _Declaration(
                            context=tuple(context), selectors=tuple(selectors), prop=prop,
                            value=value_key, display_value=_collapse_ws(value_clean),
                            important=important, start=start + pos,
                            end=start + (len(body_masked) if semi is None else semi + 1),
                        )
                        found.append(decl)
            if semi is None:
                break
            pos = semi + 1

    walk(0, len(text), ())
    return found


def _effective(declarations):
    """For duplicate declarations, important wins; otherwise the later one wins."""
    return max(declarations, key=lambda d: (d.important, d.start))


def _display(decl):
    return decl.display_value + (" !important" if decl.important else "")


def find_css_conflicts(base_text, extra_text, base_sources=None, extra_sources=None):
    """Return a deterministic list of structural base-vs-extra conflicts."""
    base_groups, extra_groups = {}, {}
    for side, text in ((base_groups, base_text), (extra_groups, extra_text)):
        for decl in _declarations(text):
            key = (decl.context, decl.selectors, decl.prop)
            side.setdefault(key, []).append(decl)
    conflicts = []
    for key in sorted(set(base_groups) & set(extra_groups)):
        bd, ed = _effective(base_groups[key]), _effective(extra_groups[key])
        if bd.value == ed.value:
            continue
        context, selectors, prop = key
        conflicts.append({
            "id": "C%d" % (len(conflicts) + 1),
            "scope": " > ".join(context) if context else "(top level)",
            "context": list(context),
            "selectors": list(selectors),
            "selector": ", ".join(selectors),
            "property": prop,
            "base_value": _display(bd),
            "extra_value": _display(ed),
            "base_sources": list(base_sources or []),
            "extra_sources": list(extra_sources or []),
        })
    return conflicts


def apply_css_conflict_resolutions(base_text, extra_text, conflicts, resolutions):
    """Remove conflicting declarations from the side the user chose against.

    The original template files are never modified.  ``base`` removes the
    conflicting declaration from the generated extra CSS; ``extra`` removes it
    from the generated base CSS so the later split stylesheet can take effect.
    """
    remove_base, remove_extra = set(), set()
    for conflict in conflicts:
        cid = conflict["id"]
        rec = resolutions.get(cid)
        if not isinstance(rec, dict) or rec.get("choice") not in ("base", "extra"):
            raise PlanError("template CSS conflict %s is unresolved" % cid)
        key = (tuple(conflict["context"]), tuple(sorted(conflict["selectors"])), conflict["property"])
        (remove_base if rec["choice"] == "extra" else remove_extra).add(key)
    if not remove_base and not remove_extra:
        return base_text, extra_text

    def filter_text(text, remove):
        spans = set()
        for decl in _declarations(text):
            key = (decl.context, decl.selectors, decl.prop)
            if key in remove:
                cleanup = text[decl.start:decl.end]
                # Keep a leading inline comment separate from the declaration
                # span's layout whitespace; removing the whole segment is fine.
                spans.add((decl.start, decl.end))
        if not spans:
            return text
        out = text
        for start, end in sorted(spans, reverse=True):
            out = out[:start] + out[end:]
        return out

    return filter_text(base_text, remove_base), filter_text(extra_text, remove_extra)
