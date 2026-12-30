# 模板与成品结构

模板是你过去的**成品卷**，用它决定这本书怎样呈现。新书的源文、图片和元数据仍来自新书；不要沿用旧卷的文字内容。没有用户成品时，整套流程照旧，页面布局优先参照仓库的整书模板 `templates/book/epub-template.epub`，用 `use-template` 导入即可。`templates/pages/` 中的八个 `tmp-*.xhtml`（`tmp-cover`、`tmp-title`、`tmp-message`、`tmp-summary`、`tmp-illus1`、`tmp-contents`、`tmp-section000`、`tmp-postscript`）是整书模板 `OEBPS/Text/` 的逐页拆分原件，保留实际的标签、类名、行内样式与副封面内嵌 `<style>`；归档内的页面仍使用 `cover.xhtml`、`title.xhtml`、`Section000.xhtml` 等原文件名。这些页里的示例文字只用于说明版式，不是新书内容。仓库模板不等于已经替用户做了字体、副封面文字或页面取舍决定。

## 成品目录与书脊

```
mimetype                          第一项，不压缩，application/epub+zip
META-INF/container.xml
OEBPS/
  content.opf                     元数据、manifest、spine（EPUB2 风格）
  toc.ncx                          层级/顺序目录
  Styles/style.css                选定的基础版式
  Styles/style-extra.css          可选；模板独立 extra、页内嵌 CSS 与本次新规则
  Fonts/                          用户提供的字体
  Images/                         成品实际引用的图片；必带 note.png
  Text/cover.xhtml                封面图页
  Text/title.xhtml                副封面
  Text/message.xhtml              制作信息
  Text/summary.xhtml              简介
  Text/illus1.xhtml …             彩插，一页一张
  Text/contents.xhtml             文字目录
  Text/contents-illus*.xhtml      可选；确认的目录图页
  Text/DividerNNN.xhtml           确认的章节隔页，独立成页
  Text/SectionNNN.xhtml           正文，000 起
  Text/Postscript.xhtml           后记（存在时）
  Text/Ebook.xhtml                特典（存在时）
```

- 顺序：封面 → 副封面 → 制作信息 → 简介 → 彩插 → 目录（若有目录图，一张或多张图页在文字目录前）→ 按确认插入的章节隔页和正文 → 后记 → 特典。不要将隔页合并到正文、简介或目录。
- 用户真的要求省略某页时，才在计划中 `omit`/相应空值；页面缺失、字号难看或想省事不是省略理由。封面缺失、骨架占位都是未完成，必须在交付前补全或向用户说明。
- `toc.ncx` 包含封面、实际存在的制作信息/简介、彩插入口、目录入口、各章及确认加入目录的辅助页；各章 `starts_chapter: true` 的隔页是目录入口，显示文字用该章标题。未标章首的隔页不占章入口。后记/中记/特典等若不在源目录，按 `toc-page` 逐页确认后加入 `toc.ncx` 与 `contents.xhtml`；不入目录也仍保留书脊。确认过的目录图形态按计划生成，不能把已确认的导航结构无故覆盖。
- `contents_nav` 标记的目录图不属于普通彩页：`plan.illustrations` 中相应对象按确认顺序生成图页，单张 `contents-illus.xhtml`，多张 `contents-illus001.xhtml` 等并放在文字目录之前，`toc.ncx`/guide 的目录入口指到第一张。不要为凑图页把正文彩图设成目录图。若原书只有目录图、没有简介，先提醒用户，仍要确实确认用途。

## 从成品模板复用

```powershell
python scripts/epub_restyle.py use-template .\work\book\plan.json .\用户成品.epub
```

它在工作目录里写：

