---
name: epub-maker
description: Use when 用户要把一本中文 EPUB、TXT + 图片散件或同系列未排版的新卷（如《书名 3》）按用户自制成品的样式重排（中文 epub 排版、换模板、用成品卷当模板、自制 epub、散件做书），或要检查、修正这样生成的成品。只换版式，不改写、不翻译、不总结、不编造书稿文字；正文与后记仅做已授权的空格、全角字母数字、span 标签和冗余空行机械清理；可选按用户提供的日文原档正文样式逐项提议换行/加粗/上标/大写并由用户确认。支持隔页入目录、星号分隔、正文插图、脚注、用户提供字体（默认整份嵌入，可选子集化）、简介/目录清洁和元数据补齐。
---

# epub-maker：中文 EPUB 模板重排

把已有的中文书稿（整本 EPUB，或 TXT + 图片 + 字体散件）换成用户做好的固定模板，产出可阅读的 EPUB。**这是排版工作，不是编辑工作。**

## 执行顺序（每次强制）

每次使用本 skill，都必须从第 1 步开始，按编号顺序执行到最后一步。不得跳步、倒序、把多个步骤合并为一次操作，也不得只凭印象直接跳到构建。每完成一步，先用一句话向用户汇报本步做了什么、得到什么结果，再进入下一步；遇到要求确认的步骤必须停下等用户真实回复。

1. 判断输入类型，运行 `inspect-epub` 或 `inspect-loose`，只生成草案与报告。
2. 阅读 `report.md`、`plan.json`，实际打开候选图；核对页面、图片、简介、目录、字体、日文原档与是否存在无小标题的正文节。
3. 汇总全部待确认项，先问日文原档，再逐项问页面、图片、副封面、字体、简介/目录、额外图片；源书没有类似小标题时同时问 `heading_fallback`。发出问题后结束本轮。
4. 等用户实际回复；逐项运行 `confirm`（没有小标题时按回复运行 `confirm ... heading_fallback`），只记录用户真实回答。
5. 按确认结果写 `plan.json`、`blocks/*.json` 和制作信息/简介；只排版，不改书稿文字。
6. 需要沿用成品卷版式时，运行 `use-template` 并在同一轮核对合并后的 CSS、title、contents、额外图片与字体；有多个模板卷只看用户指定的那一卷。
7. 制作副封面：先问是否采用模板样式、只改文字并问清模板字段；记录 `template-title` 后写 `title.xhtml`（或由模板带入并核对）。
8. 确认命名、存放目录和完整输出路径：先 `name --dir`，等用户回复，再 `name --user-said`。
9. 运行 `build`；若因缺确认、无小标题、缺字体、额外图片未确认等被拒绝，回到第 3/4 步向用户提问，不得绕过。
10. 运行 `verify`，逐项核对 `build-report.json`、成品 XHTML/CSS/图片/字体；按需修复后重建、复验。
11. 交付成品 EPUB 和说明（未用图、字体状态、空白清理结果、验证结论）。
12. 运行 `cleanup --dry-run`，把影响说明和完整文件清单发给用户并等待回复；同意才按回复清理，不同意则全部保留。未完成第 11 步不得询问清理。

下文按步骤编号展开具体要求；编号与上面的执行顺序一一对应，不得因为某步看起来简单就省略。

## 铁律

1. **正文不改写。** 原文的段落、顺序、字、标点、原有行内标记原样搬运，只更换 XHTML 外壳、class、模板空白和模板要求的标签结构。允许的例外只有第 10 条（用户提供日文原档、逐项确认后的样式标签/class）和第 13 条（正文与后记的固定排版清洁）；仍然不改中文用字、不改读法、不补字、不删减、不润色、不重排句子。
2. **不编内容。** 简介、后记、特典、制作信息、译者/校对等只能来自用户给的文字或源书已有文字。没有就让用户决定“留空”或“不要这页”，不要替对方写。
3. **日文原档默认不读，只按用户决定对照正文样式。** 先问用户有没有日文原档；有则说明只会对照其正文样式（换行、加粗、上标、大写等），不改中文文字、不翻译，并且**每一处拟改都要用户确认**；把用户给出的路径记入 `plan.json`。不读封面、彩插、目录、后记、特典等非正文页作对照。不自动新增原文没有的脚注、上标、大写、换行或 ruby；用户逐项确认的样式提议是唯一例外。**源书自己已有的脚注要按模板转格式**（见下），不能丢掉；这不是新增脚注。
4. **图片只用源书/用户实际用到的。** 封面、彩页、章节隔页、正文插图都必须由脚本列候选并让用户确认；不下载、不生成。成品只打包最终页面实际引用的源书/用户图片和模板必带的 `note.png`；没被引用的源书图片、`items` 里没被页面引用的图片、散件目录里没被引用的图片都不进成品，要在 `unused_images` 里列出并**提醒用户哪些图片没用上**。
5. **`note.png` 是例外。** 模板自带的注释图标每本书都必带，始终打进 `OEBPS/Images/note.png`，保留原名和原始字节，不替换、不改名、不省略。只有源书或用户新内容实际使用脚注时才在页面里引用它。
6. **制作副封面就先问用户。** 无论源书有没有成品模板，只要要制作 `title.xhtml`，都必须先问用户：“是否采用模板样式、只替换文字内容？”用户明确不采用模板也要记录答复。成品模板常见的字段有书名、卷名/卷号、副标题、英文名或小标题、作者名、画师/插画师名；书中没有对应文案或不知道结构怎么填时，必须一项项问用户，不能编造、不能静默省略。采用模板时保留其标签结构、class、style 和 CSS，只替换文字。
7. **存放目录和文件名必须用户确认。** 最后生成前请用户给存放目录并确认命名选项；文件名由脚本给出后再请用户确认完整路径，之后才允许 `build`。不要沿用旧默认名、不要自己编成品路径。
8. **固定页面按内容认，不按源文件名认。** 页面写着“制作信息/制作人员”就是制作信息，输出固定 `Text/message.xhtml`；页面是“简介”就是简介，输出固定 `Text/summary.xhtml`。一本书通常各只有一个；有多个疑似页面时让用户选。内容只做原文重排，不改写、不删段。
10. **样式提议逐项确认，文字不动。** 日文原档只提供样式依据；支持的提议类型只有 `linebreak`（句中 `<br/>`）、`bold`（`span.bold`）、`superscript`（`sup`）、`uppercase`（`span.upper`，CSS 大写显示，原文仍保留大小写）。每个提议必须对应到确切中文正文位置、说明日文依据，并经用户逐项批准；不允许直接改稿或自动应用。ruby、纵中横 tcy、强调点等不属于这四种，不自动转嫁，不新增注释文字或翻译。
11. **图片角色先让用户确认。** 彩色图通常是彩页（写入 `illustrations`，一页一张 `illusN.xhtml`）；带“第几章”“标题”等字样的黑白图通常是文章之间的隔页（写入 `dividers`，单独生成 `DividerNNN.xhtml`，**绝不能合并进正文**）；其余才是正文插图或不用。拿不准必须问，不能凭文件名或位置替用户判断。
12. **正文页命名与空白（v10）。** `Section000.xhtml` 一般是序章、`Section001.xhtml` 一般是第一章，按正文顺序连续编号，最后一个通常是终章；确认报告里的章节。最终成品中 `style.css` 必须紧凑，无多余空行；所有 XHTML 任意两标签之间**只保留一个空行**（`\n\n`），不得出现三个或更多连续换行。压缩空白只裁掉标签外的多余空行/行尾空格，不改变标签、属性、文字内容或文字内部全半角空格。
13. **正文与后记的固定机械清洁（v8）。** 只对生成的 `Section*.xhtml` 正文与 `Postscript.xhtml`（不动 `Ebook.xhtml`、简介、制作信息等）执行，且不依赖用户口头同意：
    - 每个正文段落及后记段落开头的 `　`（U+3000）全部去掉；句子中间出现的 `　` 改为普通半角空格。装饰用的 `＊　＊　＊` 分隔符整块保留，不改符号、不改空格。
    - 正文与后记中用于排版的 `<span …>…</span>` 外层标签去掉，只保留标签里面的文字与已有内容，不丢弃也不改写文字。
    - 正文与后记出现全角数字 `０-９` 或全角拉丁字母 `Ａ-Ｚ`、`ａ-ｚ` 时逐个改为对应的半角 ASCII（例如 `１９３１`→`1931`、`ＢＡＣＣＡＮＯ`→`BACCANO`）；中文标点（如 `！`、`？`）保持原样。
    - 章节标题 `p.pius1` 之后的空行只保留排版要求的块间空白，不保留 `<p><br /></p>` 空行段。
    - 正文图片块之后若源文紧接着已有空行段（`<p><br /></p>`，含 `<br/>` 写法），不再自动补第二个空行；没有时才按模板补一个。章节末尾仍不补。
    - 这些清洁是机械的「只删空格/去外层 span/换半角字母数字/去重复空行」，不得顺手改错别字、润色、改写句子或增删内容；`verify` 也按同一规范核对文字保持。
