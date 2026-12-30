# -*- coding: utf-8 -*-
"""Smoke tests for epub-restyle (stdlib only, synthetic test books).

Run from anywhere:  python tests/test_smoke.py
Artifacts are left under test-work/unit-<timestamp>/ (nothing is deleted).
"""
import json
import importlib.util
import html
import re
import shutil
import string
import subprocess
import sys
import time
import zipfile
from pathlib import Path
from xml.etree import ElementTree as ET
from xml.sax.saxutils import escape

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "scripts" / "epub_restyle.py"
RUN = ROOT / "test-work" / ("unit-%d" % time.time_ns())
RUN.mkdir(parents=True)

PSEUDO_JPEG = b"\xff\xd8\xff\xe0epub-restyle-test-image"
SUFFIX = " -DSH制作.epub"
USER_REPLY = "确认：页面和图片按报告里的这版做；命名和成品路径也对。"
CONFIRM_TOPICS = ("pages", "images", "extras", "naming", "publisher")


def run(*args):
    print("$", "python", *[str(a) for a in args])
    env = dict(__import__("os").environ, PYTHONIOENCODING="utf-8")
    r = subprocess.run([sys.executable, str(SCRIPT)] + [str(a) for a in args],
                       capture_output=True, text=True, encoding="utf-8", errors="replace", env=env)
    print(r.stdout.strip())
    if r.stderr.strip():
        print(r.stderr.strip(), file=sys.stderr)
    return r


