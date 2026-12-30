#!/usr/bin/env python3
"""Use a finished volume as the layout reference for another volume.

This helper NEVER copies old volume *text* as finished book text silently: it copies
only CSS/fonts and a title-page scaffold, writes an inspection report, and requires
the caller to confirm title/font decisions before build.
"""
import argparse
import base64
import hashlib
import json
import re
import shutil
import sys
from pathlib import Path
import xml.etree.ElementTree as ET

from .common import PlanError, resolve_against
from .confirm import display_title_unpadded
from .source import Source, read_package
from .styles import extract_style_blocks, find_css_conflicts
from .prototype import page_role, role_from_document


def _write(path, obj):
    Path(path).write_text(json.dumps(obj, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _pick_title_page(pkg):
    for item in pkg["manifest"]:
        if re.search(r"(^|/)(title|副封面|扉页)[^/]*\.x?,?x?html$", item["href"], re.I):
            return item["href"]
    for sp in pkg["spine"]:
        if "title" in Path(sp["path"]).stem.lower():
            return sp["path"]
    return None


def _pick_contents_page(pkg):
    """Return the finished volume's Contents page (never its NCX)."""
    preferred = re.compile(r"(^|/)(contents|content|nav|toc|目录|目錄)[^/]*\.(?:xhtml|html|htm)$", re.I)
    for item in pkg["manifest"]:
        if preferred.search(item["href"]) and not item["href"].lower().endswith(".ncx"):
            return item["href"]
    for sp in pkg["spine"]:
        if preferred.search(sp["path"]):
            return sp["path"]
    return None


def _replace_text_nodes(raw, old, new):
    """Replace visible text only, leaving tag names, classes and attributes intact."""
    def one(m):
        return ">" + m.group(1).replace(old, new) + "<"
    protected = re.compile(r"<(style|script)\b[^>]*>.*?</\1\s*>|<!--.*?-->", re.I | re.S)
    out = []
    pos = 0
    for m in protected.finditer(raw):
        out.append(re.sub(r">([^<]+)<", one, raw[pos:m.start()]))
        out.append(m.group(0))
        pos = m.end()
    out.append(re.sub(r">([^<]+)<", one, raw[pos:]))
    return "".join(out)


def use_template(plan_path, template_epub, user_said=None, title_mode=None, font_policy=None, replacements=None):
    """Attach template CSS, fonts and title scaffold to a inspected plan.

    ``title_mode=template`` means copy title.xhtml structure with candidate text
    substitutions; the caller must show the candidate to the user.
    """
    plan_path = Path(plan_path).resolve()
    plan = json.loads(plan_path.read_text(encoding="utf-8"))
    wd = plan_path.parent
    src = Source(template_epub)
    pkg = read_package(src)
    md = pkg["md"]

    css_parts = []
    css_names = []
    extra_css_parts = []
    extra_css_names = []
    embedded_parts = []
    embedded_sources = []
    pages_without_styles = {}
    for m in pkg["manifest"]:
        if m.get("media_type") == "text/css" or m["href"].lower().endswith(".css"):
            raw = src.read(m["href"]).decode("utf-8")
            # Keep relative asset references working after append to Styles/style.css.
            def data_url(mt):
                data = src.read_from_styles(mt.group(1)) if hasattr(src, "read_from_styles") else None
                return mt.group(0)
            if Path(m["href"]).name.lower() == "style-extra.css":
                extra_css_parts.append(raw)
                extra_css_names.append(m["href"])
            else:
                css_parts.append(raw)
                css_names.append(m["href"])
    # A template page (including title/contents, which some books omit from the
    # spine) may carry its own CSS in a <style> block.  Collect every XHTML
    # manifest item; only the generated title/contents pages are rewritten
    # below, never the supplied EPUB.
    for item in pkg.get("manifest", []):
        page = item.get("path") or item.get("href")
        if not page or page in pages_without_styles or not re.search(r"\.x?html?$", page, re.I):
            continue
        raw_page = src.read(page).decode("utf-8")
        cleaned, style_blocks = extract_style_blocks(raw_page)
        pages_without_styles[page] = cleaned
        for number, css in enumerate(style_blocks, 1):
            embedded_parts.append(css)
            embedded_sources.append("%s <style#%d>" % (page, number))
    if not css_parts and extra_css_parts:
        # A lone style-extra.css has no style.css to import it: treat it as a
        # normal template stylesheet (documented compatibility branch).
        css_parts, extra_css_parts = extra_css_parts, []
        css_names, extra_css_names = extra_css_names, []
    if not css_parts:
        raise PlanError("template EPUB has no CSS")
    template_extra_present = bool(extra_css_parts or embedded_parts)
    css_extra_requires_choice = bool(extra_css_parts)
    css_extra_origin = ("+".join(k for k, v in (
        ("file", bool(extra_css_parts)), ("embedded", bool(embedded_parts))) if v) or None)
    base_has_extra_import = template_extra_present and any(
        re.search(r"@import\b[^;]*style-extra\.css", raw, re.I) for raw in css_parts)
    base_css_path = Path(__file__).resolve().parent.parent.parent / "assets" / "style.css"
    base_css = base_css_path.read_text(encoding="utf-8") if base_css_path.is_file() else ""
    marker = "/* 仅用于用户逐项确认的正文大写样式（不改变文字本身） */"
    def css_core(text):
        # The extracted reference CSS has extra blank lines/indentation but the
        # same rules; compare canonical non-empty lines, not whitespace layout.
        core = text.split(marker, 1)[0]
        return "\n".join(line.strip() for line in core.splitlines() if line.strip())
    combined_css = ("\n\n".join(
        "/* ==== template css source: %s ==== */\n%s" % (name, part.rstrip())
        for name, part in zip(css_names, css_parts)) + "\n")
    extra_blocks = [
        ("template extra css source: %s" % name, part.rstrip())
        for name, part in zip(extra_css_names, extra_css_parts)
    ] + [
        ("template embedded css source: %s" % source, part.rstrip())
        for source, part in zip(embedded_sources, embedded_parts)
    ]
    combined_extra = "\n\n".join("/* ==== %s ==== */\n%s" % item for item in extra_blocks)
    if combined_extra:
        combined_extra += "\n"
    all_extra_sources = extra_css_names + embedded_sources
    css_conflicts = find_css_conflicts(combined_css, combined_extra, css_names, all_extra_sources)
    css_already_in_base = len(css_parts) == 1 and css_core(combined_css) == css_core(base_css)
    css_file = wd / "template-style.css"
    css_extra_file = wd / "template-style-extra.css"
    if css_already_in_base:
        # build always starts from assets/style.css; avoid appending the same
        # stylesheet (and every @font-face) a second time.
        if plan.get("extra_css") == str(css_file.resolve()):
            plan.pop("extra_css", None)
        if plan.get("extra_css") == str(css_file):
            plan.pop("extra_css", None)
    else:
        css_file.write_text(combined_css, encoding="utf-8")
        # New plans store the imported template CSS separately.  build merges
        # it BEFORE the skill's base style.css, so base stays authoritative on
        # conflicts.  Older plans may still have extra_css pointing here.
        if str(plan.get("extra_css") or "") in (str(css_file), str(css_file.resolve())):
            plan.pop("extra_css", None)
    if template_extra_present:
        css_extra_file.write_text(combined_extra, encoding="utf-8")

    # Embedded fonts in a finished volume are normally subsets.  They are
    # evidence of which fonts the layout used, never source files for the new
    # book.  Do not copy their bytes or create a fonts directory here.
    reference_font_files = sorted(Path(m["href"]).name for m in pkg["manifest"]
                                  if m["href"].lower().endswith((".ttf", ".otf", ".woff", ".woff2")))
    font_slots = set()
    for raw_css in css_parts + extra_css_parts + embedded_parts:
        clean_css = re.sub(r"/\*.*?\*/", "", raw_css, flags=re.S)
        for body in re.findall(r"@font-face\s*\{([^{}]*)\}", clean_css, re.I):
            font_slots.update(Path(name).stem for name in re.findall(
                r"url\(\s*['\"]?[^)\"']*?/Fonts/([^)\"'\s]+)", body, re.I))
    css_font_families = sorted({clean.strip("'\" ") for part in css_parts + extra_css_parts + embedded_parts
                                for clean in re.findall(r"(?<!-)font-family\s*:\s*([^;}]+)", part, re.I)
                                if clean.strip("'\" ")})

    # Save sanitised page copies as real prototypes.  The caller's EPUB is
    # never changed; later build steps clone one matching page per page kind.
    proto_dir = wd / "template-pages"
    proto_dir.mkdir(parents=True, exist_ok=True)
    prototypes = {}
    role_rank = {}
    for item in pkg.get("manifest", []):
        page = item.get("path") or item.get("href")
        if page not in pages_without_styles or not re.search(r"\.x?html?$", page, re.I):
            continue
        role = page_role(page)
        if role == "other":
            role = role_from_document(pages_without_styles[page]) or role
        if role in ("title", "contents"):
            role_name = role
        elif role == "cover":
            role_name = "cover"
        elif role in ("message", "summary", "postscript", "ebook"):
            role_name = role
        elif role == "illustration":
            role_name = "illustration"
        elif role == "section":
            role_name = "section"
        else:
            continue
        if role_name in ("cover", "illustration"):
            image_count = len(re.findall(r"<(?:img|image)\b", pages_without_styles[page], re.I))
            if image_count != 1:
                # A multi-image gallery is not a safe single-page prototype.
                # That page falls back to the generic layout, reported below.
                continue
        score = (role_name == "section", -len(re.findall(r"<p\b", pages_without_styles[page], re.I)))
        if role_name in prototypes and role_rank.get(role_name, (False, 0)) >= score:
            continue
        filename = "proto-%02d-%s" % (len(prototypes) + 1, Path(page).name)
        (proto_dir / filename).write_text(pages_without_styles[page], encoding="utf-8")
        prototypes[role_name] = {"source": page, "file": str((proto_dir / filename).relative_to(wd)).replace("\\", "/")}
        role_rank[role_name] = score
    # A finished volume can name its chapters without the word "Section".
    # Pick the remaining prose page with the most paragraphs as the generic
    # chapter prototype, unless a named chapter was already found.
    if "section" not in prototypes:
        candidates = [(len(re.findall(r"<p\b", pages_without_styles[p], re.I)), p)
                      for p in pages_without_styles if re.search(r"\.x?html?$", p, re.I)
                      and page_role(p) == "other"]
        candidates = [x for x in candidates if x[0] >= 3]
        if candidates:
            count, page = max(candidates)
            if count >= 3:
                filename = "proto-%02d-%s" % (len(prototypes) + 1, Path(page).name)
                (proto_dir / filename).write_text(pages_without_styles[page], encoding="utf-8")
                prototypes["section"] = {"source": page, "file": str((proto_dir / filename).relative_to(wd)).replace("\\", "/")}
    # Also copy CSS-referenced images that the template may use as decoration.
    imgs = []
    for m in pkg["manifest"]:
        if m.get("media_type", "").startswith("image/") and Path(m["href"]).name.lower() in ("note.png",):
            imgs.append(m["href"])
    # Title scaffold, copied and candidate-substituted only.
    title_page = _pick_title_page(pkg)
    old_title = md.get("title", "") or ""
    plan_naming = plan.get("naming") or {}
    new_title = display_title_unpadded(plan_naming) if (plan_naming.get("title") and plan_naming.get("volume")) else ((plan.get("metadata") or {}).get("title", "") or "")
    replaced = []
    if title_page:
        raw = pages_without_styles.get(title_page)
        if raw is None:
            raw = extract_style_blocks(src.read(title_page).decode("utf-8"))[0]
        subs = [(old_title, new_title)] if old_title and new_title and old_title != new_title else []
        # Common case: only the volume marker changed (3 -> 4).
        om = re.search(r"(\d+)\s*$", old_title)
        nm = re.search(r"(\d+)\s*$", new_title)
        if om and nm and om.group(1) != nm.group(1):
            subs.append((om.group(1), nm.group(1)))
        for old, new in (replacements or []):
            if not old:
                raise PlanError("--replace needs a non-empty old value (OLD=NEW)")
            new_raw = _replace_text_nodes(raw, old, new)
            if new_raw != raw:
                raw = new_raw
                replaced.append([old, new])
        for old, new in subs:
            if old and new and old != new:
                new_raw = _replace_text_nodes(raw, old, new)
                if new_raw != raw:
                    raw = new_raw
                    replaced.append([old, new])
        rel = Path(title_page).name
        title_out = wd / ("template-title-" + rel)
        title_out.write_text(raw, encoding="utf-8")
        plan["title_xhtml"] = str(title_out)
    else:
        replaced = []

    # Contents page scaffold: preserve its classes/styles/nesting; build will
    # replace only each entry's label and href with this volume's own.
    contents_page = _pick_contents_page(pkg)
    contents_out = None
    if contents_page:
        raw_contents = pages_without_styles.get(contents_page)
        if raw_contents is None:
            raw_contents = extract_style_blocks(src.read(contents_page).decode("utf-8"))[0]
        contents_out = wd / ("template-contents-" + Path(contents_page).name)
        contents_out.write_text(raw_contents, encoding="utf-8")

    # The template is a layout reference, not the new book's metadata.  Never
    # fill a missing naming field with its sample title or placeholder author.
    # Naming must come from the inspected source and the user's own reply.

    plan["template_clone"] = {
        "template": str(Path(template_epub).resolve()),
        "css_sources": css_names,
        "css_file": str(css_file.resolve()) if not css_already_in_base else None,
        "css_extra_file": str(css_extra_file.resolve()) if template_extra_present else None,
        "css_extra_sources": all_extra_sources,
        "css_extra_file_sources": extra_css_names,
        "embedded_style_sources": embedded_sources,
        "css_extra_origin": css_extra_origin,
        "css_extra_requires_choice": css_extra_requires_choice,
        "css_conflicts": css_conflicts,
        "css_extra_imported_in_base": base_has_extra_import,
        "css_already_in_base": css_already_in_base,
        "fonts_copied": [],
        "reference_font_files": reference_font_files,
        "font_slots": sorted(font_slots),
        "css_font_families": css_font_families,
        "prototypes": prototypes,
        "title_source": title_page,
        "title_replacements": replaced,
        "contents_source": contents_page,
        "contents_xhtml": str(contents_out) if contents_out else None,
        "title_needs_confirmation": True,
        "font_policy": "ask_user",
        "template_publisher": md.get("publisher", "") or "",
    }
    confirmations = plan.get("template_confirmations")
    if isinstance(confirmations, dict):
        # Conflict IDs and the set of extra sources are derived from this run.
        confirmations.pop("css_conflicts", None)
        if not css_extra_requires_choice:
            confirmations.pop("css", None)
    if title_mode or font_policy or user_said:
        if not user_said:
            raise PlanError("--user-said is required with title/font decisions")
        state = plan.setdefault("template_confirmations", {})
        if title_mode:
            state["title_mode"] = {"value": title_mode, "user_said": user_said}
        if font_policy:
            state["font_policy"] = {"value": font_policy, "user_said": user_said}
    _write(plan_path, plan)
    report = [
        "# 模板卷复用报告", "",
        f"- 模板：`{Path(template_epub).resolve()}`",
        f"- 模板 CSS：{', '.join(css_names) or '无'}"
        + ("（与 skill 的基础 style.css 一致，成品沿用这份样式）"
           if css_already_in_base else
           "（按源文件顺序合并；成品只采用这份模板 CSS，不再叠加技能内置的 style.css；本书 extra_css 最后追加）"),
        "- 带入字体：无。参考中的嵌入字体（可能是子集）绝不提取或复用；不从模板复制字体。",
        f"- 参考中嵌入的字体文件名（仅告知，不取用）：{', '.join(reference_font_files) or '无'}",
        f"- CSS 引用的字体文件槽位（需用户提供完整原件）：{', '.join(sorted(font_slots)) or 'CSS 未声明字体文件；请检查页面内联字体并用 fontTools 列出字体族与样式'}",
        f"- CSS 声明的 font-family（仅供核对原件）：{', '.join(css_font_families) or '无'}",
        f"- 保存的页面原型：{'; '.join(k + '←' + v['source'] for k, v in sorted(prototypes.items())) or '无'}",
        f"- 标题页模板：{title_page or '未找到；请自行制作 title.xhtml'}",
        f"- 已做的候选文本替换：{replaced or '无（请人工检查标题文字）'}",
        f"- 模板出版社（dc:publisher）：{md.get('publisher') or '模板未提供'}",
        f"- 目录模板：{contents_page or '未找到；目录会用默认样式'}",
    ]
    if embedded_sources:
        report += [
            "- 已从模板页面提取内嵌 `<style>`：" + "、".join("`%s`" % s for s in embedded_sources),
            "  这些 CSS 已合并到 `template-style-extra.css`（带来源注释），生成的 title/contents 副本不再含"
            " `<style>`，行内 style 属性保留。原件不改，不是把整段多出的内容交给技能兜底。",
        ]
    if extra_css_parts:
        report += ["- 模板原有的独立 `style-extra.css`：" + "、".join(extra_css_names)]
    if not template_extra_present:
        report += ["- 额外 CSS：模板没有内嵌 `<style>` 或独立 `style-extra.css`。"]
    if css_extra_requires_choice:
        report += [
            "", "## 模板 CSS 保留方式（需确认）", "",
            "模板同时提供基础样式与独立的 `style-extra.css`。向用户说明两份内容及保留/移除的影响，"
            "用用户真实回复记录：`template-css <plan> --style keep|drop|builtin --extra keep|drop --user-said \"<原话>\"`。"
            "内嵌 `<style>` 已经自动提取，不需单独运行这条保留方式确认。",
        ]
    report += ["", "## CSS 冲突（模板额外 CSS 对比 style.css）", ""]
    if css_conflicts:
        report += [
            "发现以下已能静态判定的冲突。**必须先向用户逐项展示两边的值及影响，再按用户选择处理**；"
            "可以在用户明确整批选择时记录全部，但不得替用户默认选边。未记录前 build 会拒绝。",
            "",
        ]
        for conflict in css_conflicts:
            report += [
                f"- **{conflict['id']}** · 作用域 `{conflict['scope']}` · 选择器 `{conflict['selector']}` · "
                f"属性 `{conflict['property']}`：style.css 为 `{conflict['base_value']}`；"
                f"额外 CSS 为 `{conflict['extra_value']}`。",
                "  - 额外来源：" + "、".join("`%s`" % s for s in conflict["extra_sources"])
                + "；基础来源：" + "、".join("`%s`" % s for s in conflict["base_sources"]),
            ]
        report += [
            "",
            "记录用户真实回复：`template-conflict <plan> --set C1=base --set C2=extra --user-said \"<原话>\"`；"
            "用户明确整批选同一边时可用 `--all base|extra`。`base` 保留模板 style.css 的值，"
            "从生成的 style-extra 副本去掉冲突声明；`extra` 保留额外 CSS 的值，从生成的 style.css 副本去掉冲突声明。"
            "只处理列出的同名属性声明，原件不改。",
            "检测口径是相同条件作用域、相同完整选择器组合、相同属性且最终值不同；"
            "简写覆盖、不同选择器间的特异性、选择器组局部重叠、行内样式等不可静态确定的层叠不在此列表。"
            "报告只代表结构检查，不是完整 CSS 引擎。",
        ]
    else:
        report += ["未发现上述口径的同名冲突。内嵌 CSS 按用户要求导入；build 时若同名冲突未记录仍会拒绝。"]
    report += [
        "", "## 其他必须确认的模板决定", "",
        "**必须先向用户确认**：是否采用模板 title 页样式并只替换文字；模板 title 中的书名、卷号、副标题、"
        "英文名、作者名、插画师名等每一项都要和用户确认。缺少某项文案时请询问用户，不得编造。"
        "字体必须由用户提供原字体文件，本技能不自动识别或选择字体。"
        "build 前用 template-title / template-font 记录用户真实回复。"
        "另须向用户确认 dc:publisher 是否沿用模板出版社相同的内容；"
        "确认后用 confirm <plan> publisher --user-said 记录。",
        "",
        "标题文字若按字符拆在多个 span 中，自动整串替换不会命中；请查看 `title.xhtml` 预览，"
        "用 `use-template --replace \"旧字=新字\"` 传精确替换（可重复），再核对报告里的“已做的候选文本替换”。",
        "",
        "有参考时，除标题/目录骨架外，其余页面也从对应原型克隆：保留页面外壳、嵌套标签、类名与行内属性，"
        "只替换文字、图片引用和内容槽数量。原型的正文/示例文字不会带入成品。模板 CSS 按源文件顺序合并，"
        "后写覆盖前写；`extra_css` 是本书新增规则，不等于模板额外 CSS。",
        "",
    ]
    (wd / "template-report.md").write_text("\n".join(report), encoding="utf-8")
    print("TEMPLATE IMPORTED:", len(css_names), "css, 0 fonts copied, prototypes:", len(prototypes), "title:", title_page)
    if font_slots:
        print("FONTS REQUIRED FROM USER (complete originals; reference subsets are not reusable):", ", ".join(sorted(font_slots)))
    print("TEMPLATE REPORT:", wd / "template-report.md")


def _require_template_decisions(plan):
    if not plan.get("template_clone"):
        return
    state = plan.get("template_confirmations") or {}
    for k in ("title_mode", "font_policy"):
        rec = state.get(k)
        if not isinstance(rec, dict) or not str(rec.get("user_said") or "").strip() or not str(rec.get("value") or "").strip():
            raise PlanError(f"missing user template decision: {k}; show template-report.md and ask the user")


def _cmd_use(args):
    pairs = []
    for item in args.replace or []:
        if "=" not in item:
            raise PlanError("--replace must be OLD=NEW")
        old, new = item.split("=", 1)
        if not old:
            raise PlanError("--replace old value must not be empty")
        pairs.append((old, new))
    use_template(args.plan, args.template, args.user_said, args.title_mode, args.font_policy, pairs)
    return 0


def _cmd_title(args):
    p = Path(args.plan).resolve()
    plan = json.loads(p.read_text(encoding="utf-8"))
    if not (args.user_said or "").strip():
        raise PlanError("需要 --user-said（用户实际回复）")
    state = plan.setdefault("template_confirmations", {})
    state["title_mode"] = {"value": args.value, "user_said": args.user_said}
    _write(p, plan)
    print("TEMPLATE TITLE CONFIRMED:", args.value)
    return 0


def _cmd_font(args):
    p = Path(args.plan).resolve()
    plan = json.loads(p.read_text(encoding="utf-8"))
    if not plan.get("template_clone"):
        raise PlanError("本 plan 未导入模板；请先运行 use-template")
    if not (args.user_said or "").strip():
        raise PlanError("需要 --user-said（用户实际回复）")
    state = plan.setdefault("template_confirmations", {})
    state["font_policy"] = {"value": args.value, "user_said": args.user_said}
    _write(p, plan)
    print("TEMPLATE FONT CONFIRMED:", args.value)
    return 0


def record_template_css(plan_path, style_mode, extra_mode, user_said):
    if not str(user_said or "").strip():
        raise PlanError("需要 --user-said（用户实际回复）")
    p = Path(plan_path)
    plan = json.loads(p.read_text(encoding="utf-8"))
    tc = plan.get("template_clone") or {}
    if not tc.get("css_extra_file") or not tc.get("css_extra_requires_choice", True):
        raise PlanError("this template has no separate style-extra.css to confirm")
    if style_mode not in ("keep", "drop", "builtin") or extra_mode not in ("keep", "drop"):
        raise PlanError("style must be keep/drop/builtin and extra must be keep or drop")
    if style_mode == "drop" and extra_mode == "keep":
        raise PlanError("cannot keep template style-extra.css without style.css: ask the user whether to use the bundled style.css as base (re-run with --style builtin --extra keep) or drop both")
    state = plan.setdefault("template_confirmations", {})
    state["css"] = {"style": style_mode, "extra": extra_mode, "user_said": user_said}
    _write(p, plan)
    print("TEMPLATE CSS CONFIRMED: style=%s extra=%s" % (style_mode, extra_mode))
    return 0


def record_template_conflicts(plan_path, assignments, all_choice, user_said):
    """Record the user's per-conflict choice between template base and extra CSS."""
    if not str(user_said or "").strip():
        raise PlanError("需要 --user-said（用户实际回复）")
    p = Path(plan_path)
    plan = json.loads(p.read_text(encoding="utf-8"))
    conflicts = ((plan.get("template_clone") or {}).get("css_conflicts") or [])
    if not conflicts:
        raise PlanError("this template has no recorded CSS conflicts to confirm")
    by_id = {c["id"]: c for c in conflicts}
    chosen = {}
    if all_choice:
        if assignments:
            raise PlanError("use either --set C1=base|extra or --all base|extra, not both")
        if all_choice not in ("base", "extra"):
            raise PlanError("--all must be base or extra")
        chosen = {cid: all_choice for cid in by_id}
    for assignment in assignments or []:
        if "=" not in assignment:
            raise PlanError("--set must be C1=base or C1=extra")
        cid, choice = assignment.split("=", 1)
        if cid not in by_id:
            raise PlanError("unknown CSS conflict %s (available: %s)" % (cid, ", ".join(by_id)))
        if choice not in ("base", "extra"):
            raise PlanError("choice for %s must be base or extra" % cid)
        if cid in chosen and chosen[cid] != choice:
            raise PlanError("conflicting choices for %s" % cid)
        chosen[cid] = choice
    if not chosen:
        raise PlanError("no CSS conflict choice supplied; use --set C1=base|extra or --all base|extra")
    state = plan.setdefault("template_confirmations", {})
    recorded = state.get("css_conflicts")
    if not isinstance(recorded, dict):
        recorded = {}
    for cid in sorted(chosen):
        c = by_id[cid]
        recorded[cid] = {
            "choice": chosen[cid], "user_said": user_said,
            "property": c["property"], "selector": c["selector"], "scope": c["scope"],
        }
    state["css_conflicts"] = recorded
    _write(p, plan)
    print("TEMPLATE CSS CONFLICTS CONFIRMED: " + ", ".join("%s=%s" % (cid, chosen[cid]) for cid in sorted(chosen)))
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(prog="epub_restyle.py")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("use-template", help="reuse another volume's CSS/fonts/title scaffold")
    p.add_argument("plan"); p.add_argument("template")
    p.add_argument("--user-said", default=None); p.add_argument("--title-mode", default=None); p.add_argument("--font-policy", default=None)
    p.add_argument("--replace", action="append", metavar="OLD=NEW",
                   help="replace visible text in the copied title page (repeatable; CSS untouched)")
    p.set_defaults(func=_cmd_use)
    p = sub.add_parser("template-title", help="record confirmed title-page mode/text decision")
    p.add_argument("plan"); p.add_argument("--value", required=True); p.add_argument("--user-said", required=True)
    p.set_defaults(func=_cmd_title)
    p = sub.add_parser("template-font", help="record confirmed font policy")
    p.add_argument("plan"); p.add_argument("--value", required=True); p.add_argument("--user-said", required=True)
    p.set_defaults(func=_cmd_font)
    p = sub.add_parser("template-css", help="record whether template style.css / style-extra.css content is kept")
    p.add_argument("plan")
    p.add_argument("--style", choices=("keep", "drop", "builtin"), required=True)
    p.add_argument("--extra", choices=("keep", "drop"), required=True)
    p.add_argument("--user-said", required=True)
    p.set_defaults(func=lambda a: record_template_css(a.plan, a.style, a.extra, a.user_said))
    p = sub.add_parser("template-conflict", help="record the user's base/extra choice for detected CSS conflicts")
    p.add_argument("plan")
    p.add_argument("--set", dest="assignments", action="append", metavar="C1=base|extra",
                   help="choose one side for a conflict (repeatable)")
    p.add_argument("--all", dest="all_choice", choices=("base", "extra"),
                   help="user explicitly chose the same side for every recorded conflict")
    p.add_argument("--user-said", required=True)
    p.set_defaults(func=lambda a: record_template_conflicts(a.plan, a.assignments, a.all_choice, a.user_said))
    args = ap.parse_args(argv)
    try:
        return args.func(args)
    except (PlanError, OSError, KeyError, ValueError) as e:
        print("TEMPLATE ERROR: " + str(e), file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
