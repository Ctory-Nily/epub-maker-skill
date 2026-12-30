"""Build the templated EPUB from a fully confirmed plan."""
from __future__ import annotations

from html import unescape as _html_unescape
from .common import ASSETS, CONTAINER_XML, HEADING_FALLBACK_TOPIC, IMAGE_EXTS, Path, PlanError, XHTML_LANG, _BLANK_BR_HTML_RE, _NOTE_REF_RE, _dt, clean_ws, compact_css, compact_xhtml_markup, drop_blank_after_pius1, drop_blank_around_headings, esc_attr, esc_text, esc_value, ext_of, fullwidth_space_groups, heading_fallback_confirmed, image_ext, is_separator_block, json, linkify_html, media_type_for, message_is_disclaimer, message_is_red_notice, message_rule_text, normalize_body_blocks, normalize_body_text, normalize_contents_markup, normalize_separator_spacing, normalize_summary_text, posixpath, re, require_user_confirmations, resolve_against, sys, uuid, zipfile
from .source import Source, extract_blocks
from .render import COVER_BLANK_BODY, EBOOK_BLANK_BODY, MESSAGE_BLANK_BODY, POSTSCRIPT_BLANK_BODY, SUMMARY_BLANK_BODY, TITLE_BLANK_BODY, load_blocks_for, referenced_image_names, wrap_xhtml
from .fonts import relabel_anchor_preserving_markup, subset_title_fonts
from .confirm import compose_epub_filename, sync_metadata_from_naming, validate_naming, validate_divider_naming, write_json
from .common import normalize_xml_ampersands
from .common import _BLANK_BR_LINE_RE
from .styles import apply_css_conflict_resolutions
from .prototype import apply_reference_prototypes

_STYLE_EXTRA_IMPORT = '@import url("style-extra.css");'
_STYLE_EXTRA_IMPORT_RE = re.compile(r"@import\b[^;]*style-extra\.css[^;]*;", re.I)

# The bundled template's reading notice is fixed boilerplate, not book prose.
# Keep this byte-for-byte aligned with templates/book/epub-template.epub (and
# templates/pages/tmp-message.xhtml); tests verify the three copies agree.
BUNDLED_MESSAGE_NOTICE = '''    <p class="cut-line center">-----------------------------------------------</p>
    
    <div class="center em08">

      <p class="message">僅供個人學習交流使用，禁作商業用途</p>
  
      <p class="message">下載後請在24小時內刪除，TSDM不負擔任何責任</p>
  
      <p class="message">請尊重翻譯、掃圖、錄入、校對的辛勤勞動</p>
 
      <p class="message">轉載請保留完整的資訊，否則往後一律禁止</p>
   
      <p class="message"><br/></p>

      <p class="message">建議使用『<span style="color: #eb9586">多看閱讀器</span>』獲得最佳閱讀體驗</p>
    </div>'''


def _uses_bundled_template(plan):
    """Whether this plan selected the bundled layout (not a finished volume)."""
    tc = plan.get("template_clone") or {}
    if not tc or not tc.get("template"):
        return False
    bundled = (Path(__file__).resolve().parents[2] / "templates" / "book" /
               "epub-template.epub").resolve()
    try:
        ref = Path(tc["template"]).resolve()
        return (ref == bundled
                or (ref.name == "epub-template.epub"
                    and ref.parent.name == "book"
                    and ref.parent.parent.name == "templates"))
    except OSError:
        return False


def _rendered_heading_text(rendered):
    """Visible text of the first generated heading, with its real spacing."""
    for line in rendered:
        match = (re.match(r'^\s*<p class="pius1">(.*?)</p>\s*$', line or "", re.S)
                 or re.match(r'^\s*<h4\b[^>]*>(.*?)</h4>\s*$', line or "", re.S))
        if not match:
            continue
        text = _html_unescape(re.sub(r"<[^>]+>", "", match.group(1)))
        # Directory, NCX and rendered headings share this exact label.
        # Collapse only ASCII layout whitespace, never the intended U+3000.
        return re.sub(r"[ \t\r\n\f\v]+", " ", text).strip(" \t\r\n\f\v")
    return ""


def _template_metadata_order(template_path):
    """dc/meta element order from a template OPF; [] when unavailable."""
    try:
        with zipfile.ZipFile(template_path) as archive:
            names = [n for n in archive.namelist() if n.lower().endswith(".opf")]
            if not names:
                return []
            raw = archive.read(names[0]).decode("utf-8")
    except (OSError, KeyError, UnicodeDecodeError, zipfile.BadZipFile):
        return []
    match = re.search(r"<(?:\w+:)?metadata\b[^>]*>(.*?)</(?:\w+:)?metadata>", raw, re.S | re.I)
    if not match:
        return []
    order = []
    for token in re.finditer(r"<dc:([A-Za-z]+)\b|<meta\b", match.group(1), re.I):
        name = token.group(1).lower() if token.group(1) else "meta"
        if name not in order:
            order.append(name)
    return order


def _strip_style_extra_imports(text):
    """Return template CSS without imports of the optional split stylesheet."""
    return _STYLE_EXTRA_IMPORT_RE.sub("", text or "")


def _with_style_extra_import(text):
    """Insert the import after @charset; @import must precede normal CSS rules."""
    m = re.match(r"(?is)^\s*(@charset\s+[^;]+;\s*)", text)
    if m:
        return m.group(1) + _STYLE_EXTRA_IMPORT + "\n" + text[m.end():]
    return _STYLE_EXTRA_IMPORT + "\n" + text


