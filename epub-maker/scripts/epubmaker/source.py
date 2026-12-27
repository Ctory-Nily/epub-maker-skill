"""EPUB source model, package/NCX parsing and source-text extraction."""
from __future__ import annotations

from .common import BLOCK_TAGS, CONTAINER_TAGS, EPUB_NS, Path, XLINK_NS, _KEEP_ATTRS, _NOTE_REF_END, _NOTE_REF_TOKEN, _SKIP_INLINE, child_elems, clean_ws, esc_attr, esc_text, ext_of, first_child, local, parse_xml, posixpath, re, split_href, zipfile

def is_title_only_message(blocks, title):
    """A colophon candidate whose whole body is just one book-title line."""
    paras = [b for b in blocks
             if b.get("kind") not in ("image", "heading", "footnote_def")
             and clean_ws(b.get("text", ""))]
    return len(paras) == 1 and bool(title) and canonical(paras[0]["text"]) == canonical(title)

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
    # v18 serializes both ASCII & and fullwidth ＆ as &amp; (visible "&").
    return re.sub(r"\s+", "", text or "").replace("＆", "&")