def load_restyle_module():
    spec = importlib.util.spec_from_file_location("epub_restyle_under_test", SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def check_css_conflict_parser():
    print("\n=== embedded CSS parser ===")
    scripts = str(ROOT / "scripts")
    if scripts not in sys.path:
        sys.path.insert(0, scripts)
    from epubmaker import styles

    base = (
        ':root { --accent: blue; }\n'
        '@media screen { .x { color: #112233; font-weight: bold !important; } }\n'
        '.a, .b { margin-top: 1em; }\n'
    )
    extra = (
        ':root { --accent: green; }\n'
        '@media screen { .x { color: #445566; font-weight: bold !important; } }\n'
        '.b, .a { margin-top: 2em; }\n'
    )
    conflicts = styles.find_css_conflicts(base, extra, ["style.css"], ["title.xhtml"])
    assert [(c["property"], c["base_value"], c["extra_value"]) for c in conflicts] == [
        ("margin-top", "1em", "2em"),
        ("--accent", "blue", "green"),
        ("color", "#112233", "#445566"),
    ], conflicts
    assert all(c["scope"] == "@media screen" for c in conflicts if c["property"] == "color")
    base_out, extra_out = styles.apply_css_conflict_resolutions(
        base, extra, conflicts, {"C1": {"choice": "base"}, "C2": {"choice": "base"}, "C3": {"choice": "extra"}}
    )
    assert "--accent: blue" in base_out and "--accent: green" not in extra_out
    assert "color: #112233" not in base_out and "color: #445566" in extra_out
    assert "margin-top: 1em" in base_out and "margin-top: 2em" not in base_out
    assert "font-weight: bold !important" in base_out and "font-weight: bold !important" in extra_out
    cleaned, blocks = styles.extract_style_blocks(
        '<html><head><style><![CDATA[.a { color: red; }]]></style></head>'
        '<body><p style="color: blue;">文</p></body></html>'
    )
    assert blocks == [".a { color: red; }"] and "<style" not in cleaned and 'style="color: blue;"' in cleaned
    print("CSS CONFLICT PARSER TEST: PASS")


def check_name_patterns():
    print("\n=== filename patterns ===")
    mod = load_restyle_module()
    base = {"author": "作者甲", "title": "作品名", "volume": "3", "label": ""}
    expected = {
        ("简", "日翻", False, False): "[作者甲] 作品名 03 [简] (日翻)" + SUFFIX,
        ("简", "日翻", False, True): "[作者甲] 作品名 03 [简] (日翻) [追加特典]" + SUFFIX,
        ("简", "日翻", True, False): "[作者甲] 作品名 03 [自制] [简] (日翻)" + SUFFIX,
        ("简", "日翻", True, True): "[作者甲] 作品名 03 [自制] [简] (日翻) [追加特典]" + SUFFIX,
        ("简", "台版", False, False): "[作者甲] 作品名 03 [简] (台版)" + SUFFIX,
        ("简", "台版", False, True): "[作者甲] 作品名 03 [简] (台版) [追加特典]" + SUFFIX,
        ("简", "台版", True, False): "[作者甲] 作品名 03 [自制] [简] (台版)" + SUFFIX,
        ("简", "台版", True, True): "[作者甲] 作品名 03 [自制] [简] (台版) [追加特典]" + SUFFIX,
    }
    for (script, edition, self_made, bonus), wanted in expected.items():
        naming = dict(base, script=script, edition=edition, self_made=self_made, bonus=bonus,
                      label="天使" if self_made else "")
        got = mod.compose_epub_filename(naming)
        assert got == wanted, (got, wanted)
    assert mod.compose_epub_filename(dict(base, script="繁", edition="台版", self_made=False,
                                          bonus=False, label="")) == "[作者甲] 作品名 03 [繁] (台版)" + SUFFIX
    assert mod.compose_epub_filename(dict(base, script="繁", edition="台版", self_made=True,
                                          bonus=False, label="")) == "[作者甲] 作品名 03 [自制] [繁] (台版)" + SUFFIX
    long_name = dict(base, author="成田良悟", title="BACCANO！大騷動！", volume="13",
                     subtitle="2002【B side】Blood Sabbath", script="繁", edition="台版",
                     self_made=True, label="天使", bonus=False)
    assert mod.compose_epub_filename(long_name) == "[成田良悟] BACCANO！大騷動！13 2002【B side】Blood Sabbath [自制] [繁] (台版) -DSH制作.epub"
    assert mod.display_title_from_naming(long_name) == "BACCANO！大騷動！13 2002【B side】Blood Sabbath"
    assert mod.display_title_unpadded(long_name) == "BACCANO！大騷動！13 2002【B side】Blood Sabbath"
    assert mod.display_title_unpadded(dict(base, title="为美好的世界献上祝福", volume="1")) == "为美好的世界献上祝福 1"
    assert mod.compose_epub_filename(dict(base, volume="XII", script="简", edition="日翻", self_made=False, bonus=False, label="")) == "[作者甲] 作品名 XII [简] (日翻)" + SUFFIX
    assert mod.compose_epub_filename(dict(base, volume="7", script="简", edition="日翻", self_made=False, bonus=False, label="")) == "[作者甲] 作品名 07 [简] (日翻)" + SUFFIX
    assert mod.format_volume("1") == "01" and mod.format_volume("123") == "123"
    try:
        mod.display_title_from_naming(dict(base, title="测试", volume="一"))
    except mod.PlanError:
        pass
    else:
        raise AssertionError("non-Arabic/non-Roman volume must require explicit confirmation")
    zh_plan = {"naming": dict(base, script="繁"), "metadata": {"title": "旧"}}
    mod.sync_metadata_from_naming(zh_plan)
    assert zh_plan["metadata"]["language"] == "zh-TW" and zh_plan["metadata"]["title"] == "作品名 03"
    zh_plan["naming"]["script"] = "简"
    mod.sync_metadata_from_naming(zh_plan)
    assert zh_plan["metadata"]["language"] == "zh-CN"
    print("FILENAME PATTERN TEST: PASS")


def doc(body, lang="zh-CN"):
    return ('<?xml version="1.0" encoding="utf-8"?>\n'
            '<!DOCTYPE html PUBLIC "-//W3C//DTD XHTML 1.1//EN" "http://www.w3.org/TR/xhtml11/DTD/xhtml11.dtd">\n'
            '<html xmlns="http://www.w3.org/1999/xhtml" xmlns:epub="http://www.idpf.org/2007/ops" '
            'xml:lang="%s"><head><title></title></head>'
            '<body>%s</body></html>' % (lang, body))


def make_tiny_ttf(path, title_chars):
    """Make a legal small TTF that covers title_chars plus one extra glyph."""
    from fontTools.fontBuilder import FontBuilder
    from fontTools.pens.ttGlyphPen import TTGlyphPen
    chars = sorted(set(ord(c) for c in title_chars + "\u989d"))
    names = {cp: "u%04X" % cp for cp in chars}
    glyph_order = [".notdef"] + [names[cp] for cp in chars]
    fb = FontBuilder(1000, isTTF=True)
    fb.setupGlyphOrder(glyph_order)
    fb.setupCharacterMap({cp: names[cp] for cp in chars})
    glyphs = {}
    metrics = {}
    for cp in [None] + chars:
        name = ".notdef" if cp is None else names[cp]
        pen = TTGlyphPen(None)
        if cp is not None and not chr(cp).isspace():
            pen.moveTo((80, 0))
            pen.lineTo((80, 700))
            pen.lineTo((420, 700))
            pen.lineTo((420, 0))
            pen.closePath()
        glyphs[name] = pen.glyph()
        metrics[name] = (500, 0)
    fb.setupGlyf(glyphs)
    fb.setupHorizontalMetrics(metrics)
    fb.setupHorizontalHeader(ascent=800, descent=-200)
    fb.setupNameTable({"familyName": "Restyle Test Title", "styleName": "Regular",
                       "uniqueFontIdentifier": "Restyle Test Title Regular",
                       "fullName": "Restyle Test Title Regular",
                       "psName": "RestyleTestTitle-Regular", "version": "Version 1.0"})
    fb.setupOS2(sTypoAscender=800, sTypoDescender=-200, usWinAscent=800, usWinDescent=200)
    fb.setupPost()
    fb.save(str(path))


def fixture_font_chars(*extra_sources):
    """Characters a test font must cover: generated pages come from our own
    code and synthetic source text, so taking a superset of those is safe."""
    chars = set(string.printable)
    for p in [SCRIPT, ROOT / "scripts" / "template_clone.py", Path(__file__)]:
        chars.update(p.read_text(encoding="utf-8"))
    for source in extra_sources:
        with zipfile.ZipFile(source) as z:
            for n in z.namelist():
                if n.endswith((".xhtml", ".html", ".opf", ".ncx")):
                    text = html.unescape(z.read(n).decode("utf-8", "replace"))
                    chars.update(text)
    return "".join(sorted(c for c in chars if c.isprintable()))


def make_source_epub(path, title_only_message=False):
    files = {}
    files["mimetype"] = b"application/epub+zip"
    files["META-INF/container.xml"] = (
        '<?xml version="1.0"?><container version="1.0" '
        'xmlns="urn:oasis:names:tc:opendocument:xmlns:container"><rootfiles>'
        '<rootfile full-path="OEBPS/content.opf" media-type="application/oebps-package+xml"/>'
        '</rootfiles></container>').encode("utf-8")
    manifest = [
        ("ncx", "toc.ncx", "application/x-dtbncx+xml"),
        ("cover-img", "Images/cover.jpg", "image/jpeg"),
        ("color1", "Images/color1.jpg", "image/jpeg"),
        ("color2", "Images/color2.jpg", "image/jpeg"),
        ("inline1", "Images/inline1.jpg", "image/jpeg"),
        ("inline2", "Images/inline2.jpg", "image/jpeg"),
        ("divider1", "Images/divider1.jpg", "image/jpeg"),
        ("titleart", "Images/title-art.png", "image/png"),
        ("spare", "Images/spare.png", "image/png"),
        ("coverpage", "Text/Cover.xhtml", "application/xhtml+xml"),
        ("illus", "Text/Illustrations.xhtml", "application/xhtml+xml"),
        ("intro", "Text/zwji.xhtml", "application/xhtml+xml"),
        ("credits", "Text/zzxx.xhtml", "application/xhtml+xml"),
        ("ch1", "Text/ch1.xhtml", "application/xhtml+xml"),
        ("break", "Text/break.xhtml", "application/xhtml+xml"),
        ("ch2", "Text/ch2.xhtml", "application/xhtml+xml"),
        ("afterword", "Text/ch3.xhtml", "application/xhtml+xml"),
    ]
    files["OEBPS/content.opf"] = (
        '<?xml version="1.0" encoding="utf-8"?>\n'
        '<package xmlns="http://www.idpf.org/2007/opf" version="2.0" unique-identifier="bookid">'
        '<metadata xmlns:dc="http://purl.org/dc/elements/1.1/" xmlns:opf="http://www.idpf.org/2007/opf">'
        '<dc:title>测试之书</dc:title><dc:creator opf:role="aut">作者甲</dc:creator>'
        '<dc:language>zh-CN</dc:language><dc:identifier id="bookid">urn:uuid:00000000-0000-0000-0000-000000000001</dc:identifier>'
        '<dc:subject>旧主题</dc:subject><dc:source>测试来源社</dc:source>'
        '<dc:description>一段测试简介。第二行。</dc:description><meta name="cover" content="cover-img"/>'
        '</metadata><manifest>'
        + "".join('<item id="%s" href="%s" media-type="%s"/>' % x for x in manifest)
        + '</manifest><spine toc="ncx">'
          '<itemref idref="coverpage"/><itemref idref="illus"/>'
          '<itemref idref="intro"/><itemref idref="credits"/>'
          '<itemref idref="ch1"/><itemref idref="break"/><itemref idref="ch2"/><itemref idref="afterword"/>'
          '</spine><guide><reference type="cover" href="Text/Cover.xhtml" title="封面"/></guide></package>'
    ).encode("utf-8")
    nav = [
        ("n1", "封面", "Text/Cover.xhtml"),
        ("n2", "插图", "Text/Illustrations.xhtml"),
        ("n3", "简介", "Text/zwji.xhtml"),
        ("n4", "制作信息", "Text/zzxx.xhtml"),
        ("n5", "第一章 开始", "Text/ch1.xhtml"),
        ("n6", "第二章 继续", "Text/ch2.xhtml"),
        ("n7", "后记", "Text/ch3.xhtml"),
    ]
    files["OEBPS/toc.ncx"] = (
        '<?xml version="1.0" encoding="utf-8"?>'
        '<ncx xmlns="http://www.daisy.org/z3986/2005/ncx/" version="2005-1"><head>'
        '<meta name="dtb:uid" content="urn:uuid:00000000-0000-0000-0000-000000000001"/></head>'
        '<docTitle><text>测试之书</text></docTitle><navMap>'
        + "".join('<navPoint id="%s" playOrder="%d"><navLabel><text>%s</text></navLabel><content src="%s"/></navPoint>'
                  % (nid, i + 1, escape(label), src) for i, (nid, label, src) in enumerate(nav))
        + '</navMap></ncx>').encode("utf-8")
    files["OEBPS/Styles/style.css"] = b"body { margin: 0; }\n"
    files["OEBPS/Images/cover.jpg"] = PSEUDO_JPEG + b"-cover"
    files["OEBPS/Images/color1.jpg"] = PSEUDO_JPEG + b"-color1"
    files["OEBPS/Images/color2.jpg"] = PSEUDO_JPEG + b"-color2"
    files["OEBPS/Images/inline1.jpg"] = PSEUDO_JPEG + b"-inline1"
    files["OEBPS/Images/inline2.jpg"] = PSEUDO_JPEG + b"-inline2"
    files["OEBPS/Images/divider1.jpg"] = PSEUDO_JPEG + b"-divider1"
    files["OEBPS/Images/title-art.png"] = PSEUDO_JPEG + b"-title-art"
    files["OEBPS/Images/spare.png"] = PSEUDO_JPEG + b"-spare"
    files["OEBPS/Images/orphan.png"] = PSEUDO_JPEG + b"-orphan"
    files["OEBPS/Text/Cover.xhtml"] = doc('<div><img src="../Images/cover.jpg" alt="cover"/></div>').encode("utf-8")
    files["OEBPS/Text/Illustrations.xhtml"] = doc(
        '<div><img src="../Images/color1.jpg" alt="c1"/><img src="../Images/color2.jpg" alt="c2"/></div>').encode("utf-8")
    files["OEBPS/Text/zwji.xhtml"] = doc(
        '<div><h2>内容简介</h2><p>第一段简介。</p><p>第二段简介。</p></div>').encode("utf-8")
    if title_only_message:
        files["OEBPS/Text/zzxx.xhtml"] = doc(
            '<div><h2>制作信息</h2><p>测试之书</p></div>').encode("utf-8")
    else:
        files["OEBPS/Text/zzxx.xhtml"] = doc(
            '<div><h2>制作信息</h2><p>作者：作者甲</p><p>翻译：测试译者</p>'
            '<p>百合会：<a href="https://bbs.yamibo.com/">bbs.yamibo.com</a></p>'
            '<p>来源：https://example.com/book?id=1&amp;v=2。</p>'
            '<p>──────────────</p>'
            '<p>本书所用素材均来源于网络，仅作参考学习之用，请勿用于商业用途</p>'
            '<p>如果喜欢本书，请购买正版</p>'
            '<p>禁止未经过授权就转载资源到任何地方，也禁止在任何地方要资源，请尊重汉化组的劳动成果</p>'
            '</div>').encode("utf-8")
    files["OEBPS/Text/ch1.xhtml"] = doc(
        '<div><h1>第一章 开始</h1><p><br /></p>'
        '<p>第一段：甲 &amp; 乙 &lt;丙&gt;。</p>'
        '<p>第二段，保留标点“？”。<a epub:type="noteref" href="#fn1" id="ref1">[1]</a></p>'
        '<p>第三段含第二个<a epub:type="noteref" href="#fn2">注</a>。</p>'
        '<p class="asterisk">＊　＊　＊</p>'
        '<p>◆　◇　◆</p>'
        '<p>……</p>'
        '<p>　　──……</p>'
        '<p>第四段，<em>保留的强调</em>。</p>'
        '<p>　　１９３１年<span class="tcy">12</span>月<span class="tcy">31</span>日　傍晚</p>'
        '<p>　　ＢＡＣＣＡＮＯ！是英文。</p>'
        '<p>　　<span class="x">开</span>头　带空格的<span>中间</span>句子。</p>'
        '<p>半角 &amp; 与全角＆符号。</p>'
        '<p><br /></p>'
        '<p><img src="../Images/inline2.jpg" alt=""/></p>'
        '<p><br /></p>'
        '<p>图片后面的正文。</p>'
        '<h2>带注的小标题<a epub:type="noteref" href="#fn3">[3]</a></h2>'
        '<p><br /></p>'
        '<p>重复引用<a epub:type="noteref" href="#fn1">[1]</a>。</p>'
        '<aside epub:type="footnote" id="fn1"><p>第一条注释，<em>保留注释里的强调</em>。</p></aside>'
        '<aside epub:type="footnote" id="fn2"><p>第二条注释。</p></aside>'
        '<aside epub:type="footnote" id="fn3"><p>第三条注释。</p></aside></div>').encode("utf-8")
    files["OEBPS/Text/ch2.xhtml"] = doc(
        '<div><h1>第二章 继续</h1><p>第二章的句子。</p>'
        '<p>另一页的注释<a epub:type="noteref" href="#n1">1</a>。</p>'
        '<p><img src="../Images/inline1.jpg" alt=""/></p>'
        '<aside epub:type="footnote" id="n1"><p>第二章的注释。</p></aside></div>').encode("utf-8")
    files["OEBPS/Text/break.xhtml"] = doc(
        '<div><img src="../Images/divider1.jpg" alt="chapter divider"/></div>').encode("utf-8")
    files["OEBPS/Text/ch3.xhtml"] = doc(
        '<div><h1>后记</h1><p>后记里的句子。</p>'
        '<p>　　１９３１年<span class="tcy">12</span>月<span class="tcy">31</span>日　傍晚。</p>'
        '<p>　　后记<span class="x">保留</span>内容　还有ＢＡＣＣＡＮＯ。</p></div>').encode("utf-8")
    with zipfile.ZipFile(path, "w") as z:
        zi = zipfile.ZipInfo("mimetype")
        zi.compress_type = zipfile.ZIP_STORED
        z.writestr(zi, files.pop("mimetype"))
        for name, data in files.items():
            z.writestr(name, data)


def rewrite_zip_members(path, replacements):
    """Replace selected members of a synthetic source EPUB, keeping ZIP order."""
    with zipfile.ZipFile(path) as z:
        entries = [(info, z.read(info.filename)) for info in z.infolist()]
    tmp = path.with_name(path.stem + "-rewrite.epub")
    with zipfile.ZipFile(tmp, "w") as z:
        for info, data in entries:
            z.writestr(info, replacements.get(info.filename, data))
    tmp.replace(path)


def test_epub_mode():
    print("\n=== EPUB mode ===")
    out = RUN / "epub"
    src = RUN / "synthetic-source.epub"
    make_source_epub(src)
    r = run("inspect-epub", src, "--out", out)
    assert r.returncode == 0
    plan = json.loads((out / "plan.json").read_text(encoding="utf-8"))
    assert plan["cover"] == "OEBPS/Images/cover.jpg"
    assert plan["candidates"]["front_images"] == ["OEBPS/Images/color1.jpg", "OEBPS/Images/color2.jpg"]
    assert [s["title"] for s in plan["sections"]] == ["第一章 开始", "第二章 继续"]
    assert all(it["type"] == "text" for s in plan["sections"] for it in s["items"])
    assert plan["postscript"] and plan["postscript"]["items"][0]["source"] == "OEBPS/Text/ch3.xhtml"
    # 原书的制作信息页、简介页要按标题/标签识别到固定模板页，不能当正文。
    assert plan["summary"] == {"text": "第一段简介。\n第二段简介。", "source": "OEBPS/Text/zwji.xhtml"}
    assert plan["message"]["items"] == [{"type": "text", "source": "OEBPS/Text/zzxx.xhtml"}]
    # 文章之间的纯图片页默认不合并；必须由用户确认彩页 / 隔页 / 插图归属。
    assert plan["illustrations"] == [] and plan["dividers"] == []
    between = plan["candidates"]["between_images"]
    assert len(between) == 1 and between[0]["source"] == "OEBPS/Images/divider1.jpg"
    assert between[0]["doc"] == "OEBPS/Text/break.xhtml"
    assert between[0]["after"] == "OEBPS/Text/ch1.xhtml"
    assert between[0]["before"] == "OEBPS/Text/ch2.xhtml"
    assert between[0]["before_section"] == 1 and between[0]["after_section"] == 0
    assert between[0]["after_title"] == "第一章 开始" and between[0]["before_title"] == "第二章 继续"
    report_text = (out / "report.md").read_text(encoding="utf-8")
    assert "制作信息页" in report_text and "简介页" in report_text
    assert "between_images" in report_text and "隔页" in report_text
    assert "默认整份嵌入所提供字体" in report_text and "--subset-fonts" in report_text
    assert "likefont.com" not in report_text.lower() and "acgrip" not in report_text.lower()
    assert (out / ".epub-maker-workdir.json").is_file()
    assert {x["source"] for x in plan["extra_images"]} >= {
        "OEBPS/Images/color1.jpg", "OEBPS/Images/color2.jpg",
        "OEBPS/Images/divider1.jpg", "OEBPS/Images/title-art.png",
        "OEBPS/Images/spare.png"}
    assert all(x["keep"] is None for x in plan["extra_images"])
    assert plan["ebook"] is None
    assert plan["output"] is None and plan["output_dir"] is None and not plan["output_confirmed"]
    assert plan["naming"]["title"] == "测试之书" and plan["naming"]["edition"] == ""
    assert plan["metadata"]["title"] == "测试之书"
    assert plan["metadata"]["source"] == "测试来源社"
    assert plan["confirmations"] == {**{topic: None for topic in CONFIRM_TOPICS}}

    # 确认门槛：检查完成不等于用户确认。还没收到用户回复时，不能靠自设路径/确认构建。
    r = run("build", out / "plan.json")
    assert r.returncode != 0 and "missing user confirmations" in r.stderr.lower(), r.stderr
    assert not (out / "restyled.epub").exists()
    r = run("name", out / "plan.json", "--user-said", USER_REPLY)
    assert r.returncode != 0 and "preview" in r.stderr.lower(), r.stderr
    assert json.loads((out / "plan.json").read_text(encoding="utf-8"))["output_confirmed"] is False

    # 用户确认后的决定（测试夹具）
    plan["illustrations"] = ["OEBPS/Images/color1.jpg", "OEBPS/Images/color2.jpg"]
    plan["dividers"] = [{"source": "OEBPS/Images/divider1.jpg", "before_section": 1,
                         "starts_chapter": True}]
    plan["items"] = [{"source": "OEBPS/Images/title-art.png"},
                     {"source": "OEBPS/Images/spare.png"}]
    # The fixture's user reply: drop color/divider used through their own
    # roles, keep title-art and spare under chosen names.
    plan["extra_images"] = [
        {"source": "OEBPS/Images/color1.jpg", "keep": False},
        {"source": "OEBPS/Images/color2.jpg", "keep": False},
        {"source": "OEBPS/Images/divider1.jpg", "keep": False},
        {"source": "OEBPS/Images/title-art.png", "keep": True, "name": "item01.png"},
        {"source": "OEBPS/Images/spare.png", "keep": True, "name": "item02.png"},
    ]
    plan["naming"].update({"author": "作者甲", "title": "测试之书", "volume": "03",
                           "edition": "日翻", "script": "简", "self_made": False,
                           "label": "", "bonus": False})
    fonts = out / "fonts"
    fonts.mkdir(exist_ok=True)
    all_chars = fixture_font_chars(src)
    make_tiny_ttf(fonts / "illus1.ttf", all_chars)
    make_tiny_ttf(fonts / "title2.ttf", "作者甲")
    make_tiny_ttf(fonts / "title1.ttf", "测试之书")
    (out / "extra.css").write_text(".book-title { color: #123456; }\n", encoding="utf-8")
    plan["extra_css"] = "extra.css"
    (out / "title.xhtml").write_text(
        doc('<div class="center illus1"><p class="tilh em26 title1 book-title">测试之书</p>'
            '<p class="em16 title2 tco1">作者甲</p>'
            '<img alt="装饰" src="../Images/item01.png"/></div>'), encoding="utf-8")
    plan["title_xhtml"] = "title.xhtml"
    (out / "plan.json").write_text(json.dumps(plan, ensure_ascii=False, indent=2), encoding="utf-8")

    # 测试夹具模拟用户逐项回复：只有真实回复才能经 CLI 记录为确认。
    r = run("confirm", out / "plan.json", *CONFIRM_TOPICS, "--user-said", USER_REPLY)
    assert r.returncode == 0, r.stderr
    plan = json.loads((out / "plan.json").read_text(encoding="utf-8"))
    assert all(plan["confirmations"][topic]["user_said"] == USER_REPLY for topic in CONFIRM_TOPICS)
    # biaoti1 is the book-wide default; it does not require a mandatory style
    # questionnaire.  A recorded explicit biaoti2 choice is tested separately.
    assert plan.get("separator_style") is None
    r = run("build", out / "plan.json")
    assert r.returncode != 0 and not (out / "restyled.epub").exists()
    r = run("confirm", out / "plan.json", "pages", "--user-said", "   ")
    assert r.returncode != 0 and "user's actual reply" in r.stderr.lower()
    # 任何副封面的制作方式（含是否沿用模板）都必须先由用户确认。
    r = run("template-title", out / "plan.json", "--value", "custom",
            "--user-said", "副封面采用模板样式，只替换成这本书的文字。")
    assert r.returncode == 0, r.stderr

    # 未给出并确认成品路径：build 必须拒绝；name 只产生待确认的路径
    r = run("build", out / "plan.json")
    assert r.returncode != 0 and not (out / "restyled.epub").exists()
    deliver_dir = RUN / "delivered"
    r = run("name", out / "plan.json", "--dir", deliver_dir)
    assert r.returncode == 0, r.stderr
    plan = json.loads((out / "plan.json").read_text(encoding="utf-8"))
    final_epub = deliver_dir / ("[作者甲] 测试之书 03 [简] (日翻)" + SUFFIX)
    assert plan["output_confirmed"] is False and Path(plan["output"]) == final_epub.resolve()
    assert plan["metadata"]["title"] == "测试之书 03"
    assert plan["metadata"]["creator"] == "作者甲" and plan["metadata"]["creators"] == ["作者甲"]
    assert plan["metadata"]["language"] == "zh-CN" and plan["metadata"]["subjects"] == ["旧主题"]
    assert plan["metadata"]["rights"] == "制作者：DSH" and plan["metadata"]["source"] == "测试来源社"
    assert "[作者甲] 测试之书 03 [简] (日翻)" + SUFFIX in r.stdout
    r = run("build", out / "plan.json")
    assert r.returncode != 0 and not final_epub.exists()
    # 没有“看到 name 给出的文件名再确认”的单命令捷径，旧的布尔开关也已被移除。
    r = run("name", out / "plan.json", "--dir", deliver_dir, "--user-said", USER_REPLY)
    assert r.returncode != 0 and "preview" in r.stderr.lower(), r.stderr
    assert json.loads((out / "plan.json").read_text(encoding="utf-8"))["output_confirmed"] is False
    r = run("name", out / "plan.json", "--confirm")
    assert r.returncode != 0
    # 自己把布尔值改成 true 也不够：必须有对应用户原话和路径记录。
    forged = json.loads((out / "plan.json").read_text(encoding="utf-8"))
    forged["output_confirmed"] = True
    forged_path = out / "plan-forged.json"
    forged_path.write_text(json.dumps(forged, ensure_ascii=False, indent=2), encoding="utf-8")
    r = run("build", forged_path)
    assert r.returncode != 0 and "output path was not confirmed by the user" in r.stderr.lower(), r.stderr
    assert not final_epub.exists()

    r = run("name", out / "plan.json", "--user-said", USER_REPLY)
    assert r.returncode == 0, r.stderr
    plan = json.loads((out / "plan.json").read_text(encoding="utf-8"))
    assert plan["output_confirmed"] is True
    assert plan["output_confirmation"]["user_said"] == USER_REPLY
    assert plan["output_confirmation"]["output"] == plan["output"]

    # Explicit opt-in keeps the old convenience subsetting behavior for this
    # fixture; the default full-font path is exercised right after.
    r = run("build", out / "plan.json", "--subset-fonts")
    assert r.returncode == 0 and "BUILD OK" in r.stdout
    report = json.loads((out / "build-report.json").read_text(encoding="utf-8"))
    assert report["blank_pages"] == [], report["blank_pages"]
    assert report["fonts_missing"] == [] and report["fonts"] == ["illus1.ttf", "title1.ttf", "title2.ttf"]
    assert report["unused_images"] == ["OEBPS/Images/orphan.png"], report["unused_images"]
    assert "UNUSED IMAGES" in r.stdout and "OEBPS/Images/orphan.png" in r.stdout
    assert report["packaged_images"] == ["001.jpg", "002.jpg", "co1.jpg", "co2.jpg", "cover.jpg",
                                         "divider01.jpg", "item01.png", "item02.png", "note.png"], report["packaged_images"]
    assert {x["file"] for x in report["font_subsetting"]["subsetted"]} == {"illus1.ttf", "title1.ttf", "title2.ttf"}
    assert report["font_subsetting"]["errors"] == [], report["font_subsetting"]
    assert {x["file"]: x["scope"] for x in report["font_subsetting"]["subsetted"]} == {
        "title1.ttf": "title", "title2.ttf": "title", "illus1.ttf": "illus"}
    by_font = report["font_subsetting"]["characters_by_font"]
    assert by_font["title1.ttf"] == len("测试之书") and by_font["title2.ttf"] == len("作者甲"), by_font
    assert by_font["illus1.ttf"] > 0, by_font

    # Default: supplied complete font bytes are embedded unchanged and
    # fontTools is not required. No --subset-fonts flag is passed here.
    supplied = {name: (out / "fonts" / name).read_bytes()
                for name in ("illus1.ttf", "title1.ttf", "title2.ttf")}
    r = run("build", out / "plan.json")
    assert r.returncode == 0 and "BUILD OK" in r.stdout
    report = json.loads((out / "build-report.json").read_text(encoding="utf-8"))
    fs = report["font_subsetting"]
    assert fs["mode"] == "full" and fs["enabled"] is False, fs
    assert fs["subsetted"] == [] and fs["errors"] == [] and fs["missing_glyphs"] == {}, fs
    assert {x["file"]: x["bytes"] for x in fs["kept_full"]} == {
        name: len(data) for name, data in supplied.items()}, fs
    with zipfile.ZipFile(final_epub) as z:
        for name, data in supplied.items():
            assert z.read("OEBPS/Fonts/" + name) == data, name
    # Rebuild again with explicit opt-in so all legacy subset-specific checks
    # above have already run, and the remaining assertions see a valid EPUB.
    r = run("build", out / "plan.json", "--subset-fonts")
    assert r.returncode == 0 and "BUILD OK" in r.stdout
    report = json.loads((out / "build-report.json").read_text(encoding="utf-8"))
    assert report["dividers"][0]["starts_chapter"] is True
    r = run("verify", out / "plan.json")
    assert r.returncode == 0 and "VERIFY: PASS" in r.stdout

    with zipfile.ZipFile(final_epub) as z:
        names = z.namelist()
        assert names[0] == "mimetype" and z.getinfo("mimetype").compress_type == zipfile.ZIP_STORED
        for required in ("OEBPS/Text/cover.xhtml", "OEBPS/Text/title.xhtml", "OEBPS/Text/message.xhtml",
                         "OEBPS/Text/summary.xhtml", "OEBPS/Text/illus1.xhtml", "OEBPS/Text/illus2.xhtml",
                          "OEBPS/Text/contents.xhtml", "OEBPS/Text/Section000.xhtml",
                          "OEBPS/Text/Section001.xhtml", "OEBPS/Text/Section002.xhtml",
                          "OEBPS/Text/Postscript.xhtml", "OEBPS/Styles/style.css", "OEBPS/toc.ncx"):
            assert required in names, required
        assert "OEBPS/Text/Section003.xhtml" not in names
        assert "OEBPS/Text/Ebook.xhtml" not in names
        assert z.read("OEBPS/Images/note.png") == (ROOT / "assets" / "Images" / "note.png").read_bytes()
        assert report["pages"].index("Section000.xhtml") + 1 == report["pages"].index("Section001.xhtml")
        assert report["pages"].index("Divider001.xhtml") == report["pages"].index("Section002.xhtml") - 1
        css = z.read("OEBPS/Styles/style.css")
        css_text = css.decode("utf-8")
        # v10: the bundled stylesheet is still the source for non-template
        # books, but the delivered CSS is compact (no blank lines).
        base_text = (ROOT / "assets" / "style.css").read_text(encoding="utf-8")
        expected_base = "\n".join(line.rstrip() for line in base_text.splitlines() if line.strip())
        assert css_text.startswith('@import url("style-extra.css");\n' + expected_base)
        assert "\n\n" not in css_text and "" not in [line.strip() for line in css_text.splitlines()]
        extra_css_text = z.read("OEBPS/Styles/style-extra.css").decode("utf-8")
        assert ".book-title { color: #123456; }" in extra_css_text
        assert "style-extra.css" in z.read("OEBPS/content.opf").decode("utf-8")
        for xname in names:
            if xname.endswith(".xhtml"):
                xtext = z.read(xname).decode("utf-8")
                assert not re.search(r"\n[ \t]*\n[ \t]*\n", xtext), xname
        assert '<style' not in z.read("OEBPS/Text/title.xhtml").decode("utf-8")
        assert 'style="' not in z.read("OEBPS/Text/title.xhtml").decode("utf-8")
        assert z.read("OEBPS/Images/co1.jpg") == PSEUDO_JPEG + b"-color1"
        assert z.read("OEBPS/Images/co2.jpg") == PSEUDO_JPEG + b"-color2"
        sec = z.read("OEBPS/Text/Section000.xhtml").decode("utf-8")
        assert '<p class="pius1">第一章 开始</p>' in sec
        assert '<p class="biaoti1">＊　＊　＊</p>' in sec
        assert '<p class="biaoti1">◆　◇　◆</p>' in sec
        assert '<p>……</p>' in sec
        assert '<p>──……</p>' in sec
        assert '<p class="biaoti1">──……</p>' not in sec
        assert '<em>保留的强调</em>' in sec and "第一段：甲 &amp; 乙 &lt;丙&gt;。" in sec
        assert "</p>\n\n    <p" in sec, "top-level正文 tags must be separated by a blank line"
        assert '<a class="duokan-footnote" epub:type="noteref" href="#note1" id="note_ref1">' in sec
        assert '<a class="duokan-footnote" epub:type="noteref" href="#note2" id="note_ref2">' in sec
        assert '<aside epub:type="footnote" id="note1"><a href="#note_ref1"></a><ol class="duokan-footnote-content" style="list-style:none"><li class="duokan-footnote-item" id="note1" value="1">第一条注释，<em>保留注释里的强调</em>。</li></ol></aside>' in sec
        assert '<li class="duokan-footnote-item" id="note2" value="2">第二条注释。</li>' in sec
        assert '第二段，保留标点“？”。<a class="duokan-footnote" epub:type="noteref" href="#note1"' in sec
        assert "[1]" not in sec and ">注</a>" not in sec
        # pius1 is the only heading class; blank paragraphs around it are removed.
        assert sec.count('<p class="pius1">') == 1
        sec1 = z.read("OEBPS/Text/Section001.xhtml").decode("utf-8")
        assert '<p class="pius1">带注的小标题<a class="duokan-footnote" epub:type="noteref" href="#note1" id="note_ref1">' in sec1
        h2_at = sec1.index('<p class="pius1">带注的小标题')
        after_h2 = sec1[sec1.index('</p>', h2_at) + 4:].lstrip()
        assert after_h2.startswith('<aside'), sec1
        assert '第三条注释。' in after_h2 and 'id="note_ref2"' in sec1
        assert sec.count('<aside epub:type="footnote"') == 2 and sec1.count('<aside epub:type="footnote"') == 2
        assert sec.index('id="note_ref1"') < sec.index('<aside epub:type="footnote" id="note1"')
        assert sec.index('<aside epub:type="footnote" id="note1"') < sec.index('id="note_ref2"')
        assert '<p><br /></p>' not in sec.split('<p class="pius1">第一章 开始</p>', 1)[1].split('<p>第一段', 1)[0]
        assert '<p>1931年<span class="tcy">12</span>月<span class="tcy">31</span>日　傍晚</p>' in sec
        assert '<p>BACCANO！是英文。</p>' in sec
        assert '<p><span class="x">开</span>头　带空格的中间句子。</p>' in sec
        assert '<p>半角 &amp; 与全角&amp;符号。</p>' in sec
        assert '＆' not in sec
        assert '<span class="x">开</span>' in sec and '<span>中间</span>' not in sec
        mid_img = '<div class="illus duokan-image-single"><img alt="001" src="../Images/001.jpg"/></div>'
        before_img = sec[:sec.index(mid_img)].rstrip()
        assert not before_img.endswith('<p><br /></p>'), "inline image must not have a blank paragraph above"
        after_img = sec.index(mid_img)
        text_after_img = sec.index('<p>图片后面的正文。</p>', after_img)
        assert sec[after_img:text_after_img].count('<p><br /></p>') == 1
        assert after_img < sec.index('<p><br /></p>', after_img) < text_after_img
        sec2 = z.read("OEBPS/Text/Section002.xhtml").decode("utf-8")
        assert '<p class="pius1">第二章 继续</p>' in sec2 and 'src="../Images/002.jpg"' in sec2
        assert 'href="#note1" id="note_ref1"' in sec2 and "note_ref2" not in sec2
        assert sec2.rstrip().endswith('</div>\n</body>\n</html>')
        assert '<p><br /></p>' not in sec2.split('../Images/002.jpg')[1].split('</div>')[1]
        divider = z.read("OEBPS/Text/Divider001.xhtml").decode("utf-8")
        assert 'src="../Images/divider01.jpg"' in divider
        contents = z.read("OEBPS/Text/contents.xhtml").decode("utf-8")
        assert 'href="Divider001.xhtml"' in contents and "第二章 继续" in contents
        post = z.read("OEBPS/Text/Postscript.xhtml").decode("utf-8")
        assert '<h4 class="illus1">后记</h4>' in post and "后记里的句子。" in post
        assert '<p>1931年<span class="tcy">12</span>月<span class="tcy">31</span>日　傍晚。</p>' in post
        assert '<p>后记<span class="x">保留</span>内容　还有BACCANO。</p>' in post
        assert 'src="../Images/002.jpg"' not in post
        assert z.read("OEBPS/Images/001.jpg") == PSEUDO_JPEG + b"-inline2"
        assert z.read("OEBPS/Images/002.jpg") == PSEUDO_JPEG + b"-inline1"
        assert z.read("OEBPS/Images/divider01.jpg") == PSEUDO_JPEG + b"-divider1"
        assert z.read("OEBPS/Images/item01.png") == PSEUDO_JPEG + b"-title-art"
        assert z.read("OEBPS/Images/item02.png") == PSEUDO_JPEG + b"-spare"
        assert "OEBPS/Images/spare.png" not in names and "OEBPS/Images/orphan.png" not in names
        assert "OEBPS/Images/note.png" in names
        message = z.read("OEBPS/Text/message.xhtml").decode("utf-8")
        assert '<h4 class="illus1">制作信息</h4>' in message
        assert '<div class="illus1 center">' in message
        assert '<p class="message">作者：作者甲</p>' in message
        assert '<p class="message">翻译：测试译者</p>' in message
        assert '<a href="https://bbs.yamibo.com/">bbs.yamibo.com</a>' in message
        assert '<a href="https://example.com/book?id=1&amp;v=2">https://example.com/book?id=1&amp;v=2</a>。' in message
        assert '<p class="message center">──────────────</p>' in message
        assert '<div class="em08 center">' in message
        assert '<p class="message">如果喜欢本书，请购买正版</p>' in message
        assert '<p class="message" style="color: red">禁止未经过授权就转载资源到任何地方，也禁止在任何地方要资源，请尊重汉化组的劳动成果</p>' in message
        assert message.index('class="illus1 center"') < message.index('class="message center"') < message.index('class="em08 center"')
        summary = z.read("OEBPS/Text/summary.xhtml").decode("utf-8")
        assert '<h4 class="illus1">简介</h4>' in summary
        assert "<p>第一段简介。</p>" in summary and "<p>第二段简介。</p>" in summary
        assert "目录" not in z.read("OEBPS/Text/contents.xhtml").decode("utf-8")  # reference uses Contents
        ncx = z.read("OEBPS/toc.ncx").decode("utf-8")
        assert "第一章 开始" in ncx and "带注的小标题" in ncx and "后记" in ncx and "Section000.xhtml" in ncx
        assert "<docTitle>\n    <text>测试之书 03</text>\n  </docTitle>" in ncx
        assert 'src="Text/Divider001.xhtml"' in ncx
        assert 'src="Text/Section001.xhtml"' in ncx and 'src="Text/Section002.xhtml"' not in ncx
        assert "带注的小标题" in z.read("OEBPS/Text/contents.xhtml").decode("utf-8")
        opf = z.read("OEBPS/content.opf").decode("utf-8")
        assert "<dc:title>测试之书 03</dc:title>" in opf
        assert '<dc:creator opf:role="aut">作者甲</dc:creator>' in opf
        assert "<dc:language>zh-CN</dc:language>" in opf
        assert "<dc:subject>旧主题</dc:subject>" in opf
        assert "<dc:source>测试来源社</dc:source>" in opf
        assert "<dc:rights>制作者：DSH</dc:rights>" in opf
        assert "<dc:creator>作者甲</dc:creator>" not in opf and "雪子" not in opf
        from io import BytesIO
        from fontTools.ttLib import TTFont
        with TTFont(BytesIO(z.read("OEBPS/Fonts/title1.ttf"))) as embedded:
            chars = set(embedded.getBestCmap())
            assert all(ord(c) in chars for c in "测试之书")
            assert ord("额") not in chars
            assert embedded["name"].getDebugName(1) == "Restyle Test Title"
            assert "Regular" in (embedded["name"].getDebugName(2) or "")
            assert len(z.read("OEBPS/Fonts/title1.ttf")) < (fonts / "title1.ttf").stat().st_size
    # Pure title-only colophon body must be flagged for an explicit user question.
    only = RUN / "synthetic-titleonly.epub"
    make_source_epub(only, title_only_message=True)
    only_out = RUN / "epub-titleonly"
    r = run("inspect-epub", only, "--out", only_out)
    assert r.returncode == 0
    only_plan = json.loads((only_out / "plan.json").read_text(encoding="utf-8"))
    assert only_plan["candidates"]["message_title_only"] is True
    only_report = (only_out / "report.md").read_text(encoding="utf-8")
    assert "正文仅一行" in only_report and "向用户确认" in only_report
    print("EPUB MODE TEST: PASS")


def make_loose_fixture():
    src = RUN / "loose-src"
    img = src / "images"
    fonts = src / "fonts"
    img.mkdir(parents=True)
    fonts.mkdir(parents=True)
    (img / "cover.jpg").write_bytes(PSEUDO_JPEG + b"-cover")
    (img / "co1.jpg").write_bytes(PSEUDO_JPEG + b"-co1")
    (img / "001.jpg").write_bytes(PSEUDO_JPEG + b"-inline1")
    (img / "unused.jpg").write_bytes(PSEUDO_JPEG + b"-unused")
    make_tiny_ttf(fonts / "illus1.ttf", fixture_font_chars())
    (src / "book.txt").write_text(
        "第一章 起点\n\n　　这是第一段，`不是代码`，只是一段文字。\n"
        "　　这是第二段，含有 A & B 和 <尖括号>。\n\n## 一个小节\n　　\n"
        "　　小节里的段落一。\n\n第二章 继续\n　　第二章的段落。\n\n后记\n　　这是后记的文字。\n",
        encoding="utf-8")
    return src


def test_loose_mode():
    print("\n=== loose mode ===")
    src = make_loose_fixture()
    out = RUN / "loose"
    r = run("inspect-loose", "--title", "散件测试书", "--author", "作者乙",
            "--text", src / "book.txt", "--images", src / "images", "--fonts", src / "fonts", "--out", out)
    assert r.returncode == 0
    loose_report = (out / "report.md").read_text(encoding="utf-8")
    assert "默认整份嵌入所提供字体" in loose_report and "--subset-fonts" in loose_report
    assert "likefont.com" not in loose_report.lower() and "acgrip" not in loose_report.lower()
    plan = json.loads((out / "plan.json").read_text(encoding="utf-8"))
    assert plan["cover"] == "auto" and plan["illustrations"] == "auto"
    assert [s["title"] for s in plan["sections"]] == ["第一章 起点", "第二章 继续"]
    assert plan["postscript"]["title"] == "后记"
    first = json.loads((out / "blocks" / "Section000.json").read_text(encoding="utf-8"))
    kinds = [b["kind"] for b in first]
    assert kinds == ["heading", "para", "para", "subhead", "para"], kinds
    assert first[2]["text"] == "这是第二段，含有 A & B 和 <尖括号>。"
    assert first[2]["html"] == "这是第二段，含有 A &amp; B 和 &lt;尖括号&gt;。"
    assert plan["output"] is None and plan["output_dir"] is None and not plan["output_confirmed"]
    assert plan["confirmations"] == {**{topic: None for topic in CONFIRM_TOPICS}}

    # 用户已把正文图 001.jpg 放好并指定位置；agent 只插入图片块
    first.insert(3, {"kind": "image", "src": "001.jpg"})
    (out / "blocks" / "Section000.json").write_text(json.dumps(first, ensure_ascii=False, indent=2), encoding="utf-8")
    plan["naming"].update({"author": "作者乙", "title": "散件测试书", "volume": "12",
                           "edition": "台版", "script": "繁", "self_made": True,
                           "label": "天使", "bonus": False})
    (out / "plan.json").write_text(json.dumps(plan, ensure_ascii=False, indent=2), encoding="utf-8")
    r = run("confirm", out / "plan.json", *CONFIRM_TOPICS, "--user-said", USER_REPLY)
    assert r.returncode == 0, r.stderr
    assert r.returncode == 0, r.stderr
    r = run("template-title", out / "plan.json", "--value", "custom",
            "--user-said", "副封面采用模板样式，只替换成这本书的文字。")
    assert r.returncode == 0, r.stderr

    deliver_dir = RUN / "delivered-loose"
    r = run("name", out / "plan.json", "--dir", deliver_dir)
    assert r.returncode == 0, r.stderr
    r = run("name", out / "plan.json", "--user-said", USER_REPLY)
    assert r.returncode == 0, r.stderr
    plan = json.loads((out / "plan.json").read_text(encoding="utf-8"))
    final_epub = deliver_dir / ("[作者乙] 散件测试书 12 [自制] [繁] (台版)" + SUFFIX)
    assert Path(plan["output"]) == final_epub.resolve()
    r = run("build", out / "plan.json", "--subset-fonts")
    assert r.returncode == 0 and "BUILD OK" in r.stdout
    report = json.loads((out / "build-report.json").read_text(encoding="utf-8"))
    assert report["unused_images"] == ["unused.jpg"], report["unused_images"]
    r = run("verify", out / "plan.json")
    assert r.returncode == 0 and "VERIFY: PASS" in r.stdout

    with zipfile.ZipFile(final_epub) as z:
        names = z.namelist()
        assert "OEBPS/Text/illus1.xhtml" in names and "OEBPS/Text/illus2.xhtml" not in names
        assert z.read("OEBPS/Images/cover.jpg") == PSEUDO_JPEG + b"-cover"
        assert z.read("OEBPS/Images/co1.jpg") == PSEUDO_JPEG + b"-co1"
        assert z.read("OEBPS/Images/001.jpg") == PSEUDO_JPEG + b"-inline1"
        assert "OEBPS/Images/unused.jpg" not in names
        assert z.read("OEBPS/Images/note.png") == (ROOT / "assets" / "Images" / "note.png").read_bytes()
        sec = z.read("OEBPS/Text/Section000.xhtml").decode("utf-8")
        assert '<p>一个小节</p>' in sec
        assert '<div class="illus duokan-image-single"><img alt="001" src="../Images/001.jpg"/></div>' in sec
        from io import BytesIO
        from fontTools.ttLib import TTFont
        with TTFont(BytesIO(z.read("OEBPS/Fonts/illus1.ttf"))) as embedded:
            cmap = set(embedded.getBestCmap())
            assert all(ord(c) in cmap for c in "第一章继续后记")
            assert ord("散") not in cmap  # title uses a different style slot, not illus1
            assert len(z.read("OEBPS/Fonts/illus1.ttf")) < (src / "fonts" / "illus1.ttf").stat().st_size
        assert "后记里的文字" not in sec and "后记" in z.read("OEBPS/Text/Postscript.xhtml").decode("utf-8")

        # omit 第一章：后续 Section 编号前移，verify 仍能找到对应 blocks
        plan2 = json.loads((out / "plan.json").read_text(encoding="utf-8"))
        plan2["sections"][0]["omit"] = True
        p2 = out / "plan-omit.json"
        p2.write_text(json.dumps(plan2, ensure_ascii=False, indent=2), encoding="utf-8")
    omitted_dir = RUN / "delivered-loose-omit"
    r = run("name", p2, "--dir", omitted_dir)
    assert r.returncode == 0, r.stderr
    plan2 = json.loads(p2.read_text(encoding="utf-8"))
    assert plan2["output_confirmed"] is False  # 换了路径，旧确认作废，必须重新确认
    r = run("name", p2, "--user-said", USER_REPLY)
    assert r.returncode == 0, r.stderr
    plan2 = json.loads(p2.read_text(encoding="utf-8"))
    omitted_epub = Path(plan2["output"])
    r = run("build", p2)
    assert r.returncode == 0
    with zipfile.ZipFile(omitted_epub) as z:
        assert "OEBPS/Text/Section001.xhtml" not in z.namelist()
        assert "第二章 继续" in z.read("OEBPS/Text/Section000.xhtml").decode("utf-8")
    r = run("verify", p2)
    assert r.returncode == 0 and "VERIFY: PASS" in r.stdout
    print("LOOSE MODE TEST: PASS")


def make_template_clone_epub(path, title_style=None):
    """A finished-volume stand-in with two CSS files, split-span TOC entries and a title shell."""
    base = RUN / "template-clone-base.epub"
    make_source_epub(base)
    with zipfile.ZipFile(base) as z:
        files = {n: z.read(n) for n in z.namelist()}
        title_doc = doc(
            '<div class="title-shell"><p class="tilh old-title title1">测试之书</p>'
            '<p class="tilh new-title title2">作者甲</p></div>')
        if title_style:
            title_doc = title_doc.replace(
                "</head>", '  <style type="text/css">\n' + title_style + "\n  </style>\n</head>")
        files["OEBPS/Text/title.xhtml"] = title_doc.encode("utf-8")
        files["OEBPS/Text/ch3.xhtml"] = doc(
            '<div class="after-shell"><h4 class="after-heading"><span class="ornament">✦</span> 后记</h4>'
            '<div class="after-body"><p class="after-para">后记里的句子。</p></div></div>').encode("utf-8")
        files["OEBPS/Text/contents.xhtml"] = doc(
            '<div class="bold illus1" style="margin: 0;">'
            '<p class="contents"><b>Contents</b></p>'
            '<p class="mulu"><a class="no-d keep-me" href="old1.xhtml" style="letter-spacing: 2px;">旧<span class="tco1">一</span>章</a></p>'
            '<p class="mulu"><a class="no-d keep-me" href="old2.xhtml"><span class="tco3">旧二</span><br/></a></p>'
            '</div>').encode("utf-8")
        files["OEBPS/Styles/ref-a.css"] = b"/* TEMPLATE_A */ body { margin-left: 77px; } .tpl-only { color: #112233; }\n"
        files["OEBPS/Styles/ref-b.css"] = b"/* TEMPLATE_B */ .tpl-only { font-style: italic; }\n"
        opf = files["OEBPS/content.opf"].decode("utf-8")
        additions = (
            '<item id="tpl-title" href="Text/title.xhtml" media-type="application/xhtml+xml"/>'
            '<item id="tpl-contents" href="Text/contents.xhtml" media-type="application/xhtml+xml"/>'
            '<item id="tpl-css-a" href="Styles/ref-a.css" media-type="text/css"/>'
            '<item id="tpl-css-b" href="Styles/ref-b.css" media-type="text/css"/>')
        opf = opf.replace("</manifest>", additions + "</manifest>")
        files["OEBPS/content.opf"] = opf.encode("utf-8")
    with zipfile.ZipFile(path, "w") as z:
        zi = zipfile.ZipInfo("mimetype")
        zi.compress_type = zipfile.ZIP_STORED
        z.writestr(zi, files.pop("mimetype"))
        for name, data in files.items():
            z.writestr(name, data)


def test_template_clone_mode():
    print("\n=== finished-volume template mode ===")
    source_plan_dir = RUN / "epub"
    assert (source_plan_dir / "plan.json").is_file(), "run test_epub_mode first"
    out = RUN / "template-clone"
    shutil.copytree(source_plan_dir, out)
    plan_path = out / "plan.json"
    template = RUN / "finished-volume-template.epub"
    make_template_clone_epub(template, title_style=".embedded-title-only { color: #224466; }")
    r = run("use-template", plan_path, template)
    assert r.returncode == 0, r.stderr
    plan = json.loads(plan_path.read_text(encoding="utf-8"))
    # The copied plan's test fonts only covered the old title. Give this
    # standalone fixture fonts that cover the cloned title text as well.
    fonts = out / "fonts"
    chars = fixture_font_chars(template)
    for font in fonts.glob("*.ttf"):
        make_tiny_ttf(font, chars)
    plan["fonts_dir"] = str(fonts)
    plan_path.write_text(json.dumps(plan, ensure_ascii=False, indent=2), encoding="utf-8")
    tc = plan["template_clone"]
    assert tc["css_sources"] == ["OEBPS/Styles/ref-a.css", "OEBPS/Styles/ref-b.css"], tc
    assert tc["css_extra_origin"] == "embedded" and not tc["css_extra_requires_choice"], tc
    assert tc["embedded_style_sources"] == ["OEBPS/Text/title.xhtml <style#1>"], tc
    assert tc["fonts_copied"] == [] and tc["reference_font_files"] == [], tc
    assert tc["prototypes"]["postscript"]["source"] == "OEBPS/Text/ch3.xhtml", tc["prototypes"]
    assert Path(tc["css_file"]).name == "template-style.css" and Path(tc["css_file"]).is_file()
    assert tc["contents_xhtml"] and Path(tc["contents_xhtml"]).is_file()
    assert tc["title_source"] == "OEBPS/Text/title.xhtml"
    assert Path(plan["title_xhtml"]).name == "template-title-title.xhtml"
    title_candidate = Path(plan["title_xhtml"]).read_text(encoding="utf-8")
    assert "<style" not in title_candidate.lower() and "embedded-title-only" not in title_candidate
    assert "embedded-title-only" in (out / "template-style-extra.css").read_text(encoding="utf-8")
    assert "template CSS conflicts" not in (out / "template-report.md").read_text(encoding="utf-8").split("## CSS 冲突")[1].split("## 其他")[0]
    # use-template must not put the imported template CSS into per-book extra_css.
    assert str(plan.get("extra_css") or "") != str(tc["css_file"])
    r = run("template-title", plan_path, "--value", "template",
            "--user-said", "副封面沿用成品卷的结构和 CSS，只换新卷文字。")
    assert r.returncode == 0, r.stderr
    r = run("template-font", plan_path, "--value", "user-provided",
            "--user-said", "字体我会自己补。")
    assert r.returncode == 0, r.stderr
    r = run("build", plan_path)
    assert r.returncode == 0 and "BUILD OK" in r.stdout, r.stderr
    r = run("verify", plan_path)
    assert r.returncode == 0 and "VERIFY: PASS" in r.stdout, r.stderr
    built = Path(json.loads(plan_path.read_text(encoding="utf-8"))["output"])
    proof = json.loads((out / "verify-report.json").read_text(encoding="utf-8"))
    assert proof["status"] == "PASS" and proof["output"] == str(built), proof
    assert len(proof["sha256"]) == 64 and proof["size"] == built.stat().st_size
    assert (out / ".epub-maker-workdir.json").is_file()
    with zipfile.ZipFile(built) as z:
        built_title = z.read("OEBPS/Text/title.xhtml").decode("utf-8")
        assert "<style" not in built_title.lower()
        assert ".embedded-title-only { color: #224466; }" in z.read("OEBPS/Styles/style-extra.css").decode("utf-8")
        cloned_post = z.read("OEBPS/Text/Postscript.xhtml").decode("utf-8")
        assert 'class="after-shell"' in cloned_post and 'class="after-heading"' in cloned_post
        assert 'class="after-body"' in cloned_post and 'class="after-para"' in cloned_post
        assert "✦" not in cloned_post and "后记里的句子。" in cloned_post
        assert 'style="letter-spacing: 2px;"' in z.read("OEBPS/Text/contents.xhtml").decode("utf-8")
        contents = z.read("OEBPS/Text/contents.xhtml").decode("utf-8")
        assert 'class="mulu"' in contents and 'class="no-d keep-me"' in contents
        assert 'style="letter-spacing: 2px;"' in contents
        assert '<span class="tco1">一</span>' in contents
        assert 'class="tco3"' in contents and '<br/>' in contents
        assert 'old1.xhtml' not in contents and 'old2.xhtml' not in contents
        assert 'href="Section000.xhtml"' in contents and 'href="Postscript.xhtml"' in contents
        assert '第<span class="tco1">一</span>章 开始' in contents
        assert '<span class="tco3">第二章 继续</span>' in contents
        assert '<span class="tco3">后记</span>' in contents
        assert 'href="Divider001.xhtml"' in contents
        css = z.read("OEBPS/Styles/style.css").decode("utf-8")
        ia, ib = css.index("/* TEMPLATE_A */"), css.index("/* TEMPLATE_B */")
        assert ia < ib, (ia, ib)
        assert "/* ==== skill template style.css" not in css
        assert "body { margin-left: 77px; }" in css
        assert ".tpl-only { color: #112233; }" in css
        assert ".tpl-only { font-style: italic; }" in css
        assert "text-indent: 2em" not in css, "bundled style.css must not be appended to a template book"
    clone_report = json.loads((out / "build-report.json").read_text(encoding="utf-8"))["template_prototypes"]
    clone_by_file = {x["file"]: x for x in clone_report["pages"]}
    assert clone_by_file["Postscript.xhtml"]["status"] == "cloned"
    assert clone_by_file["Postscript.xhtml"]["source"] == "OEBPS/Text/ch3.xhtml"
    assert clone_by_file["Postscript.xhtml"]["changed_slots"] >= 1

    # Cleanup needs an explicit reply, a PASS record matching the current
    # output bytes, and a marked work directory; otherwise it refuses.
    before_cleanup = sorted(str(p.resolve()) for p in plan_path.parent.rglob("*") if p.is_file())
    r = run("cleanup", plan_path, "--dry-run")
    assert r.returncode == 0 and "CLEANUP DRY RUN" in r.stdout and out.exists(), r.stderr
    assert "无法回溯" in r.stdout, r.stdout
    wildcard = str(plan_path.parent.resolve() / "*")
    assert ("CLEANUP TARGET: %s" % wildcard) in r.stdout, r.stdout
    assert "files to delete" not in r.stdout.lower() and "FILES TO DELETE" not in r.stdout, r.stdout
    listed_files = [p for p in before_cleanup if p in r.stdout]
    assert not listed_files, "dry-run should show only the work-folder wildcard, not file paths: %r" % listed_files
    r = run("cleanup", plan_path)
    assert r.returncode != 0 and "actual reply" in r.stderr.lower() and out.exists()
    original = built.read_bytes()
    built.write_bytes(original + b"x")
    r = run("cleanup", plan_path, "--user-said", USER_REPLY)
    assert r.returncode != 0 and "differs from the verified file" in r.stderr and out.exists()
    built.write_bytes(original)
    unrelated = RUN / "not-a-workdir"
    unrelated.mkdir()
    r = run("cleanup", unrelated / "plan.json", "--dry-run")
    assert r.returncode != 0 and "refusing cleanup" in r.stderr.lower()
    # A new run's --user-said still has to be given the actual agreeing reply.
    r = run("cleanup", plan_path, "--user-said", USER_REPLY)
    assert r.returncode == 0 and "CLEANED:" in r.stdout, r.stderr
    assert not out.exists() and built.exists(), "cleanup must remove only the work directory"
    print("TEMPLATE CLONE MODE TEST: PASS")


def test_template_style_conflicts():
    print("\n=== template embedded CSS conflicts ===")
    source_plan_dir = RUN / "epub"
    out = RUN / "template-conflicts"
    shutil.copytree(source_plan_dir, out)
    plan_path = out / "plan.json"
    template = RUN / "conflict-template.epub"
    make_template_clone_epub(template, title_style=".tpl-only { color: #445566; }")
    r = run("use-template", plan_path, template)
    assert r.returncode == 0, r.stderr
    plan = json.loads(plan_path.read_text(encoding="utf-8"))
    tc = plan["template_clone"]
    assert tc["css_extra_origin"] == "embedded", tc
    assert [c["id"] for c in tc["css_conflicts"]] == ["C1"], tc
    conflict = tc["css_conflicts"][0]
    assert conflict["selector"] == ".tpl-only" and conflict["property"] == "color", conflict
    assert conflict["base_value"] == "#112233" and conflict["extra_value"] == "#445566", conflict
    report = (out / "template-report.md").read_text(encoding="utf-8")
    assert "**C1**" in report and "#112233" in report and "#445566" in report
    assert "template-conflict" in report and "template-css" not in report.split("## CSS 冲突")[1].split("## 其他")[0]
    fonts = out / "fonts"
    chars = fixture_font_chars(template)
    for font in fonts.glob("*.ttf"):
        make_tiny_ttf(font, chars)
    plan["fonts_dir"] = str(fonts)
    plan_path.write_text(json.dumps(plan, ensure_ascii=False, indent=2), encoding="utf-8")
    r = run("name", plan_path, "--dir", RUN / "diff-conflict-delivered")
    assert r.returncode == 0 and "FILENAME:" in r.stdout, r.stderr
    r = run("name", plan_path, "--user-said", USER_REPLY)
    assert r.returncode == 0 and "OUTPUT CONFIRMED" in r.stdout, r.stderr
    for cmd, reply in (("template-title", "沿用模板标题版式并替换字段。"), ("template-font", "使用我提供的字体。")):
        r = run(cmd, plan_path, "--value", "template", "--user-said", reply)
        assert r.returncode == 0, r.stderr
    r = run("build", plan_path)
    assert r.returncode != 0 and "template CSS conflicts need user decisions" in r.stderr, (r.stdout, r.stderr)
    r = run("template-conflict", plan_path, "--set", "C1=extra", "--user-said", "")
    assert r.returncode != 0 and "用户实际回复" in r.stderr, (r.stdout, r.stderr)
    r = run("template-conflict", plan_path, "--set", "C1=extra", "--user-said", "冲突的 .tpl-only 颜色采用额外 CSS 的橙色值。")
    assert r.returncode == 0 and "C1=extra" in r.stdout, r.stderr
    r = run("build", plan_path)
    assert r.returncode == 0 and "BUILD OK" in r.stdout, r.stderr
    r = run("verify", plan_path)
    assert r.returncode == 0 and "VERIFY: PASS" in r.stdout, r.stderr
    built = Path(json.loads(plan_path.read_text(encoding="utf-8"))["output"])
    with zipfile.ZipFile(built) as z:
        base_css = z.read("OEBPS/Styles/style.css").decode("utf-8")
        extra_css = z.read("OEBPS/Styles/style-extra.css").decode("utf-8")
        assert "#112233" not in base_css, "the overridden base declaration must be removed from the copy"
        assert ".tpl-only { color: #445566; }" in extra_css and "#112233" not in extra_css
        assert ".tpl-only { font-style: italic; }" in base_css
        assert "embedded-title" not in z.read("OEBPS/Text/title.xhtml").decode("utf-8")
    # The inverse choice removes the extra declaration and preserves the base value.
    r = run("template-conflict", plan_path, "--set", "C1=base", "--user-said", "算了，冲突的 .tpl-only 颜色采用模板基础 CSS 的深色值。")
    assert r.returncode == 0 and "C1=base" in r.stdout, r.stderr
    r = run("build", plan_path)
    assert r.returncode == 0 and "BUILD OK" in r.stdout, r.stderr
    built = Path(json.loads(plan_path.read_text(encoding="utf-8"))["output"])
    with zipfile.ZipFile(built) as z:
        base_css = z.read("OEBPS/Styles/style.css").decode("utf-8")
        extra_css = z.read("OEBPS/Styles/style-extra.css").decode("utf-8")
        assert ".tpl-only { color: #112233; }" in base_css
        assert "#445566" not in base_css and "#445566" not in extra_css
        assert ".tpl-only { font-style: italic; }" in base_css
        assert ".embedded-title-only" not in base_css
    print("TEMPLATE EMBEDDED CSS CONFLICT TEST: PASS")


def test_bundled_template_mode():
    """v1.05: the shipped template keeps its page layouts for real book text."""
    print("\n=== bundled template, complete generated book ===")
    source_plan_dir = RUN / "epub"
    assert (source_plan_dir / "plan.json").is_file(), "run test_epub_mode first"
    out = RUN / "bundled-template"
    shutil.copytree(source_plan_dir, out)
    plan_path = out / "plan.json"
    template = ROOT / "templates" / "book" / "epub-template.epub"
    r = run("use-template", plan_path, template)
    assert r.returncode == 0, r.stderr
    plan = json.loads(plan_path.read_text(encoding="utf-8"))
    tc = plan["template_clone"]
    assert tc["fonts_copied"] == [] and tc["reference_font_files"] == [], tc
    assert tc["prototypes"]["section"]["source"] == "OEBPS/Text/Section000.xhtml", tc["prototypes"]
    assert tc["prototypes"]["postscript"]["source"] == "OEBPS/Text/Postscript.xhtml", tc["prototypes"]
    fonts = out / "fonts"
    chars = fixture_font_chars(template)
    for font in fonts.glob("*.ttf"):
        make_tiny_ttf(font, chars)
    # The bundled base CSS names title.ttf. Supplying a fixture for that name
    # keeps this integration test focused on layout, not missing-font warnings.
    make_tiny_ttf(fonts / "title.ttf", chars)
    plan["fonts_dir"] = str(fonts)
    plan_path.write_text(json.dumps(plan, ensure_ascii=False, indent=2), encoding="utf-8")
    r = run("template-title", plan_path, "--value", "template",
            "--user-said", "副封面沿用模板的结构和 CSS，只替换这本书的文字。")
    assert r.returncode == 0, r.stderr
    r = run("template-font", plan_path, "--value", "user-provided",
            "--user-said", "字体我会自己提供。")
    assert r.returncode == 0, r.stderr
    r = run("build", plan_path)
    assert r.returncode == 0 and "BUILD OK" in r.stdout, r.stderr
    r = run("verify", plan_path)
    assert r.returncode == 0 and "VERIFY: PASS" in r.stdout, r.stderr
    report = json.loads((out / "build-report.json").read_text(encoding="utf-8"))
    assert report["section_pages"] == [
        ["Section000.xhtml", "Section001.xhtml"], ["Section002.xhtml"]
    ], report["section_pages"]
    by_file = {x["file"]: x for x in report["template_prototypes"]["pages"]}
    assert by_file["Section000.xhtml"]["status"] == "cloned"
    assert by_file["Section001.xhtml"]["status"] == "cloned"
    assert by_file["Section002.xhtml"]["status"] == "cloned"
    assert by_file["Postscript.xhtml"]["status"] == "cloned"
    assert by_file["message.xhtml"]["status"] == "manual"
    built = Path(json.loads(plan_path.read_text(encoding="utf-8"))["output"])
    proof = json.loads((out / "verify-report.json").read_text(encoding="utf-8"))
    assert proof["status"] == "PASS" and proof["output"] == str(built), proof
    with zipfile.ZipFile(built) as z:
        names = z.namelist()
        message = z.read("OEBPS/Text/message.xhtml").decode("utf-8")
        assert "\n    <p class=\"meg\">制作信息</p>\n    <p class=\"message\">" in message
        assert "<h4" not in message
        from epubmaker import build as build_module
        # compact_xhtml_markup may remove blank lines/indent, never markup or
        # words.  Compare ignoring layout whitespace so every declaration
        # character and tag remains covered by this test.
        compact_ws = lambda s: re.sub(r"\s+", "", s)
        assert compact_ws(build_module.BUNDLED_MESSAGE_NOTICE) in compact_ws(message)
        assert "僅供個人學習交流使用，禁作商業用途" in message
        assert "TSDM不負擔任何責任" in message
        assert '<span style="color: #eb9586">多看閱讀器</span>' in message
        for name in names:
            if re.fullmatch(r"OEBPS/Text/Section\d+\.xhtml", name):
                page = z.read(name).decode("utf-8")
                assert page.count('class="pius1"') == 1, (name, page[:500])
                assert '\n      <p class="pius1">' in page, name
        first = z.read("OEBPS/Text/Section000.xhtml").decode("utf-8")
        second = z.read("OEBPS/Text/Section001.xhtml").decode("utf-8")
        third = z.read("OEBPS/Text/Section002.xhtml").decode("utf-8")
        assert "第一章 开始" in first and "第一段" in first
        assert "带注的小标题" in second and "第一条注释" in second
        # The fixture's first note is referenced by a paragraph on each side
        # of the split; keeping the definition on both pages is intentional.
        assert "第一条注释" in first and "第一条注释" in second
        assert "带注的小标题" not in first and "第一章 开始" not in second
        for page in (first, second, third):
            assert '<aside epub:type="footnote"' in page or "aside" not in page
        assert 'class="illus duokan-image-single"' in first
        assert 'class="asterisk' in first or 'class="separator' in first or 'class="biaoti1"' in first
        # Separators have exactly one blank paragraph on each side. Count only
        # `<p><br /></p>` adjacent lines, not other blank markup in the page.
        sep_lines = first.splitlines()
        for i, line in enumerate(sep_lines):
            if 'class="biaoti1"' in line:
                prev_blank = i > 0 and sep_lines[i - 1].strip() == "<p><br /></p>"
                next_blank = i + 1 < len(sep_lines) and sep_lines[i + 1].strip() == "<p><br /></p>"
                if prev_blank or next_blank:
                    assert prev_blank and next_blank, (i, sep_lines[i - 4:i + 4])
                before = i - 1
                while before >= 0 and sep_lines[before].strip() == "<p><br /></p>":
                    before -= 1
                after = i + 1
                while after < len(sep_lines) and sep_lines[after].strip() == "<p><br /></p>":
                    after += 1
                assert i - before <= 2 and after - i <= 2, (i, sep_lines[i - 4:i + 5])
        opf = z.read("OEBPS/content.opf").decode("utf-8")
        assert "<dc:description" not in opf
        extra = z.read("OEBPS/Styles/style-extra.css").decode("utf-8")
        for css_name in (".tco1", ".tco2", ".tco3", ".contents", ".mulu", ".back", ".bg"):
            assert css_name in extra, css_name
        contents = z.read("OEBPS/Text/contents.xhtml").decode("utf-8")
        assert "第一章<br />" in contents and "开始" in contents
        # Visible contents labels and NCX labels must agree after normalising
        # only layout whitespace; generated headings use the same words.
        anchors = re.findall(r"<a\b[^>]*>(.*?)</a>", contents, flags=re.S | re.I)
        labels = [html.unescape(re.sub(r"<[^>]+>", "", x)).strip() for x in anchors]
        labels = [re.sub(r"\s+", " ", x).strip() for x in labels if re.sub(r"\s+", "", x)]
        ncx = z.read("OEBPS/toc.ncx").decode("utf-8")
        nav = re.findall(r"<navLabel>\s*<text>(.*?)</text>\s*</navLabel>", ncx, flags=re.S | re.I)
        nav = [html.unescape(x).strip() for x in nav]
        # NCX also lists cover/message/summary/illustrations/contents ahead of
        # the same chapter/postscript labels shown by contents.xhtml.
        assert labels == nav[-len(labels):], (labels, nav)
    print("BUNDLED TEMPLATE COMPLETE BOOK TEST: PASS")


def test_illustrated_contents_lead():
    print("\n=== illustrated contents lead ===")
    out = RUN / "epub-illustrated-lead"
    src = RUN / "synthetic-illustrated-lead.epub"
    make_source_epub(src)
    r = run("inspect-epub", src, "--out", out)
    assert r.returncode == 0, r.stderr
    plan = json.loads((out / "plan.json").read_text(encoding="utf-8"))
    plan["cover"] = "OEBPS/Images/cover.jpg"
    # A standard illustration keeps illus1.xhtml. The special final lead keeps
    # its original coN bytes but uses a custom page name and directs 目录 to it.
    plan["illustrations"] = [
        "OEBPS/Images/color1.jpg",
        {"source": "OEBPS/Images/color2.jpg", "contents_nav": True},
    ]
    plan["dividers"] = []
    plan["items"] = []
    for x in plan.get("extra_images", []):
        x["keep"] = False
    plan["naming"].update({"author": "作者甲", "title": "测试之书", "volume": "01",
                           "edition": "台版", "script": "繁", "self_made": False,
                           "label": "", "bonus": False})
    fonts = out / "fonts"
    fonts.mkdir(exist_ok=True)
    make_tiny_ttf(fonts / "illus1.ttf", fixture_font_chars(src))
    make_tiny_ttf(fonts / "title1.ttf", "测试之书")
    make_tiny_ttf(fonts / "title2.ttf", "作者甲")
    (out / "title.xhtml").write_text(
        doc('<div class="center illus1"><p class="tilh em26 title1">测试之书</p>'
            '<p class="em16 title2">作者甲</p></div>'), encoding="utf-8")
    plan["title_xhtml"] = "title.xhtml"
    plan_path = out / "plan.json"
    plan_path.write_text(json.dumps(plan, ensure_ascii=False, indent=2), encoding="utf-8")
    r = run("confirm", plan_path, *CONFIRM_TOPICS, "--user-said", USER_REPLY)
    assert r.returncode == 0, r.stderr
    assert r.returncode == 0, r.stderr
    r = run("confirm-separator", plan_path, "biaoti2", "--user-said", "隔断符全书的写法统一采用第二种样式。")
    assert r.returncode == 0, r.stderr
    r = run("template-title", plan_path, "--value", "custom",
            "--user-said", "副封面采用模板样式，只替换成这本书的文字。")
    assert r.returncode == 0, r.stderr
    deliver_dir = RUN / "delivered-illus-lead"
    r = run("name", plan_path, "--dir", deliver_dir)
    assert r.returncode == 0, r.stderr
    r = run("name", plan_path, "--user-said", USER_REPLY)
    assert r.returncode == 0, r.stderr
    r = run("build", plan_path)
    assert r.returncode == 0 and "BUILD OK" in r.stdout, r.stderr
    plan = json.loads(plan_path.read_text(encoding="utf-8"))
    report = json.loads((out / "build-report.json").read_text(encoding="utf-8"))
    pages = report["pages"]
    assert pages.index("illus1.xhtml") + 1 == pages.index("contents-illus.xhtml")
    assert pages.index("contents-illus.xhtml") + 1 == pages.index("contents.xhtml")
    assert report["contents_illustration"] == "contents-illus.xhtml"
    r = run("verify", plan_path)
    assert r.returncode == 0 and "VERIFY: PASS" in r.stdout, r.stderr
    with zipfile.ZipFile(plan["output"]) as z:
        names = z.namelist()
        assert "OEBPS/Text/contents-illus.xhtml" in names
        assert "OEBPS/Text/illus2.xhtml" not in names
        assert z.read("OEBPS/Images/co2.jpg") == PSEUDO_JPEG + b"-color2"
        page = z.read("OEBPS/Text/contents-illus.xhtml").decode("utf-8")
        assert 'src="../Images/co2.jpg"' in page and "contents-illus" not in page.split("<body", 1)[1].split("<img", 1)[0]
        opf = z.read("OEBPS/content.opf").decode("utf-8")
        assert '<reference type="toc" title="目录" href="Text/contents-illus.xhtml"/>' in opf
        ncx = z.read("OEBPS/toc.ncx").decode("utf-8")
        assert '<text>目录</text>\n      </navLabel>\n      <content src="Text/contents-illus.xhtml"/>' in ncx
        assert 'idref="' in opf
        assert 'properties="duokan-page-fitwindow"' in opf

    # v16: two illustrated contents leads get numbered pages in confirmed order.
    plan["illustrations"] = [
        {"source": "OEBPS/Images/color1.jpg", "contents_nav": True},
        {"source": "OEBPS/Images/color2.jpg", "contents_nav": True},
    ]
    plan_path.write_text(json.dumps(plan, ensure_ascii=False, indent=2), encoding="utf-8")
    r = run("build", plan_path)
    assert r.returncode == 0 and "BUILD OK" in r.stdout, r.stderr
    report = json.loads((out / "build-report.json").read_text(encoding="utf-8"))
    pages = report["pages"]
    i1 = pages.index("contents-illus001.xhtml")
    i2 = pages.index("contents-illus002.xhtml")
    assert i2 == i1 + 1 and pages[i2 + 1] == "contents.xhtml"
    assert report["contents_illustration"] == "contents-illus001.xhtml"
    assert report["contents_illustrations"] == ["contents-illus001.xhtml", "contents-illus002.xhtml"]
    r = run("verify", plan_path)
    assert r.returncode == 0 and "VERIFY: PASS" in r.stdout, r.stderr
    with zipfile.ZipFile(plan["output"]) as z:
        assert "OEBPS/Text/illus1.xhtml" not in z.namelist() and "OEBPS/Text/illus2.xhtml" not in z.namelist()
        ncx = z.read("OEBPS/toc.ncx").decode("utf-8")
        assert '<text>目录</text>\n      </navLabel>\n      <content src="Text/contents-illus001.xhtml"/>' in ncx
        assert 'href="Text/contents-illus002.xhtml"' not in z.read("OEBPS/content.opf").decode("utf-8").split('<guide>')[1]

    # v16: a non-chapter-start divider requires the user's placement and names.
    plan["dividers"] = [{"source": "OEBPS/Images/divider1.jpg", "before_section": 1,
                         "starts_chapter": False}]
    plan_path.write_text(json.dumps(plan, ensure_ascii=False, indent=2), encoding="utf-8")
    r = run("build", plan_path)
    assert r.returncode != 0 and "BUILD REFUSED" in r.stderr
    r = run("confirm-divider", plan_path, "0", "--before-section", "1",
            "--image-name", "map.jpg", "--xhtml-name", "Map.xhtml",
            "--user-said", "隔页放在第一节前，图片叫 map.jpg，页面叫 Map.xhtml。")
    assert r.returncode == 0, r.stderr
    r = run("build", plan_path)
    assert r.returncode == 0 and "BUILD OK" in r.stdout, r.stderr
    report = json.loads((out / "build-report.json").read_text(encoding="utf-8"))
    assert report["pages"].index("Map.xhtml") == report["pages"].index("Section002.xhtml") - 1
    assert report["dividers"][0]["image"] == "map.jpg" and report["dividers"][0]["file"] == "Map.xhtml"
    r = run("verify", plan_path)
    assert r.returncode == 0 and "VERIFY: PASS" in r.stdout, r.stderr
    with zipfile.ZipFile(plan["output"]) as z:
        assert "OEBPS/Text/Map.xhtml" in z.namelist() and "OEBPS/Images/map.jpg" in z.namelist()
        assert 'src="../Images/map.jpg"' in z.read("OEBPS/Text/Map.xhtml").decode("utf-8")
        assert "Map.xhtml" not in z.read("OEBPS/Text/contents.xhtml").decode("utf-8")
    print("ILLUSTRATED CONTENTS LEAD TEST: PASS")


def check_v10_formatting_and_gate():
    mod = load_restyle_module()
    css = "a {\n    color: red;\n\n\n}\n\n"
    assert mod.compact_css(css) == "a {\n    color: red;\n}\n"
    dirty = '<div>\n    <p>甲　乙</p>\n\n\n\n    <p><br /></p>\n</div>'
    clean = mod.compact_xhtml_markup(dirty)
    assert clean == '<div>\n    <p>甲　乙</p>\n\n    <p><br /></p>\n</div>\n'
    assert "甲　乙" in clean
    assert mod.heading_fallback_confirmed({"confirmations": {}}) is False
    assert mod.heading_fallback_confirmed(
        {"confirmations": {"heading_fallback": {"user_said": "可以由目录标题生成"}}}
    ) is True
    print("V10 WHITESPACE AND HEADING GATE TEST: PASS")


def check_v13_section_indent():
    mod = load_restyle_module()
    # v13: in Section/Postscript paragraphs remove at most two leading U+3000.
    assert mod.normalize_section_text("　一") == "一"
    assert mod.normalize_section_text("　　一") == "一"
    assert mod.normalize_section_text("　　　一") == "　一"
    assert mod.normalize_section_text("　　　　一") == "　　一"
    assert mod.normalize_section_text("　　　　　　一") == "　　　　一"
    assert mod.normalize_section_text("　　　　　　　　　　　　一") == "　　　　　　　　　　一"
    assert mod.normalize_section_text(" 　　一") == " 　　一", "half-width leading space is not eligible"
    assert mod.normalize_section_text("甲　乙　") == "甲　乙", "strip trailing U+3000"
    assert mod.normalize_section_text("　　甲　乙　") == "甲　乙"
    plain = [{"kind": "para", "text": "　　<br/>"}, {"kind": "para", "text": "　　　　<ruby>生乃所應恐怖的肉親<rt>生乃所應恐怖的肉親</rt></ruby>"}]
    normalized = mod.normalize_body_blocks(plain)
    assert normalized[0]["text"] == "<br/>"
    assert normalized[1]["text"] == "　　<ruby>生乃所應恐怖的肉親<rt>生乃所應恐怖的肉親</rt></ruby>"
    inline = mod.normalize_body_inline_html("　　「<ruby>死乃所應畏懼的鄰人<rt>死乃所應畏懼的鄰人</rt></ruby>")
    assert inline == "「<ruby>死乃所應畏懼的鄰人<rt>死乃所應畏懼的鄰人</rt></ruby>"
    inline6 = mod.normalize_body_inline_html("　　　　<emphasis>生乃所應恐怖的肉親</emphasis>")
    assert inline6 == "　　<emphasis>生乃所應恐怖的肉親</emphasis>"
    inline_blank = mod.normalize_body_inline_html("　　<br/>")
    assert inline_blank == "<br/>"
    # v15: classification must survive the later whitespace cleanup. An
    # indented narrative line is normalized, then rendered as a normal <p>;
    # the normalized copy must not be re-labelled as a decorative divider.
    ornament = [{"kind": "para", "text": "　　──……", "html": "　　──……", "orig_class": ""}]
    normalized_ornament = mod.normalize_body_blocks(ornament)
    assert normalized_ornament[0]["text"] == "──……"
    assert normalized_ornament[0]["_is_separator"] is False
    assert mod.is_separator_block(normalized_ornament[0]) is False
    genuine = [{"kind": "para", "text": "＊　＊　＊", "html": "＊　＊　＊", "orig_class": ""}]
    normalized_genuine = mod.normalize_body_blocks(genuine)
    assert normalized_genuine[0]["_is_separator"] is True
    assert mod.is_separator_block(normalized_genuine[0]) is True
    # Summary/contents retain their pre-v13 cleaning behavior.
    assert mod.normalize_summary_text("　　　　X　Y") == "X　Y"
    print("V13 SECTION LEADING INDENT TEST: PASS")


def check_bundled_reference_pages():
    """The editable split pages must stay the exact pages inside the template."""
    template = ROOT / "templates" / "book" / "epub-template.epub"
    pages_dir = ROOT / "templates" / "pages"
    page_names = {
        "tmp-cover.xhtml": "cover.xhtml",
        "tmp-title.xhtml": "title.xhtml",
        "tmp-message.xhtml": "message.xhtml",
        "tmp-summary.xhtml": "summary.xhtml",
        "tmp-illus1.xhtml": "illus1.xhtml",
        "tmp-contents.xhtml": "contents.xhtml",
        "tmp-section000.xhtml": "Section000.xhtml",
        "tmp-postscript.xhtml": "Postscript.xhtml",
    }
    assert {p.name for p in pages_dir.glob("*.xhtml")} == set(page_names)
    with zipfile.ZipFile(template) as z:
        for editable_name, archive_name in page_names.items():
            assert z.read("OEBPS/Text/" + archive_name) == (pages_dir / editable_name).read_bytes(), editable_name
        assert "font-face" in z.read("OEBPS/Styles/style.css").decode("utf-8")
        assert z.testzip() is None
    title = (pages_dir / "tmp-title.xhtml").read_text(encoding="utf-8")
    assert "<style type=\"text/css\">" in title
    assert ".tco1 {" in title and ".tco2 {" in title and ".tco3 {" in title
    contents = (pages_dir / "tmp-contents.xhtml").read_text(encoding="utf-8")
    assert "<style type=\"text/css\">" in contents
    for rule in (".contents{", ".mulu{", ".back{", ".bg{"):
        assert rule in contents, rule
    base_css = (ROOT / "assets" / "style.css").read_text(encoding="utf-8")
    for name in [*(f"tco{i}" for i in range(7)), *(f"box{i}" for i in range(1, 5)), "upper"]:
        assert re.search(r"(?<![\w-])\." + re.escape(name) + r"(?![\w-])", base_css) is None, name
    with zipfile.ZipFile(template) as z:
        archived_css = z.read("OEBPS/Styles/style.css").decode("utf-8")
        for rule in (".contents", ".mulu", ".back", ".bg"):
            assert re.search(r"(?<![\w-])\\?" + re.escape(rule) + r"(?![\w-])", archived_css) is None, rule
    print("BUNDLED REFERENCE SPLIT PAGES TEST: PASS")


def check_v104_contract():
    """v1.04: grouped whitespace provenance, optional TOC entries, default divider."""
    mod = load_restyle_module()
    blocks = [
        {"kind": "para", "text": "甲　　乙", "_source": "OEBPS/Text/ch1.xhtml"},
        {"kind": "para", "text": "丙　　丁", "_source": "OEBPS/Text/ch1.xhtml"},
        {"kind": "para", "text": "中间的普通段落。", "_source": "OEBPS/Text/ch1.xhtml"},
        {"kind": "para", "text": "戊　　己", "_source": "OEBPS/Text/ch2.xhtml"},
    ]
    groups = mod.fullwidth_space_groups(blocks)
    assert len(groups) == 2, groups
    assert groups[0]["source"] == "OEBPS/Text/ch1.xhtml"
    assert [p["block_index"] for p in groups[0]["paragraphs"]] == [0, 1]
    assert groups[1]["source"] == "OEBPS/Text/ch2.xhtml"
    assert [p["block_index"] for p in groups[1]["paragraphs"]] == [3]
    # inspect reports the normalized blocks build would actually render:
    # ordinary two-U+3000 paragraph indents must not be listed as spacing
    # decisions. Four leading U+3000 leave a two-space run after cleanup.
    indent_only = mod.normalize_body_blocks([
        {"kind": "para", "text": "　　普通缩进。", "html": "　　普通缩进。", "_source": "ch.xhtml"},
        {"kind": "para", "text": "　　　　extra one", "html": "　　　　extra one", "_source": "ch.xhtml"},
        {"kind": "pius1", "text": "　　标题", "html": "　　标题", "_source": "ch.xhtml"},
    ])
    leftover = mod.fullwidth_space_groups(indent_only)
    assert len(leftover) == 1 and len(leftover[0]["paragraphs"]) == 1, leftover
    assert leftover[0]["paragraphs"][0]["text"].startswith("　　"), leftover

    import epubmaker.build as build_module
    guard = build_module._auxiliary_in_toc
    assert guard({"mode": "epub"}, "postscript", {"source_in_toc": True}) is True
    assert guard({"mode": "epub", "directory_choices": {"postscript": {"include": False}}},
                 "postscript", {"source_in_toc": False}) is False
    assert guard({"mode": "epub", "directory_choices": {"postscript": {"include": True}}},
                 "postscript", {"source_in_toc": False}) is True
    assert guard({"mode": "loose"}, "ebook", {}) is True
    ebook_in_toc = {"items": [{"type": "text", "source": "OEBPS/Text/bonus.xhtml"}]}
    listed_plan = {"mode": "epub", "candidates": {"toc": [{"path": "OEBPS/Text/bonus.xhtml"}]}}
    assert guard(listed_plan, "ebook", ebook_in_toc) is True
    absent_plan = {"mode": "epub", "candidates": {"toc": [{"path": "OEBPS/Text/ch1.xhtml"}]}}
    try:
        guard(absent_plan, "ebook", ebook_in_toc)
        raise AssertionError("ebook absent from source TOC must require a choice")
    except mod.PlanError as exc:
        assert "toc-page" in str(exc)
    try:
        guard({"mode": "epub"}, "postscript", {"source_in_toc": False})
        raise AssertionError("missing auxiliary TOC confirmation must be refused")
    except mod.PlanError as exc:
        assert "toc-page" in str(exc)
    font_css = """
    @font-face { font-family: 'H1 Font'; src: url("../Fonts/h1.ttf"); }
    @font-face { font-family: shortfont; src: url("../Fonts/short.woff"); }
    @font-face { font-family: spaced; src: url("../Fonts/spaced.otf"); }
    @font-face { font-family: unused; src: url("../Fonts/unused.ttf"); }
    h1 { font-family: 'H1 Font', serif; }
    .lead { font: italic 16px/1.5 shortfont, serif; }
    p.remote { font: 12px/1.4 spaced, serif; }
    .unused { font-family: unused; }
    """
    font_page = '<html><body><h1>标题</h1><p class="lead">正文</p></body></html>'
    fonts = build_module._fonts_required_for_layout(font_css, [font_page])
    assert fonts == ["h1.ttf", "short.woff"], fonts
    # Declaring a face in CSS is not enough: unused title fonts are not asked.
    assert not build_module._fonts_required_for_layout(
        font_css, ["<html><body><p class='other'>正文</p></body></html>"])

    import epubmaker.prototype as prototype_module
    proto = ('<html xmlns="http://www.w3.org/1999/xhtml"><head><title>旧</title></head><body>'
             '<div class="book-box" id="box1"><p title="OLD ONE" aria-label="OLD LABEL" data-note="OLD NOTE">PROTO ONE</p>'
             'PROTO TAIL TEXT<p>PROTO TWO</p></div><div class="footer"><p>PROTO END</p></div></body></html>')
    generated_page = ('<html xmlns="http://www.w3.org/1999/xhtml"><head><title>新</title></head><body>'
                      '<div class="content"><p title="NEW TIP" aria-label="NEW LABEL">第一段</p>'
                      '<p>第二段</p><p data-note="NEW NOTE">第三段</p></div></body></html>')
    cloned, detail = prototype_module.clone_reference_page(proto, generated_page, "section")
    assert "PROTO" not in cloned and "OLD " not in cloned, cloned
    assert cloned.count('class="book-box"') == 1, cloned
    assert 'id="box1"' not in cloned, cloned
    assert 'title="NEW TIP"' in cloned and 'aria-label="NEW LABEL"' in cloned, cloned
    assert 'data-note="NEW NOTE"' in cloned, cloned
    assert [x for x in re.findall(r"<p\b[^>]*>([^<]+)</p>", cloned)] == ["第一段", "第二段", "第三段"], cloned
    assert detail["added_nodes"] == ["paragraph"] * 3, detail

    proto_plan = {"template_clone": {"template": "sample.epub", "prototypes": {
        "contents": {"source": "old-contents.xhtml", "file": "proto-contents.xhtml"}}}}
    contents_ledger = prototype_module.apply_reference_prototypes(
        proto_plan, {"contents.xhtml": "<html/>"}, [{"file": "contents.xhtml", "kind": "contents"}], RUN,
        contents_cloned=False)
    assert contents_ledger["pages"][0]["status"] == "fallback", contents_ledger
    contents_ledger = prototype_module.apply_reference_prototypes(
        proto_plan, {"contents.xhtml": "<html/>"}, [{"file": "contents.xhtml", "kind": "contents"}], RUN,
        contents_cloned=True)
    assert contents_ledger["pages"][0]["status"] == "cloned-by-contents-builder", contents_ledger
    print("V104 CONFIRMATION CONTRACT TEST: PASS")


def check_v105_contract():
    """v1.05: classed separators, page splitting, bundled message and metadata."""
    mod = load_restyle_module()
    blocks = mod.normalize_body_blocks([
        {"kind": "para", "text": "　　　　　　§", "html": "　　　　　　§", "orig_class": "biaoti1"},
        {"kind": "para", "text": "　　普通段落。", "html": "　　普通段落。", "orig_class": ""},
        {"kind": "para", "text": "　　※　※", "html": "　　※　※", "orig_class": "asterisk"},
    ])
    assert blocks[0]["_is_separator"] is True and blocks[0]["text"] == "§", blocks[0]
    assert blocks[1]["_is_separator"] is False and blocks[1]["text"] == "普通段落。", blocks[1]
    assert blocks[2]["_is_separator"] is True and blocks[2]["text"] == "※　※", blocks[2]
    lines = [
        "    <p><br /></p>",
        "    <p><br /></p>",
        '    <p class="biaoti1">　　§</p>',
        "    <p><br /></p>",
        "    <p><br /></p>",
        "    <p><br /></p>",
        "    <p>后文。</p>",
        '    <p class="biaoti1">　　　　　　※</p>',
        "    <p><br /></p>",
        "  </div>",
    ]
    spaced = mod.normalize_separator_spacing(lines)
    assert spaced == [
        "    <p><br /></p>",
        '    <p class="biaoti1">　　§</p>',
        "    <p><br /></p>",
        "    <p>后文。</p>",
        "    <p><br /></p>",
        '    <p class="biaoti1">　　　　　　※</p>',
        "    <p><br /></p>",
        "  </div>",
    ], spaced
    contents = (
        '<p class="mulu"><a href="Section000.xhtml">'
        '　　序幕5　<span class="tco1">愛公私不分</span></a></p>'
    )
    cleaned_contents = mod.normalize_contents_markup(contents)
    assert "序幕5　<span" in cleaned_contents and "　　序幕" not in cleaned_contents, cleaned_contents
    assert '<span class="tco1">愛公私不分</span>' in cleaned_contents

    import epubmaker.build as build_module
    from epubmaker import prototype

    assert build_module._rendered_heading_text(
        ['    <p class="pius1">序幕1　標題</p>']) == "序幕1　標題"
    assert build_module._rendered_heading_text(
        ["    <h4>後記</h4>"]) == "後記"
    assert build_module._rendered_heading_text(
        ['    <p class="pius1">短標題</p>']) == "短標題"

    template = ROOT / "templates" / "book" / "epub-template.epub"
    with zipfile.ZipFile(template) as z:
        archived_message = z.read("OEBPS/Text/message.xhtml").decode("utf-8")
        archived_opf = z.read("OEBPS/content.opf").decode("utf-8")
    editable_message = (ROOT / "templates" / "pages" / "tmp-message.xhtml").read_text(encoding="utf-8")
    notice = build_module.BUNDLED_MESSAGE_NOTICE
    assert notice in archived_message and notice in editable_message
    assert '<p class="meg">制作信息</p>' in archived_message
    assert "僅供個人學習交流使用，禁作商業用途" in notice
    assert "TSDM不負擔任何責任" in notice
    assert '<span style="color: #eb9586">多看閱讀器</span>' in notice
    assert "<h4" not in notice
    assert "<dc:description" not in archived_opf

    proto = (
        '<html xmlns="http://www.w3.org/1999/xhtml"><head><title>旧</title></head><body>'
        '<div class="box"><p class="old">旧一</p><p class="old">旧二</p></div></body></html>'
    )
    generated = (
        '<html xmlns="http://www.w3.org/1999/xhtml"><head><title>新</title></head><body>'
        '<div><p>新一</p><p>新二</p></div></body></html>'
    )
    cloned, _detail = prototype.clone_reference_page(proto, generated, "section")
    body = cloned.split("<body>", 1)[1]
    assert "\n    <div class=\"box\">\n      <p class=\"old\">新一</p>\n      <p class=\"old\">新二</p>\n    </div>\n" in body, body
    msg_proto = (
        '<html xmlns="http://www.w3.org/1999/xhtml"><head><title></title></head><body>'
        '<div><p class="meg">制作信息</p><p class="message">旧</p></div></body></html>'
    )
    msg_generated = (
        '<html xmlns="http://www.w3.org/1999/xhtml"><head><title></title></head><body>'
        '<div><p class="meg">制作信息</p><p class="message">新</p></div></body></html>'
    )
    msg_cloned, _ = prototype.clone_reference_page(msg_proto, msg_generated, "message")
    assert 'class="meg"' in msg_cloned and "新" in msg_cloned
    print("V105 LAYOUT CONTRACT TEST: PASS")


if __name__ == "__main__":
    check_name_patterns()
    check_css_conflict_parser()
    check_v10_formatting_and_gate()
    check_v13_section_indent()
    check_bundled_reference_pages()
    check_v104_contract()
    check_v105_contract()
    test_epub_mode()
    test_illustrated_contents_lead()
    test_loose_mode()
    test_template_clone_mode()
    test_template_style_conflicts()
    test_bundled_template_mode()
    print("\nALL SMOKE TESTS PASSED (artifacts in %s)" % RUN)
