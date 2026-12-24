"""Font usage inspection, validation and explicit opt-in subsetting."""
from __future__ import annotations

from .common import Path, esc_text, html, parse_xml, re, shutil, subprocess, sys, tempfile, uuid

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
