"""Reuse actual reference pages as DOM prototypes.

The generic renderer remains the fallback for books without a reference.  When
a reference is selected, this module starts from a copy of the matching page,
keeps its wrapper elements/classes/attributes and replaces only content nodes.
"""
from __future__ import annotations

import copy
import re
import xml.etree.ElementTree as ET
from collections import Counter
from pathlib import Path

from .common import PlanError, local, parse_xml, resolve_against

_HTML = "http://www.w3.org/1999/xhtml"
_EPUB = "http://www.idpf.org/2007/ops"
for _prefix, _uri in (("", _HTML), ("epub", _EPUB), ("xlink", "http://www.w3.org/1999/xlink")):
    try:
        ET.register_namespace(_prefix, _uri)
    except ValueError:
        pass


def page_role(path):
    """Conservatively classify a reference page by its book-side filename."""
    stem = Path(path).stem.lower()
    if re.search(r"(^|[-_.])(cover|封面)($|[-_.\d])", stem):
        return "cover"
    if re.search(r"(^|[-_.])(title|titles|扉页|副封面)", stem):
        return "title"
    if re.search(r"(message|colophon|制作信息|版权|imprint)", stem):
        return "message"
    if re.search(r"(summary|synopsis|intro|简介|内容介绍)", stem):
        return "summary"
    if re.search(r"(^|[-_.])(illus|illustration|color|colour|彩插|彩页)[-_]?\d*", stem):
        return "illustration"
    if re.search(r"(contents|toc|目录|目錄|^nav$)", stem):
        return "contents"
    if re.search(r"(postscript|afterword|后记|後記|epilogue)", stem):
        return "postscript"
    if re.search(r"(ebook|bonus|special|特典|番外|小册)", stem):
        return "ebook"
    if re.search(r"(section|chapter|text|正文|第.{1,4}[章回节])", stem):
        return "section"
    return "other"


def role_from_document(raw):
    """Recognise auxiliary pages named only by a heading (e.g. ch3 → 后记)."""
    try:
        root = _parse(raw)
    except Exception:
        return None
    for el in root.iter():
        if local(el.tag) not in ("h1", "h2", "h3", "h4", "h5", "h6") and "pius1" not in _classes(el):
            continue
        title = _text(el).strip()
        if re.search(r"(后记|後記|afterword|postscript|epilogue)", title, re.I):
            return "postscript"
        if re.search(r"(特典|番外|小册|ebook|bonus|special)", title, re.I):
            return "ebook"
        if re.search(r"(制作信息|版权信息|colophon|imprint)", title, re.I):
            return "message"
        if re.search(r"(内容简介|作品简介|summary|synopsis)", title, re.I):
            return "summary"
        if re.search(r"(^|[（(])(目录|目錄|contents)([）)]|$)", title, re.I):
            return "contents"
    return None


def _body(root):
    for el in root.iter():
        if local(el.tag) == "body":
            return el
    raise PlanError("reference XHTML has no body")


def _child_elements(el):
    return list(el)


def _classes(el):
    return set((el.get("class") or "").split())


def _text(el):
    return "".join(el.itertext())


def _is_blank(el):
    if local(el.tag) != "p" or _text(el).strip():
        return False
    return any(local(x.tag) == "br" for x in el.iter())


def _has_image(el):
    return any(local(x.tag) in ("img", "image") for x in el.iter())


def _kind(el):
    tag = local(el.tag)
    cls = _classes(el)
    if tag == "aside" or any("footnote" in c.lower() for c in cls):
        return "footnote"
    if tag in ("img", "image"):
        return "image"
    if _has_image(el):
        # An inline note icon is part of a paragraph, not an illustration page.
        links = any(c in ("duokan-footnote", "noteref") or "footnote" in c.lower()
                    for x in el.iter() for c in _classes(x))
        if not links and not "".join(el.itertext()).strip():
            return "image"
    if _is_blank(el):
        return "blank"
    if "pius1" in cls:
        return "heading"
    if re.search(r"biaoti[12]", " ".join(cls)) or "asterisk" in cls:
        return "separator"
    if tag in ("h1", "h2", "h3", "h4", "h5", "h6"):
        return "heading"
    if tag in ("p", "div", "blockquote"):
        return "paragraph"
    return "other"


def _content_container(body):
    """Return the wrapper whose children are the page's content blocks."""
    children = _child_elements(body)
    if len(children) == 1 and local(children[0].tag) in ("div", "section", "article", "main"):
        node = children[0]
        while True:
            kids = _child_elements(node)
            if len(kids) == 1 and local(kids[0].tag) in ("div", "section", "article", "main"):
                node = kids[0]
            else:
                break
        return node
    return body