14. **字体默认整份嵌入（v9）；简介/目录也做机械清洁。** 用户提供原字体并经确认槽位后，默认把完整原字体按槽位改名/复制进成品，不删字形、不要求 `fontTools`、不缺字拒绝。只有用户明确要求并传 `--subset-fonts` 时才子集化；缺字或失败把原始报错反馈用户。`summary.xhtml` 和 `contents.xhtml` 只对显示文字节点执行去掉段首全角空格、句内全角空格改半角、全角数字/拉丁字母改 ASCII（模板克隆的目录 class/style、标签、链接目标不变）。空行只清 `p.pius1` 后紧邻的空行段，**`biaoti2` 后的空行保持原样**。
15. **输出空白与无标题正文（v10）。** `build` 在打包前对所有页面执行 `compact_xhtml_markup`，对成品 `style.css` 执行 `compact_css`：前者把标签间多余空行压成恰好一个空行（`\n\n`），后者删除空行与行尾空白；源文字不被修改。正文 `Section*.xhtml` 的第一个正文块应该是 `p.pius1` 或 `biaoti2` 开头的小标题，`body` 后直接进入标题块，不插入凭空的 `<p><br /></p>` 空段。如果源书没有类似小标题的内容，**不得自行用章节名补标题，也不得合并段落**：必须先向用户说明哪一节缺少标题，问清是否允许用已确认的目录标题生成 `p.pius1` 并移除其后的空行段；收到真实回复后用 `confirm <plan> heading_fallback --user-said "<用户原话>"` 记录。用户不同意则不生成标题，保留原结构并继续按用户指定方案处理；`build` 缺少该确认会拒绝。

## 确认闸门（强制，先于任何编辑）

**`inspect-*` 成功、报告写好或用户最初给了输入/输出路径，都不是开始定案或构建的许可。** 报告和 `plan.json` 只是草案；确认闸门未通过就停下。

1. 运行 `inspect-epub` 或 `inspect-loose` 后，先读报告、打开候选图，整理出页面识别、图片角色、特典/后记与命名，以及“是否制作副封面、是否采用模板样式只换文字/模板中的英文名、副标题、书名、卷数、作者、画师等字段如何填”、字体槽位、是否有日文原档等待确认问题（其中日文原档在流程一开始就应先问）。**把清单发给用户（可用 `ask_user_question`）后立即结束本轮，等真实回复。**
2. 收到用户实际回复之前：**不得编辑 `plan.json`、`blocks/*.json` 或 `title_xhtml`；不得运行 `confirm`、`name --user-said`、`build`。** 只读检查可以做，但不能把自己的推荐、默认值或沉默当成回复。
3. 收到回复后，只记录用户实际回答过的事项；把用户原话逐字交给脚本：

   ```powershell
   python scripts/epub_restyle.py confirm "<work>/plan.json" pages images extras naming --user-said "<用户实际回复原话>"
   ```

   只答了部分事项就只传对应的项（可用项：`pages`、`images`、`extras`、`naming`）；其余保持 `null`，继续问并停下。**绝不能把你的提问、自己的建议、猜测或编造的“用户同意”写进 `--user-said`。** 用户明确授权你决定的事项，才把授权原话记录到对应项。若确认清单或 `build` 预检指出某一节没有源 `pius1`/`biaoti2` 标题，必须单独问“是否允许用该节目录标题生成小标题并移除后面空段”；得到真实回复后运行 `confirm "<work>/plan.json" heading_fallback --user-said "<用户原话>"`，不得静默生成或合并段落。