- `template-style.css`：模板多个基础 CSS 按引用顺序合并的副本；若与内置 `assets/style.css` 实质相同，报告会说明采用内置基准；不要把整份再塞进 `extra_css`。
- `template-style-extra.css`：模板附带的额外 CSS。它会收集模板 XHTML 页面里的 `<style>` 块（按页面与块出现顺序），也包含模板独立的 `style-extra.css`（若有）。仅有内嵌 CSS 时不需要整份保留取舍；若模板另有独立 `style-extra.css` 与基础 `style.css` 共存，必须让用户决定整份保留方式，再用 `template-css`。报告和 `template_clone.css_extra_origin(s)` 会说明来源。页内 `<style>` 提取后进入全书共用的 `style-extra.css`，并非只绑定原页面；若其选择器与原书其他页面的 class 重名，可能连带改到那些页面，必须对照成品逐页检查。
- **不复制模板字体。** 报告按模板 CSS 的 `@font-face` 引用列出候选槽位（尤其 `title1`、`title2` 等同字多形态）；构建时再按最终页面实际命中的 CSS 规则（包括标签选择器、`font` 简写与行内字体）核对必需原件，未用的字面不会强行索要。参考卷中的字体通常是子集，不能复用为新卷成品字体。请用户逐槽位提供完整原字体并放入 `fonts_dir`，未提供则停止询问；构建缺必需原件会拒绝。
- `template-title-…xhtml`：候选副封面，结构/class/行内样式都保留，只做已允许的候选文字替换或你传入的 `--replace`。原页的 `<style>` 块已提取到 `template-style-extra.css`，并从这份生成副本移除（原模板不动），所以定稿后样式仍在最终 extra 中，不要手动再复制一遍。把它逐项给用户核对后定稿，它才是新书的 `title_xhtml`。
- `template-contents-…xhtml`：目录结构的副本，供 build 沿用标签/样式并重写新书条目。同样会提取并移除副本中的 `<style>` 块。旧卷章名与链接不会当新书内容保留。
- `template-report.md`：来源、CSS、字体、标题字段替换、模板出版社等总览。先看它再问。

`use-template` 带入版式、页面 DOM 原型、候选副封面/目录结构并生成报告，**不会**把模板旧正文、简介、制作信息、封面或彩页当新书内容，也不复制字体。有自制成品时，能对应的正文、后记、特典、简介、制作信息等最终页按报告中的真实原型克隆 DOM/class/布局并填入新书真实内容，不是只复制 CSS 后换回默认模板。`template-report.md` 与 `build-report.json` 的 `template_prototypes` 逐页记录来源、状态与替换项：`cloned` 是实际克隆，`cloned-by-contents-builder` 是目录构造器沿用目录原型，`fallback` 是尝试沿用但目录条目对不上而回退通用生成（带 `reason`），`no-prototype` 表示参考没有对应原型而使用通用生成；对未沿用原型的页面须向用户说明，不能声称沿用了参考版式。用户给了多模板/旧卷分卷不统一时，先确认以哪一版为准，不混搭类名和字体而破坏视觉。

### 副封面确认

模板副封面常包含多行书名、副标题、卷号、作者、英文名、插画/画师名。核对真实成品图中每个可见字段：与新书相同的保留；需要换的逐项替换；模板有但新书没有对应信息时不编造，问用户是删除/保留还是不采用该设计。

- 采用结构只换字：`use-template ... --replace "旧字=新字"`（可重复），仅替换可见文字节点，标签、class、属性与 CSS 不动。被拆成多个 span 的整串可能不命中，看候选和 `title_replacements`，用精确文本操作并检查。
- 自行排版：用已有 class 写完整 XHTML 文件并设置 `title_xhtml`；新增 class/字体/尺寸写到单独 `extra_css`，没有模板时不要在 title 中写 inline `style` 或 `<style>` 块（build 会拒绝）。有模板时 build 放宽这个限制为沿用原页，但模板页里的 `<style>` 由导入流程提取；自己新写样式仍应放 `extra_css`，避免把样式散落页面。`templates/pages/tmp-title.xhtml` 是参考副封面的拆分原件，不是新书的空白自排骨架。
- 确认后记录：

```powershell
python scripts/epub_restyle.py template-title .\work\book\plan.json --value template --user-said "<用户核对后的原话>"
# 或自排时 --value custom；用户真正确认的是新副封面的文字与设计
```

`template-title` 的 `--value` 是决定标签，不是自动校验。不要用“custom”替代用户要求沿用。替换后的文字必须给用户实际看过；不能只记录旧模板已确认。

### 字体槽与策略

模板和内置 CSS 通常按约定名字引用：

- `illus1.ttf`：简介、制作信息、目录、正文等通用页面字体。
- `illus2.ttf`、`illus3.ttf`…：额外字体槽，具体用途由用户决定。
- `title1.ttf`、`title2.ttf`…：副封面展示字体；同一字可分成不同形态。报告识别到的第三种及更多字体用 `title3.ttf`… 槽位，build 对用户提供而模板未覆盖的槽位自动加 `@font-face`/类。必须仍按实际需要设计展示效果，不能自称自动还原每个字形。

字体由用户提供到 `fonts_dir`，不要在技能目录、模板或网上找字体自动补；模板内嵌字体不复制。默认**完整原样嵌入**用户提供的字体，不删字形、不自动 subset。仅当用户明确要求通过 `--subset-fonts` 构建时才子集化，依赖 `fontTools`；原字体不改，缺字/无分配字符/子集化失败会拒绝，向用户报告具体槽位和原错误，不要改正文、换字或瞒着改用完整字体。最终页面实际使用的 CSS 字体槽位缺文件时 `build` 拒绝；缺字体不是“已经完美”。

