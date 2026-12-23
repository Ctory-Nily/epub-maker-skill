from __future__ import annotations

import hashlib
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time
import unittest
import zipfile

import opencc
from fontTools.fontBuilder import FontBuilder
from fontTools.pens.ttGlyphPen import TTGlyphPen
from fontTools.ttLib import TTFont

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "epub_convert.py"

CONTAINER = b'''<?xml version="1.0" encoding="utf-8"?>
<container version="1.0" xmlns="urn:oasis:names:tc:opendocument:xmlns:container">
  <rootfiles><rootfile full-path="OEBPS/content.opf" media-type="application/oebps-package+xml"/></rootfiles>
</container>'''

STYLE = b'''/* \xe8\xbf\x99\xe9\x87\x8c\xe7\x9a\x84\xe5\xa4\xb4\xe5\x8f\x91\xe4\xb8\x8d\xe8\xbd\xac\xe6\x8d\xa2 */
@font-face { font-family: "BookFont"; src: url("../Fonts/book.ttf"); }
p { text-indent: 2em; }
.illus1 { font-size: 1.3em; }
'''


def xml_entry(title: str, description: str, creator: str) -> str:
    return f'''<?xml version="1.0" encoding="utf-8"?>
<package xmlns="http://www.idpf.org/2007/opf" version="2.0" unique-identifier="BookId">
  <metadata xmlns:dc="http://purl.org/dc/elements/1.1/">
    <dc:title>{title}</dc:title>
    <dc:creator>{creator}</dc:creator>
    <dc:description>{description}</dc:description>
    <dc:language>zh-CN</dc:language>
    <dc:identifier id="BookId">urn:uuid:fixed-test-id</dc:identifier>
  </metadata>
  <manifest>
    <item id="ncx" href="toc.ncx" media-type="application/x-dtbncx+xml"/>
    <item id="nav" href="nav.xhtml" media-type="application/xhtml+xml"/>
    <item id="css" href="Styles/style.css" media-type="text/css"/>
    <item id="section" href="Text/Section000.xhtml" media-type="application/xhtml+xml"/>
    <item id="notes" href="Text/notes.xhtml" media-type="application/xhtml+xml"/>
    <item id="pic" href="Images/pic.png" media-type="image/png"/>
  </manifest>
  <spine toc="ncx"><itemref idref="nav"/><itemref idref="section"/><itemref idref="notes"/></spine>
</package>'''


def ncx_entry(label: str) -> str:
    return f'''<?xml version="1.0" encoding="utf-8"?>
<ncx xmlns="http://www.daisy.org/z3986/2005/ncx/" version="2005-1">
  <head><meta name="dtb:uid" content="urn:uuid:fixed-test-id"/></head>
  <docTitle><text>{label}</text></docTitle>
  <navMap><navPoint id="p1" playOrder="1"><navLabel><text>{label}</text></navLabel><content src="Text/Section000.xhtml"/></navPoint></navMap>
</ncx>'''


def nav_entry(label: str) -> str:
    return f'''<?xml version="1.0" encoding="utf-8"?>
<!DOCTYPE html>
<html xmlns="http://www.w3.org/1999/xhtml" xmlns:epub="http://www.idpf.org/2007/ops" xml:lang="zh-CN" lang="zh-CN">
<head><title>{label}</title></head>
<body><nav epub:type="toc"><ol><li><a href="Text/Section000.xhtml">{label}</a></li></ol></nav></body>
</html>'''


def section_entry() -> str:
    return '''<?xml version="1.0" encoding="utf-8"?>
<!DOCTYPE html>
<html xmlns="http://www.w3.org/1999/xhtml" xml:lang="zh-CN" lang="zh-CN">
<head><title>后来 头发</title><style>.后来 { color: red; }</style><script>var 后来 = "头发";</script></head>
<body>
<!-- 注释里的头发不要转 -->
<p id="后来" class="头发" title="头发很软，面条很香" data-note="后来">
  后来，她说：“头发没有关系。”<br/><span class="bold">面条在这里。</span>
  &amp; 100% &lt;3 面包。
</p>
<p>再见 &#160; 后来 &#x6765;</p>
<aside>这里的注释也有头发。</aside>
</body>
</html>'''


