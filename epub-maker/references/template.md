# 模板结构、类名和副封面

`epub_restyle.py build` 生成的就是下面这套结构，不需要手工写 `content.opf`、`toc.ncx` 或目录页。

## 成品目录

```
mimetype                       ← 第一项、不压缩，application/epub+zip
META-INF/container.xml
OEBPS/
  content.opf                  ← 元数据、manifest、spine；EPUB2 风格以兼容旧阅读器
  toc.ncx                      ← 层级目录
Styles/style.css             ← 有成品模板时只用模板多 CSS 合并结果（模板内部后写优先）；无成品模板时用内置兜底 CSS；最后追加 extra_css
  Fonts/                       ← 用户提供的字体（v9 默认整份嵌入；仅显式 --subset-fonts 才子集化）
  Images/cover.*  co1.* …      ← 成品页面实际用到的封面、彩页
  Images/divider01.* …         ← 用户确认的章节隔页原图
  Images/001.* 002.* …         ← 实际用到的正文插图（EPUB 源按顺序编号）
  Images/note.png              ← 模板固定注释图标：每本必带，模板原名、原始字节，不替换不删除
  Text/cover.xhtml             ← 封面图页
  Text/title.xhtml             ← 副封面（必做，见下）
  Text/message.xhtml           ← 制作信息
  Text/summary.xhtml           ← 简介
  Text/illus1.xhtml …           ← 彩插，一页一张
Text/contents.xhtml          ← 目录页（Contents + 章节链接）
Text/contents-illus.xhtml    ← 可选的目录图（确认目录是图片时；目录入口先到这里再进入文字目录）
  Text/Divider000.xhtml …       ← 用户确认的章节隔页（从 Divider000 起），独立成页，不并入正文或目录
  Text/Section000.xhtml …       ← 正文；文件名从 000 起
  Text/Postscript.xhtml        ← 后记
  Text/Ebook.xhtml             ← 特典（可选）
```

- 书脊顺序：cover → title → message → summary → illus1…N → contents → 正文区（按 `dividers[].before_section` 在对应 Section 前插入独立且同号的 Divider000…，然后是 Section000…）→ Postscript → Ebook（后两者存在时）。隔页绝不能合并进正文。
- **除固定的模板 `note.png` 外，只打包成品页面实际引用到的图片。** 封面、彩页、章节隔页、正文插图、`title.xhtml` 引用的 `../Images/...` 才计入；源书里没被用到的图、`items` 里没被页面引用的图、散件目录里没有被引用的图都不会写进成品。它们列在 `<work>/build-report.json` 的 `unused_images`（终端也会打印 `UNUSED IMAGES`），交付时必须告诉用户哪些图片没用上；`packaged_images` 是实际打包清单。`OEBPS/Images/note.png` 是例外：**每本书都必带**，由 skill 原样复制模板的 `note.png`，保持文件名和字节不变，不替换、不删除。不要为了“都用上”而往正文里硬塞图片。
- 目录列出所有实际生成的正文 Section 与 Postscript/Ebook；`contents.xhtml` 列出正文 Section 与后记（与参考成品一致，不列特典）。`dividers[].starts_chapter: true` 的隔页是某一章的开头：该章的 `toc.ncx` navPoint 和 `contents.xhtml` 条目链接到 `DividerNNN.xhtml`（标题仍用对应 Section 的标题）；未标 `starts_chapter` 的隔页不进 toc.ncx/目录页，仍单独成页。若用户确认原书目录是一张图，把该图作为 `illustrations` 的一项并加 `"contents_nav": true`：生成独立页 `contents-illus.xhtml`，`toc.ncx` 的「目录」先指向它，页内的目录链接再进入文字 `contents.xhtml`。没有简介时必须提醒用户目录可能是图片，但不得把普通彩页或简介空白当成目录图确认。
- `title`、`message`、`summary`、`Section*`、`Postscript`、`Ebook` 可用 `"omit"`（或散件里的对应设置）去掉；cover、illus 为空的处理见 `references/plan-schema.md`。
- `build` 按已确认的 `naming` 补齐输出元数据：`title = 大标题 序号 小标题`（无小标题为 `大标题 序号`）、`creator = creators[0] = naming.author`、`language = "zh-TW"`（繁）/`"zh-CN"`（简）、`publisher` 必须经用户确认（有模板先问是否沿用）、`subjects = ["轻小说"]`、`rights = "制作者：DSH"`；源书的 `identifier`、`date`、`publisher`、`description`、`source` 等保留。别凭空改作者/语言。