def _strip_css_comments(text):
    return re.sub(r"/\*.*?\*/", "", text or "", flags=re.S)


def _fonts_required_for_layout(css, page_texts):
    """Return CSS font files actually selected by the generated pages' styles.

    A stylesheet may declare unused title fonts.  They are not requirements for
    a book whose pages never select them; every selected face still requires
    its complete original file from the user.
    """
    text = _strip_css_comments(css)
    faces = []
    for rule in _split_css_rules(text):
        head, sep, rest = rule.partition("{")
        if not sep or head.strip().lower() != "@font-face":
            continue
        body = rest.rsplit("}", 1)[0]
        family = re.search(r"font-family\s*:\s*['\"]?([^;'\"]+)", body, re.I)
        if not family:
            continue
        files = re.findall(r"url\(\s*['\"]?[^)\"']*?/Fonts/([^)\"'\s]+)", body, re.I)
        for name in files:
            faces.append((family.group(1).strip().lower(), name))
    families = {family for family, _ in faces}

    def declared_families(body):
        """Families selected by font-family or the font shorthand."""
        out = set()
        for value in re.findall(r"(?<![\w-])font-family\s*:\s*([^;}]+)", body, re.I):
            out.add(value.split(",")[0].strip(" '\"").lower())
        for value in re.findall(r"(?<![\w-])font\s*:\s*([^;}]+)", body, re.I):
            low = value.lower()
            for family in families:
                if re.search(r"(?<![\w-])%s(?![\w-])" % re.escape(family), low):
                    out.add(family)
        return out

    def style_blocks(source):
        for rule in _split_css_rules(source):
            head, sep, rest = rule.partition("{")
            if not sep:
                continue
            name = head.strip()
            body = rest.rsplit("}", 1)[0]
            if name.lower().startswith(("@media", "@supports")):
                yield from style_blocks(body)
            elif not name.startswith("@"):
                yield name, body

    def selector_might_match(selector, tags, classes, ids):
        """Conservative matching: all tokens must occur somewhere in the page.

        This does not resolve ancestor relationships, so an unusual rule can be
        counted as used even when its exact element is absent.  That can ask for
        an extra original font, but never silently drops a font actually used.
        """
        for group in re.split(r",(?![^()]*\))", selector):
            if any(c not in classes for c in re.findall(r"\.([A-Za-z_][\w-]*)", group)):
                continue
            if any(ident not in ids for ident in re.findall(r"#([A-Za-z_][\w-]*)", group)):
                continue
            raw = re.sub(r"\[[^\]]*\]", " ", group)
            raw = re.sub(r"::?[\w-]+(?:\([^)]*\))?", " ", raw)
            wanted_tags = re.findall(r"(?:^|[\s>+~,(])\s*([A-Za-z][\w-]*)", raw)
            if any(tag.lower() not in tags for tag in wanted_tags):
                continue
            return True
        return False

    used_classes, used_ids, used_tags, used_families = set(), set(), set(), set()
    for raw in page_texts:
        raw = raw.decode("utf-8") if isinstance(raw, bytes) else str(raw)
        for tag, attrs in re.findall(r"<([A-Za-z][\w:.-]*)\b([^<>]*)>", raw):
            used_tags.add(tag.split(":")[-1].lower())
            for value in re.findall(r"\bclass\s*=\s*[\"']([^\"']+)[\"']", attrs, re.I):
                used_classes.update(value.split())
            for value in re.findall(r"\bid\s*=\s*[\"']([^\"']+)[\"']", attrs, re.I):
                used_ids.add(value)
            for value in re.findall(r"\bstyle\s*=\s*[\"']([^\"']*)[\"']", attrs, re.I):
                used_families.update(declared_families(value))
    for selector, body in style_blocks(text):
        if selector_might_match(selector, used_tags, used_classes, used_ids):
            used_families.update(declared_families(body))
    return sorted({name for family, name in faces if family in used_families})


def _split_css_rules(text):
    """Split top-level CSS rules/at-rules without being confused by nested braces."""
    text = _strip_css_comments(text)
    rules, start, depth = [], 0, 0
    quote, escaped = None, False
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
        elif c == "{":
            depth += 1
        elif c == "}":
            depth = max(0, depth - 1)
            if depth == 0:
                rule = text[start:i + 1].strip()
                if rule:
                    rules.append(rule)
                start = i + 1
        elif c == ";" and depth == 0:
            rule = text[start:i + 1].strip()
            if rule:
                rules.append(rule)
            start = i + 1
    tail = text[start:].strip()
    if tail:
        rules.append(tail)
    return rules


def _css_rule_key(rule):
    s = re.sub(r"\s+", " ", _strip_css_comments(rule)).strip()
    s = re.sub(r"\s*([{}:;,>~+])\s*", r"\1", s)
    return s


def _collect_new_css(blocks, existing_text):
    """Drop rules already present in template/base CSS and duplicates in the additions."""
    existing = {_css_rule_key(r) for r in _split_css_rules(existing_text)}
    added, added_keys, skipped = [], set(), []
    for block in blocks:
        for rule in _split_css_rules(block):
            key = _css_rule_key(rule)
            if not key or key in existing:
                skipped.append(rule)
            elif key not in added_keys:
                added.append(rule)
                added_keys.add(key)
    return added, skipped