def notes_entry() -> str:
    return '''<?xml version="1.0" encoding="utf-8"?>
<html xmlns="http://www.w3.org/1999/xhtml" xml:lang="zh-CN">
<head><title>注释</title></head>
<body><p><img src="../Images/pic.png" alt="封面说明" title="后面的头发"/>后来。</p></body>
</html>'''


def make_test_font(path: Path, characters: set[str]) -> None:
    """Create a miniature TrueType font with one simple glyph per character."""
    chars = sorted(ch for ch in characters if not ch.isspace() and ch != "\ufeff")
    glyph_order = [".notdef"] + [f"u{ord(ch):04X}" for ch in chars]
    builder = FontBuilder(1000, isTTF=True)
    builder.setupGlyphOrder(glyph_order)
    builder.setupCharacterMap({ord(ch): f"u{ord(ch):04X}" for ch in chars})
    glyphs = {}
    for name in glyph_order:
        pen = TTGlyphPen(None)
        if name != ".notdef":
            pen.moveTo((50, 0)); pen.lineTo((50, 500))
            pen.lineTo((500, 500)); pen.lineTo((500, 0)); pen.closePath()
        glyphs[name] = pen.glyph()
    builder.setupGlyf(glyphs)
    builder.setupHorizontalMetrics({name: (600, 50) for name in glyph_order})
    builder.setupHorizontalHeader(ascent=800, descent=-200)
    builder.setupNameTable({"familyName": "TestBookFont", "styleName": "Regular"})
    builder.setupOS2(); builder.setupPost()
    builder.save(str(path))


def write_fixture(path: Path, font_path: Path | None = None) -> None:
    entries = [
        ("mimetype", b"application/epub+zip", zipfile.ZIP_STORED),
        ("META-INF/container.xml", CONTAINER, zipfile.ZIP_DEFLATED),
        ("OEBPS/content.opf", xml_entry("后来，她说", "头发和面条", "张三").encode("utf-8"), zipfile.ZIP_DEFLATED),
        ("OEBPS/toc.ncx", ncx_entry("后来").encode("utf-8"), zipfile.ZIP_DEFLATED),
        ("OEBPS/nav.xhtml", nav_entry("后来，她说").encode("utf-8"), zipfile.ZIP_DEFLATED),
        ("OEBPS/Styles/style.css", STYLE, zipfile.ZIP_DEFLATED),
        ("OEBPS/Text/Section000.xhtml", section_entry().encode("utf-8"), zipfile.ZIP_DEFLATED),
        ("OEBPS/Text/notes.xhtml", notes_entry().encode("utf-8"), zipfile.ZIP_DEFLATED),
        ("OEBPS/Images/pic.png", bytes(range(256)) * 3, zipfile.ZIP_STORED),
    ]
    if font_path is not None:
        entries.append(("OEBPS/Fonts/book.ttf", font_path.read_bytes(), zipfile.ZIP_STORED))
    with zipfile.ZipFile(path, "w") as zf:
        for name, data, compression in entries:
            info = zipfile.ZipInfo(name, (2026, 12, 23, 0, 0, 0))
            info.compress_type = compression
            info.external_attr = 0o644 << 16
            zf.writestr(info, data)
        zf.comment = b"test-epub-comment"


