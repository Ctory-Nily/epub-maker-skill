"""Inspect EPUB or loose inputs into a draft plan and report."""
from __future__ import annotations

from .common import BIG_HEAD_RE, Path, SMALL_HEAD_RE, XHTML_LANG, empty_confirmations, esc_text, ext_of, fullwidth_space_groups, normalize_body_blocks, posixpath, re, shutil
from .source import Source, blocks_text, extract_blocks, is_title_only_message, parse_toc, read_package
from .confirm import _with_font_help, front_doc_role, is_front_label, is_postscript_label, propose_naming, sync_metadata_from_naming, write_json, write_workdir_marker

def _report_whitespace(a, blocks):
    """Report one item per contiguous run in its source XHTML file."""
    groups = fullwidth_space_groups(blocks)
    if not groups:
        return
    a("## 连续全角空格：按来源文件逐组询问")
    a("")
    a("以下每组是一个源文件内连续的受影响段落。展示时保留完整原文，不要只摘前两段；询问用户是否保留间距或逐组修改。确认前 build 会拒绝。")
    for gi, group in enumerate(groups, 1):
        a("### 空格组 %d — 来源文件 `%s`" % (gi, group["source"]))
        for pi, para in enumerate(group["paragraphs"], 1):
            line = "（源行 %s）" % para["line"] if para.get("line") else ""
            a("%d. %s %s" % (pi, para["text"], line))
        a("")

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
            for block in blocks:
                block["_source"] = p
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
        # Keep the source's TOC membership on the page.  Only absent pages
        # need a new include/exclude decision in the generated book.
        postscript["source_in_toc"] = bool(postscript_paths) and postscript_paths.issubset(
            {e.get("path") for e in toc if e.get("path")})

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
    a("- 出版社（dc:publisher）：%s —— **必须向用户确认**填写什么或不写；若参考成品存在出版社（模板），应先问用户是否沿用模板相同的内容。" % (md["publisher"] or "（源书未提供）"))
    if summary_source:
        a("- 简介页：已从源书 `%s` 识别到并收入 `summary.xhtml`（段落原样，套用模板样式）；请对照检查没有漏段。" % summary_source)
    else:
        a("- 简介来源（原档 `dc:description`）：%s" % ("已取得，共 %d 字符，已作为候选放入 `plan.summary.text`，确认后只排进 `summary.xhtml`；生成的 `content.opf` 不写入 `dc:description`。" % len(md["description"]) if md["description"] else "**没有** —— 已生成空白骨架，必须问用户填什么或是否删除；同时提醒用户：原书目录可能是一张图片（可单独成页 contents-illus.xhtml，点击目录先到那里，再到文字 contents.xhtml）"))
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
    # Report only spacing that survives the mechanical cleanup build will do:
    # leading indentation of up to two U+3000 and trailing whitespace do not
    # need a user decision.
    _report_whitespace(a, normalize_body_blocks([b for p in spine_paths
                                                  for b in docs.get(p, {}).get("blocks", [])]))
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
    a("- 后记（自动识别）：%s" % (("有：`%s`；源目录归属：%s" % (
        postscript["title"], "原本在源目录中" if postscript.get("source_in_toc")
        else "源目录未收录；必须询问是否写入成品 contents.xhtml 与 toc.ncx，页面始终保留在书脊"))
        if postscript else "**没有** —— 将按骨架生成空白 Postscript.xhtml，问用户填什么或是否删除"))
    a("- 特典：**脚本不会自行决定**。默认 `ebook: null`（不生成）。必须问用户有没有特典；有才在 plan 里补上。")
    a("  若来源中存在特典/中记等不在源目录的附属页，逐页询问是否写入成品目录；用 `toc-page <plan> <postscript|ebook> <include|exclude> --user-said \"<用户实际回复>\"` 记录。")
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
    a("**现在就在回复正文中用纯文字编号清单向用户提问，然后结束本轮；不要用选项式提问工具。收到用户的实际回复之前：**")
    a("- 不得改 `plan.json`、`blocks/*.json` 或 `title_xhtml` 去按你的猜测定案；")
    a("- 不得运行 `name --user-said` 或 `build`；")
    a("- 用户最初只给了输入文件或存放目录，不是对页面识别、图片角色、命名选项或成品文件名的确认；")
    a("- 不得替用户回答、把沉默/未反对当确认，或把你的提问写成用户原话。")
    a("")
    a("1. 直接在回复中内嵌 `images/` 的封面和**每一类纯图片候选**给用户看；**不要为此调用 `dsh-ego-browser`、Edge 或其他浏览器，不要要求用户打开预览网页或启动任何本地预览/验收服务**。逐张/分组请用户确认是彩页、隔页、正文插图还是不用。收到回复后才填 `illustrations` / `dividers` / `sections[].items`/什么都不填。拿不准必须问用户，不许自行归入章节或当成彩页。")
    a("2. 请用户确认 sections、识别的制作信息页和简介页是否正确；`message`/`summary` 已是原书文字重排的结果，只需检查有没有漏段或漏行，不要改写。")
    a("3. 制作信息已自动取源书；若未识别到，问用户要**制作信息**（作者、插画、翻译、润色、图源、嵌字、美工；没给的字段不要写）后再填 `message`。有源页时不要另编。")
    a("4. 问用户**有没有特典**。没有 → `ebook` 保持 null；有 → 填 `{\"title\": \"…\", \"items\": [...]}` 或 `\"blank\"`。")
    a("6. 所有字体由用户提供：把用户给的字体文件放进 `%s`（现在为空）。槽位约定：`title1.ttf`、副封面需要第二种字体时的 `title2.ttf`，以及任意 `title3.ttf`…都用于 `title.xhtml`（构建时自动在 style.css 加 @font-face/.titleN 类）；`illus1.ttf` 用于除 title 外的正文/标题/简介/制作信息/目录/后记（CSS 已定义）。若书籍有特殊样式需要其他字体，问用户**是否需要、用哪个字体文件、用在哪里**，并放入 `illus2.ttf`、`illus3.ttf`…。默认**整份嵌入**用户提供的字体，不裁剪；仅当用户明确要求时才在构建时使用 `--subset-fonts`。**不要自行使用、下载或推断任何其他字体**。" % fonts_dir.resolve())
    a("7. 检查 `summary`：若已识别到源书简介页，会保留其段落（去掉标题）；若没有识别到，原档 `dc:description` 只会作为候选纯文本填入 `plan.summary.text`，没有描述则是 `blank` 空白骨架——请让用户确认内容来源和去留。简介成品只排进 `summary.xhtml`，不要写入生成的 `content.opf` 的 `dc:description`。")
    a("8. `title.xhtml` 不能用空白骨架交付：可先用 `use-template` 复用成品模板的副封面候选并核对替换文字，或参照封面风格手工制作后把 XHTML 路径填入 `title_xhtml`。给用户看过文字和设计，收到实际答复后用 `template-title` 记录。")
    a("9. **只有收到用户回复后**，才把用户对每类事项的**实际回复原话**记录到 `confirmations`（不要记录自己的提问或猜测）。")
    a("")
    a("   ```powershell")
    a("   python scripts/epub_restyle.py confirm \"%s\" pages images extras naming --user-said \"<用户实际回复原话>\"" % (workdir / "plan.json"))
    a("   ```")
    a("")
    a("   用户只答了其中几类就只记录那几类，其余保持 null 并继续等用户回答。")
    a("10. `title.xhtml` 完成后才询问命名选项与存放目录；改 `plan.json` 的 `naming`，先运行 `name <plan> --dir <目录>` 得到候选文件名，把 `FILENAME:` / `OUTPUT:` 原样发给用户，**再次停下来等确认**，之后才运行 `name <plan> --user-said \"<用户实际回复原话>\"`。换目录或改命名后必须重新预览、重新确认。")
    a("")
    a("说明：`postscript`/`summary` 为 null 或 `\"blank\"` 时会生成**空白骨架页**；要删掉那一页请把对应字段改成 `\"omit\"`。`message` 为 `null` 或 `\"omit\"` 也可删掉该页；`{}` 是空白骨架。模板自带 `note.png` 会自动打包，注释图标始终可显示。")
    (workdir / "report.md").write_text("\n".join(_with_font_help(lines)) + "\n", encoding="utf-8")
    src.close()
    write_workdir_marker(workdir)
    return plan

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
                heading_report.append(("subhead", f.name, i + 1, s))
            else:
                blocks.append({"kind": "para", "text": s, "html": esc_text(s)})
            blocks[-1]["_source"] = str(f)
            blocks[-1]["_line"] = i + 1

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
    a("- 处理方式：脚本识别出的 `heading` 块映射为章标题（`pius1`）；`subhead` 与 `para` 按普通段落渲染，`biaoti1`/`biaoti2` 只用于隔断符。以下分类是候选，必须由用户确认。")
    a("")
    a("## 脚本识别出的标题（需要让用户确认！）")
    a("| 类型 | 文件 | 行号 | 文字 |")
    a("|---|---|---|---|")
    for kind, fn, ln, tx in heading_report:
        a("| %s | %s | %d | %s |" % (kind, fn, ln, tx.replace("|", "\\|")))
    a("")
    a("若识别错了：改 `blocks/*.json` 里对应条目的 `kind`（`heading`=章标题；`subhead`/`para`=普通段落），或调整 `plan.json` 的 `sections`。不要把装饰隔断符当标题；是否要新增标题、标题缺失时可否由目录名回退生成，按确认规则询问。")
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
    a("上面全是脚本候选，`plan.json` 的 `confirmations` 全是 null。**现在就在回复正文中用纯文字编号清单向用户提问，然后结束本轮；不要用选项式提问工具。收到用户实际回复之前：**")
    a("- 不得改 `plan.json`、`blocks/*.json` 或 `title_xhtml` 去按你的猜测定案；")
    a("- 不得运行 `name --user-said` 或 `build`；")
    a("- 用户最初只给了输入文件或存放目录，不是确认；不得替用户回答、把沉默当确认，或把你的提问写成用户原话。")
    a("")
    a("- **制作信息**：作者、插画、翻译、润色、图源、嵌字、美工；没提供的不写。填入 `plan.json` → `message`。")
    a("- **有没有特典**：默认 `ebook: null` 不生成；有才加。")
    a("- **简介**：散件默认 `summary: \"blank\"` 空白骨架；有文本就填 `{\"text\": \"…\"}`，不要给文字加样式。")
    a("- **字体**：先问用户有哪些完整原始字体、各用在哪里，把原件放进 `%s`。`title1.ttf`/`title2.ttf`/任意 `title3.ttf`…用于副封面，`illus1.ttf` 用于正文标题/文字；需要额外字体时先确认槽位与用途。不会从参考 EPUB 或模板提取字体；缺原件时停下等待。" % fdir.resolve())
    a("- **title.xhtml**：有参考成品/模板时，先沿用它对应用户的原型，只替换文字；没有参考时按用户提供的版式制作。")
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
    _report_whitespace(a, blocks)
    (workdir / "report.md").write_text("\n".join(_with_font_help(lines)) + "\n", encoding="utf-8")
    write_workdir_marker(workdir)
    return plan
