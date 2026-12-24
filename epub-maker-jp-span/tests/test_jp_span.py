#!/usr/bin/env python3
"""Regression tests for epub-maker-jp-span (stdlib unittest only)."""
import importlib.util
import json
import subprocess
import sys
import tempfile
import time
import unittest
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
_TEST_ROOT = ROOT / "test-work"
_TEST_ROOT.mkdir(parents=True, exist_ok=True)
SCRIPT = ROOT / "scripts" / "jp_span.py"


def case_dir(prefix="jp-span-test-"):
    path = _TEST_ROOT / (prefix + str(time.time_ns()))
    path.mkdir(parents=True)
    return path
spec = importlib.util.spec_from_file_location("jp_span", SCRIPT)
jp = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = jp
spec.loader.exec_module(jp)


def make_epub(path: Path, section: str, postscript: str, ebook: str = "", cls: str = "jp-style"):
    opf = ('<?xml version="1.0" encoding="utf-8"?>'
           '<package xmlns="http://www.idpf.org/2007/opf" version="2.0">'
           '<metadata/><manifest/><spine/></package>')
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("mimetype", "application/epub+zip", compress_type=zipfile.ZIP_STORED)
        z.writestr("OEBPS/content.opf", opf)
        z.writestr("OEBPS/Text/Section000.xhtml", section)
        z.writestr("OEBPS/Text/Postscript.xhtml", postscript)
        if ebook:
            z.writestr("OEBPS/Text/Ebook.xhtml", ebook)
        z.writestr("OEBPS/Styles/style.css", "body { margin: 0; }\n")