4. 页面/图片/特典确认后，再按回复修改 `plan.json`、制作副封面。`build` 缺少任何确认都会拒绝；不要手动改 `confirmations`、`output_confirmed` 或校验代码绕过，也不要把“已运行 `name --dir`”当作确认。
5. 文件名与路径是**再一次独立确认**：运行 `name --dir` 只是给候选。把 `FILENAME:`/`OUTPUT:` 原样发给用户后再次结束本轮；收到实际回复后才运行 `name --user-said "<用户实际回复原话>"`。改目录、命名选项或卷号后要重新预览、重新等回复。

## 随身文件

- `scripts/epub_restyle.py`：`inspect-epub`、`inspect-loose`、`confirm`、`name`、`build`、`verify`、`cleanup`，以及可选的 `japanese`、`inspect-japanese`、`style-edits`、`confirm-style`；另有 `use-template`、`template-title`、`template-font`。核心只用 Python 标准库。`build` 默认把用户提供的槽位字体的完整原文件嵌入成品（不调用 `pyftsubset`、不删字形、不需要 `fontTools`）；只有显式传 `--subset-fonts` 才做子集化，此时缺字、字体损坏或子集化失败会报原始错误并停止构建。
- `assets/style.css`：末带 `.upper` 的兜底模板（仅在没有成品模板 CSS 时使用）。普通书的新增样式写到 `extra_css`，构建时追加到成品副本。用成品卷作模板时，成品卷自己的全部 CSS 按 manifest/引用顺序合并到 `template_clone.css_file`，**这份模板 CSS 就是成品 `OEBPS/Styles/style.css` 的唯一基础**，不再叠内附加 `assets/style.css`；模板多 CSS 内部冲突按文件顺序后写优先（尽量以模板为准），本书 `extra_css` 最后追加。`assets/Images/note.png` 每本必带、原名原字节不改；源书或成品卷中其他用途不明的小图（如 `item.png`）逐项向用户确认是否保留。
- `assets/style.css` 在成品中会压缩成紧凑 CSS（去空行）；各生成 XHTML 会去掉标签间多余空行，只保留一个空行（`\n\n`）。
- `references/template.md`：成品页面、目录、脚注和副封面制作指南。
- `references/plan-schema.md`：`plan.json` 字段、散件 `blocks/*.json` 的格式。

以下命令都在“本 SKILL.md 所在目录”执行；核心只用 Python 3 标准库。默认不运行字体子集化，也不需要 `fontTools`；只有用户明确要求时给 `build` 加 `--subset-fonts`，此时需要 `fontTools` 提供 `pyftsubset`，失败或缺失就停止并把完整错误交给用户查看。`<work>` 是你为这本书新建的工作目录，建议放在当前工作区下，**不要写进源书文件、不要覆盖原始 EPUB**。

## 工作流

### 0. 定输入

| 用户给的是 | 用哪个命令 |
|---|---|
| 一本 EPUB（中文源书） | `inspect-epub` |
| 书名（+作者）、一份或多份 TXT、图片散件、字体 | `inspect-loose` |

散件模式至少要书名和正文文本；没有文本就不能成书，先向用户要，别自己补。缺作者可只在元数据留空，别称作者名。

```powershell
# 只有中文源 EPUB
python scripts/epub_restyle.py inspect-epub "<源书.epub>" --out "<work>"

# 散件（--text 可以给多个，按书页顺序；文本默认按大标题/小标题/段落拆）
python scripts/epub_restyle.py inspect-loose --title "<书名>" --author "<作者>" `
  --text "<正文1.txt>" "<正文2.txt>" --images "<图片文件夹>" --fonts "<字体文件夹>" `
  [--summary "<用户提供的简介>"] --out "<work>"
```

`inspect-*` 生成 `<work>/plan.json`、`<work>/report.md`，EPUB 模式还会拷出候选图到 `<work>/images/`。原始文件只读。脚本不会改用户的散件图片名，也不会把图片插进正文。

### 1. 看报告，一次问清待确认项，然后停下等回复

读 `<work>/report.md`、`<work>/plan.json` 与 `<work>/build-report.json`（若已构建过）。用图片查看工具**实际打开候选图**，不要凭文件名猜。然后一次性给用户一份确认清单并结束本轮（此步只读，不改 `plan.json`）。

清单第一项必须是：**“有没有日文原档？”** 向用户说明：如果有，会只按日文原档的**正文文章样式**对照（例如日文哪里换行/加粗/上标/大写），在中文对应位置给出逐项提议；不改任何中文文字、不翻译，所有更改都要用户确认，其他页不参与对照。若有，请用户给出日文原档的 EPUB 路径；若没有，就按无原档流程。用户的真实回答用 `japanese` 命令记录（见下方“日文原档正文样式对照”）。

其余确认项：

