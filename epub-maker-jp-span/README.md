# epub-maker-jp-span

给已有中文 EPUB 的**正文与后记**中的日语文字加上用户指定 class 的 `<span>`，只插入标签，不改一个字。适合在 EPUB 模板重排后处理混杂日文引语、人名、短句。

## 安全流程

1. 先问用户使用哪个 class（不写死 `illus1`，不改 CSS）。
2. `scan` 只读生成 `proposal.json` 和 `review.md`。脚本的自动建议只是候选，不是已确认修改。
3. 逐条核对并由用户确认原句与修改后的样子；调整提案后要重新确认。
4. `approve --user-said` 记录用户真实回复；`apply` 才另存新的 EPUB。
5. `verify` 必须 `VERIFY: PASS`，确保去除新增 span 后文字和原字节无变化。

## 处理范围

只处理 `OEBPS/Text/Section000.xhtml`、`Section001.xhtml`、`Section002.xhtml`……以及 `Postscript.xhtml`。这些文件中的 `p` 是主要对象，也处理 `p` 内的 `em`、脚注 `li`、`ruby/rt` 和 `sup` 等可见正文文字。不处理 `Ebook.xhtml`、封面、title、message、summary、contents、OPF、NCX、CSS、图片、字体。

## 命令

```powershell
# 1. 只读扫描（class 必须先得到用户确认）
python scripts/jp_span.py scan "book.epub" --work "_jp_span_work_book" --class "<用户确认的class>"

# 读完 review.md，把全部拟修改发用户确认后才运行：
python scripts/jp_span.py approve "_jp_span_work_book" --user-said "<用户真实回复>"
python scripts/jp_span.py apply "_jp_span_work_book" --out "book-jp-span.epub"
python scripts/jp_span.py verify "_jp_span_work_book"
```

- 原书不覆盖；`apply` 输出新 EPUB。
- `apply` 前若改过提案，旧确认会失效，必须重新请用户确认。
- 有不能确定的中日边界（尤其纯汉字日文、单个借用的假名/片假名词）必须向用户确认，不自动决定。
- 规则、已确认例子和限制见 `references/examples.md`。

## 结构

```text
epub-maker-jp-span/
├── SKILL.md
├── README.md
├── references/examples.md
├── scripts/jp_span.py
└── tests/test_jp_span.py
```

仅用 Python 3 标准库。运行测试：`python tests/test_jp_span.py`。

## 临时文件

本 skill 为扫描产生的 `<work>` 目录、`proposal.json`、`review.md`、`approval.json`、`applied.json`、成品副本等，在工作完成后应按主技能规则询问用户是否清理：只给出完整目录通配符（如 `...\work\*`）、删除影响和清单范围，得到真实回复前不删除。