### 模板元数据

模板的 `content.opf` 提供成品元数据的字段次序与结构参考，不是新书的示例值来源。新书确认过的书名、作者、来源、分类与权利信息优先，模板里的示例出版社、出处、作者、权利等不能盖掉真实元数据，也不能写进新书冒充事实。真实源书已有的 `dc:subject`、`dc:rights` 保留；按既有流程经确认或确实缺失时才使用默认事实。模板副封面的示例作者等字段也不会被当成自动命名依据，仍须从新书来源核对或向用户确认。无论是否使用模板，简介只输出到 `summary.xhtml`：`content.opf` 不写 `dc:description`，模板的简介字段也不带入。使用内置模板时，生成的元数据按模板元件的种类与次序排列；没有真实内容或确认依据的字段不凭空补。

模板确认后记录：

```powershell
python scripts/epub_restyle.py template-font .\work\book\plan.json --value "<用户明确的策略>" --user-said "<原话>"
```

`value` 自由文本应写清决定，例如采用用户提供的哪些槽位或不沿用某字体，不要泛泛写“没问题”。

### 模板 CSS 冲突与新增规则

`use-template` 已复制基础样式，并把模板独立 `style-extra.css` 与所有 XHTML 的 `<style>` 提取到 `template-style-extra.css`。仓库模板的副封面 `tco` 配色和目录 `.contents/.mulu/.back/.bg` 页面专用规则均在页面 `<style>` 中，导入会统一进入额外样式来源；基础 `style.css` 不再包含目录专用规则，`assets/style.css` 也已移除 `tco*`、`box*`、`upper`。只有模板另带独立 `style-extra.css`、且基础样式也同时保留时，才需要运行 `template-css` 选整份保留方式；用户事先看到差异并按以下字段选择：

```powershell
python scripts/epub_restyle.py template-css .\work\book\plan.json --style keep --extra keep --user-said "<用户实际决定>"
```

- `--style keep` 保留模板基础；`drop` 或 `builtin` 改用内置基准。`--extra keep` 保留模板 `style-extra.css`；`drop` 不用。
- `drop + keep` 不允许静默通过：须再问是“内置基准 + 模板 extra”还是两份模板 CSS 都不用；没有用户决定，build 拒绝。
- 正常保留的基准是唯一基础，不把内置 `assets/style.css` 再叠到模板上；模板多份基础 CSS 按源顺序合并。只有明确选了内置时才用兜底。最后把本次 `extra_css` 追加在模板额外 CSS 之后。
- 新增字体类/局部规则在成品集中为 `style-extra.css`，基础 `style.css` 顶部用 `@import url("style-extra.css");` 引入（需 import 时位于普通规则前）。模板内嵌 `<style>` 已去重/去空白提取为额外 CSS。合并真正重复的规则可跳过，不重复贴一大份模板。
- 可选附加资源如 `item.png` 的保留与用途由 `extra_images` 确认；模板未实际引用到的装饰不能光看 CSS 猜测就带入。

#### 基础 CSS 与额外 CSS 冲突

`use-template` / `template-report.md` 会保守比较模板基础 `style.css` 与模板自身的额外 CSS（内嵌 `<style>`、独立 `style-extra.css`）。同一作用域、同一完整选择器、同名 CSS 属性在两边有不同的最终值时，报告列为 `C1`、`C2`…，同时给出来源、选择器、属性和两边值。先逐项展示，**先问用户**；用户明确选择后记录：

```powershell
python scripts/epub_restyle.py template-conflict .\work\book\plan.json --set C1=extra --user-said "<用户原话>"
# 只有用户明确说全部冲突同边处理时，才可用 --all base 或 --all extra
python scripts/epub_restyle.py template-conflict .\work\book\plan.json --all base --user-said "<用户原话>"
```

- `base`：保留模板基础值；从生成的额外 CSS 副本移除冲突声明。`extra`：保留额外 CSS 的值；从生成的基础 CSS 副本移除冲突声明。只处理报告冲突的那一条声明，不删整份 CSS，不改原模板；两份规则的其他非冲突声明照常保留。
- `build` 在存在已列出且未记录的冲突时拒绝。未列入的规则不一定是兼容的；脚本只比较导入时模板自带的 CSS，不理解 CSS 变量继承、简写属性、选择器特异度/源顺序整体级联、媒体查询合并或行内样式优先级，也不代表之后手写 `extra_css` 与模板的兼容性，交付前仍须逐项检查模板报告与成品渲染。不要承诺自动解决所有 CSS 冲突。
- 冲突属于模板 CSS；若用户尚未确认模板 CSS 保留方式，先完成 `template-css`；无独立 extra 的纯内嵌模板不触发它。

