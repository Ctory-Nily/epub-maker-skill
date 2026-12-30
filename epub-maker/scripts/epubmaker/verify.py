"""Verify the final EPUB package, links, text and resources."""
from __future__ import annotations

from .common import ASSETS, Path, PlanError, VERIFY_REPORT_NAME, _dt, child_elems, ext_of, first_child, image_ext, json, local, normalize_section_text, normalize_summary_text, parse_xml, posixpath, re, resolve_against, split_href, zipfile
from .source import Source, canonical, extract_blocks, is_footnote_def, read_package
from .confirm import _sha256_file, validate_divider_naming, write_json


def _verify_bundled_message_text(actual_text, source_text):
    """Allow exactly the bundled template's own colophon additions.

    Source fields must still be present verbatim (modulo existing whitespace
    canonicalization), in the same order.  Only the template-owned heading,
    rule before the fixed notice, optional footer rule, and fixed notice are
    outside the source message.
    """
    from html import unescape
    from .build import BUNDLED_MESSAGE_NOTICE

    prefix = canonical("制作信息──────────────")
    notice = canonical(unescape(re.sub(r"<[^>]+>", "", BUNDLED_MESSAGE_NOTICE)))
    actual = canonical(actual_text)
    expected = canonical(source_text)
    if actual.startswith(prefix):
        actual = actual[len(prefix):]
    else:
        return False
    if notice and actual.endswith(notice):
        actual = actual[:-len(notice)]
    else:
        return False
    if actual == expected:
        return True
    # When a source notice is followed by footer fields, bundled-template
    # rendering separates them with one more template rule.  No other text
    # insertion is permitted.
    rule = canonical("──────────────")
    return any(actual[i:i + len(rule)] == rule
               and actual[:i] + actual[i + len(rule):] == expected
               for i in range(len(actual) - len(rule) + 1))