def _replace_content(proto, generated):
    """Keep prototype wrapper/attachments, put the new content inside."""
    if len(proto) == 0:
        proto.text = generated.text
        for c in list(proto):
            proto.remove(c)
        for c in list(generated):
            proto.append(copy.deepcopy(c))
        return
    if len(generated) == 0:
        # Keep fixed decorative spans (e.g. a heading star) and replace only
        # the longest free text slot with the new book's content.
        slots = [(0, "text")]
        for i, child in enumerate(list(proto)):
            slots.append((i + 1, "tail"))
        def current(slot):
            _, where = slot
            return proto.text if where == "text" else list(proto)[_ - 1].tail
        _, where = max(slots, key=lambda s: len((current(s) or "").strip()))
        if where == "text":
            proto.text = generated.text
        else:
            list(proto)[_-1].tail = generated.text
        return
    proto.text = generated.text
    for c in list(proto):
        proto.remove(c)
    for c in list(generated):
        proto.append(copy.deepcopy(c))


def _fill_image(proto, generated):
    p_imgs = [x for x in proto.iter() if local(x.tag) in ("img", "image")]
    g_imgs = [x for x in generated.iter() if local(x.tag) in ("img", "image")]
    if not p_imgs or not g_imgs:
        return False
    for pi, gi in zip(p_imgs, g_imgs):
        for attr in ("src", "{http://www.w3.org/1999/xlink}href", "alt"):
            if gi.get(attr) is not None:
                pi.set(attr, gi.get(attr))
    return True


def _parse(raw):
    return parse_xml(raw.encode("utf-8") if isinstance(raw, str) else raw)


def _serialise(root):
    _indent_layout(root)
    text = ET.tostring(root, encoding="unicode")
    return '<?xml version="1.0" encoding="utf-8"?>\n' + text + "\n"


def _indent_layout(el, level=0):
    """Pretty-print block tags without injecting whitespace into inline runs."""
    children = list(el)
    if not children or local(el.tag) not in _LAYOUT_TAGS | {"ul", "ol", "table", "thead",
                                                          "tbody", "tfoot", "tr", "dl"}:
        return
    if not all(local(child.tag) in _LAYOUT_CHILDREN for child in children):
        return
    if (el.text or "").strip() or any((child.tail or "").strip() for child in children):
        return
    el.text = "\n" + "  " * (level + 1)
    for index, child in enumerate(children):
        _indent_layout(child, level + 1)
        child.tail = ("\n" + "  " * (level + 1) if index < len(children) - 1
                      else "\n" + "  " * level)


def _normalise_styles(root):
    """Point copied pages at the final merged stylesheet, never old CSS names."""
    found = False
    for parent in root.iter():
        for i, child in reversed(list(enumerate(list(parent)))):
            if local(child.tag) != "link" or "stylesheet" not in (child.get("rel") or "").lower():
                continue
            if not found:
                child.set("href", "../Styles/style.css")
                child.set("rel", "stylesheet")
                child.set("type", "text/css")
                found = True
            else:
                parent.remove(child)
    if not found:
        head = next((x for x in root.iter() if local(x.tag) == "head"), None)
        if head is not None:
            ET.SubElement(head, "{%s}link" % _HTML, {"href": "../Styles/style.css", "rel": "stylesheet", "type": "text/css"})


_BLOCK_TAGS = {"p", "h1", "h2", "h3", "h4", "h5", "h6", "aside", "figure", "blockquote",
               "ol", "ul", "li", "table", "img", "image", "hr", "pre"}
_CONTAINER_TAGS = {"div", "section", "article", "main"}
_LAYOUT_TAGS = _CONTAINER_TAGS | {"body", "head", "html"}
_LAYOUT_CHILDREN = (_BLOCK_TAGS | _CONTAINER_TAGS |
                    {"body", "head", "html", "title", "link", "meta", "style", "script",
                     "thead", "tbody", "tfoot", "tr", "dl", "dt", "dd", "nav"})


def _block_leaves(container):
    """Find block content nodes while retaining the reference's wrapper tree."""
    leaves = []
    for child in list(container):
        tag = local(child.tag)
        if tag in ("style", "script"):
            continue
        if tag in _CONTAINER_TAGS:
            descendants = [x for x in child.iter() if x is not child]
            image_only = (_has_image(child) and not _text(child).strip()
                          and not any(local(x.tag) in _BLOCK_TAGS
                                      and local(x.tag) not in ("img", "image")
                                      for x in descendants))
            if image_only:
                # A wrapper around the image is part of the block's layout
                # (for example div.illus.duokan-image-single).  Do not flatten
                # the image out of that wrapper.
                leaves.append(child)
            elif any(local(x.tag) in _BLOCK_TAGS or local(x.tag) in _CONTAINER_TAGS
                     for x in descendants):
                leaves.extend(_block_leaves(child))
            else:
                leaves.append(child)
        elif tag in _BLOCK_TAGS or tag in _CONTAINER_TAGS:
            leaves.append(child)
    return leaves


