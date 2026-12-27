# epub-maker 详细工作流（分）

> 下列路径相对技能根目录。每次从第 1 步依次执行；需要暂停的步骤必须等用户回复。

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

**首次确认展示（v17）**：若 `<work>/qa-previews/` 存在，第一条确认消息里要把其中**每一张拼图作为可见图片**逐张发给用户（不是只写文件夹路径），为每张标注文件名、对应源图/候选编号/页面及要确认的问题；本次后新增或改动的拼图也要在下条消息展示。全部待确认问题用**纯文字编号**写出（可给文字选项），不要用 `ask_user_question` 等选项式控件；发出后结束本轮，等用户真实文字回复。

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

见 [`fonts.md`](fonts.md)：先问用户原字体，再由用户确认槽位；默认整份嵌入，不自动选字体、不自动子集化。

#### 日文原档正文样式对照（可选，默认不读）

见 [`japanese-style.md`](japanese-style.md)：只对照正文样式，每一处拟改都须逐项确认。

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
| `metadata` | `title`/`creator`/`language`/`subjects`/`rights` 会在输出时由已确认的 `naming` 补齐（`title` 加卷号、作者取 `naming.author`、语言按简繁 `zh-CN`/`zh-TW`、分类 `轻小说`、版权行 `制作者：DSH`）；`publisher` 必须单独向用户确认（有模板时问是否沿用模板）；`identifier`/`date`/`description`/`source` 等保留。不要手填与用户确认相反的元数据。 |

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

见 [`cleanup.md`](cleanup.md)：先说明影响并只给出工作目录通配符，等待真实回复后才可删除。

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

## v12 命名、元数据与末尾隔页

1. 向用户确认作者、大标题、数字/罗马序号、小标题（若有）、简/繁、台版/日翻、是否自制、是否追加特典。
2. 文件名为 `[作者] 大标题 序号 小标题 [自制] [简/繁] (台版/日翻) -DSH制作.epub`；无小标题时省掉小标题；仅 `bonus: true` 追加 `[追加特典]`；不再拼 `~label`。数字序号在文件名/OPF/NCX/目录至少两位，title 副封面上的卷号不补零，罗马序号原样。
3. `publisher` 必问：有模板时先告知模板中的出版社并问是否沿用，回复后运行 `confirm "<work>/plan.json" publisher --user-said "<用户原话>"`。
4. 隔页编号从 000 开始并跟随下面的 Section：第 0 个 Section 前为 `Divider000.xhtml`，第 1 个前为 `Divider001.xhtml`；文末隔页无后继编号，先问命名再运行 `confirm "<work>/plan.json" trailing_divider_naming --user-said "<用户原话>"`。
5. 正文与后记的 `<p>` 开头按 v13 只去最多两个 `　`，更多缩进、段首半角空格、句中/句尾 `　` 保留；自动小标题先查本节开头是否已有同文字段落，有则只替换该段为唯一 `p.pius1`。

## 配套 Skill：简繁转换

需要把已有中文 EPUB 转为繁体、简体或台湾/香港用字时，使用独立的 `epub-maker-convert` skill。它只通过 OpenCC 转换书里呈现给读者的文字；保留原版式、图片、字体、目录链接，不翻译不润色，不覆盖原书。它不代替本 skill 的模板重排：需要模板时先用本 skill 生成成品并通过 `verify`，再把成品的新副本交给 `epub-maker-convert`。常用配置为 `s2t`/`t2s`/`s2tw`/`s2twp`/`s2hk`；`s2twp`/`tw2sp` 会同时转换地区用词，应事先向用户说明。

## v16 隔页命名、多目录图、CSS 拆分

1. **所有 `starts_chapter:false` 的隔页**（正文前、中、文末）都要逐张提问：位置（`before_section`）、`image_name`（如 `map.jpg`）、`file`（如 `Map.xhtml`），不能套用默认 `DividerNNN.xhtml`。收到回复用 `confirm-divider` 记录，`build` 校验记录与当前值一致和文件名不冲突。`starts_chapter:true` 仍按后续 Section 自动编号。
2. **目录图**：多张候选要问是否都分别成页、顺序；同意后 `contents_nav:true` 的多张按顺序生成 `contents-illus001.xhtml`、`002`……，全部连续排在 `contents.xhtml` 前，NCX/guide 目录入口指向第一张。单张仍为 `contents-illus.xhtml`；不要擅自把普通彩页设成目录图。
3. **CSS**：模板普通 CSS 合并进基础 `style.css`，模板 `style-extra.css` 单独保留；模板两者都有时先 `template-css` 问是否保留 style.css / style-extra.css 内容。本书新增样式去重后写成品 `style-extra.css`，基础 `style.css` 顶部用 `@import url("style-extra.css");` 导入。无新增不建文件。模板原 EPUB 不修改。

## v18：实体与正文插图上方的空行

- 成品内所有 `&` 与全角 `＆` 都以 `&amp;` 输出，XML 解析后的显示文字为半角 `&`；原有合法实体不重复转义。
- 仅正文内嵌图片块上方不得保留 `<p><br /></p>` 空行段（多个连续也清除）；独立图片页不受影响，图片下方规则不变。