## 页面 XHTML 约定

所有页面都是同一副骨架（`build` 会生成，只有 `title.xhtml` 由你提供整页）：

```xml
<?xml version="1.0" encoding="utf-8"?>
<!DOCTYPE html PUBLIC "-//W3C//DTD XHTML 1.1//EN" "http://www.w3.org/TR/xhtml11/DTD/xhtml11.dtd">
<html xmlns="http://www.w3.org/1999/xhtml" xml:lang="zh-CN">
  <head><title></title><link href="../Styles/style.css" rel="stylesheet" type="text/css"/></head>
  <body>…</body>
</html>
```

| 页 | 生成内容 / class |
|---|---|
| cover.xhtml | `<div class="cover illus"><img alt="cover" class="coverborder" src="../Images/cover.jpg"/></div>` |
| illusN.xhtml | `<div class="illus duokan-image-single"><img alt="coN" src="../Images/coN.jpg"/></div>` |
| DividerNNN.xhtml | `<div class="illus duokan-image-single"><img alt="dividerN" src="../Images/dividerNN.jpg"/></div>`；独立成页，位于 `before_section` 指定正文前 |
| message.xhtml | `<h4 class="illus1">制作信息</h4>`；主体是 `<div class="illus1 center">` 里的 `<p class="message">…</p>`（字段形式为 `字段：值`）；示例里的横线分隔为 `<p class="message center">…</p>`；后面的免责声明/阅读提示放 `<div class="em08 center">`，其中“禁止未经授权转载资源”警告写成 `<p class="message" style="color: red">…</p>`；链接必须是可点击的 `<a href="…">…</a>`。原文内容不改，只套模板样式；按源文字分段，不把书名写进来（若源页解析后只剩书名行，先问用户，不要直接套）。 |
| summary.xhtml | `<h4 class="illus1">简介</h4>` + 按换行分段的普通 `<p>` |
| contents.xhtml | `div.bold.illus1` → `p.contents > b` 写 `Contents` → `p.mulu > a.no-d` 指向每个 Section（及后记） |
| Section*.xhtml | `div` 包正文块；章标题 `p.pius1`；文内小标题 `p.biaoti2`；普通段落 `p`；源文里的 `＊　＊　＊` 分隔前后各一行 `<p><br /></p>`，中间 `p.biaoti1`；脚注用模板 `a/span/img/aside/ol/li` 结构 |
| Postscript / Ebook | `div`；标题 `h4.illus1`；其余普通 `p`；放得下插图块和源文已有的脚注 |

脚本从源书取段落时：`h1`–`h6` → 标题块；`p`/`blockquote`/`li` 等 → 段落块；`p.asterisk` 或文本为星号/＊等分隔符 → `p.biaoti1`。正文 inline 内容（如 `ruby`、`span`、`sup`、`a` 等）会作为 `html` 写入，但只保留 id/class/style/title/lang/dir/href/src/alt/colspan/rowspan 这些属性；源样式 class 不一定在新 CSS 中。**除 v8 固定机械清洁外不改文字，也不保证复刻源书的行内样式。** 块内插图会被提成独立的插图块接在该段之后。正文 XHTML 的每个块级标签之间输出一个空行（`\n\n`）。

### v8 正文与后记机械清洁

- 只作用于 `Section*.xhtml` 和 `Postscript.xhtml`；`Ebook.xhtml`、简介、制作信息等保持原文。
- v13：正文/后记 `<p>` 开头最多去掉两个 `　`（U+3000），更长的缩进只保留其剩余部分；段首半角空格、句中/句尾的 `　` 保留。星号/符号分隔块整块保护（例如 `＊　＊　＊` 保持一个字符都不变）。
- 段落 `html` 中的 `<span …>…</span>` 去掉外壳但保留内容（含嵌套的 span）；`ruby`、`sup`、`a` 等其他 inline 标签不在此规则内。
- 全角数字 `０-９` → ASCII `0-9`；全角字母 `Ａ-Ｚ`/`ａ-ｚ` → ASCII `A-Z`/`a-z`；中文标点不改。
- 章标题 `p.pius1` 后不留 `<p><br /></p>` 空行块。
- 正文插图块后面若已有空行段（`<p><br /></p>` 或 `<p><br/></p>` 等 `<br>` 写法）就不再自动补一个；没有时后续有正文才补，章节末尾不补。