def _adopt_block(gen, proto):
    """Keep all new content, adopting the prototype block's tag and presentation.

    Only the leaf block itself is restyled. Its text and inline descendants are
    copied from the generated page verbatim, so nested emphasis, links,
    footnote backlinks and unusual sentence counts cannot inherit old prose.
    """
    out = copy.deepcopy(gen)
    # Tails belong to the prototype's old text, never to its layout.
    out.tail = None
    out.tag = proto.tag
    attrs = _layout_attrs(proto.attrib)
    for key, value in gen.attrib.items():
        if key in ("id", "href", "src", "alt", "name") or key.endswith("}type") or key == "type":
            attrs[key] = value
        elif key not in attrs:
            attrs[key] = value
    out.attrib.clear()
    out.attrib.update(attrs)
    return out


def _layout_attrs(attrs):
    """Copy presentation attributes, never old identifiers or prose tooltips."""
    return {key: value for key, value in attrs.items()
            if key not in ("id", "title", "aria-label", "aria-description", "aria-valuetext",
                           "data-note", "longdesc")}


def _replace_head_title(proot, groot):
    """Keep the reference's head markup but use the new book's page title."""
    ptitle = next((x for x in proot.iter() if local(x.tag) == "title"), None)
    gtitle = next((x for x in groot.iter() if local(x.tag) == "title"), None)
    if ptitle is not None and gtitle is not None:
        ptitle.text = "".join(gtitle.itertext())
        for child in list(ptitle):
            ptitle.remove(child)


def _style_signature(el):
    attrs = tuple(sorted((key, value) for key, value in el.attrib.items()
                         if key not in ("id", "href", "src", "alt", "name")
                         and not key.endswith("}type") and key != "type"))
    return (local(el.tag), attrs)


def _most_common_style(elements):
    """Pick the dominant reusable style for surplus generated blocks."""
    if not elements:
        return None
    counts = Counter(_style_signature(x) for x in elements)
    signature = counts.most_common(1)[0][0]
    return next(x for x in elements if _style_signature(x) == signature)


def _copy_ancestor_shell(leaf, adopted, parents, stop, shells):
    """Wrap one generated block in its prototype's single-slot shells.

    Containers such as div.illus belong to the block they wrap.  Rebuilding
    them around the generated block (instead of leaving them at their old
    prototype position) keeps shared wrappers/classes while following the new
    page's own block order.  Text and sibling content from the prototype are
    never copied into the finished page.  Blocks from the same prototype
    wrapper group reuse one rebuilt shell so a layout box is not duplicated
    once per paragraph.
    """
    chain = []
    cur = leaf
    while True:
        parent = parents.get(cur)
        if parent is None or parent is stop:
            break
        chain.append(parent)
        cur = parent
    if not chain:
        return adopted
    key = tuple(chain)
    if key in shells:
        # The outer shell is already in the new page.  Later paragraphs from
        # the same prototype group go into its shared inner container.
        shells[key][1].append(adopted)
        return None
    outer = inner = None
    for parent in reversed(chain):
        shell = ET.Element(parent.tag, _layout_attrs(parent.attrib))
        # Direct text between grouped nodes in the prototype is old prose.
        shell.text = None
        if outer is None:
            outer = shell
        else:
            inner.append(shell)
        inner = shell
    inner.append(adopted)
    shells[key] = (outer, inner)
    return outer


