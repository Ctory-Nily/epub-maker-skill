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
    if not css_parts and extra_css_parts:
        # A lone style-extra.css has no style.css to import it: treat it as a
        # normal template stylesheet (documented compatibility branch).
        css_parts, extra_css_parts = extra_css_parts, []
        css_names, extra_css_names = extra_css_names, []
    if not css_parts:
        raise PlanError("template EPUB has no CSS")
    template_extra_present = bool(extra_css_parts)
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
        css_extra_file.write_text("\n\n".join(
            "/* ==== template extra css source: %s ==== */\n%s" % (name, part.rstrip())
            for name, part in zip(extra_css_names, extra_css_parts)) + "\n", encoding="utf-8")

    font_dir = Path(resolve_against(plan.get("fonts_dir") or "fonts", wd))
    font_dir.mkdir(parents=True, exist_ok=True)
    fonts = []
    for m in pkg["manifest"]:
        if m["href"].lower().endswith((".ttf", ".otf", ".woff", ".woff2")):
            dest = font_dir / Path(m["href"]).name
            dest.write_bytes(src.read(m["href"]))
            fonts.append(dest.name)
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
        raw = src.read(title_page).decode("utf-8")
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
        raw_contents = src.read(contents_page).decode("utf-8")
        contents_out = wd / ("template-contents-" + Path(contents_page).name)
        contents_out.write_text(raw_contents, encoding="utf-8")

    # Keep source metadata but enrich naming from it (user still confirms naming).
    naming = plan.setdefault("naming", {})
    if new_title and not naming.get("title"):
        naming["title"] = new_title
    creators = md.get("creators") or []
    if creators and not naming.get("author"):
        naming["author"] = "、".join(creators)

    plan["template_clone"] = {
        "template": str(Path(template_epub).resolve()),
        "css_sources": css_names,
        "css_file": str(css_file.resolve()) if not css_already_in_base else None,
        "css_extra_file": str(css_extra_file.resolve()) if template_extra_present else None,
        "css_extra_sources": extra_css_names,
        "css_extra_imported_in_base": base_has_extra_import,
        "css_already_in_base": css_already_in_base,
        "fonts_copied": sorted(fonts),
        "title_source": title_page,
        "title_replacements": replaced,
        "contents_source": contents_page,
        "contents_xhtml": str(contents_out) if contents_out else None,
        "title_needs_confirmation": True,
        "font_policy": "ask_user",
        "template_publisher": md.get("publisher", "") or "",
    }
    if title_mode or font_policy or user_said:
        if not user_said:
            raise PlanError("--user-said is required with title/font decisions")
        state = plan.setdefault("template_confirmations", {})
        if title_mode:
            state["title_mode"] = {"value": title_mode, "user_said": user_said}
        if font_policy:
            state["font_policy"] = {"value": font_policy, "user_said": user_said}
    _write(plan_path, plan)
    (wd / "template-report.md").write_text(
        "# 模板卷复用报告\n\n"
        f"- 模板：`{Path(template_epub).resolve()}`\n"
        f"- 模板 CSS：{', '.join(css_names) or '无'}"
        + ("（与 skill 的基础 style.css 一致，成品沿用这份样式）\n" if css_already_in_base else "（按源文件顺序合并；成品只采用这份模板 CSS，不再叠加技能内置的 style.css；本书 extra_css 最后追加）\n")
        +
        f"- 带入字体：{', '.join(sorted(fonts)) or '无'}\n"
        f"- 标题页模板：{title_page or '未找到；请自行制作 title.xhtml'}\n"
        f"- 已做的候选文本替换：{replaced or '无（请人工检查标题文字）'}\n\n"
        f"- 模板出版社（dc:publisher）：{md.get('publisher') or '模板未提供'}\n\n"
        f"- 目录模板：{contents_page or '未找到；目录会用默认样式'}\n\n"
        "**必须先向用户确认**：是否采用模板 title 页样式并只替换文字；模板 title 中的书名、卷号、副标题、英文名、作者名、插画师名等每一项都要和用户确认。"
        "缺少某项文案时请询问用户，不得编造。字体必须由用户提供原字体文件，本技能不自动识别或选择字体。"
        "build 前用 template-title / template-font 记录用户真实回复。"
        "另须向用户确认 dc:publisher 是否沿用模板出版社相同的内容；确认后用 confirm <plan> publisher --user-said 记录。\n"
        "标题文字若按字符拆在多个 span 中，自动整串替换不会命中；"
        "请查看 `title.xhtml` 预览，用 `use-template --replace \"旧字=新字\"` 传精确替换（可重复），"
        "再核对报告里的“已做的候选文本替换”。\n"
        "本次只从模板带入 CSS、字体与结构化标题页；正文、简介、制作信息、图片、目录链接来自源书。\n"
        "模板 CSS 按多文件合并、内部冲突后写覆盖前写；与技能内置 CSS 冲突时以模板为准。\n",
        encoding="utf-8",
    )
    print("TEMPLATE IMPORTED:", len(css_names), "css,", len(fonts), "fonts, title:", title_page)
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
    if not tc.get("css_extra_file"):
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
    args = ap.parse_args(argv)
    try:
        return args.func(args)
    except (PlanError, OSError, KeyError, ValueError) as e:
        print("TEMPLATE ERROR: " + str(e), file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