### 正文插图与脚注（build 机械转换）

- 图片块：`<div class="illus duokan-image-single"><img alt="NNN" src="../Images/NNN.jpg"/></div>`。图片后面的空行规则是：**后面还有正文块、且源文未自带空行段时**加一个 `<p><br /></p>` 空行块；源文已有 `<p><br /></p>`/`<p><br/></p>` 就不重复补；**图片在章节最底部时不要补**。隔页图不在这里：它必须是独立的 `DividerNNN.xhtml`。
- 星号/符号分隔：源书原有的分隔符（如 `＊　＊　＊`）-> `<p><br /></p>`、`<p class="biaoti1">…</p>`、`<p><br /></p>`；不改符号、不新增分隔符到原文没有的地方。
- 注释（仅当源书已有 footnotes）：正文引用转 `a.duokan-footnote`（`epub:type="noteref"`，`href="#noteN"`，唯一 `id="note_refM"`，内含 `<sup><img alt="note" class="footnote" src="../Images/note.png"/></sup>`）；定义转 `<aside epub:type="footnote" id="noteN"><a href="#note_ref…"></a><ol class="duokan-footnote-content" style="list-style:none"><li class="duokan-footnote-item" id="noteN" value="N">…</li></ol></aside>`。一页内不同注释编号递增；同一 note 被多处引用时，引用 `id` 必须唯一（`note_ref1`、`note_ref4`…），`href` 可以都指向 `#note1`，回链到第一次引用的锚点。注释文字内容原样保留，不翻译、不新增；build 会检查每个 `href` 都有对应 aside、每个 aside 都有回链。`note.png` 每本原样打包，不管这本书是否有脚注引用。

### 源书已有脚注的示例

```xml
<p>正文句子<a class="duokan-footnote" epub:type="noteref" href="#note1" id="note_ref1"><sup><img alt="note" class="footnote" src="../Images/note.png"/></sup></a>。</p>

<aside epub:type="footnote" id="note1"><a href="#note_ref1"></a><ol class="duokan-footnote-content" style="list-style:none"><li class="duokan-footnote-item" id="note1" value="1">源书原有的注释文字</li></ol></aside>
```

以上由 build 自动生成；不要为了填 CSS 的类名而新增脚注或注释文字。可选的日文原档对照只按 `SKILL.md` 的流程提供正文样式证据、逐项等用户确认；不翻译、不改字，不新增注释文字，也不看封面、彩插、目录、后记、特典等非正文页。

正文页用 `p.pius1` 的首个标题只认第一处标题块；若源页没有任何标题而 `sections[].title` 有值，build 会用该 title 补一个 `p.pius1`——这会多出原文没有的章名，`verify` 允许但会警告。源书正文明明自带章标题时不要另加。

## 副封面 `title.xhtml`

**制作副封面前先问用户是否采用模板样式、只替换文字内容。** 成品模板可以是装饰性文字页，常见字段包括书名、卷号、副标题、英文名或小标题、作者名、插画/画师名；模板中没有对应新卷文字或字段含义不明时要逐项问用户，不能编造、不能把旧卷文案留下。采用模板时保留原标签结构、class、style 与 CSS 只改可见文字，可用 `use-template ... --replace "旧字=新字"`；文字的逐项确认与 `title_mode` 缺失时 build 会拒绝。没有模板时再自行排版，仍须先记录用户答复；`title_xhtml` 指向完整 XHTML 文件（`build` 不改其内容），CSS 引用必须写 `../Styles/style.css`。

`assets/style.css` 里可直接用的类和用途（原始规则在文件里，先查阅）：