- **封面**：脚本候选（以及你的推荐，讲清是哪张图）；不正确就让用户指定。源书元数据里的封面可能是日文原版封面，而中文化封面在别的候选里。
- **彩页 / 彩插**：打开 `candidates.front_images` 等预览，彩色图通常是彩页，但必须让用户确认哪几张、什么顺序、哪些不要；确认后才写入 `illustrations`，按顺序生成 `illus1.xhtml`…（`co1.*`…）。脚本给的默认通常是空列表，不要默认全收。
- **章节隔页 / 正文插图 / 不用**：把报告“图片角色候选”的 `between_images`、`trailing_images`、`inline_images` 等逐类给用户看图确认。带“第几章”“标题”等信息的黑白图通常是**章节隔页**：写入 `dividers`（`{"source": "源图路径", "before_section": N}`），会单独生成 `DividerNNN.xhtml` 排在对应正文前，**不能合并进正文**。若这张隔页本身就写着该章标题、作为这一章的起始页，加 `"starts_chapter": true`，目录/NXC 的这一章就链接到 `DividerNNN.xhtml`；没标或普通分隔图不进目录（详见 `references/template.md`）。留在正文里的才填 `sections[].items`；不需要的就不填，未用的源图会进 `unused_images`。拿不准必须问用户，不能凭文件名或位置猜。
- **正文章节**：识别出的章节标题、顺序；有没有被漏掉或误认成别的页（`candidates.skipped`、未用的源页在 `verify` 里也会提示）。通常 `Section000.xhtml` 是序章、`Section001.xhtml` 是第一章，依此类推连续编号，最后一个通常是终章；按确认后的正文顺序生成。
- **制作信息**：页面标题/标签写着“制作信息/制作人员”就认作此页（`report.md` 会给出源文件），输出固定为 `message.xhtml`，**不要改名**。按用户给的样式：`<h4 class="illus1">制作信息</h4>`，正文各条放 `<div class="illus1 center">` 里的 `<p class="message">字段：内容</p>`；横线分隔用 `<p class="message center">…</p>`；后面的免责声明/阅读提示放 `<div class="em08 center">` 里的 `p.message`，红色警告保持红色；**链接保留为可点的 `<a href="…">…</a>` 标签**。原文文字、字段、顺序、链接 URL 不改；只套模板 class/分段。**不要把书名写进制作信息页**：源页若是书名等标题行，解析器会跳过标题块；若识别结果只有一行像书名的文字，`inspect` 会存成候选并要你向用户确认，不要自行当正文套模板。做法见 `references/template.md`。不要从参考成品抄。
- **简介 / 后记 / 特典**：页面写着“简介”就认作简介，脚本保留段落到 `summary.xhtml`（名称固定；正常一本书只有一个简介页，有多个就让用户选）；`dc:description` 只是回退，仍要用户确认。**如果没有简介，要提醒用户：原书可能把目录做成了图片（如 `contents-illus.xhtml`，类似彩页，单独成页；目录点击先跳这张图，再到文字 `contents.xhtml`）。** 用 `illustrations[].contents_nav=true` 标记该图；`text` 的 `contents.xhtml` 仍按确认的章节列表生成，不能编简介。后记/特典有没有、用户要不要、文字用什么也要确认，脚本没识别到不等于没有。
- **散件图片**（仅 loose）：把建议名发给用户，请**用户自己**在 `<work>/images/` 改名：封面 `cover.jpg`、彩页 `co1.jpg`…、章节隔页 `divider01.jpg`…、正文图 `001.jpg`…、小图 `item01.png`…；正文图/隔页的位置由用户指定。脚本不替用户改名，也不自动往正文塞图。模板的 `note.png` 是每本固定必带的注释图标，不用用户准备、改名或替换。
- **字体**：见下面“字体确认（由用户提供）”。先把当前需要的字体槽位和提示发给用户，等用户给字体；不要自动识别、选择或下载字体。
- **命名与存放目录**：见第 4 步；收尾时必须拿到用户的回答。

用户已明确授权你决定的项目可照办，并在交付说明里写出来；把用户的授权原话记到对应确认项，不能自行假设授权。收到回复后先按“确认闸门”运行 `confirm`，再继续。

#### 字体确认（由用户提供）