def _auxiliary_in_toc(plan, key, entry):
    """Return whether a postscript/ebook belongs in the generated TOC.

    Loose mode has no source TOC and keeps the legacy include default.
    For EPUB input, preserve pages already listed in the source TOC; any
    auxiliary page absent there needs a recorded user decision.
    """
    choice = (plan.get("directory_choices") or {}).get(key)
    if isinstance(choice, dict) and isinstance(choice.get("include"), bool):
        return choice["include"]
    if plan.get("mode", "epub") == "loose":
        return True
    # inspect can populate postscript.source_in_toc directly, but ebook is
    # added to the plan later when the user confirms it exists. In that case
    # compare its actual text items with the source TOC saved by inspect.
    if isinstance(entry, dict):
        paths = {it.get("source") for it in (entry.get("items") or [])
                 if isinstance(it, dict) and it.get("type") == "text" and it.get("source")}
        toc_paths = {t.get("path") for t in ((plan.get("candidates") or {}).get("toc") or [])
                     if isinstance(t, dict) and t.get("path")}
        if paths and paths.issubset(toc_paths):
            return True
    if isinstance(entry, dict) and entry.get("source_in_toc") is True:
        return True
    raise PlanError(
        "%s is not listed in the source TOC. Show this auxiliary page to the user and ask "
        "whether it should appear in the finished contents.xhtml and toc.ncx (the page itself "
        "stays in the spine either way). After their reply run: toc-page <plan> %s include|exclude "
        "--user-said \"<their actual reply>\"" % (key, key))


def confirmed_output_path(plan, plan_dir):
    """Return the confirmed output path; refuses to guess a filename or directory."""
    require_user_confirmations(plan)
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