def clone_reference_page(prototype_raw, generated_raw, role, page_title=None):
    """Return (xhtml, detail), reusing reference presentation in source order."""
    proot = _parse(prototype_raw)
    groot = _parse(generated_raw)
    pbody, gbody = _body(proot), _body(groot)
    detail = {"changed_slots": 0, "added_nodes": [], "dropped_template_content": 0}
    _normalise_styles(proot)
    _replace_head_title(proot, groot)
    ptitle = next((x for x in proot.iter() if local(x.tag) == "title"), None)
    if ptitle is not None and not (ptitle.text or "").strip():
        ptitle.text = (page_title or "").strip()

    if role in ("cover", "illustration"):
        p_imgs = [x for x in pbody.iter() if local(x.tag) in ("img", "image")]
        g_imgs = [x for x in gbody.iter() if local(x.tag) in ("img", "image")]
        if len(p_imgs) != 1 or len(g_imgs) != 1:
            raise PlanError("reference %s page must have exactly one image prototype matching one new image" % role)
        if not _fill_image(p_imgs[0], g_imgs[0]):
            raise PlanError("reference %s page has no replaceable image" % role)
        detail["changed_slots"] = 1
        return _serialise(proot), detail

    pc, gc = _content_container(pbody), _content_container(gbody)
    generated = _block_leaves(gc)
    if not generated:
        raise PlanError("generated %s page has no content to place in the reference" % role)
    parents = {child: parent for parent in pc.iter() for child in list(parent)}
    original = _block_leaves(pc)
    by_kind = {}
    for leaf in original:
        by_kind.setdefault(_kind(leaf), []).append(leaf)
    common = {kind: _most_common_style(leaves) for kind, leaves in by_kind.items()}

    # Keep the reference content wrapper and its attributes, but populate it
    # with the new page's blocks in their own order.  For each block, adopt a
    # matching prototype's tag/classes/inline attributes and rebuild the
    # single-slot wrapper around it.  Footnotes and other structural blocks
    # without a matching prototype keep their generated markup unchanged;
    # they must never be downgraded to a plain paragraph prototype.
    for child in list(pc):
        pc.remove(child)
    pc.text = None
    used = Counter()
    wrappers = []
    shells = {}
    for gen in generated:
        kind = _kind(gen)
        pool = by_kind.get(kind, [])
        ordinal = used[kind]
        used[kind] += 1
        style = pool[ordinal] if ordinal < len(pool) else common.get(kind)
        if style is None:
            out = copy.deepcopy(gen)
        else:
            adopted = _adopt_block(gen, style)
            out = _copy_ancestor_shell(style, adopted, parents, pc, shells)
        if out is not None:
            wrappers.append(out)
        detail["changed_slots"] += 1
        detail["added_nodes"].append(kind)
    for item in wrappers:
        item.tail = None
        pc.append(item)
    detail["dropped_template_content"] = len(original)
    return _serialise(proot), detail


def apply_reference_prototypes(plan, pages, page_order, plan_dir, blank_files=(),
                               contents_cloned=False, skip_roles=()):
    """Clone every selected page from its saved prototype; return a build ledger."""
    tc = plan.get("template_clone") or {}
    protos = tc.get("prototypes") or {}
    if not tc:
        return None
    wd = Path(plan_dir).resolve()
    ledger = []
    role_for_kind = {"cover": "cover", "title": "title", "message": "message",
                     "summary": "summary", "illustration": "illustration",
                     "contents": "contents", "section": "section", "divider": "illustration",
                     "postscript": "postscript", "ebook": "ebook"}
    for entry in page_order:
        name = entry["file"]
        role = role_for_kind.get(entry.get("kind"), "other")
        if name in blank_files or role == "title":
            continue
        if role in skip_roles:
            # The bundled template's colophon is rendered by its dedicated
            # builder (fixed notice + template-specific fields), not by the
            # generic reference-page mapper.  Keep that page visible in the
            # ledger so it is clear this was deliberate, not a missed clone.
            ledger.append({"file": name, "role": role, "status": "manual"})
            continue
        if role == "ebook" and not protos.get("ebook") and protos.get("postscript"):
            role = "postscript"
            fallback = True
        else:
            fallback = False
        proto = protos.get(role)
        if not proto:
            # A blank skeleton has no source prose to place into a prototype;
            # it stays a clearly reported blank until the user fills it.
            if role in ("section", "postscript") and name not in blank_files:
                raise PlanError("reference has no %s page prototype; cannot preserve its prose layout" % role)
            ledger.append({"file": name, "role": role, "status": "no-prototype"})
            continue
        if role == "contents":
            # The contents builder already loaded this exact page and rebuilt
            # its hrefs; cloning it again would discard those new links.
            # It can fall back to generic contents when its link slots do not
            # match, so report the actual outcome rather than assuming reuse.
            ledger.append({"file": name, "role": role,
                           "status": "cloned-by-contents-builder" if contents_cloned else "fallback",
                           "source": proto["source"],
                           "reason": None if contents_cloned else "contents link slot count did not match; generic contents used"})
            continue
        raw = pages[name]
        if isinstance(raw, bytes):
            raw = raw.decode("utf-8")
        proto_text = (wd / proto["file"]).read_text(encoding="utf-8")
        title = entry.get("title") or {
            "cover": "封面", "illustration": "彩插", "message": "制作信息",
            "summary": "简介", "contents": "目录",
        }.get(role, "")
        cloned, detail = clone_reference_page(proto_text, raw, role, page_title=title)
        pages[name] = cloned
        detail.update({"file": name, "role": role, "status": "cloned",
                       "source": proto["source"], "fallback_role": fallback})
        ledger.append(detail)
    return {"pages": ledger, "reference": tc.get("template"), "fonts_copied": tc.get("fonts_copied", [])}