模板 CSS 通常需要 `OEBPS/Fonts/illus1.ttf`（除副封面外，目录、正文标题、简介、制作信息、后记等通用字体）和副封面用的 `title1.ttf`；封面里出现第二、第三种字形时依次用 `title2.ttf`、`title3.ttf`…；正文小标题等另有需求时再用 `illus2.ttf`、`illus3.ttf`…（由用户决定是否需要、用在哪）。以成品 CSS 的 `@font-face` 为准。**本技能不再自动识别或选择字体；要求用户自己提供原字体文件。** 可以提醒用户用 [LikeFont](https://www.likefont.com/) 识别字形、用[超级字体整合包 XZ](https://pan.acgrip.com/?dir=%E8%B6%85%E7%BA%A7%E5%AD%97%E4%BD%93%E6%95%B4%E5%90%88%E5%8C%85%20XZ) 查找，或让用户自己另行寻找；是否下载、授权和能否嵌入由用户决定。不得上传书稿、未公开图片或把系统字体当模板字体。

1. 将 `fonts_required_by_css` 列出的槽位、现有字体文件的 SHA-256/大小/证据、缺什么告诉用户，请用户把对应字体以槽位名放进 `<work>/fonts/`（如 `illus1.ttf`、`title1.ttf`、`title2.ttf`、`title3.ttf`、`illus2.ttf`、`illus3.ttf`），或告诉用户该槽位不需要。未得到用户确认的候选不得写入、下载或改成 `plan.fonts_dir` 的字体。模板卷带入的字体只是一份待用户确认的参考；不得静默当作用户选定字体。
2. 用户可按槽位名把原字体放进 `<work>/fonts/`（如 `illus1.ttf`、`title1.ttf`、`title2.ttf`、`title3.ttf`、`illus2.ttf`…）；文件名对不上时可先征得用户同意后把**工作副本**改名为对应槽位名，原文件不动。`build` 默认把用户提供的每个槽位字体**整份原样嵌入**成品对应路径，不删字形、不调用 `pyftsubset`、不检查缺字、不因缺 `fontTools` 失败；原字体与用户原文件字节相同。只有用户明确要求精简时才加 `--subset-fonts`，此时才会按该字体实际用到的字符子集化，缺字/字体损坏/子集失败时停止并把具体字体、字符、原始错误交用户查看，不得改正文迁就。
5. 构建报告里的 `fonts_required_by_css`、`font_classes_added`、`font_warnings`、`font_subsetting`、`fonts_embedded` 要核对：确认新增的 `titleN`/`illusN` 槽位都来自用户，额外字体类实际被副封面/用户指定位置引用；`font_classes_added` 只证明 CSS 类已添加，不会自动把 `illus2.ttf` 套到某段文字上，使用位置需你按用户确认写进 `title_xhtml`/`extra_css`/模板。默认 `font_subsetting.mode="full"`、`enabled=false`、`kept_full` 是正常的：表示完整原字体嵌入，报告 `fonts_embedded` 的字节数与 SHA-256 应与用户原字体一致。只有显式 `--subset-fonts` 才看 `subsetted`/`characters_by_font`/`missing_chars`；出现错误或非零退出时必须把具体字体、字符和原始错误反馈给用户。

#### 日文原档正文样式对照（可选，默认不读）

1. 进入确认清单时先问用户有没有日文原档。用 `japanese <plan> --user-said "<用户实际回答>"` 记录；若用户说有并给出路径，再加 `--path "<日文原档.epub>"`。`--user-said` 必须是真实回答，不能编造。通用 `confirm` 不接受 `japanese` 主题。
2. 有原档时运行：

   ```powershell
   python scripts/epub_restyle.py inspect-japanese "<work>/plan.json"
   ```

   它只扫描日文原档的正文文章页并写 `<work>/japanese-signals.json`、`<work>/japanese-report.md`；不比较封面、标题副封面、彩插、目录、后记/特典/制作信息，也不翻译。报告会列显式换行 `<br>`、加粗 `<b>/<strong>`、上标 `<sup>`、大写样式（CSS `text-transform:uppercase` 或大写 class），并单独列出 `ruby`、`tcy`、`emphasis` 等日文专有标记为“不自动转嫁”。独立空段落 `<p><br/></p>` 是段落留白，报告只计数，不当作句中换行候选。没有日文原档时记录 `none`，不要读取日文原档。
3. **从证据到提议**：读日文报告，只按语义位置把日文证据对应到中文 flattened 后的正文段落，写 `<work>/style-edits.json`，再运行：

   ```powershell
   python scripts/epub_restyle.py style-edits "<work>/plan.json" "<work>/style-edits.json"
   ```

   每条提议必须有 `section`（0 起，按非 omit 的 sections 计）、`block`（0 起，含标题/图片/空白块在内的展开块索引）、`type`（`linebreak`、`bold`、`superscript`、`uppercase`）、`reason`、非空 `ja_ref`。`linebreak` 用 `offset`（中文段落中插入 `<br/>` 的字符位置，0 < offset < 该段文字长度）；其余用 `start`/`end`（Python 切片，选中该段纯文字中的片段）。目标必须是纯 `para` 且该段原本没有行内标记；不支持改标题、图片或脚注。宁缺毋滥：定位不到、日文 ruby/纵中横/强调点等不在支持类型内的，跳过并告诉用户，不要猜或翻译。
4. `style-edits` 只把提议写进 plan 的 `japanese.edits`（每项有 `E001` 等编号和待确认状态），**不改变书稿**。然后向用户逐项展示：原中文短句、提议后中文样式、对应日文依据、改后效果；必须征得用户真实同意才能记录。用户可只批准部分。
5. 用户回复后逐项运行：

   ```powershell
   python scripts/epub_restyle.py confirm-style "<work>/plan.json" E001 E002 --decision approve --user-said "<用户实际回复原话>"
   ```

   不同意的逐项用 `--decision reject` 记录，或对全部待确认项用编号 `all`；每条记录包含提议指纹和用户原话。不得替用户确认。重新运行 `style-edits` 会替换全部提议并使旧确认失效；有任何待确认项时 `build` 拒绝。
6. 只有全部已批准项才会在 `build` 时应用到**展开后的中文正文块**：`linebreak` 插 `<br/>`，`bold` 用 `<span class="bold">…</span>`，`superscript` 用 `<sup>…</sup>`，`uppercase` 用 `<span class="upper">…</span>`（CSS 仅视觉大写，原文大小写不变）。不新增或改写任何文字，不翻译，不新增脚注/注释正文；`verify` 必须通过文字保持检查。构建后核对 `build-report.json` 的 `style_edits_applied`/`style_edits_rejected` 与报告，确认只应用了批准项、没有任何未经确认的改动。

### 2. 写 `<work>/plan.json`

按确认结果改这些常用字段（完整说明见 `references/plan-schema.md`）：

| 字段 | 可写内容 |
|---|---|
| `cover` | EPUB：候选源路径（如 `OEBPS/Images/227019.jpg`）；或 `"omit"`。loose：保持 `"auto"`，按 `cover.*` 找；或写已改名图片的文件名。 |
| `illustrations` | 有序源路径数组（EPUB）或已改名文件名数组（loose，`"auto"` 按 `coN.*` 排序）。`[]` = 不要彩插页。 |
| `sections` | 保留检查出的 `items`/`blocks_file` 与顺序；不要改正文。仅当用户确认可删时给某项加 `"omit": true`。 |
| `dividers` | 用户确认为**章节隔页**的源图数组：`[{"source": "OEBPS/Images/break.jpg", "before_section": 1, "starts_chapter": true}]`。`before_section` 是插在第几个实际生成的 Section 之前（从 0 起）；每项单独生成 `DividerNNN.xhtml`，不并入正文。`starts_chapter: true` 时该章的目录/NXC 从这张隔页开始；不写（false）则隔页不进目录。 |
| `message` | 源制作信息页通常已自动填入 `{"items": [{"type": "text", "source": "OEBPS/Text/xxx.xhtml"}]}`（原文套模板，不改字，保留 `<a>`）；也可用用户给的字段形式 `{"作者": "…", "插画": "…"}`；`"omit"` 不要此页；`{}` 是待填空白页。 |
| `summary` | 通常保留自动填入的 `{"text": "…", "source": "OEBPS/Text/xxx.xhtml"}`（源简介页段落或回退的 dc:description 原文）；`"blank"` 是待填空页；`"omit"` 不要此页。 |
| `postscript` | `{"title": "后记", "items": [{"type": "text", "source": "OEBPS/Text/xxx.xhtml"}]}`（loose 用 `"blocks_file"`）；`"omit"` 不要此页。默认 `null` 是脚本未识别，不是没有。 |
| `ebook` | 特典；格式同 `postscript`；`null`/`"omit"` = 不生成。不要因为参考成品有特典就假设源书有。 |
| `items` | 额外小图：EPUB 为 `[{"source": "OEBPS/Images/x.png", "name": "item01.png"}]`；loose 中图片留在 `<work>/images/` 即可。 |
| `fonts_dir` | 指向 `<work>/fonts`。只自动打包这里的字体文件。 |
| `extra_css`（别名 `title_css`） | 本书追加的样式文件路径（相对 `plan.json` 或绝对路径）。副封面需要的特殊排版/新增 `@font-face` 写在这个文件，`build` 把它追加到成品 `OEBPS/Styles/style.css` 末尾。skill 自带的 `assets/style.css` 是参考样式加 `.upper` 规则、构建时只读不改。用 `use-template` 合并成品卷样式时，模板 CSS 写入 `template_clone.css_file`/`css_sources`，普通 `extra_css` 仍在其后追加。 |
| `title_xhtml` | 做好的副封面 XHTML 路径；`"omit"` 才是不要副封面页。页面只能用 class，不能用 inline `style=` 或 `<style>`。 |
| `metadata` | `title`/`creator`/`language`/`subjects`/`rights` 会在输出时由已确认的 `naming` 补齐（`title` 加卷号、作者取 `naming.author`、语言 `zh-CN`、分类 `轻小说`、版权行 `制作者：DSH`）；源书的 `publisher`/`identifier`/`date`/`description`/`source` 等保留。不要手填与用户确认相反的元数据。 |

正文中的这些情况由 build 机械处理，**不需要也不应手改正文**：

- **星号/符号分隔**：源书段落本身是 `＊　＊　＊`（或识别出的星号类分隔）→ 转成 `p.biaoti1`，并在前后各留一个 `<p><br /></p>`；单段普通文字 `……` 等不会误套。
- **正文插图**：实际插在段落之间的图片转成 `<div class="illus duokan-image-single"><img alt="NNN" src="../Images/NNN.jpg"/></div>`，按顺序命名。图片后面还有内容时加一个 `<p><br /></p>` 空行块；**在正文最底部时后面不补**。图片块独占一个块级位置。
- **已存在的脚注**：源 XHTML 的 `epub:type="noteref"` + `epub:type="footnote"`（或已识别的注释标记）转成模板的 `a.duokan-footnote` + `sup > img.footnote(src="../Images/note.png")` + `aside[epub:type=footnote] > ol.duokan-footnote-content > li.duokan-footnote-item`。一页多个脚注各自编号 `note1/note2/…`、`note_ref1/…`；同一 note 被多次引用时每个引用锚点仍须唯一 id。正文内保留原注释文字（可用 `<em>` 等语法），不翻译不新写。缺定义/找不到引用时不要猜，问用户或修映射。源书没有脚注就绝不新增。

例（EPUB 模式，保留源书正文，换一张中文封面、加两张彩插、填制作信息）：

```json
"cover": "OEBPS/Images/227019.jpg",
"illustrations": ["OEBPS/Images/227021.jpg", "OEBPS/Images/227022.jpg"],
"message": {"作者": "……", "插画": "……", "翻译": "……"}
```

**后记/特典要从源书继承时，先确认对应源文件**（`report.md` 的 `toc`、源 OPF spine 里看）。若它本来是独立章节被分进了 `sections`，把它从 `sections` 删出并放入 `postscript`/`ebook` 的 `items`，这是用户确认的结构调整；正文内容仍原样搬运。

**散件往正文插图**：用户改好名并指明确切位置后，Agent 在对应 `<work>/blocks/*.json` 的段落间插入 `{"kind": "image", "src": "001.jpg"}`。不改任何文字块。**只有这一步才写 `kind:"image"`；不要自动插。**

### 3. 做副封面 `<work>/title.xhtml`（先确认）

**无论有没有成品模板，制作副封面之前都必须先问用户是否采用模板样式、只替换文字内容。** 若有成品模板，按“用成品卷做模板”一节用 `use-template` 带入其 title 结构与样式，先预览候选替换再请用户确认真实文字。若采用模板或另做 title，要先逐项确认模板中出现的字段：书名、卷号/卷名、副标题、英文名/小标题、作者名、插画/画师名等；成品模板里某个字段没有对应新书文字时，**问用户该项写什么、留空还是删除**，不能编造、不能擅自保留上一卷的文字。未采用模板的自制页也须先问过并记录真实回复，再写 XHTML（class-only；禁止 inline `style="..."` 或 `<style>`）；用 `template-title <plan> --value template|custom --user-said "<原话>"` 记录。只有用户明确不要副封面才写 `"omit"`；此时问过用户的记录仍要保留。

### 4. 确认成品文件名与存放目录（`build` 的前置门槛）

收尾时（版面内容和特典页已经确认、准备生成之前）向用户确认这些项：

1. **存放目录**：成品的 `.epub` 放到哪个文件夹？必须让用户明确给出路径，不要擅自用桌面、工作目录或旧默认路径。目录可以尚不存在，`build` 会按用户给的路径创建。
2. **版本来源**：`日翻` 还是 `台版`？
3. **字形**：`简` 还是 `繁`？
4. **是否标 `[自制]`**：是的话 `~` 后的来源标签写什么（例如 `天使`）？不标则 `self_made: false`、`label: ""`。
5. **是否追加特典**：`naming.bonus` 只表示是否加 `[追加特典]` 后缀，必须与 `plan.ebook` 是否真的存在特典页一致。没有特典文字却想要这个后缀时，不能编造特典来凑；请用户提供特典或改回否。

作者、书名、卷号沿用或修正 `inspect-*` 预填的 `plan.json["naming"]`（卷号用两位数字，如 `03`；无卷号写 `00`）。把用户的回答写进 `naming`：`author`、`title`、`volume`、`edition`（只能是 `日翻`/`台版`）、`script`（只能是 `简`/`繁`）、`self_made`、`label`、`bonus`。**文件名不要手写**，由脚本拼：

- 非自制：`[作者] 作品名 00 [简] (日翻)` 或 `[作者] 作品名 00 [简] (台版)`
- 追加特典：在上面的 `(...)` 后加 ` [追加特典]`
- 自制：`[作者] 作品名 00 [自制] [简] (日翻~天使)`（台版同理）
- 最后统一追加 ` -DSH制作.epub`（注意前面有一个空格）

先用脚本按 `naming` 生成待确认的完整路径（此时还不打包、`output_confirmed` 仍为否）：

```powershell
python scripts/epub_restyle.py name "<work>/plan.json" --dir "<用户指定的存放目录>"
```

把输出里的 `FILENAME:` 和 `OUTPUT:` 原样发给用户请其确认或修改，然后**结束本轮等用户实际回复**。**只有收到确认之后**，才运行（不要再传 `--dir`）：

```powershell
python scripts/epub_restyle.py name "<work>/plan.json" --user-said "<用户实际回复原话>"
```

改任何命名项或存放目录后都要重新运行 `name --dir ...` 并再次请用户确认。`--user-said` 必须是你真实收到的用户回复原话，不是你自己编的“确认”；脚本会记下这句话并核对预览路径没有变化。不要手改 `confirmations`、`output_confirmed` 或 `output_confirmation`。未确认、记录缺失、`output` 与 `naming` 拼出的结果不一致，或 `naming.bonus` 与是否真的有 `Ebook.xhtml` 不一致时，`build` 会打印 `BUILD REFUSED: ...` 并失败；这不是可以绕过的提醒。

页面/图片/特典/命名选项也要先按“确认闸门”用 `confirm` 记录用户对每一类的真实回复。分两次确认是故意的：一次确认内容与命名选项，另一次确认脚本生成后的完整路径。

### 5. 构建 + 必做验证

```powershell
python scripts/epub_restyle.py build "<work>/plan.json"
python scripts/epub_restyle.py verify "<work>/plan.json"
```

`build` 打印 `BUILD OK` 和成品路径；读 `<work>/build-report.json` 的 `blank_pages`、`fonts_missing`、`font_warnings`、`packaged_images`、`unused_images`、`dividers`、`font_subsetting`、`fonts_required_by_css`、`font_classes_added`、`metadata`、`style_edits_applied`、`style_edits_rejected`、`notes`。除固定的模板 `note.png` 外，只打包最终页面实际引用到的源书/用户图片；`note.png` 每本都在 `OEBPS/Images/note.png`，保持原名和原始字节。没被用到的图片在 `unused_images` 和终端 `UNUSED IMAGES` 中，**交付时必须明确告诉用户哪些图片没被用上（没进成品）**。

- `verify` 必须打印 **`VERIFY: PASS`**（退出码 0）才算通过。它检查 EPUB 容器、OPF/spine/内部链接、正文与脚注文字一致性、脚注引用/回链、固定 `note.png`、隔页是否独立存在及顺序、源图片字节和字体引用；经批准样式只比较去掉样式标记后的可见文字、另查脚注定义文字。v4/v5 的目录起始隔页、`extra_css`、模板克隆的 `contents.xhtml` class/style 与链接、多个 `titleN`/`illusN` 字体、元数据同步、字体子集化、日文样式确认记录等要核对下面的 build-report 与成品（本 skill 的 `tests/test_smoke.py` 对这些有独立断言）；`VERIFY: PASS` 不等于这些全部合格。
- check `dividers[].starts_chapter`：报告会显示哪些隔页是章节起始页；确认成品的 `contents.xhtml` 和 `toc.ncx` 中对应章节链接到 `DividerNNN.xhtml`（而不是后面的 `SectionNNN.xhtml`）。未标记的隔页不进目录。
- check `font_subsetting`：默认 `mode="full"`、`enabled=false`，每个字体应出现在 `kept_full` 或 `fonts_embedded` 中且字节/SHA-256 与用户原文件一致——这是 v9 的正常成功状态，不是失败。只有传了 `--subset-fonts` 才要求 `subsetted` 有每个字体与原/新字节数/`characters_by_font`，此时 `missing_chars`/`errors`/无分配字符才是失败并把原始错误交用户。`font_warnings`、CJK 标题被识别为 `illus1` 等情况也要核对报告。
- `WARNINGS` 要逐条看：未用的源文本页可能意味着漏了章节；non-source 图片可能意味着映射错。不要把警告静默丢掉。
- `blank_pages` 里的页不算完成：用户给了内容就填入/指定源文件后重建；用户确认没有这页就设为 `"omit"`；然后重建、复验。只有用户明确说“先留空”才可以留下骨架。
- 缺字体或缺 `title.xhtml` 都不算完成目标样式；向用户要或经确认获取字体、做副封面，不能把“能打开”说成“按模板做好”。

### 6. 交付说明

最后必须把做好的书以 `.epub` 文件交付：`build` 产出的成品路径就是 `<work>/plan.json` 的 `output`（由 `name` 按用户确认的命名和存放目录生成，文件名以 ` -DSH制作.epub` 结尾；EPUB 容器，ZIP 内 `mimetype` 为第一项且不压缩）。交付前确认该文件存在、`verify` 打印 `VERIFY: PASS`。不要把解包后的 XHTML 文件夹、测试页或空白骨架当成正式书交付。

给出成品 `.epub` 的路径；列出实际生成的页面/彩插/封面、被 `omit` 或仍为空白的页、用户提供的字体与嵌入结果（是否完整嵌入或显式执行了子集化）、哪些章节目录从隔页开始、未用的源文本页、`unused_images`（明确提醒哪些图片没被用上、没打进成品），以及 `verify` 的结果与源文本比对结论。不要在没有字体证据时声称“字体就是某款”。

### 7. 交付后必须询问是否清理工作目录

制作或修改 EPUB 完成并通过 `verify` 后，必须执行以下清理确认流程，不得省略、不得把询问合并到其他问题里，也不得先删除再问：

1. **生成清单。** 在工作目录运行：

   ```powershell
   python scripts/epub_restyle.py cleanup "<work>/plan.json" --dry-run
   ```

   脚本会输出 `CLEANUP DRY RUN`、`CLEANUP IMPACT` 和 `FILES TO DELETE (N):`。其中每一行都是将要删除的文件的完整绝对路径。
2. **把三项信息一起发给用户。** 把 `CLEANUP IMPACT` 的影响说明原文、`FILES TO DELETE (N):` 及**其后逐个列出的全部文件路径**一起发给用户，并明确问：“是否删除以上列出的全部临时文件？”影响至少包括：删除后无法回溯本工作目录里的中间产物（`plan.json`、`blocks`、候选图、报告、临时字体/CSS 等），以后如需改版或重建必须重新 `inspect`、重新生成；已交付的成品 EPUB、原书、用户原字体和其他目录不受影响。**不得只报文件数量、总大小或目录名。**
3. **停下等回复。** 发出清单后结束本轮，等待用户真实回复；不得自行代表用户同意，也不得在未回复时删除。
4. **按回复执行。**
   - 用户明确**同意**删除清单中的全部文件：把用户原话作为 `--user-said` 交给脚本，由脚本校验并删除整个工作目录：

     ```powershell
     python scripts/epub_restyle.py cleanup "<work>/plan.json" --user-said "<用户实际同意删除的原话>"
     ```

   - 用户**不同意**、只同意保留部分，或回复意思不明确：**不删除任何文件**，保留清单中的所有内容。部分同意如何处理应由用户明确说明；未明确前按“不删除”处理。

`inspect-*` 会在工作目录写 `.epub-maker-workdir.json`，`verify` 会写 `verify-report.json`（`status`、成品绝对路径、SHA-256、字节数）。`cleanup` 只删 `inspect-*` 标记过的工作目录，拒绝未标记目录、成品位于目录内、`verify-report.json` 非 `PASS`、成品路径或 SHA-256 与验证记录不符的情况；删除时必须有真实的 `--user-said`。它只删除工作目录，保留原书、成品 EPUB、用户原字体和其他目录。删除前核对 `CLEANUP TARGET` 就是用户同意删除的绝对路径；不得用其他命令删除未获同意的文件。

## 不要做的事

- 不擅自读取/对照日文原版。只有用户明确给出日文原档路径后，才可用 `inspect-japanese` 读取其正文样式证据；不翻译，不自动新增源书没有的脚注、注释文字、上标、大写、换行或 ruby。任何样式提议都须匹配确切中文原文并被用户逐项确认，构建只应用已批准项。
- 不为了省事改写 skill 资源；有成品模板 CSS 时不再让 `assets/style.css` 覆盖它，本书新增样式只写 `extra_css` 并追加到成品副本。不为了让构建通过而修改校验器或源文。
- 不把用户书稿或未公开图片上传到外部服务；不自动联网识别、下载或安装字体，应让用户自己提供原字体并遵守授权。
- 不把临时草稿、`test-work`、`_epub_work` 当成交付物；交付的是成品 EPUB 和这本 skill 本身。

## 用成品卷做模板（沿用旧卷的样式）

用户说“这本没有排版、用我做好那本的样式”时，不要只把它当普通源书：**成品 EPUB 是样式模板，新书是内容来源**。成品可能是《书名 1》《书名 2》，而手上没排版的稿是《书名 3》；绝不能照抄成品书的卷号、标题、制作信息或简介。

1. 先按上述流程对新中文书运行 `inspect-epub ... --out <work>` 并完成页面/图片/日文原档询问。
2. 再导入成品模板：`python scripts/epub_restyle.py use-template "<work>/plan.json" "<成品.epub>"`。它带入模板全部 CSS 的合并副本、title 与 contents 壳子及候选替换，生成 `template-report.md`。成品书的 `contents.xhtml` 会**保留原标签、class、style 和内嵌标记**，只替换为新书的目录文字和章节链接；空模板不覆盖新书自动生成的目录。多个模板 CSS 按 manifest/引用顺序合并；**成品只采用模板 CSS，不再叠加内置 `assets/style.css`**；模板内部冲突按合并顺序后写生效，本书 `extra_css` 最后追加。报告里的 `template_css.sources`/`css_sources`、`css_file`、`contents_template` 都要核对。旧标题/目录文字只做候选替换；成品的 title 常把每个字拆进不同 `<span>`，整串匹配不命中时用 `use-template ... --replace "旧字=新字"`（可重复，只改可见文字，不改标签/class/style/CSS），最后必须确认 title 字段的新卷文字全部正确。正文、简介、制作信息、彩页/隔页、命名仍来自新书并须用户确认。
3. 字体：**不再自动识别或选择字体，必须让用户自己提供字体文件。** 模板卷带入的字体可作为给用户看的参考，但通常缺新卷的字形；任何槽位（`title1.ttf`、`title2.ttf`、`title3.ttf`…；`illus1.ttf` 用于副封面外；`illus2.ttf`、`illus3.ttf`…用于小标题等，是否要、用哪个、用在哪由用户说）都要由用户确认/提供，并把字体文件放进 `<work>/fonts/`（经用户同意可把工作副本改名为槽位名）。**v9 起默认整份嵌入用户原字体**，不删字形、不做缺字检查、不需要 `fontTools`；只在用户明确要求时加 `--subset-fonts` 才按实际用字子集化，出现缺字/失败要把原始报错反馈给用户；不要为了凑字改正文。
4. 写入用户实际确认：`title_mode` 必须从用户真实回复记录（`use-template --title-mode template` 或在详细确认后 `template-title <plan> --value template --user-said "<原话>"`；用户不要模板也要记录 custom/omit），并且必须逐项问清模板 title 里的书名、卷号、副标题、英文名、作者、画师等字段；`template-font <plan> --value user-provided --user-said "<原话>"`。二者缺失时 `build` 会拒绝。成品里的非页模板小图（如 `item.png`、`note.png`）以及新书源里没被标准页面引用的其他图片，脚本在 `extra_images` 列出，每个都要问用户是否保留；在 `plan.json` 的 `extra_images` 逐项填 `{"source": "...", "keep": true, "name": "item.png"}` 或 `{"source": "...", "keep": false}`；任一 `keep` 为 `null` 时 `build` 拒绝。每个新卷（《书名 3》《书名 4》…）都要独立确认，不得沿用旧卷内容。
5. 之后照常 `confirm`、`japanese`、`name`、`build`、`verify`。**只替换文字/链接，不把旧卷内容留进新书**；交付前核对封面、title、contents、toc.ncx、message、summary、正文标题均为新卷内容，且 `verify` 打印 `VERIFY: PASS`。

多卷时每卷重复：成品 EPUB 只作模板；新卷源书独立检查；绝不把旧卷的制作信息、简介、插图当成新卷内容。正文样式若需要日文原档对照，另按 v4 的可选流程逐项确认。

## 配套 Skill：简繁转换

需要把已有中文 EPUB 转为繁体、简体或台湾/香港用字时，使用独立的 `epub-maker-convert` skill。它只通过 OpenCC 转换书里呈现给读者的文字；保留原版式、图片、字体、目录链接，不翻译不润色，不覆盖原书。它不代替本 skill 的模板重排：需要模板时先用本 skill 生成成品并通过 `verify`，再把成品的新副本交给 `epub-maker-convert`。常用配置为 `s2t`/`t2s`/`s2tw`/`s2twp`/`s2hk`；`s2twp`/`tw2sp` 会同时转换地区用词，应事先向用户说明。