def build_from_plan(plan_path, subset_fonts=False):
    plan_path = Path(plan_path).resolve()
    plan_dir = plan_path.parent
    plan = json.loads(plan_path.read_text(encoding="utf-8"))
    separator_style = plan.get("separator_style") or {}
    # biaoti1 is the book-wide default separator.  Only an explicit choice of
    # biaoti2/none changes it; discovering candidates no longer triggers a
    # mandatory style questionnaire.  Which rows are separators is still a
    # candidate that must be confirmed by the heading/paragraph review.
    separator_class = (separator_style.get("class") if isinstance(separator_style, dict) else None) or "biaoti1"
    plan["metadata"] = dict(plan.get("metadata") or {})
    sync_metadata_from_naming(plan)
    mode = plan.get("mode", "epub")
    out_path = confirmed_output_path(plan, plan_dir)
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
    if not fonts:
        raise PlanError(
            "missing user-provided original font files. Inspect which font roles the reference "
            "needs, ask the user to provide the complete original files, and set fonts_dir to "
            "that directory. Embedded/subset fonts from a reference or template are never reused.")
    # ---- stylesheets: template/base + optional style-extra.css ------------
    builtin_css_text = files["OEBPS/Styles/style.css"].decode("utf-8")
    base_css_text = builtin_css_text
    tc = plan.get("template_clone") or {}
    template_css_info = None
    template_css_path = None
    template_extra_path = None
    template_extra_text = ""
    css_conflict_info = []
    css_choice = "keep" if tc.get("css_file") else "drop"
    css_extra_choice = "keep" if tc.get("css_extra_file") else "drop"
    if tc.get("css_file"):
        tp = Path(resolve_against(tc["css_file"], plan_dir))
        if not tp.is_file():
            raise PlanError("template css file not found: %s" % tc["css_file"])
        template_css_path = tp.resolve()
        base_css_text = tp.read_text(encoding="utf-8").rstrip() + "\n"
    if tc.get("css_extra_file"):
        exp = Path(resolve_against(tc["css_extra_file"], plan_dir))
        if not exp.is_file():
            raise PlanError("template extra css file not found: %s" % tc["css_extra_file"])
        template_extra_path = exp.resolve()
        rec = (plan.get("template_confirmations") or {}).get("css")
        if tc.get("css_extra_requires_choice", True) and (not isinstance(rec, dict) or not str(rec.get("user_said") or "").strip()
                or rec.get("style") not in ("keep", "drop", "builtin") or rec.get("extra") not in ("keep", "drop")):
            raise PlanError(
                "missing template CSS decision: template has style.css and style-extra.css. "
                "Ask the user whether to keep style.css content and whether to keep style-extra.css content, "
                "then run: template-css <plan> --style keep|drop|builtin --extra keep|drop --user-said \"<actual reply>\"")
        if tc.get("css_extra_requires_choice", True):
            css_choice = rec["style"]
            css_extra_choice = rec["extra"]
        else:
            # Embedded <style> blocks are imported by default.  Only an
            # existing separate style-extra.css asks the broad keep/drop question.
            css_choice = "keep" if tc.get("css_file") else "drop"
            css_extra_choice = "keep"
        if css_choice == "drop" and css_extra_choice == "keep":
            raise PlanError("template CSS choice drop style.css + keep style-extra.css needs another decision: "
                            "ask whether to use the bundled style.css as base with template style-extra.css, "
                            "or drop both template CSS files; nothing was silently chosen")
        if css_choice == "drop":
            base_css_text = builtin_css_text
        if css_choice == "builtin":
            base_css_text = builtin_css_text
        if css_extra_choice == "keep":
            template_extra_text = exp.read_text(encoding="utf-8").rstrip() + "\n"
    if tc.get("css_file") or tc.get("css_extra_file"):
        template_css_info = {"file": str(template_css_path) if template_css_path and css_choice == "keep" else None,
                             "sources": tc.get("css_sources", []),
                             "style_decision": css_choice,
                             "style_extra_decision": css_extra_choice,
                             "style_extra_sources": tc.get("css_extra_sources", []),
                             "style_extra_imported_in_template": bool(tc.get("css_extra_imported_in_base"))}
        notes.append("template CSS decision: style.css=%s, style-extra.css=%s" % (css_choice, css_extra_choice))
    base_css_text = _strip_style_extra_imports(base_css_text)
    conflicts = tc.get("css_conflicts") or []
    if template_extra_text.strip() and conflicts and css_extra_choice == "keep":
        resolutions = (plan.get("template_confirmations") or {}).get("css_conflicts") or {}
        unresolved = [c["id"] for c in conflicts
                      if not isinstance(resolutions.get(c["id"]), dict)
                      or resolutions[c["id"]].get("choice") not in ("base", "extra")
                      or not str(resolutions[c["id"]].get("user_said") or "").strip()]
        if unresolved:
            detail = "; ".join("%s %s %s: style.css=%s, extra=%s" % (
                c["id"], c["selector"], c["property"], c["base_value"], c["extra_value"])
                for c in conflicts if c["id"] in unresolved)
            raise PlanError("template CSS conflicts need user decisions before build: "
                            + ", ".join(unresolved) + ". Show both values from template-report.md, "
                            "ask the user which side to use, then run template-conflict <plan> "
                            "--set C1=base|extra --user-said \"<actual reply>\". " + detail)
        base_css_text, template_extra_text = apply_css_conflict_resolutions(
            base_css_text, template_extra_text, conflicts, resolutions)
        css_conflict_info = [
            {"id": c["id"], "choice": resolutions[c["id"]]["choice"],
             "user_said": resolutions[c["id"]]["user_said"],
             "selector": c["selector"], "property": c["property"],
             "scope": c["scope"], "base_value": c["base_value"],
             "extra_value": c["extra_value"]}
            for c in conflicts
        ]
        notes.append("template CSS conflicts resolved: "
                     + ", ".join("%s=%s" % (c["id"], c["choice"]) for c in css_conflict_info))
    if template_css_info is not None:
        template_css_info.update({
            "style_extra_file": str(template_extra_path) if template_extra_path and css_extra_choice == "keep" else None,
            "style_extra_origin": tc.get("css_extra_origin", "file" if tc.get("css_extra_file") else "embedded"),
            "embedded_style_sources": tc.get("embedded_style_sources", []),
            "conflicts": css_conflict_info,
        })
    existing_template_text = base_css_text + "\n" + template_extra_text

    extra_css = plan.get("extra_css") or plan.get("title_css")
    candidate_blocks = []
    if extra_css:
        ecpath = Path(resolve_against(extra_css, plan_dir))
        if not ecpath.is_file():
            raise PlanError("extra_css file not found: %s" % extra_css)
        extra_text = ecpath.read_text(encoding="utf-8")
        if extra_text.strip():
            # Legacy plans stored the imported finished-volume CSS in extra_css.
            if template_css_path is None or ecpath.resolve() != template_css_path:
                candidate_blocks.append(extra_text)
        else:
            notes.append("extra_css is empty: %s" % extra_css)

    # Any supplied titleN.ttf / illusN.ttf missing from selected template CSS
    # gets its candidate @font-face/class; duplicates are filtered below too.
    auto_font_classes = []
    for fn in sorted(fonts):
        m = re.fullmatch(r"(title|illus)(\d+)\.(?:ttf|otf|woff2?|ttc)", fn, re.I)
        if not m:
            continue
        if re.search(r"url\([^)]*" + re.escape(fn) + r"[^)]*\)", existing_template_text, re.I):
            continue
        family = m.group(1).lower() + str(int(m.group(2)))
        candidate_blocks.append(
            "/* 用户字体槽位: %s */\n@font-face{\n    font-family: \"%s\";\n"
            "    src: url(../Fonts/%s);\n}\n.%s{\n    font-family: %s;\n}\n"
            % (fn, family, fn, family, family))
        auto_font_classes.append({"file": fn, "class": family})

    new_css_rules, skipped_css_rules = _collect_new_css(candidate_blocks, existing_template_text)
    style_extra_text = template_extra_text
    if new_css_rules:
        style_extra_text = (style_extra_text.rstrip() + "\n\n" if style_extra_text.strip() else "") + "\n\n".join(new_css_rules) + "\n"
    if style_extra_text.strip():
        files["OEBPS/Styles/style-extra.css"] = compact_css(style_extra_text).encode("utf-8")
        css_text = _with_style_extra_import(compact_css(base_css_text))
    else:
        css_text = compact_css(base_css_text)
    files["OEBPS/Styles/style.css"] = css_text.encode("utf-8")
    style_split_info = {
        "file": "OEBPS/Styles/style-extra.css" if style_extra_text.strip() else None,
        "rules_added": [r.strip() for r in new_css_rules],
        "duplicate_rules_skipped": [r.strip() for r in skipped_css_rules],
        "template_extra_kept": bool(template_extra_text.strip()),
    }
    font_css_text = css_text
    if "OEBPS/Styles/style-extra.css" in files:
        font_css_text += "\n" + files["OEBPS/Styles/style-extra.css"].decode("utf-8")
    required_fonts = sorted(set(re.findall(r"\.\./Fonts/([^)\"'\s]+)", font_css_text)))
    for fn in re.findall(r"url\([^)]*Fonts/([^)]+)\)", font_css_text):
        fn = fn.strip("\"' ")
        if fn and fn not in required_fonts:
            required_fonts.append(fn)
    required_for_layout = _fonts_required_for_layout(font_css_text, pages.values())
    missing_user_fonts = sorted(req for req in required_for_layout if req not in fonts)
    if missing_user_fonts:
        raise PlanError(
            "missing user-provided complete original font files required by the final CSS: %s. "
            "List the required font files and where they are used, then wait for the user to "
            "provide every original in fonts_dir. Never extract or reuse fonts embedded in "
            "a reference or template, and do not substitute a default font."
            % ", ".join(missing_user_fonts))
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
    validate_divider_naming(plan)
    sections_plan = plan.get("sections", []) or []
    built_section_total = sum(
        1 for s in sections_plan if isinstance(s, dict) and not s.get("omit"))
    dc_plan = plan.get("dividers", []) or []
    if not isinstance(dc_plan, list):
        raise PlanError("dividers must be a list of {source, before_section}")
    divider_infos = []
    divider_sources = set()
    chapter_start = {}
    divider_files = set()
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
            if starts_chapter:
                name = "divider%02d%s" % (i + 1, image_ext(srcp))
            else:
                name = d["image_name"]
            if name in images:
                raise PlanError("divider image_name conflicts with another output image: %s" % name)
            images[name] = src.read(srcp)
            image_sources[name] = src.actual_name(srcp) or srcp
        else:
            original_name = Path(srcp).name
            if original_name not in images:
                raise FileNotFoundError("divider missing in loose images: %s" % srcp)
            if starts_chapter:
                name = original_name
            else:
                name = d["image_name"]
                if name in images and name != original_name:
                    raise PlanError("divider image_name conflicts with another loose image: %s" % name)
                images[name] = images[original_name]
            divider_sources.add(name)
        divider_sources.add(srcp)
        divider_number = slot
        info_file = ("Divider%03d.xhtml" % divider_number) if starts_chapter else d["file"]
        if info_file in divider_files:
            raise PlanError("more than one divider would use %s; ask the user for distinct divider names" % info_file)
        divider_files.add(info_file)
        info = {"source": srcp, "name": name, "file": info_file,
                "slot": slot, "alt": "divider%d" % divider_number, "starts_chapter": starts_chapter}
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
        """heading_style: 'section' (headings are pius1) or 'back' (first heading h4.illus1)."""
        out = []
        first_heading = [True]
        skip_images = skip_images or set()
        # Headings are finalized before this stage. Only ordinary paragraphs
        # (not pius1, subheads, or explicit separator paragraphs) are checked
        # for runs of full-width spaces that remain after removing <=2 leading
        # and all trailing U+3000. Such runs need a real user decision.
        long_space = []
        for b in blocks:
            if b.get("kind") not in ("para", "footnote_def"):
                continue
            if b.get("kind") == "para" and is_separator_block(b):
                continue
            raw = b.get("text", "")
            if "\u3000\u3000" in _html_unescape(re.sub(r"<[^>]+>", "", raw or b.get("html", ""))):
                long_space.append(raw)
        space_groups = fullwidth_space_groups(blocks)
        decision = (plan.get("confirmations") or {}).get("whitespace_layout")
        if space_groups and not (isinstance(decision, dict) and str(decision.get("user_said") or "").strip()):
            raise PlanError(
                "consecutive full-width spaces remain. Show EACH group below, with the source "
                "XHTML file and every affected paragraph, to the user; wait for their reply. "
                "then either edit the blocks as requested or, if they accept keeping the spacing, run "
                "confirm <plan> whitespace_layout --user-said \"<their actual reply>\".\n"
                + json.dumps(space_groups, ensure_ascii=False, indent=2))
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
            # Headings never carry paragraph indentation. Strip leading/trailing
            # layout spaces before they become p.pius1 so a paragraph with
            # many full-width leading spaces can become e.g.
            # <p class="pius1">序章Ⅶ　大不自然的恩惠</p>.
            inner = render_inner(inner).strip(" \u3000")
            if heading_style == "back":
                cls = "illus1"
                out.append('    <h4 class="%s">%s</h4>' % (cls, inner))
            else:
                # pius1 is the only subtitle/heading class. biaoti1/biaoti2
                # are reserved for separators.
                cls = "pius1"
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
                out.append('    <p>%s</p>' % render_inner(b.get("html", esc_text(b.get("text", "")))))
            elif kind == "para":
                if is_separator_block(b):
                    if separator_class == "none":
                        out.append('    <p>%s</p>' % render_inner(b.get("html", esc_text(b.get("text", "")))))
                    else:
                        out.append('    <p><br /></p>')
                        out.append('    <p class="%s">%s</p>' % (separator_class, linkify_html(b.get("html", esc_text(b.get("text", ""))))))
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
        # v18: only inline image blocks in prose: no blank paragraph above.
        # Keep blank paragraphs after an image and every ordinary paragraph.
        cleaned = []
        for idx, line in enumerate(out):
            if _BLANK_BR_LINE_RE.match(line):
                j = idx + 1
                while j < len(out) and _BLANK_BR_LINE_RE.match(out[j]):
                    j += 1
                if j < len(out) and out[j].lstrip().startswith('<div class="illus duokan-image-single">'):
                    continue
            cleaned.append(line)
        return cleaned

    def collect_epub_blocks(items):
        """Extract source XHTML items in order into template-neutral blocks."""
        allblocks = []
        for it in items:
            if it["type"] == "image":
                allblocks.append({"kind": "image", "src": it["source"], "_source": it["source"]})
            elif it["type"] == "text":
                data = src.read(it["source"])
                extracted = extract_blocks(data, it["source"])
                for block in extracted:
                    block["_source"] = it["source"]
                allblocks.extend(extracted)
            elif it["type"] == "blocks":
                allblocks.extend(it.get("blocks", []))
        return allblocks

    def render_epub_items(items, heading_style, skip_images=None):
        """Extract source XHTML items in order and render their blocks."""
        return render_blocks(normalize_body_blocks(collect_epub_blocks(items)),
                             heading_style, skip_images)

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
    using_bundled_template = _uses_bundled_template(plan)
    if msg != "omit" and (msg is not None or using_bundled_template):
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
                    # Preserve the separator class used by the template's
                    # message page (e.g. cut-line) when source blocks carry it.
                    orig_classes = str(b.get("orig_class") or "").split()
                    rule_class = "cut-line center" if "cut-line" in orig_classes else "message center"
                    return '      <p class="%s">%s</p>' % (rule_class, inner)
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
        if using_bundled_template:
            # The bundled template owns this page's structure: p.meg heading,
            # p.message rules/fields, then its fixed, unmodified declaration.
            # It must not be passed through the generic/finished-book message
            # prototype mapper (which cannot know these template slots).
            parts = ['  <div>',
                     '    <p class="meg">制作信息</p>',
                     '    <p class="message">──────────────</p>']
            parts += ["    " + line.strip() for line in msg_rendered]
            if msg_notice is not None:
                parts.append("    " + emit_message_block(msg_notice).strip())
            if msg_secondary_rendered:
                parts += ['    <p class="message"><br /></p>',
                          '    <p class="message">──────────────</p>']
                for line in msg_secondary_rendered:
                    footer = line.strip()
                    footer = re.sub(r'^<p class="message"(?=[ >])',
                                    '<p class="message em08"', footer, count=1)
                    parts.append("    " + footer)
            parts.append(BUNDLED_MESSAGE_NOTICE)
            parts.append('  </div>')
            pages["message.xhtml"] = wrap_xhtml("\n".join(parts))
        elif msg_rendered or msg_notice is not None or msg_secondary_rendered:
            parts = ['  <div>', '    <h4 class="illus1">制作信息</h4>']
            if msg_rendered:
                parts += ['    <div class="illus1 center">'] + msg_rendered + ['    </div>']
            if msg_notice is not None:
                parts.append("    " + emit_message_block(msg_notice).strip())
            if msg_secondary_rendered:
                parts += ['    <div class="em08 center">'] + msg_secondary_rendered + ['    </div>']
            parts.append('  </div>')
            pages["message.xhtml"] = wrap_xhtml("\n\n".join(parts))
        elif not using_bundled_template:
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
    contents_illus_files = []
    lead_indices = [n for n, it in enumerate(illus)
                    if isinstance(it, dict) and it.get("contents_nav") is True]
    multi_lead = len(lead_indices) > 1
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
            if contents_nav:
                if multi_lead:
                    # Multiple illustrated contents leads are numbered in their
                    # confirmed illustration order; custom file names must match.
                    required_name = "contents-illus%03d.xhtml" % (lead_indices.index(i) + 1)
                    if custom_file is not None and custom_file != required_name:
                        raise PlanError("multiple contents illustrations use fixed names; illustrations[%d].file must be %s" % (i, required_name))
                    output_file = required_name
                elif custom_file is None:
                    # The single illustrated contents lead keeps its legacy name.
                    output_file = "contents-illus.xhtml"
        else:
            srcp = item
        if not srcp:
            continue
        if output_file in pages or any(p["file"] == output_file for p in illus_pages):
            raise PlanError("illustration output filename is duplicated or reserved: " + output_file)
        if contents_nav:
            contents_illus_files.append(output_file)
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
    contents_illus_file = contents_illus_files[0] if contents_illus_files else None
    if multi_lead and contents_illus_files:
        # All illustrated contents pages sit together, in confirmed order,
        # immediately at the end of the illustration block (before contents).
        illus_start = next((n for n, e in enumerate(page_order) if e["kind"] == "illustration"), len(page_order))
        lead_entries = [e for e in page_order if e["kind"] == "illustration" and e.get("contents_nav")]
        page_order = [e for e in page_order if not (e["kind"] == "illustration" and e.get("contents_nav"))]
        after_last_plain = max((n + 1 for n, e in enumerate(page_order) if e["kind"] == "illustration"),
                               default=min(illus_start, len(page_order)))
        page_order[after_last_plain:after_last_plain] = lead_entries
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
    def _section_groups(blocks):
        """One page per pius1 heading; leading/blank-only groups stay attached."""
        def has_content(block):
            kind = block.get("kind")
            if kind in ("heading", "image", "footnote_def"):
                return True
            raw = block.get("html") or block.get("text") or ""
            return bool(re.sub(r"<[^>]+>", "", _html_unescape(raw)).strip())

        groups, current = [], []
        for block in blocks:
            if (block.get("kind") == "heading" and current
                    and any(has_content(item) for item in current)):
                groups.append(current)
                current = []
            current.append(block)
        if current:
            groups.append(current)
        groups = groups or [[]]

        # Source EPUBs usually collect aside footnotes at the end of the file.
        # After splitting pages, each page still needs the definitions cited
        # on that page.  Keep each definition only where it is referenced;
        # unreferenced definitions stay for the existing warning, not a crash.
        definitions = {}
        for group in groups:
            for block in group:
                if block.get("kind") == "footnote_def":
                    fid = block.get("id") or ""
                    if fid in definitions:
                        raise PlanError("duplicate footnote definition id in one section: %s" % fid)
                    definitions[fid] = block
        referenced = set()
        for group in groups:
            refs = []
            for block in group:
                if block.get("kind") not in ("heading", "subhead", "para"):
                    continue
                for match in _NOTE_REF_RE.finditer(block.get("html") or ""):
                    fid = match.group(1)
                    if fid not in refs:
                        refs.append(fid)
            group[:] = [block for block in group if block.get("kind") != "footnote_def"]
            for fid in refs:
                if fid in definitions:
                    group.append(definitions[fid])
                    referenced.add(fid)
        for fid, block in definitions.items():
            if fid not in referenced:
                groups[-1].append(block)
        return groups

    built_sections = []
    section_count = 0
    for s in plan.get("sections", []):
        if not isinstance(s, dict) or s.get("omit"):
            continue
        slot_index = section_count
        section_count += 1
        title = s.get("title") or ("Section%03d" % slot_index)
        if mode == "loose":
            blocks = normalize_body_blocks(load_blocks_for(s, plan_dir) or [])
            if blocks is None:
                blocks = s.get("blocks", [])
            if not blocks:
                blocks = normalize_body_blocks(s.get("blocks", []))
        else:
            blocks = normalize_body_blocks(collect_epub_blocks(s.get("items", [])))
        for group_index, group in enumerate(_section_groups(blocks)):
            page_index = len(built_sections)
            rendered = render_blocks(group, "section", divider_sources)
            # heading fallback: if no heading block was rendered, use the TOC/title label
            has_heading = any('class="pius1"' in x for x in rendered)
            if not has_heading:
                if not heading_fallback_confirmed(plan):
                    raise PlanError(
                        "Section%03d (%s) has no source pius1/biaoti2 heading. Do not silently "
                        "insert or merge one: ask the user whether to generate a heading from the "
                        "title and remove the following blank paragraph. After the user replies, "
                        "record it with: confirm <plan> %s --user-said \"<user's actual reply>\""
                        % (page_index, title or "(unnamed)", HEADING_FALLBACK_TOPIC))
                if title:
                    heading_html = '    <p class="pius1">%s</p>' % esc_text(title)
                    # v12: the opening paragraphs may repeat the volume title.
                    # Keep exactly one copy, turned into the generated heading.
                    def _plain_markup(s):
                        return clean_ws(_html_unescape(re.sub(r"<[^>]+>", "", s)))
                    wanted = clean_ws(title)
                    replaced = False
                    seen = 0
                    for j, line in enumerate(rendered):
                        if _plain_markup(line) == wanted and not replaced:
                            rendered[j] = heading_html
                            replaced = True
                            break
                        if _plain_markup(line):
                            seen += 1
                            if seen >= 4:
                                break
                    if not replaced:
                        rendered.insert(0, heading_html)
            rendered = normalize_separator_spacing(drop_blank_around_headings(rendered))
            fname = "Section%03d.xhtml" % page_index
            body = "  <div>\n" + "\n\n".join(rendered) + "\n  </div>"
            pages[fname] = wrap_xhtml(body)
            actual_title = _rendered_heading_text(rendered) or title
            page_entry = {"file": fname, "kind": "section", "title": actual_title,
                          "section_slot": slot_index, "first_in_slot": group_index == 0}
            page_order.append(page_entry)
            built_sections.append(dict(page_entry))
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
            rendered = normalize_separator_spacing(drop_blank_around_headings(rendered))
            title = _rendered_heading_text(rendered) or title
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
                blocks = normalize_body_blocks(load_blocks_for(eb, plan_dir) or eb.get("blocks", []))
                rendered = render_blocks(blocks, "back", divider_sources)
            else:
                rendered = render_epub_items(eb.get("items", []), "back", divider_sources)
            has_heading = any("<h4 " in x for x in rendered)
            if not has_heading and title:
                rendered.insert(0, '    <h4 class="illus1">%s</h4>' % esc_text(title))
            rendered = normalize_separator_spacing(drop_blank_around_headings(rendered))
            title = _rendered_heading_text(rendered) or title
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
        seen_slots = set()
        for ent in page_order:
            if ent["kind"] == "section":
                slot = ent.get("section_slot")
                if slot is not None and slot not in seen_slots:
                    for info in by_slot.get(slot, []):
                        augmented.append(divider_page(info))
                    seen_slots.add(slot)
            augmented.append(ent)
        if by_slot.get(built_section_total):
            at = next((i for i, e in enumerate(augmented) if e["kind"] in ("postscript", "ebook")),
                      len(augmented))
            augmented[at:at] = [divider_page(info) for info in by_slot[built_section_total]]
        page_order = augmented

    # ---- contents page --------------------------------------------------
    include_post_in_toc = bool(built_post) and _auxiliary_in_toc(plan, "postscript", post)
    include_ebook_in_toc = bool(built_ebook) and _auxiliary_in_toc(plan, "ebook", eb)
    contents_entries = []
    for s in built_sections:
        slot = s.get("section_slot")
        if s.get("first_in_slot") and slot in chapter_start:
            target = chapter_start[slot]["file"]
        else:
            target = s["file"]
        contents_entries.append((target, s["title"]))
    if include_post_in_toc:
        contents_entries.append(("Postscript.xhtml", built_post["title"]))
    if include_ebook_in_toc:
        contents_entries.append((built_ebook["file"], built_ebook["title"]))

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
        font_subsetting = subset_title_fonts(fonts, pages, font_css_text, scratch_dir=plan_dir)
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
    if "OEBPS/Styles/style-extra.css" in files:
        manifest.append('    <item id="style-extra.css" href="Styles/style-extra.css" media-type="text/css"/>')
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
    # The summary belongs on summary.xhtml only. Never write a synopsis into
    # package metadata, even when an old plan still carries metadata.description.
    meta_tagged = [
        ("identifier", '    <dc:identifier id="BookId" opf:scheme="UUID">%s</dc:identifier>' % esc_value(identifier)),
        ("title", '    <dc:title>%s</dc:title>' % esc_value(title)),
        ("language", '    <dc:language>%s</dc:language>' % esc_value(language)),
    ]
    for c in creators:
        meta_tagged.append(("creator", '    <dc:creator opf:role="aut">%s</dc:creator>' % esc_value(c)))
    meta_tagged.append(("date", '    <dc:date opf:event="modification">%s</dc:date>' % esc_value(date)))
    if md.get("publisher"):
        meta_tagged.append(("publisher", '    <dc:publisher>%s</dc:publisher>' % esc_value(md["publisher"])))
    for s in md.get("subjects", []) or []:
        meta_tagged.append(("subject", '    <dc:subject>%s</dc:subject>' % esc_value(s)))
    if md.get("source"):
        meta_tagged.append(("source", '    <dc:source>%s</dc:source>' % esc_value(md["source"])))
    if md.get("rights"):
        meta_tagged.append(("rights", '    <dc:rights>%s</dc:rights>' % esc_value(md["rights"])))
    if cover_image_id:
        meta_tagged.append(("meta", '    <meta name="cover" content="%s"/>' % esc_attr(cover_image_id)))
    template_order = _template_metadata_order(resolve_against(tc["template"], plan_dir)) if tc.get("template") else []
    if template_order:
        rank = {name: index for index, name in enumerate(template_order)}
        meta_tagged = sorted(enumerate(meta_tagged),
                             key=lambda pair: (rank.get(pair[1][0], len(rank)), pair[0]))
        meta_tagged = [entry for _, entry in meta_tagged]
    meta_lines = [line for _tag, line in meta_tagged]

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
    for e in page_order:
        if e["kind"] == "section":
            slot = e.get("section_slot")
            target = (chapter_start[slot]["file"]
                      if e.get("first_in_slot") and slot in chapter_start else e["file"])
            nav.append((e["title"], target))
    if include_post_in_toc:
        nav.append((built_post["title"], built_post["file"]))
    if include_ebook_in_toc:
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

    prototype_report = apply_reference_prototypes(
        plan, pages, page_order, plan_dir, {name for name, _reason in blank_pages}, cloned_contents,
        {"message"} if using_bundled_template else ())

    for n in sorted(pages):
        page = pages[n]
        if isinstance(page, bytes):
            page = page.decode("utf-8")
        files["OEBPS/Text/" + n] = compact_xhtml_markup(page)
    for n, b in images.items():
        files["OEBPS/Images/" + n] = b
    for n, b in fonts.items():
        files["OEBPS/Fonts/" + n] = b

    # v18: every ampersand in reader-visible markup and its attributes is
    # serialized as &amp; (including fullwidth ＆, normalized to ASCII &).
    # Existing character references are kept, so previously escaped text is
    # never double-escaped.
    for name in list(files):
        if name.startswith("OEBPS/") and name.endswith((".xhtml", ".opf", ".ncx")):
            value = files[name]
            if isinstance(value, bytes):
                value = value.decode("utf-8")
            files[name] = normalize_xml_ampersands(value).encode("utf-8")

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
        "section_pages": [
            [s["file"] for s in built_sections if s.get("section_slot") == slot]
            for slot in range(sum(1 for s in plan.get("sections", [])
                                  if isinstance(s, dict) and not s.get("omit")))
        ],
        "blank_pages": [b[0] for b in blank_pages],
        "blank_reasons": {b[0]: b[1] for b in blank_pages},
        "fonts": sorted(fonts),
        "fonts_required_by_css": required_fonts,
        "fonts_required_for_layout": required_for_layout,
        "fonts_missing": font_warnings_with_missing,
        "font_warnings": font_warnings,
        "font_classes_added": auto_font_classes,
        "font_subsetting": font_subsetting,
        "template_css": template_css_info,
        "style_extra": style_split_info,
        "extra_images": [{"source": r.get("source"), "keep": r.get("keep"), "name": r.get("name")}
                         for r in (plan.get("extra_images") or [])],
        "inline_images": inline_images,
        "illustrations": illus_names,
        "contents_illustration": contents_nav_file,
        "contents_illustrations": contents_illus_files,
        "dividers": [{"file": d["file"], "image": d["name"], "source": d["source"],
                      "before_section": d["slot"], "starts_chapter": d["starts_chapter"]}
                     for d in divider_infos],
        "cover": cover_name,
        "packaged_images": sorted(images),
        "unused_images": unused_images,
        "notes": notes,
        "template_prototypes": prototype_report,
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