class JapaneseSpanTests(unittest.TestCase):
    def test_requested_examples_text_ranges(self):
        cases = {
            "彼女ハ学生": ["彼女ハ学生"],
            "他说日本語を勉強しています": ["を勉強しています"],
            "第1章は面白いです。AIが進歩した。": ["は面白いです", "が進歩した"],
            "彼は「来ない」と言った。": ["彼は「来ない」と言った"],
            "他说「ありがとう」然后走了。下次再见。": ["ありがとう"],
            "今天天气很好。彼は日本語を勉強しています。我们明天见。": ["彼は日本語を勉強しています"],
            "今天天气很好。この本は面白いです。友達に勧められました。我也觉得不错。": ["この本は面白いです", "友達に勧められました"],
            "这段有日语：今日はいい天気ですね。第三句是中文。": ["今日はいい天気ですね"],
            "还有一句话，ミネさん，以及大家。": ["ミネさん"],
            "かんじ": ["かんじ"],
        }
        for text, wanted in cases.items():
            got = [text[s:e] for s, e in jp.suggest_spans(text)]
            self.assertEqual(got, wanted, text)

    def test_custom_class_inline_ruby_and_note(self):
        section = (
            '<?xml version="1.0" encoding="utf-8"?>\n'
            '<html xmlns="http://www.w3.org/1999/xhtml"><head><title>日本語</title>'
            '<style>p { color: red; }</style></head><body>\n'
            '<div>\n'
            '<p>彼女ハ学生</p>\n'
            '<p>他说日本語を勉強しています</p>\n'
            '<p>第1章は面白いです。AIが進歩した。</p>\n'
            '<p>彼は「来ない」と言った。</p>\n'
            '<p><em>とても</em>いい天気です。</p>\n'
            '<p><ruby>漢字<rt>かんじ</rt></ruby></p>\n'
            '<aside><ol><li>注：ここは日本語です。</li></ol></aside>\n'
            '<p>这完全是中文。</p>\n'
            '</div>\n</body></html>\n'
        )
        postscript = '<html><body><p>また会いましょう。</p><p>仅中文。</p></body></html>'
        ebook = '<html><body><p>これはEbookで、触ってはいけません。</p></body></html>'
        cls = "jp-style"
        if True:
            base = case_dir()
            src = base / "in.epub"
            out = base / "out.epub"
            workdir = base / "work"
            make_epub(src, section, postscript, ebook, cls)
            with zipfile.ZipFile(src) as z0:
                original = {n: z0.read(n) for n in z0.namelist()}

            r = subprocess.run([sys.executable, str(SCRIPT), "scan", str(src), "--work", str(workdir), "--class", cls],
                               capture_output=True, text=True, encoding="utf-8")
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertIn("STOP:", r.stdout)
            review = (workdir / "review.md").read_text(encoding="utf-8")
            self.assertIn('<span class="jp-style">を勉強しています</span>', review)

            r = subprocess.run([sys.executable, str(SCRIPT), "apply", str(workdir), "--out", str(out)],
                               capture_output=True, text=True, encoding="utf-8")
            self.assertNotEqual(r.returncode, 0, "apply must refuse before user approval")
            self.assertIn("approval.json missing", r.stderr)

            r = subprocess.run([sys.executable, str(SCRIPT), "approve", str(workdir), "--user-said", "确认这些修改，class 用 jp-style。"],
                               capture_output=True, text=True, encoding="utf-8")
            self.assertEqual(r.returncode, 0, r.stderr)
            r = subprocess.run([sys.executable, str(SCRIPT), "apply", str(workdir), "--out", str(out)],
                               capture_output=True, text=True, encoding="utf-8")
            self.assertEqual(r.returncode, 0, r.stderr)
            r = subprocess.run([sys.executable, str(SCRIPT), "verify", str(workdir)],
                               capture_output=True, text=True, encoding="utf-8")
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertIn("VERIFY: PASS", r.stdout)

            with zipfile.ZipFile(out) as z:
                sec = z.read("OEBPS/Text/Section000.xhtml").decode("utf-8")
                self.assertIn(f'<p><span class="{cls}">彼女ハ学生</span></p>', sec)
                self.assertIn('他说日本語<span class="jp-style">を勉強しています</span>', sec)
                self.assertIn('第1章<span class="jp-style">は面白いです</span>。AI<span class="jp-style">が進歩した</span>。', sec)
                self.assertIn('<span class="jp-style">彼は「来ない」と言った</span>。', sec)
                self.assertIn('<em><span class="jp-style">とても</span></em><span class="jp-style">いい天気です</span>。', sec)
                self.assertIn('<ruby>漢字<rt><span class="jp-style">かんじ</span></rt></ruby>', sec)
                self.assertIn('<li>注：<span class="jp-style">ここは日本語です</span>。</li>', sec)
                self.assertIn('<p>这完全是中文。</p>', sec)
                self.assertEqual(z.read("OEBPS/Text/Postscript.xhtml").decode("utf-8"),
                                 '<html><body><p><span class="jp-style">また会いましょう</span>。</p><p>仅中文。</p></body></html>')
                self.assertEqual(z.read("OEBPS/Text/Ebook.xhtml"), original["OEBPS/Text/Ebook.xhtml"])
                self.assertEqual(z.read("OEBPS/content.opf"), original["OEBPS/content.opf"])
                self.assertEqual(z.read("OEBPS/Styles/style.css"), original["OEBPS/Styles/style.css"])
                self.assertEqual(z.read("OEBPS/Text/Section000.xhtml").decode("utf-8").replace(
                    f'<span class="{cls}">', "").replace("</span>", ""), original["OEBPS/Text/Section000.xhtml"].decode("utf-8"))

            # Running scan+approve+apply again would produce an identical copy and
            # must find zero new candidates because target-class descendants are skipped.
            work2 = base / "work2"
            r = subprocess.run([sys.executable, str(SCRIPT), "scan", str(out), "--work", str(work2), "--class", cls],
                               capture_output=True, text=True, encoding="utf-8")
            self.assertEqual(r.returncode, 0, r.stderr)
            prop = json.loads((work2 / "proposal.json").read_text(encoding="utf-8"))
            self.assertEqual(sum(len(d["spans"]) for d in prop["documents"]), 0)

    def test_approval_hash_invalidates_on_edit(self):
        if True:
            b = case_dir()
            src = b / "in.epub"
            make_epub(src, "<html><body><p>彼は日本語を勉強しています。</p></body></html>", "<html><body><p>中文。</p></body></html>")
            wd = b / "work"
            self.assertEqual(jp.main(["scan", str(src), "--work", str(wd), "--class", "jp-style"]), 0)
            self.assertEqual(jp.main(["approve", str(wd), "--user-said", "确认。"]), 0)
            p = wd / "proposal.json"
            prop = json.loads(p.read_text(encoding="utf-8"))
            # User asks to include a different range; the old approval is now stale.
            prop["documents"][0]["spans"][0]["start"] = 0
            p.write_text(json.dumps(prop, ensure_ascii=False, indent=2), encoding="utf-8")
            self.assertEqual(jp.main(["apply", str(wd), "--out", str(b / "out.epub")]), 2)


if __name__ == "__main__":
    unittest.main(verbosity=2)
