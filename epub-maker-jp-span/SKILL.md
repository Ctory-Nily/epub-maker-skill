---
name: epub-maker-jp-span
description: Use when 用户要把已有 EPUB 正文（Section*.xhtml）和后记（Postscript.xhtml）里的日语文字用指定 CSS class 的 span 标出。只插入用户确认过的标签，不改任何文字；每处修改必须先展示原句和改后样子，等用户确认后再应用。
---

# epub-maker-jp-span

只给正文日语**插入**标签。不是翻译、矫错、润色或重排。**先给用户看全部拟修改，等用户真实回复后才应用。**

## 执行顺序（每次必须遵守）

1. **问 class。** 问用户这次要用哪个 class 名，例如 `illus1` 或其它名字。没有用户确认的 class 不执行 `scan/apply`；不写死 `illus1`，不自动改 CSS。
2. **确认范围。** 只处理 `OEBPS/Text/Section000.xhtml`、`Section001.xhtml`、`Section002.xhtml`……和 `Postscript.xhtml`。不处理 `Ebook.xhtml`、封面、title、message、summary、contents、OPF、NCX、CSS、图片、字体。`p` 是主要对象，同时包括 `p` 内的 `em` 等行内标签，以及脚注 `li`、`rt`、`sup` 内的可见文字。
3. **只读扫描。** 运行：
   ```powershell
   python scripts/jp_span.py scan "<原书.epub>" --work "<本次工作目录>" --class "<用户确认的class>"
   ```
   只读不改原书，生成 `proposal.json` 和 `review.md`。
4. **读完 `review.md`，逐条核对边界。** 必须按 `references/examples.md` 的已确认例子检查；不能把规则当成简单的假名正则。遇到纯汉字日文、中文中只借用一个假名/片假名词、新的中日边界，**列入待确认清单，不静默决定**。需要增删或移动 span 时，改 `proposal.json` 里的 `documents[].spans`（`node`/`start`/`end` 是原文文本节点的字符偏移，不可改 `text` 内容）。
5. **在真正修改前，把完整变更发给用户并等待回复。** 必须说明每个文件改了哪些位置、**原句是什么、改成什么样子**（标签名/开闭位置）；可以直接发 `review.md` 的完整前后对照并说明路径。让用户确认或给建议。**未等到真实回复不得运行 `approve`/`apply`。**
6. 用户建议调整时，改提案、重新生成对照并再次等确认；不要擅自把建议当成确认。
7. **记录确认并应用。**
   ```powershell
   python scripts/jp_span.py approve "<工作目录>" --user-said "<用户真实回复原话>"
   python scripts/jp_span.py apply "<工作目录>" --out "<新.epub>"
   ```
   `apply` 会核对 `proposal.json` 的哈希是否与确认时一致；提案改过就必须重新确认。产物另存，不覆盖原书。
8. **验证。** 运行 `python scripts/jp_span.py verify "<工作目录>"`。必须输出 `VERIFY: PASS` 才算完成：除插入的 span 标签外原字节（含文字、标点、空格、换行、实体、原标签）不变；`li/rt/sup/em` 内文字照常处理；只动指定文件；已有目标 class 的祖先不二次嵌套；重复扫描不应再提出新 span。
9. **交付与汇报。** 给出成品路径、改了哪些页面和 span 数、无法判断/未处理项。不得声称只靠规则能识别所有日语。
10. 若生成或修改了 EPUB 后产生临时文件，询问清理时按主技能的清理规则：列出完整临时目录通配符、删除影响并等待用户回复；未回复不删除。

## 核心边界

- **只能加标签，不能改文字。** 原文的 `彼女ハ学生` 不改写；不转假名、不纠错、不换标点、不动空白。去除所有新增 span 后，原文件正文内容必须逐字相同。
- **每个文本节点内插入。** 跨 `<em>` 等标签时允许一句分成多个 span，保留原标签。例：`<em>とても</em>いい天気です` → `<em><span class="X">とても</span></em><span class="X">いい天気です</span>`；不合并、不删除 `<em>`。
- **`ruby` 内部也要处理。** `<ruby>漢字<rt>かんじ</rt></ruby>` → `<ruby>漢字<rt><span class="X">かんじ</span></rt></ruby>`。`rt` 内的日语是正文可见文字，不可跳过。
- **脚注 `li` 同正文。** `<li>注：ここは日本語です。</li>` 的日语一样包 span。
- span 的开闭位置按已确认的文字范围，**不能机械地把所有标点排除或包含**。见 `references/examples.md`。
- 只在用户确认的文本范围插入，不自动新增、翻译、改写日语。
- 本 skill 只依赖 Python 3 标准库；不需要 OpenCC 或 fontTools。

## 命令

- `scan <epub> --work <dir> --class <name>`：只读扫描，写 `proposal.json`/`review.md`。脚本给出的是候选，**不是已应用结果**。
- `approve <work> --user-said "<真实回复>"`：仅在你已展示全部拟修改并收到用户确认后运行；写入该提案的哈希。
- `apply <work> --out <新.epub> [--force]`：要求已确认且提案未变，另存新 EPUB。不覆盖源书。
- `verify <work>`：按已确认提案从源书重建预期并逐字节比对成品；同时检查幂等。必须 `VERIFY: PASS`。

## 文件

- `scripts/jp_span.py`：扫描建议、确认、插入、逐字节验证。
- `references/examples.md`：用户确认的例子与不明情况处理。
- `tests/test_jp_span.py`：逐字回归测试（`python tests/test_jp_span.py`）。

## 临时文件与浏览器（v14）

- 所有临时文件放当前工作区的 `_epub-maker-data\`（本技能默认 `_epub-maker-data\jp-span\...`）；若由调用者指定目录，也优先该目录下的子目录。
- 不随便安装、打开或调用用户的浏览器、应用商店或无关程序。需要浏览器时仅可使用已安装的 `dsh-ego-browser`；没有该工具或需要别的工具时先告知用户并等同意，不关闭、不改动用户的标签页或登录状态。