## 页面类型与 class

生成的样页以 `wrap_xhtml` 同副 XHTML 1.1 骨架输出；副封面是完整页面文件。构建后的 XHTML 按元素层级换行并缩进（不再全部挤在同一行），CSS 仍可紧凑。所有页面输出需 XML 合法；`&` 与全角 `＆` 在 XHTML、OPF、NCX 内容中统一序列化为 `&amp;`，不双重转义既有实体。排版空白清理只作用于书稿的既定范围，不改写原句。

| 页 | 渲染方式 |
| --- | --- |
| 封面 | 模板封面容器与图，常见 `div.cover.illus` / `img.coverborder`；源图格式保持真实。 |
| 彩插/章前隔页 | 独立图片页，常见 `div.illus.duokan-image-single`；一页一图，图按计划与源书的真实顺序。 |
| 制作信息 | 取源页真实段落/链接，按模板实际标签的 class。内置模板固定使用 `p.meg` 的「制作信息」标题、`p.message` 横线，并原样包含下方的 TSDM 阅读声明；不要把 `p.meg` 换成 `h4` 或省略横线、声明。源书字段按模板的 `p.message` 等结构排入，不改字段文字、不编造内容。只有标题占位时问用户，不能直接拿书名上线。 |
| 简介 | 标题 `h4.illus1` + 源简介分段为普通 `<p>`。不要自行模型概括正文当简介。 |
| 文字目录 | 保留模板目录的标签/class/内层结构，重写新书标签与 `href`；机械清洁只处理可见空白与全角字母数字。无模板时可用 `div.bold.illus1`、`p.contents > b` 写 `Contents`、`p.mulu > a.no-d` 等内置类。 |
| 正文 | `p.pius1` 仅用于章节小标题，且每个小标题连同其后的内容独立成一个 `SectionNNN.xhtml` 页；`p.biaoti1`/`p.biaoti2` 仅用于全书确认的隔断符；普通段落 `<p>`；插图按源位置成块；已有脚注才渲染脚注。 |
| 后记/特典 | `h4.illus1` 为小标题，正文/插图/已有脚注同规则；不要和正文章节混放。 |

### 固定制作信息声明

使用仓库内置整书模板时，`message.xhtml` 必须保留下面这段固定声明及其布局；文字、标点、classes、颜色 `#eb9586`、最后一张 `<br/>` 和 `cut-line` 横线都不删改。它位于模板示例的制作信息字段之后，仍与「制作信息」`p.meg` 标题、模板的横线和本书真实制作信息同页。它是模板要求的固定版面内容，不属于应删除的 `dc:description`、示例出版社/出处或其他占位字段。模板原件与 [tmp-message.xhtml](../templates/pages/tmp-message.xhtml) 保留原始空白排版，打包页面按模板结构输出。

```html
<p class="cut-line center">-----------------------------------------------</p>
<div class="center em08">
  <p class="message">僅供個人學習交流使用，禁作商業用途</p>
  <p class="message">下載後請在24小時內刪除，TSDM不負擔任何責任</p>
  <p class="message">請尊重翻譯、掃圖、錄入、校對的辛勤勞動</p>
  <p class="message">轉載請保留完整的資訊，否則往後一律禁止</p>
  <p class="message"><br/></p>
  <p class="message">建議使用『<span style="color: #eb9586">多看閱讀器</span>』獲得最佳閱讀體驗</p>
</div>
```

### 标题与隔断符

- 源书标题块生成 `p.pius1`，去首尾空白（含全角空格）。每个小标题及其后续文本、插图和注释拆到新的 `SectionNNN.xhtml` 页；一个页面只能有一个 `p.pius1`。`p.biaoti1` 是普通候选默认隔断 class，`p.biaoti2` 不是内嵌小标题。标题上下如果有 `<p><br /></p>` 空行块，最终只清 `p.pius1` 和 Postscript/Ebook 标题 `h4` 紧邻的；不要在这些标题前多补。
- 源书原有的装饰性整行符号可作为隔断符候选：保持符号内容，只清首尾全部全角 `　`，不按空格/标点自行“整理”字符或内部间距。全书默认 `biaoti1`；只有用户明确要求另一种全书样式才用 `confirm-separator` 覆盖为 `biaoti2`/`none`。最终每个隔断符上方和下方都恰好有一个 `<p><br /></p>` 空行段（合并多出的空行，不足则补），保留缩进但不让多余空行残留。没有候选就不加。
- 小标题缺失时问是否用目录标题生成；正文若已有同文字段只改成唯一 `p.pius1`，不能插入第二份。普通段落剩连续全角空格需问；不要拿它偷偷改标题。正文标题、`contents.xhtml` 条目与 `toc.ncx` 的可见标题统一取同一文本，保留原有全角或半角空格，不以目录排版为理由换成另一种空格。