- 通用：`.illus1`、`.center`、`.right`、`.left`、`.bold`、`.stress`、`.no-d`、`.em04`…`.em30`（字号）、`.fr` 右浮动、`.fl` 左浮动、`.vt/.vb/.vm` 垂直对齐、`.lh/.lh1/.lh2` 行高、`.rotate1`（30deg）、`.rotate2`（-26deg）。
- 标题字体：`.tilh`；`.title1` 用 `title1.ttf`，`.title2` 用 `title2.ttf`。这两个是用户提供的展示字体；先看 `@font-face` 和封面/样张。v9 默认整份嵌入用户字体，不删字形；只有用户明确要求 `--subset-fonts` 时才按成品用字子集化，此时缺字或子集化报错要向用户说明具体槽位/字符/原始错误并换合法字体。别用不存在的字体类硬套，更不要改源文字去凑字形。封面若识别出第三种（及更多）字体，用 `title3.ttf`…，`build` 会自动加字体类；默认嵌入用户原字体，只写成品副本，不改用户字体。
- 配色：`.tco0` 黑、`.tco1` 黄 `#f7b103`、`.tco2` 粉 `#ea5d9f`、`.tco3` 青 `#45bab4`、`.tco4` 黄+浅光、`.tco5` 白+青影、`.tco6` 白+黑影。
- 装饰：`.box1` 黑圆白字、`.box2` 白底黑框、`.box3` 大黑圆、`.box4` 白底黑框圆。
- 装饰边框/背景图等没有打包的不要用。`title.xhtml` **不能写 inline `style="..."` 或 `<style>` 块**（build 会拒绝）；本页新增的 position、margin、字号、颜色、额外 `@font-face` 等写到单独的 `extra_css` 文件里，并用自定义 class 引用。

一个朴素、稳妥的起点：副封面只用 class，配套 CSS 写到 `<work>/title-extra.css`，plan 设 `"extra_css": "title-extra.css"`。build 会把这段 CSS 追加到成品 `OEBPS/Styles/style.css` 尾部（相对资源路径要和该 CSS 的位置一致，例如 `../Fonts/title1.ttf`）。

`title-extra.css`（示例；按封面色/字体自行调整）：

```css
.title-page { margin-top: 18%; }
.title-page-row { text-indent: 0; }
.title-author { margin-top: 1.2em; text-indent: 0; }
.title-volume { margin-top: 2em; text-indent: 0; }
```

`title.xhtml`：

```xml
<?xml version="1.0" encoding="utf-8"?>
<!DOCTYPE html PUBLIC "-//W3C//DTD XHTML 1.1//EN" "http://www.w3.org/TR/xhtml11/DTD/xhtml11.dtd">
<html xmlns="http://www.w3.org/1999/xhtml" xml:lang="zh-CN">
<head><title></title><link href="../Styles/style.css" rel="stylesheet" type="text/css"/></head>
<body>
  <div class="center illus1 title-page">
    <p class="tilh em26 bold tco1 title-page-row">书名第一行</p>
    <p class="tilh em26 bold tco2 title1 title-page-row">书名第二行</p>
    <p class="em18 bold tco3 title-author">作者名</p>
    <p class="em14 title-volume">卷号</p>
  </div>
</body>
</html>
```

写好后在 plan 里设 `"title_xhtml": "<文件路径>"`、`"extra_css": "<title-extra.css 的路径>"`，记录用户是否采用模板与模板字段文字，重新 build + verify。若不想做整页，至少也要给用户一个带有真实书名/作者的干净副封面；**空白 `title.xhtml` 不算完成**。

## 样式来源与边界

