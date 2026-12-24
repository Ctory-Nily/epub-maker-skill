"""XHTML rendering primitives and plain-text checks."""
from __future__ import annotations

from .common import Path, PlanError, XHTML_LANG, json, parse_xml, resolve_against, split_href

def wrap_xhtml(body):
    return ('<?xml version="1.0" encoding="utf-8"?>\n'
            '<!DOCTYPE html PUBLIC "-//W3C//DTD XHTML 1.1//EN"\n'
            '  "http://www.w3.org/TR/xhtml11/DTD/xhtml11.dtd">\n\n'
            '<html xmlns="http://www.w3.org/1999/xhtml" xml:lang="%s" xmlns:epub="http://www.idpf.org/2007/ops" xmlns:xml="http://www.w3.org/XML/1998/namespace">\n'
            '<head>\n'
            '  <link href="../Styles/style.css" rel="stylesheet" type="text/css"/>\n\n'
            '  <title></title>\n'
            '</head>\n\n'
            '<body>\n%s\n</body>\n</html>\n') % (XHTML_LANG, body)

def page_comment(text):
    return "    <!-- %s -->" % text.replace("--", "—")

def is_blank_spec(spec):
    return spec is None or spec == "blank" or (isinstance(spec, dict) and not spec.get("items") and not spec.get("blocks_file") and (spec.get("blank") or not spec.get("title")))

def load_blocks_for(spec, base_dir):
    """Return blocks list for a loose-mode sections/postscript spec."""
    if not isinstance(spec, dict) or not spec.get("blocks_file"):
        return None
    p = Path(resolve_against(spec["blocks_file"], base_dir))
    return json.loads(p.read_text(encoding="utf-8"))

def referenced_image_names(pages):
    """Images actually referenced by the final XHTML pages (not by the source)."""
    refs = set()
    for fn, data in pages.items():
        try:
            root = parse_xml(data)
        except Exception as e:
            raise PlanError("cannot parse generated page %s while checking images: %s" % (fn, e))
        for el in root.iter():
            for attr, value in el.attrib.items():
                if attr.rsplit("}", 1)[-1] not in ("src", "href"):
                    continue
                v = (value or "").strip()
                if not v or v.startswith(("http:", "https:", "mailto:", "data:", "#")):
                    continue
                p, _frag = split_href("OEBPS/Text", v)
                if p and p.startswith("OEBPS/Images/"):
                    name = p[len("OEBPS/Images/"):]
                    if name:
                        refs.add(name)
    return refs

COVER_BLANK_BODY = ('  <div class="cover illus">\n'
                    + page_comment("封面空白骨架：源书没有可用的封面图。请向用户确认封面，或把 plan.cover 设为 omit。")
                    + '\n  </div>')

TITLE_BLANK_BODY = ('  <div class="center illus1" style="margin: 3em 1em 0 2em;">\n'
                    + page_comment("副封面空白骨架：请查看 cover 图的文字样式后手工设计本页（可用 tilh/emNN/title1/title2/tcoN/boxN/rotateN 等类和用户提供的字体），再把 XHTML 文件路径填入 plan.title_xhtml。")
                    + '\n  </div>')

MESSAGE_BLANK_BODY = ('  <div>\n'
                      '    <h4 class="illus1">制作信息</h4>\n'
                      + page_comment("制作信息空白骨架：向用户确认要写的字段（作者、插画、翻译、润色、图源、嵌字、美工；没提供的不写），或把 plan.message 设为 null / omit 删除本页。")
                      + '\n  </div>')

SUMMARY_BLANK_BODY = ('  <div>\n'
                      '    <h4 class="illus1">简介</h4>\n'
                      + page_comment("简介空白骨架：源书没有简介。向用户确认这里写什么，或把 plan.summary 设为 omit 删除本页。")
                      + '\n  </div>')

POSTSCRIPT_BLANK_BODY = ('  <div>\n'
                        '    <h4 class="illus1">后记</h4>\n'
                        + page_comment("后记空白骨架：源书没有后记。向用户确认写什么，或把 plan.postscript 设为 omit 删除本页。")
                        + '\n  </div>')

EBOOK_BLANK_BODY = ('  <div>\n'
                    '    <h4 class="illus1">特典</h4>\n'
                    + page_comment("特典空白骨架：用户确认有特典但还没有内容。填入内容，或把 plan.ebook 设为 null 不生成。")
                    + '\n  </div>')