def verify_from_plan(plan_path):
    plan_path = Path(plan_path).resolve()
    base = plan_path.parent
    plan = json.loads(plan_path.read_text(encoding="utf-8"))
    out_path = Path(resolve_against(plan["output"], base))
    mode = plan.get("mode", "epub")
    errors, warnings = [], []
    # v1.05: one source section can become several pages, one per pius1
    # heading.  The build ledger is the authoritative slot -> page mapping.
    section_pages = None
    try:
        candidate = json.loads((base / "build-report.json").read_text(encoding="utf-8"))
        pages_map = candidate.get("section_pages")
        if isinstance(pages_map, list) and all(isinstance(group, list) for group in pages_map):
            section_pages = pages_map
    except (OSError, ValueError, AttributeError):
        pass

    def pages_for_slot(slot):
        if section_pages is not None and slot < len(section_pages):
            return list(section_pages[slot])
        return ["Section%03d.xhtml" % slot]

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

    # v18: serialized markup must use &amp; for both ASCII & and fullwidth ＆.
    for n in sorted(n for n in parsed if n.endswith((".xhtml", ".opf", ".ncx"))):
        raw = z.read(n).decode("utf-8")
        if "＆" in raw:
            errors.append("raw fullwidth ampersand remains in %s; serialize as &amp;" % n)
        if re.search(r"&(?!#[0-9]+;|#x[0-9A-Fa-f]+;|[A-Za-z][A-Za-z0-9]+;)", raw):
            errors.append("raw ampersand remains in %s; serialize as &amp;" % n)
        if re.search(r"(?:^|/)Text/(?:Section\d+|Postscript|Ebook)\.xhtml$", n):
            if re.search(r'<p(?:\s[^>]*)?>\s*<br\s*/?>\s*</p>(?:\s*<p(?:\s[^>]*)?>\s*<br\s*/?>\s*</p>)*\s*<div class="illus duokan-image-single">', raw, re.I):
                errors.append("blank paragraph remains immediately above inline image in %s" % posixpath.basename(n))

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
    try:
        validate_divider_naming(plan)
    except PlanError as exc:
        errors.append(str(exc))
    divider_basenames = set()
    for d in div_plan:
        if not isinstance(d, dict):
            continue
        if d.get("starts_chapter") is True and isinstance(d.get("before_section"), int) and not isinstance(d.get("before_section"), bool):
            divider_basenames.add("Divider%03d.xhtml" % d["before_section"])
        elif isinstance(d.get("file"), str):
            divider_basenames.add(d["file"])
    for i, d in enumerate(div_plan):
        slot_value = d.get("before_section") if isinstance(d, dict) else None
        is_start = isinstance(d, dict) and d.get("starts_chapter") is True
        if is_start:
            number = (slot_value if isinstance(slot_value, int) and not isinstance(slot_value, bool)
                      and 0 <= slot_value <= len(enabled_for_div) else len(enabled_for_div))
            fname = "Divider%03d.xhtml" % number
        else:
            fname = d.get("file") if isinstance(d, dict) else None
        if not isinstance(fname, str) or not fname:
            errors.append("non-chapter-start divider needs a user-confirmed file name")
            continue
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
            target_files = pages_for_slot(slot)
            target = "OEBPS/Text/" + target_files[0] if target_files else None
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
                    if posixpath.basename(mid) not in divider_basenames:
                        errors.append("%s is not immediately before %s" % (fname, target))
                        break
    for i, d in enumerate(div_plan):
        if not isinstance(d, dict) or d.get("starts_chapter") is True:
            continue
        fp = "OEBPS/Text/" + str(d.get("file") or "")
        root = parsed.get(fp)
        if root is not None:
            imgs = [el.get("src") for el in root.iter() if local(el.tag) == "img"]
            expected_img = "../Images/" + str(d.get("image_name") or "")
            if imgs != [expected_img]:
                errors.append("%s should reference user-confirmed divider image %s" % (d.get("file"), expected_img))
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
    expected_contents_leads = []
    if not isinstance(illus_plan, list):
        if illus_plan != "auto":
            errors.append("illustrations in plan.json is not a list")
        illus_plan = []
    expected_illus_files = set()
    lead_indices = [n for n, it in enumerate(illus_plan)
                    if isinstance(it, dict) and it.get("contents_nav") is True]
    multi_lead = len(lead_indices) > 1
    for i, item in enumerate(illus_plan):
        if isinstance(item, dict):
            isp = item.get("source") or item.get("src")
            explicit_file = item.get("file")
            lead = item.get("contents_nav", False)
            if not isinstance(lead, bool):
                errors.append("illustrations[%d].contents_nav is not true or false" % i)
                lead = False
            if lead and multi_lead:
                fn = "contents-illus%03d.xhtml" % (lead_indices.index(i) + 1)
                if explicit_file is not None and explicit_file != fn:
                    errors.append("illustrations[%d].file must be %s for multiple contents illustrations" % (i, fn))
            else:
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
            expected_contents_leads.append(fp)

    if expected_contents_leads:
        contents_fp = "OEBPS/Text/contents.xhtml"
        if contents_fp not in names or contents_fp not in spine_paths:
            errors.append("contents.xhtml missing while an illustration flags contents_nav")
        elif all(fp in spine_paths for fp in expected_contents_leads):
            idx_lead = spine_paths.index(contents_fp)
            n_leads = len(expected_contents_leads)
            if idx_lead < n_leads or spine_paths[idx_lead - n_leads:idx_lead] != expected_contents_leads:
                errors.append("contents illustrations must be in confirmed order immediately before contents.xhtml")
        # Both the NCX 目录 entry and OPF guide toc must open the illustrated lead.
        ncx_root = parsed.get("OEBPS/toc.ncx")
        expected_ncx_src = "Text/" + posixpath.basename(expected_contents_leads[0])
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
        return "".join(normalize_section_text(b.get("text", "")) for b in blocks
                       if b.get("kind") not in ("image", "footnote_def"))

    def footnote_texts(blocks):
        return sorted(canonical(normalize_section_text(b.get("text", ""))) for b in blocks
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
        def footnote_inventory_ok(actual_texts, expected_texts):
            """Duplicated source notes across split pages are allowed, never altered/missing."""
            actual_counter = {}
            for text in actual_texts:
                actual_counter[text] = actual_counter.get(text, 0) + 1
            expected_counter = {}
            for text in expected_texts:
                expected_counter[text] = expected_counter.get(text, 0) + 1
            return (all(text in expected_counter for text in actual_counter)
                    and all(actual_counter.get(text, 0) >= count
                            for text, count in expected_counter.items()))

        # map plan section index -> actual page files (omit skipped)
        idx = 0
        for s in plan.get("sections", []):
            if not isinstance(s, dict) or s.get("omit"):
                continue
            expected_files = pages_for_slot(idx)
            idx += 1
            missing_pages = [fn for fn in expected_files if "OEBPS/Text/" + fn not in names]
            if not expected_files or missing_pages:
                errors.append("missing generated section " +
                              (", ".join(missing_pages) if missing_pages else "Section%03d.xhtml" % (idx - 1)))
                continue
            expected_blocks = ""
            expected_defs = []
            for it in s.get("items", []):
                if it.get("type") == "text":
                    sblocks = extract_blocks(source.read(it["source"]), it["source"])
                    expected_blocks += flow_text(sblocks)
                    expected_defs += footnote_texts(sblocks)
                elif it.get("type") == "blocks":
                    sblocks = it.get("blocks", [])
                    expected_blocks += flow_text(sblocks)
                    expected_defs += footnote_texts(sblocks)
            act_blocks = []
            for fn in expected_files:
                act_blocks.extend(out_blocks("OEBPS/Text/" + fn))
            actual = flow_text(act_blocks)
            title = s.get("title") or ""
            exp_c = canonical(expected_blocks)
            act_c = canonical(actual)
            fname = "OEBPS/Text/" + expected_files[0]
            if exp_c != act_c:
                if canonical(title) + exp_c == act_c:
                    warnings.append("%s: chapter heading added from title label (not in source body)" % fname)
                else:
                    errors.append("TEXT CHANGED in section slot %d %s (expected %d chars, got %d chars)" % (
                        idx - 1, ", ".join(expected_files), len(exp_c), len(act_c)))
            if not footnote_inventory_ok(footnote_texts(act_blocks), expected_defs):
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
                elif it.get("type") == "blocks":
                    sblocks = it.get("blocks", [])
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
                    elif it.get("type") == "blocks" and it.get("source"):
                        used.add(it["source"])
            for k in ("postscript", "ebook"):
                sp = plan.get(k)
                if isinstance(sp, dict):
                    for it in sp.get("items", []):
                        if it.get("type") == "text":
                            used.add(it["source"])
                        elif it.get("type") == "blocks" and it.get("source"):
                            used.add(it["source"])
            msg_spec = plan.get("message")
            if isinstance(msg_spec, dict) and msg_spec.get("items"):
                for it in msg_spec["items"]:
                    if isinstance(it, dict) and it.get("type") == "text":
                        used.add(it["source"])
                    elif isinstance(it, dict) and it.get("type") == "blocks" and it.get("source"):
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
                    elif isinstance(it, dict) and it.get("type") == "blocks":
                        for b in it.get("blocks", []):
                            if b.get("kind") not in ("image", "heading"):
                                exp_msg += b.get("text", "")
                act_msg = "".join(
                    b.get("text", "") for b in out_blocks("OEBPS/Text/message.xhtml")
                    if b.get("kind") not in ("image", "heading"))
                if plan.get("template_clone"):
                    from .build import _uses_bundled_template
                    bundled_message_ok = (
                        _verify_bundled_message_text(act_msg, exp_msg)
                        if _uses_bundled_template(plan) else None
                    )
                else:
                    bundled_message_ok = None
                message_matches = (bundled_message_ok if bundled_message_ok is not None
                                   else canonical(exp_msg) == canonical(act_msg))
                if not message_matches:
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
            expected_files = pages_for_slot(out_idx)
            fname = "OEBPS/Text/" + expected_files[0]
            out_idx += 1
            missing_pages = [fn for fn in expected_files if "OEBPS/Text/" + fn not in names]
            if not expected_files or missing_pages:
                errors.append("missing generated section " +
                              (", ".join(missing_pages) if missing_pages else fname))
                continue
            if s.get("blocks_file"):
                bf = Path(resolve_against(s["blocks_file"], base))
                exp = flow_text(json.loads(bf.read_text(encoding="utf-8")))
                act_blocks = []
                for fn in expected_files:
                    act_blocks.extend(out_blocks("OEBPS/Text/" + fn))
                actual = flow_text(act_blocks)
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
    extra_path = "OEBPS/Styles/style-extra.css"
    if extra_path in names:
        extra_css = z.read(extra_path).decode("utf-8")
        if not re.search(r'@import\s+(?:url\(\s*)?["\']style-extra\.css["\']\s*\)?\s*;', css, re.I):
            errors.append("style-extra.css exists but style.css has no @import for it")
        css = css + "\n" + extra_css
    elif re.search(r'@import\s+(?:url\(\s*)?["\']style-extra\.css["\']', css, re.I):
        errors.append("style.css imports style-extra.css but the file is missing")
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