- `assets/style.css` 是内置兜底样式（末尾带 `.upper` 供经确认的大写显示），只在没有成品模板 CSS 时使用。有成品模板时，模板 Styles 的多个 CSS 按源顺序合并后就是唯一的成品样式基础，**不再叠加内置 `assets/style.css`**；模板内部冲突按顺序后写生效。build 不改源样式，只为成品追加实际提供的 `titleN.ttf`/`illusN.ttf` 的 `@font-face`与类，再追加 `extra_css`。模板 CSS 的 `@font-face` 引用了 `../Fonts/illus1.ttf`、`title1.ttf`、`title2.ttf` 等；字体不随 skill 分发，由用户提供到 `fonts_dir`。`title1.ttf`、`title2.ttf`、第三种封面字体的 `title3.ttf`…用于副封面；`illus1.ttf` 用于除副封面外通用文字/标题；`illus2.ttf`、`illus3.ttf`…是否要、用在哪由用户决定。**本 skill 不自动识别、选择或下载字体**；可提示用户使用 LikeFont 与超级字体整合包 XZ 查找。v9 默认把每个实际提供的字体槽位**整份原样嵌入**成品（`font_subsetting.mode="full"`/`enabled=false`），不删字形、不检查缺字、不要求 `fontTools`。仅用户明确要求且 build 带 `--subset-fonts` 时，才用 `pyftsubset` 把实际使用的 `titleN`/`illusN` 字体写成子集副本，保留原字体，`font_subsetting` 报告原/新字节、保留字符和分配情况；此时缺工具、缺字、损坏或无分配字符会拒绝构建并把完整错误交用户，不得静默回退或改正文。
- 用 `use-template` 从成品卷沿用样式时：`contents.xhtml` 保留原 class/style/内层标签，只换目录文字和章节链接；多个模板 CSS 按引用顺序合并到模板样式文件，**成品 CSS 以模板为准，不再追加内置 CSS**，最后接 `extra_css`。额外小图（如 `item.png`）在 `extra_images` 中逐项确认保留与否；未确认就构建会拒绝。新卷的正文、简介、制作信息、封面、彩页、章节隔页、后记/特典都来自新书，不能拿旧卷内容冒充。
- `.back`、`.bg` 规则引用 `../Images/contents.jpg` / `contents.png`，参考成品本来也没有这两张图；只要不用这些类就不会产生断链，verify 不因此报错。
- 模板是 EPUB2 风格：只有 `toc.ncx`，不另生成 `nav.xhtml`。目录页是 `Text/contents.xhtml`。
- **可选的日文对照范围**：先问用户有没有日文原档，有则请其给出路径并说明只对照正文样式（换行、加粗、上标、大写），不改字、不翻译、不看其他页面。只生成待确认的样式提议，用户逐项批准后才应用；`ruby`、`tcy`、强调点等不会自动照搬，不新增注释文字。源书已有的脚注仍按模板转格式，这与新增注释不同。
- 本版不自动识别封面上的中/日文版本差异，也不自动判定正文里的小图、彩页、隔页、特典、后记；这些都要按报告给用户看图确认。模板的 `note.png` 则每本固定原样带入，不管是否实际引用。

## v12 补充

- 副封面 title 上的卷号不补零（如 `3`）；`dc:title`、NCX `docTitle/text` 与目录条目显示名是 `大标题 序号 小标题`（罗马序号原样）；无小标题时为 `大标题 序号`，文件名/OPF/NCX/目录的数字序号至少两位，但 title 不补零。
- 自制文件名统一为 `[作者] 大标题 序号 小标题 [自制] [简/繁] (台版/日翻) -DSH制作.epub`，不再拼 `~label`。
- `dc:publisher` 必须问用户；模板有出版社时先问是否沿用。`dc:language` 繁为 `zh-TW`、简为 `zh-CN`。
- `DividerNNN.xhtml` 从 `Divider000.xhtml` 起，编号应等于紧随其后的 `SectionNNN` 的数字（`before_section` 0→000，1→001）；末尾隔页无后继编号，须向用户确认命名。
- 自动补标题先检查本节开头是否已有同文字段落，有则只改成唯一的 `p.pius1`，不插第二份。正文段首按 v13 只去最多两个 `　`，句中/句尾 `　` 保留。

## v16 补充（优先）

- 模版 `Styles/style.css` 与 `Styles/style-extra.css` 分别存在时，先问用户保留风格/保留 extra 与否，记录 `template-css`；默认不要混成一份，也不要改模板原文件。保留 extra 时成品 `style.css` 顶部有 `@import url("style-extra.css");`；拒绝 extra 时成品删除 extra 文件并删对应 import，若之后有新规则再生成只含新规则的 extra。
- 新增规则写 `style-extra.css`，基础 `style.css` 保持模板；去重按规范化规则比较。导入必须在普通规则之前，同优先级冲突由后出现的模板 `style.css` 规则胜出。
- `starts_chapter:false` 的隔页不是固定 `DividerNNN.xhtml`：必须先问用户确认位置、`image_name` 和 `file`（`confirm-divider`），不要自行命名。
- `contents_nav` 多张时，按确认顺序生成 `contents-illus001.xhtml`、`contents-illus002.xhtml`…（单张仍 `contents-illus.xhtml`），连续放在 `contents.xhtml` 前，目录入口指第一张。

## v18 补充规则

- 成品 XHTML、`content.opf`、`toc.ncx` 中的半角 `&` 和全角 `＆` 统一序列化为 `&amp;`，所有文本和属性位置都要满足；现有合法实体不重复转义。
- 正文内嵌图片块上方不得紧邻任何 `<p><br /></p>` 空行段；只清图片上方，独立成页图片页不改，图片下方原有规则不变。