class ConvertEpubTests(unittest.TestCase):
    def setUp(self) -> None:
        test_work = ROOT / "test-work"
        test_work.mkdir(exist_ok=True)
        self.tmp = test_work / f"unit-convert-{time.time_ns()}-{os.getpid()}"
        self.tmp.mkdir()
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.src = self.tmp / "source.epub"
        write_fixture(self.src)
        self.fonts_dir = self.tmp / "fonts"
        self.fonts_dir.mkdir()
        with zipfile.ZipFile(self.src) as zf:
            plain = "\n".join(
                zf.read(name).decode("utf-8")
                for name in zf.namelist() if name.endswith((".xhtml", ".opf", ".ncx"))
            )
        charset = set(plain)
        for config in ("s2t", "t2s"):
            charset.update(opencc.OpenCC(config).convert(plain))
        charset.add("龘")  # sentinel: present in the original font, unused by the book
        self.original_font = self.fonts_dir / "book.ttf"
        make_test_font(self.original_font, charset)
        write_fixture(self.src, self.original_font)

    def run_tool(self, *args: str, supply_fonts: bool = True):
        if supply_fonts and "--out" in args and "--fonts-dir" not in args:
            args = (*args, "--fonts-dir", str(self.fonts_dir))
        env = dict(os.environ)
        env["PYTHONUTF8"] = "1"
        env["PYTHONIOENCODING"] = "utf-8"
        return subprocess.run(
            [sys.executable, str(SCRIPT), *args],
            capture_output=True, text=True, encoding="utf-8", errors="replace",
            env=env, cwd=ROOT,
        )

    def test_simplified_to_traditional_preserves_layout_and_converts_all_book_text(self) -> None:
        s2t = opencc.OpenCC("s2t").convert
        src_before = self.src.read_bytes()
        out = self.tmp / "converted.epub"
        report_path = self.tmp / "report.json"
        proc = self.run_tool(str(self.src), "--config", "s2t", "--out", str(out), "--report", str(report_path))

        self.assertEqual(proc.returncode, 0, proc.stderr + proc.stdout)
        self.assertIn("CONVERTED", proc.stdout)
        self.assertEqual(self.src.read_bytes(), src_before, "source EPUB must never change")
        self.assertTrue(report_path.is_file())

        report = json.loads(report_path.read_text(encoding="utf-8"))
        self.assertEqual(report["mode"], "convert")
        self.assertEqual(report["config"], "s2t")
        self.assertGreaterEqual(report["changed_files"], 5)
        self.assertGreater(report["text_nodes_converted"], 0)
        self.assertGreaterEqual(report["attributes_converted"], 2)
        self.assertEqual(report["input"], str(self.src.resolve()))
        self.assertEqual(report["output"], str(out.resolve()))
        self.assertTrue(any("頭髮" in s["after"] for f in report["files"] for s in f["samples"]))

        with zipfile.ZipFile(self.src) as a, zipfile.ZipFile(out) as b:
            self.assertEqual(a.namelist(), b.namelist(), "entry order and names must be preserved")
            self.assertEqual(a.comment, b.comment)
            self.assertEqual(b.namelist()[0], "mimetype")
            self.assertEqual(b.getinfo("mimetype").compress_type, zipfile.ZIP_STORED)
            self.assertEqual(b.read("mimetype"), b"application/epub+zip")
            for unchanged in ("META-INF/container.xml", "OEBPS/Styles/style.css", "OEBPS/Images/pic.png"):
                self.assertEqual(a.read(unchanged), b.read(unchanged), unchanged)
            for legacy in ("mimetype", "META-INF/container.xml", "OEBPS/Styles/style.css", "OEBPS/Images/pic.png"):
                self.assertEqual(a.getinfo(legacy).compress_type, b.getinfo(legacy).compress_type)

            opf = b.read("OEBPS/content.opf").decode("utf-8")
            self.assertIn("<dc:title>後來，她說</dc:title>", opf)
            self.assertIn(f"<dc:description>{s2t('头发和面条')}</dc:description>", opf)
            self.assertIn("<dc:creator>張三</dc:creator>", opf)
            self.assertIn("<dc:language>zh-CN</dc:language>", opf)
            self.assertIn('href="Text/Section000.xhtml"', opf)

            ncx = b.read("OEBPS/toc.ncx").decode("utf-8")
            self.assertIn("<text>後來</text>", ncx)
            self.assertIn('src="Text/Section000.xhtml"', ncx)

            nav = b.read("OEBPS/nav.xhtml").decode("utf-8")
            self.assertIn("<title>後來，她說</title>", nav)
            self.assertIn('href="Text/Section000.xhtml">後來，她說</a>', nav)

            section = b.read("OEBPS/Text/Section000.xhtml").decode("utf-8")
            self.assertIn(s2t("后来，她说：“头发没有关系。”"), section)
            self.assertIn(s2t("面条在这里。"), section)
            self.assertIn(s2t("面包"), section)
            self.assertIn(f"再見 \xa0 後來 {s2t('来')}", section)
            self.assertIn("註釋", section)
            # Only human-facing text and documented attributes change.
            title_value = s2t("头发很软，面条很香")
            self.assertIn(f'<p id="后来" class="头发" title="{title_value}" data-note="后来">', section)
            self.assertIn('<style>.后来 { color: red; }</style>', section)
            self.assertIn('<script>var 后来 = "头发";</script>', section)
            self.assertIn('<!-- 注释里的头发不要转 -->', section)
            self.assertIn('&amp; 100% &lt;3', section)

            notes = b.read("OEBPS/Text/notes.xhtml").decode("utf-8")
            self.assertIn('alt="封面說明"', notes)
            self.assertIn('title="後面的頭髮"', notes)
            self.assertIn("後來。", notes)

            # XML remains well-formed after entity handling.
            import xml.etree.ElementTree as ET
            for name in ("OEBPS/content.opf", "OEBPS/toc.ncx", "OEBPS/nav.xhtml", "OEBPS/Text/Section000.xhtml", "OEBPS/Text/notes.xhtml"):
                ET.fromstring(b.read(name))

    def test_traditional_to_simplified(self) -> None:
        t2s = opencc.OpenCC("t2s").convert
        trad = self.tmp / "traditional.epub"
        with zipfile.ZipFile(self.src) as zin, zipfile.ZipFile(trad, "w") as zout:
            for info in zin.infolist():
                payload = zin.read(info.filename)
                if info.filename == "OEBPS/Text/Section000.xhtml":
                    payload = b'''<?xml version="1.0" encoding="utf-8"?>
<html xmlns="http://www.w3.org/1999/xhtml"><head><title>\xe5\xbe\x8c\xe4\xbe\x86</title></head>
<body><p title="\xe9\xa0\xad\xe9\xab\xae">\xe9\xa0\xad\xe9\xab\xae\xe6\xb2\x92\xe6\x9c\x89\xe9\x97\x9c\xe4\xbf\x82\xe3\x80\x82\xe9\xba\xb5\xe6\xa2\x9d\xe5\x9c\xa8\xe9\x80\x99\xe8\xa3\xa1\xe3\x80\x82</p></body></html>'''
                zout.writestr(info, payload)
        out = self.tmp / "simplified.epub"
        report_path = self.tmp / "t2s-report.json"
        proc = self.run_tool(str(trad), "--config", "t2s", "--out", str(out), "--report", str(report_path))
        self.assertEqual(proc.returncode, 0, proc.stderr + proc.stdout)
        with zipfile.ZipFile(out) as zf:
            text = zf.read("OEBPS/Text/Section000.xhtml").decode("utf-8")
            self.assertIn("头发没有关系。面条在这里。", text)
            self.assertIn(f'title="{t2s("頭髮")}"', text)
            self.assertIn("<title>后来</title>", text)
        report = json.loads(report_path.read_text(encoding="utf-8"))
        self.assertEqual(report["config"], "t2s")

    def test_preview_reports_changes_without_writing_epub(self) -> None:
        report_path = self.tmp / "preview.json"
        before = sorted(p.name for p in self.tmp.iterdir())
        proc = self.run_tool(str(self.src), "--config", "s2t", "--report", str(report_path))
        self.assertEqual(proc.returncode, 0, proc.stderr + proc.stdout)
        self.assertIn("PREVIEW", proc.stdout)
        self.assertIn("沒有寫入", proc.stdout)
        after = sorted(p.name for p in self.tmp.iterdir())
        self.assertEqual(sorted(before + ["preview.json"]), after)
        report = json.loads(report_path.read_text(encoding="utf-8"))
        self.assertEqual(report["mode"], "preview")
        self.assertIsNone(report["output"])
        self.assertGreater(report["changed_files"], 0)
        self.assertNotEqual(report["files"], [])
        self.assertIn("樣本", proc.stdout)

    def test_refuses_to_overwrite_existing_file_or_source(self) -> None:
        out = self.tmp / "already.epub"
        out.write_bytes(b"keep-me")
        proc = self.run_tool(str(self.src), "--config", "s2t", "--out", str(out))
        self.assertNotEqual(proc.returncode, 0)
        self.assertIn("already exists", proc.stderr)
        self.assertEqual(out.read_bytes(), b"keep-me")

        before = self.src.read_bytes()
        proc = self.run_tool(str(self.src), "--config", "s2t", "--out", str(self.src))
        self.assertNotEqual(proc.returncode, 0)
        self.assertIn("same as the input", proc.stderr)
        self.assertEqual(self.src.read_bytes(), before)
        self.assertEqual([p.name for p in self.tmp.glob("*.epub")], ["already.epub", "source.epub"])

    def test_bad_input_and_bad_config_fail_without_output(self) -> None:
        not_zip = self.tmp / "not-an-epub.epub"
        not_zip.write_text("not a zip", encoding="utf-8")
        out = self.tmp / "should-not-exist.epub"
        proc = self.run_tool(str(not_zip), "--config", "s2t", "--out", str(out))
        self.assertNotEqual(proc.returncode, 0)
        self.assertTrue(proc.stderr.startswith("ERROR:"), proc.stderr)
        self.assertFalse(out.exists())

        proc = self.run_tool(str(self.src), "--config", "not-a-config", "--out", str(out))
        self.assertNotEqual(proc.returncode, 0)
        self.assertTrue(proc.stderr.startswith("ERROR:"), proc.stderr)
        self.assertIn("OpenCC", proc.stderr)
        self.assertFalse(out.exists())

        no_epub = self.tmp / "no-mimetype.epub"
        with zipfile.ZipFile(no_epub, "w") as zf:
            zf.writestr("hello.txt", "hi")
        proc = self.run_tool(str(no_epub), "--config", "s2t", "--out", str(out))
        self.assertNotEqual(proc.returncode, 0)
        self.assertIn("mimetype", proc.stderr)
        self.assertFalse(out.exists())

    def test_changed_bytes_and_report_counts_deterministic(self) -> None:
        report_path = self.tmp / "report.json"
        out = self.tmp / "once.epub"
        proc = self.run_tool(str(self.src), "--config", "s2t", "--out", str(out), "--report", str(report_path))
        self.assertEqual(proc.returncode, 0, proc.stderr)
        report = json.loads(report_path.read_text(encoding="utf-8"))
        changed_paths = {f["path"] for f in report["files"]}
        self.assertTrue({"OEBPS/content.opf", "OEBPS/toc.ncx", "OEBPS/nav.xhtml", "OEBPS/Text/Section000.xhtml", "OEBPS/Text/notes.xhtml"}.issubset(changed_paths))
        self.assertNotIn("OEBPS/Styles/style.css", changed_paths)
        self.assertNotIn("OEBPS/Images/pic.png", changed_paths)
        self.assertNotIn("mimetype", changed_paths)
        self.assertGreaterEqual(report["markup_files_scanned"], 5)
        self.assertEqual(len(report["files"]), report["changed_files"])
        self.assertTrue(all(f["samples"] for f in report["files"]))

    def test_conversion_requires_user_supplied_original_fonts(self) -> None:
        out = self.tmp / "no-fonts.epub"
        proc = self.run_tool(str(self.src), "--config", "s2t", "--out", str(out),
                             supply_fonts=False)
        self.assertNotEqual(proc.returncode, 0)
        self.assertIn("original fonts", proc.stderr)
        self.assertFalse(out.exists())

        empty_dir = self.tmp / "empty-fonts"
        empty_dir.mkdir()
        proc = self.run_tool(str(self.src), "--config", "s2t", "--out", str(out),
                             "--fonts-dir", str(empty_dir))
        self.assertNotEqual(proc.returncode, 0)
        self.assertIn("missing original font", proc.stderr)
        self.assertFalse(out.exists())

    def test_user_supplied_font_is_embedded_complete_by_default(self) -> None:
        out = self.tmp / "full.epub"
        report_path = self.tmp / "full-report.json"
        original_before = self.original_font.read_bytes()
        # A broken fontTools on PYTHONPATH must not matter: it is not imported
        # in the default full-embedding path.
        blocked = self.tmp / "block-fonttools"
        (blocked / "fontTools").mkdir(parents=True)
        (blocked / "fontTools" / "__init__.py").write_text(
            "raise ImportError('fontTools blocked for this test')\n", encoding="utf-8")
        env = dict(os.environ)
        env["PYTHONPATH"] = str(blocked)
        env["PYTHONUTF8"] = "1"
        env["PYTHONIOENCODING"] = "utf-8"
        proc = subprocess.run(
            [sys.executable, str(SCRIPT), str(self.src), "--config", "s2t", "--out",
             str(out), "--report", str(report_path), "--fonts-dir", str(self.fonts_dir)],
            capture_output=True, text=True, encoding="utf-8", errors="replace", env=env, cwd=ROOT,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr + proc.stdout)
        self.assertIn("fonts subsetted: 0; full embedded: 1", proc.stdout)
        report = json.loads(report_path.read_text(encoding="utf-8"))
        self.assertEqual(report["font_mode"], "full")
        self.assertEqual(report["fonts_subsetted"], 0)
        self.assertEqual(report["fonts_embedded"], 1)
        entry = report["fonts"][0]
        self.assertEqual(entry["path"], "OEBPS/Fonts/book.ttf")
        self.assertEqual(entry["original"], str(self.original_font.resolve()))
        self.assertEqual(entry["embedded_bytes"], len(original_before))
        self.assertEqual(entry["embedded_sha256"], hashlib.sha256(original_before).hexdigest())
        self.assertEqual(self.original_font.read_bytes(), original_before)
        with zipfile.ZipFile(out) as b:
            font_bytes = b.read("OEBPS/Fonts/book.ttf")
            self.assertEqual(font_bytes, original_before)
            self.assertIn("後來，她說".encode("utf-8"), b.read("OEBPS/content.opf"))
        font = TTFont(io.BytesIO(font_bytes))
        try:
            self.assertIn(ord("龘"), font.getBestCmap())
            self.assertIn(ord("後"), font.getBestCmap())
        finally:
            font.close()

    def test_subset_fonts_is_explicit_opt_in(self) -> None:
        out = self.tmp / "subset.epub"
        report_path = self.tmp / "subset-report.json"
        original_before = self.original_font.read_bytes()
        proc = self.run_tool(
            str(self.src), "--config", "s2t", "--out", str(out), "--report", str(report_path),
            "--subset-fonts",
        )
        self.assertEqual(proc.returncode, 0, proc.stderr + proc.stdout)
        self.assertIn("fonts subsetted: 1; full embedded: 0", proc.stdout)
        report = json.loads(report_path.read_text(encoding="utf-8"))
        self.assertEqual(report["font_mode"], "subset")
        self.assertEqual(report["fonts_subsetted"], 1)
        self.assertEqual(report["fonts_embedded"], 0)
        entry = report["fonts"][0]
        self.assertEqual(entry["path"], "OEBPS/Fonts/book.ttf")
        self.assertEqual(entry["original"], str(self.original_font.resolve()))
        self.assertEqual(self.original_font.read_bytes(), original_before)
        with zipfile.ZipFile(self.src) as a, zipfile.ZipFile(out) as b:
            font_bytes = b.read("OEBPS/Fonts/book.ttf")
            self.assertNotEqual(font_bytes, a.read("OEBPS/Fonts/book.ttf"))
        self.assertLess(len(font_bytes), len(original_before))
        font = TTFont(io.BytesIO(font_bytes))
        try:
            cmap = font.getBestCmap()
            self.assertIn(ord("後"), cmap)
            self.assertNotIn(ord("龘"), cmap)
        finally:
            font.close()


if __name__ == "__main__":
    unittest.main()