### 正文插图、已有脚注

内嵌图片按源顺序成为模板图片块（常见 `div.illus.duokan-image-single` + `img`），在所属正文中保留上下文，不从源文件底部全局排序猜归属。图片上方紧邻的空行段要清除；下方空行参考模板/源文安排，章节末尾不无端添空。独立彩页、隔页不参与正文图片上方清理。

源书已有脚注可按成品模板转换结构（build 渲染已有注，不靠去改原句）：

```xml
<p>正文句子<a class="duokan-footnote" epub:type="noteref" href="#note1" id="note_ref1"><sup><img alt="note" class="footnote" src="../Images/note.png"/></sup></a>。</p>

<aside epub:type="footnote" id="note1"><a href="#note_ref1"></a><ol class="duokan-footnote-content" style="list-style:none"><li class="duokan-footnote-item" id="note1" value="1">源书原有的注释文字</li></ol></aside>
```

- 引用编号可递增，`id` 唯一；同一注多处引用时 `id` 不能重复，回链指向第一次引用。aside 的定义 id 对应 ref 的 href。注文原样保留，不翻译/补写/改写编号含义。
- 源书没有脚注时不因模板有样式而添加；源有孤立或损坏注时报告具体位置问用户。模板 icon `assets/Images/note.png` 每本固定原样进成品，即使不使用 ref。

### 可用类与模板配色

先把实际使用的模板 CSS 当事实来源；没模板、或经确认使用内置 `assets/style.css` 时才从其中选类。不要引用未定义或缺资源的类。仓库整书模板的副封面把配色/阴影写在页内 `<style>` 中（`.tco1`–`.tco3` 等），导入时自动提取并进入成品 `style-extra.css`；目录专用规则同样来自 `contents.xhtml` 的页内 `<style>`。基础 `style.css` 不包含这些页面专用规则，`assets/style.css` 的 `tco*`、`box*`、`upper` 已按用户要求删除，不要搬回或另存。

内置兜底常见可用类：

- 对齐/通用：`.illus1`、`.center`、`.right`、`.left`、`.bold`、`.stress`、`.no-d`、`.em04`…`.em30`（字号）、`.fr`/`.fl`（浮动）、`.vt`/`.vb`/`.vm`（垂直对齐）、`.lh`/`.lh1`/`.lh2`（行高）、`.rotate1`/`.rotate2`。
- 字体：`.tilh`；`.title1`…映射 `title1.ttf`…；`.illus1`…映射 `illus1.ttf`…；样式无对应字体定义时 build 会尝试为提供的槽位加字体类，但仍需字体真存在。不要凭空造一个名字让全部字变默认。

副封面可以先从简：页面保留正确 CSS 链接（`../Styles/style.css`），用已有 class 排书名/作者/卷号，把新规则如 `.title-page { margin-top: 18%; }` 等写独立 `extra_css`。有仓库参考时先导入整书模板沿用或查看它的 title 配色/结构；`templates/pages/tmp-title.xhtml` 是这份参考副封面的拆分原件。不要为了漂亮改源书文字、擅自把旧卷作者/插画师留在新卷上，或引入缺失的背景图片。

## 书稿转换边界速查

- 允许的机械清理：标题首尾空白；普通正文/后记段首最多去 2 个全角空格，段尾全角空格全清；全角数字/拉丁字母→ASCII；已确认的符号规则；无 class 的纯排版 span 去壳；标题旁空行清理；正文内图上方空行清理；XML 转义规范化。清理对象与边界按正文/后记、简介、目录区分，不把源码样式表的类名照搬成新 CSS。
- 不自动做：按肉眼改句子或标点风格、改变大小写/加新上标、翻译、插新注释、删除带 class 的 span、重命名正文字词、修改原文图片内容、按日文原档对照重写样式。可以指出源文有疑似排版问题，但改动需展示并经用户确认。
- 图片只为正确显示而编号，不“优化”成另一个格式；用户原字体默认原样；模板原生 CSS 保真优先于个人偏好。没有用户确认时宁可停下，也别构造一个表面能跑但不属于用户要求的成品。
