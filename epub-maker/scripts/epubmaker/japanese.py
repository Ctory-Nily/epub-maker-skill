"""Optional Japanese-original body-style evidence and per-edit gates."""
from __future__ import annotations

from .common import ET, JA_BACK_LABEL_RE, JA_BACK_PATH_TOKENS, JA_BODY_LABEL_RE, Path, PlanError, STYLE_EDIT_TYPES, STYLE_TAG_CLOSE, STYLE_TAG_OPEN, _user_reply, clean_ws, empty_confirmations, esc_text, hashlib, html, json, local, missing_user_confirmations, normalize_body_blocks, re, resolve_against
from .source import Source, extract_blocks, parse_toc, read_package
from .render import load_blocks_for
from .confirm import write_json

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
