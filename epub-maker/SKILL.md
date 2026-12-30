---
name: epub-maker
description: 把中文 EPUB，或 TXT + 图片 + 字体散件，按用户自制成品的版式重排为 EPUB。保留书稿正文；只做已确认的页面、图片、命名、模板与有限机械清洁。全程只运行本地制作命令，用户可见预览直接内嵌当前对话，绝不启动浏览器。
---

# epub-maker

## 硬性禁止：全程不启动任何浏览器

从读取本技能到交付结束，**禁止调用 `dsh-ego-browser`、`ego_*`、Edge、Chrome 或其他浏览器**，也不要打开 `file://`、本地 HTTP 预览或截图服务。这适用于图片预览、确认、自行观感检查、验收和交付，不是可选建议；没有用户要求时更不得启动。本技能没有任何需要浏览器的步骤。

给用户看的图片只用 Markdown 图片语法**直接内嵌在当前对话**，例如 `![01：封面](<D:\work\book\images\001.jpg>)`；需要自己看图时用当前环境的图像读取工具。成品核对只用 `verify`、ZIP/XML 检查与必要的图像读取，不靠浏览器渲染。若正想为了预览打开网页或浏览器，立即停止——这不是本技能的工作流程。

## 目的与边界

用已有中文书稿和用户提供的自制成品版式，制作一本完整的 EPUB：封面、副封面、制作信息、简介、彩插、目录、正文、后记与特典。

**书稿文字不改写。** 不翻译、不续写、不润色、不补造注释、不删正文、不拿别的卷的内容填页。不读取或对照日文原档，不自动搬运其换行、上标、大写等样式。源书已有的脚注可以按模板机械转换；那是保留既有内容，不是新增内容。

这个技能同时是一份操作手册。不要只跑一条构建命令：先读本页，再按需读 [制作流程](references/workflow.md)、[确认规则](references/confirmations.md)、[工作目录与计划格式](references/plan-schema.md)、[模板与成品结构](references/template.md)、[字体与图片](references/fonts.md)、[交付后清理](references/cleanup.md)。

## 文件地图

| 位置 | 用途 |
| --- | --- |
| `scripts/epub_restyle.py` | 唯一命令行入口 |
| `scripts/epubmaker/` | 检查、确认、模板、渲染、构建、验证、清理模块 |
| `templates/pages/tmp-*.xhtml` | 仓库参考模板的八个逐页拆分文件：`tmp-cover`、`tmp-title`、`tmp-message`、`tmp-summary`、`tmp-illus1`、`tmp-contents`、`tmp-section000`、`tmp-postscript`，对应归档内同名去掉 `tmp-` 的页面；保留实际标签、类名、行内样式与 `tmp-title.xhtml` 的嵌入配色，不是新书书稿 |
| `templates/book/epub-template.epub` | 用户没有自制成品时优先参照的仓库整书模板；自带页面结构、基础 CSS 与副封面配色 |
| `assets/style.css` | 仅在确认使用内置样式时采用的兜底 CSS |
| `assets/Images/note.png` | 每本成品必带的注释图标；不改名、不重绘、不改字节 |
| `config/symbol-rules.json` | 用户可维护的异常符号处理清单 |
| `tests/test_smoke.py` | 合成书稿回归测试；不访问网络 |

用户另给的成品卷优先于仓库参考模板。工作目录默认在运行目录的 `_epub-maker-data/epub/<task>/`；不要把用户的书、图片、字体和中间产物写进技能目录。

## 第一步：检查书稿

```powershell
python scripts/epub_restyle.py inspect-epub .\书稿.epub --out .\work\book
```

TXT 和散件用 `inspect-loose`；参数可运行 `python scripts/epub_restyle.py inspect-loose --help`。一次制作建立一个工作目录，后续命令都传其中的 `plan.json`。

检查后必须先读报告、看图片、再写计划：

- `report.md`、`plan.json` 和 `candidates` 给出源书页面候选、图片角色提示和未用资源。候选只是线索，不能代替看图。
- 每张图片的原样预览副本在 `<work>/images/`（`plan.json` 的 `candidates.preview_map` 给出源路径与预览文件名的对应）。必须把**全部**图片按编号展示给用户，而不是只给路径、文件名或挑几张。说明你认为它是封面、彩页、隔页、正文插图、简介/制作信息底图、目录图还是小图标。
- 分清“源书已有”与“要生成”：源书只有零散插图、图片名不清或结构杂乱很正常；成品页面由流程重新生成，不能照搬源书目录或文件名。
- 从长正文中识别章节；不要把制作信息、简介、目录误当正文；不要漏后记、特典或文内插图。图片候选不能靠“没用上就删”处理。
- 不猜简介、特典、出版社、副标题、书名的日文读法或简体写法。无法确认就明确提问。

详细的报告读法、散件输入、选页方法和需要目检的项目见 [制作流程](references/workflow.md)。

## 第二步：展示、提问、记录真实回复

**先展示带编号的全部图片预览，再在正文里用纯文字编号问题询问。** 问题要逐项可回答，不用选项式提问。不得用沉默、含糊的“都行”、自己的推断或提问本身充当用户确认。用户只答了部分，就只记录那一部分并停下等待；不要替用户填其余答案。

必须记录的主题是 `pages`、`images`、`extras`、`naming`、`publisher`。按情形还有 `heading_fallback`、`trailing_divider_naming`、`whitespace_layout`、`toc-page`。给用户看的预览直接嵌在当前回复或确认消息里；**绝不为了预览、确认或验收调用 `dsh-ego-browser`、Edge 或其他浏览器，也不要启动本地预览/验收服务。** 助手需要自行看图时用图像读取工具。命令：

```powershell
python scripts/epub_restyle.py confirm .\work\book\plan.json pages images extras naming publisher --user-said "<用户真实回复的原文>"
```

`--user-said` 里写用户实际确认的事实，不要写自己的总结替代物。按主题可分开记录；只记录回复确实覆盖的主题。确认原文保存在 `plan.json`，是流程闸门，不是合法授权证明；你不能伪造它来推进构建。

需要补问的具体例子：

- **页面 `pages`**：源书是否有单独的制作信息、简介、后记、特典？作品缺某一页时是确认省略，还是不完整？不能拿本书简介去填模板简介。
- **图片 `images`**：哪张做封面；哪些是彩插及顺序；哪些是章节隔页及位于哪两节之间；哪些是文内插图及所属章节；有没有目录图、装饰小图、重复图或不宜用的图。
- **额外资源 `extras`**：每张 `extra_images` 是保留、如何用，还是不用；没有就按报告确认无额外资源。
- **命名 `naming`**：作者、大标题、卷号、可选小标题、简/繁、日翻/台版、是否自制、是否追加特典。没有小标题是正常情况，不追问、不编造。文件名格式和占位规则见 [计划格式](references/plan-schema.md)；预览和记录分开：
  ```powershell
  python scripts/epub_restyle.py name .\work\book\plan.json
  # 把输出的 FILENAME / OUTPUT 给用户看，收到回复后才记录：
  python scripts/epub_restyle.py name .\work\book\plan.json --user-said "<用户确认文件名和路径的原话>"
  ```
  省略 `--dir` 时默认建议 `<当前工作目录>\Dists\`；把实际预览的 `OUTPUT` 给用户看，合适就直接确认。要改目录可传 `--dir`；改目录、卷号或命名后重新预览确认。`naming` 主题不是对具体 `FILENAME/OUTPUT` 的确认，两者都需要。
- **出版社 `publisher`**：问沿用源书、沿用模板还是另填；不要默认。模板有出版社时先问是否沿用。
- **合成小标题 `heading_fallback`**：只有源书或选定正文在该有小标题的位置确实没有标题、而计划要用目录/章节名补上时才问。确认后 `build` 才允许这条回退，不能借它新增装饰标题。
- **尾端隔页 `trailing_divider_naming`**：正文末尾的隔页没有后继 Section 可编号时，先确认它的输出文件名与用法。
- **连续全角空格 `whitespace_layout`**：清理后普通段落中仍有连续多个 `　` 时 `build` 拒绝。报告按相邻段落分组并给出源 XHTML；一次提问列全同一组的段落原文、文件和建议，不要把同组拆成多个零散问题。按真实答复修改，或用户明确同意保留时才记录这个主题，再重建。
- **辅助页入目录 `toc-page`**：后记、中记或特典等辅助页存在于正文计划、却没有出现在源书目录时，逐个问是否加入新书目录。不加入不等于删页：仍保留在书脊；加入后同步更新 `contents.xhtml` 和 `toc.ncx`。命令见确认规则。
- **隔断符 `separator_style`**：默认使用书稿已识别的 `biaoti1`，不再强制逐本追问；只有用户明确要 `biaoti2` 或 `none` 时才记录覆盖。见下。

确认记录不能替代模板专用确认；需要时还须问副封面模式和模板字体策略。默认流程、允许的确认值及模板问题见 [确认规则](references/confirmations.md)。

## 第三步：选择模板，确定副封面与字体

先问用户是否有自制成品作参考。若有，传入成品 EPUB：

```powershell
python scripts/epub_restyle.py use-template .\work\book\plan.json .\成品参考.epub
```

若没有成品，再问是否使用仓库内置整书参考模板；不要擅自替用户选择。先让命令生成模板报告并读它。`use-template` 会沿用模板的样式基础、页面 DOM 结构、class 与目录/副封面骨架；它可以带旧卷 **副封面可见文字**，但绝不能带旧卷正文、简介、制作信息或彩页充当新书内容。对自制成品参考，正文、简介、制作信息、后记、特典等应能对上的页面沿用其实际页面结构与页面专用 class，仅替换内容文字与资源引用；不能改成技能另一套默认版式。每页克隆状态、来源、可替换位置见模板报告及 `build-report.json` 的 `template_prototypes`：`cloned` 已克隆，`cloned-by-contents-builder` 沿用目录原型，`fallback` 表示尝试沿用但目录条目对不上而回退通用生成（见 `reason`），`no-prototype` 表示参考没有对应原型、该页为通用生成；都要如实向用户说明，不能声称沿用了参考版式。仍须目检终稿，不能只信结构拷贝。

模板需要明确询问后才记录：

- **副封面**：沿用模板的版式与逐项文字替换，还是另做？先读模板报告，把可见文字、标签结构和保留/替换的字段列给用户。用户确认后记录 `title_mode`，用 `template-title`；采用模板文字时用 `use-template ... --replace "旧字=新字"`（可重复）只改可见文字，不改 CSS/类名/结构。整份替换的副封面放在 `title_xhtml`。
- **模板字体策略**：完成模板选择后立即检查成品实际用到的字体槽位（含同字多形态的 `title1`/`title2` 等）；报告只读取 CSS/页面的字体引用，**不复制模板内嵌字体**（成品中的内嵌字体通常是子集）。必须请用户提供这些槽位所需的完整原字体文件，放到 `fonts_dir`，缺一个都应停下询问。`template-font` 记录用户确认的字体安排；不得把参考卷子集字体改名复用、自行换字体重命名或删字凑字形。
- **模板 CSS**：报告会列出模板的基础样式、页面内嵌 `<style>` 和既有 `style-extra.css`。`use-template` 会自动把模板 XHTML 里的 `<style>` 块按来源合并到工作目录的 `template-style-extra.css`，从生成的副封面/目录工作副本去掉该块，原模板不改，行内 `style` 属性保留。内嵌内容属于模板额外 CSS，构建时进入成品 `style-extra.css`，不需要另外运行 `template-css` 询问保留方式。若内嵌/额外 CSS 与基础 `style.css` 的同一作用域、同一完整选择器、同名属性的最终值冲突，报告会列 `C1`、`C2`…及两边数值；必须先给用户看两边值、作用的元素与保留影响，按真实回复用 `template-conflict ... --set C1=base|extra --user-said "..."`（或用户明确整批同边时 `--all base|extra`）记录，未解决前 `build` 拒绝。`base` 保留基础值、移除生成 extra 副本里的冲突声明；`extra` 保留额外值、移除生成基础副本里的冲突声明。若模板还提供独立的 `style-extra.css`，按报告先用 `template-css` 记录 `--style keep|drop|builtin --extra keep|drop`；不能静默拒绝或塞进兜底样式。

记录命令的准确参数看 `python scripts/epub_restyle.py <子命令> --help` 和 [模板](references/template.md)。没有用户成品且用户同意使用内置模板时，用 `use-template` 导入 `templates/book/epub-template.epub`；整体流程照旧，不跳过检查、确认、构建和验收。它是排版参考，不是新书内容的来源，仍须让用户确认副封面和字体安排，画面与文字字段的核对不能省。模板里的页面标题、出版社（`出版社`）、出处（`出处`）、`轻小说` 等示例元数据不得直接当新书信息；按新书真实值/确认值替换。**内置模板 `message.xhtml` 的 TSDM 阅读声明是固定的成品版面内容，必须连同 `p.meg` 制作信息标题和 `p.message` 横线原样保留**（准确块见 [模板](references/template.md#固定制作信息声明)），不当作可删的示例散文。`content.opf` 按模板的字段取舍与顺序输出，不带模板的 `dc:description`、示例出版社或出处；简介只在 `summary.xhtml`。若纯内置样式兜底（用户不用模板），才用 `assets/style.css`。

**副封面不是可选装饰。** 缺了就要做：通过 `use-template` 导入整书模板可沿用参考副封面，也可查看 `templates/pages/tmp-title.xhtml` 的实际结构和配色，但不直接复制示例字样。自行设计时用已有 class 写完整 `title.xhtml`，新样式放 `extra_css`。无论哪种方式，都使用模板报告的真实书名/作者/卷号，且必须经用户确认文字字段。不能留旧卷字，也不能只有空白 `title.xhtml`。

## 第四步：编辑计划，按规则处理书稿

`plan.json` 以编辑现有生成结果为准，不要从零编造。核心字段：`cover`、`illustrations`、`dividers`、`sections`、`postscript`、`ebook`、`message`、`summary`、`items`、`extra_images`、`fonts_dir`、`title_xhtml`、`extra_css`。完整形状见 [工作目录与计划格式](references/plan-schema.md)。

- **页面顺序**：封面 → 副封面 → 制作信息 → 简介 → 彩插 → 目录（可按确认放目录图页）→ 正文区（确认的章节隔页在对应正文前）→ 后记 → 特典。制作信息、简介、后记、特典等可按确认省略；省略是计划变更，不是删除源文件。
- **章节与条目**：`sections[]` 决定生成哪些正文页及顺序；正文项通常引用源 XHTML 中的文本块。不要把同一段同时放进简介和正文，或把隔页图当正文插图。
- **非章首隔页**：不是自动 `DividerNNN`。展示位置、图片名与 XHTML 名，确认后用 `confirm-divider <plan> <index> --before-section N --image-name name --xhtml-name Name.xhtml --user-said "<原话>"` 记录到对应隔页项。位置含义与尾端命名见 [计划格式](references/plan-schema.md)。后记、特典等辅助页不在源目录时用 `toc-page <plan> postscript|ebook include|exclude --user-said "<原话>"` 记录逐页选择；未记录会拒绝构建。
- **制作信息与简介**：分别核对源文确实对应，按模板实际 class/DOM 渲染。制作信息只套原内容/模板字段和链接；使用内置整书模板时必须原样保留模板的 `p.meg` 标题、`p.message` 横线和固定 TSDM 阅读声明，再填源书已确认的制作信息字段，不另造或改写声明。简介不能由正文概括，只写到 `summary.xhtml`，不填 `metadata.description`，不写 `dc:description` 到 `content.opf`。若某页只是书名占位或没有内容，问用户如何处理，别直接上线。
- **字体**：把可用字体放入 `fonts_dir`。`illus1.ttf` 用于通用页面，`title1.ttf`、`title2.ttf`…用于副封面，额外 `illus2.ttf`…的用途由用户决定。默认完整嵌入字体原件；只有用户明确要求才传 `--subset-fonts`。详见 [字体与图片](references/fonts.md)。

### 正文文字与样式的硬规则

1. **`p.pius1` 是唯一的小标题 class，并且每个小标题另起一页。** 源稿中每个 `p.pius1` 连同它之后的正文/插图/注释单独生成一个 `SectionNNN.xhtml`，不能两个小标题同页。`p.biaoti1`、`p.biaoti2` 是全书隔断符样式，不是标题，也不要把文内小标题做成它们。正文/后记的章节标题可由现有标题或确认过的 `heading_fallback` 形成。小标题去首尾空白；只清除 `p.pius1` 和后记/特典小标题 `h4` 上下紧邻的空行段。正文标题、文字目录和 `toc.ncx` 用一致的标题文字，原稿的全角/半角空格保留，不做跨处转换。
2. **普通正文与后记段落**：段首最多去两个全角 `　`；段尾全角 `　` 全清。段中连续的全角空格不自动格式化；检查报告按相邻段落分组并标明源 XHTML，一组一次看全并问 `whitespace_layout`。这不是改句意，但拿不准时给用户看原文与拟改结果。
3. **隔断符全书默认 `biaoti1`。** 不改符号文字，不凭外观把段落判成隔断符，不在没有候选的书里编造。隔断符段落首尾的全角空格全部清掉（保留符号内部间距）；最终每个隔断符上方和下方都**有且仅有一个** `<p><br /></p>`，不能因源稿多一个空行就多保留。只有用户明确要求另一种全书隔断样式时，才让用户选 `biaoti2` 或明确选 `none`（都不加 class）并记录：
   ```powershell
   python scripts/epub_restyle.py confirm-separator .\work\book\plan.json biaoti1 --user-said "<用户明确选择全书样式的原话>"
   ```
   普通书稿默认 `biaoti1`，`build` 会据此渲染，不要求额外确认；显式记录的 `biaoti2`/`none` 覆盖默认值。详见 [确认规则](references/confirmations.md)。
4. **带 class 的 span 默认保留。** 它可能承载模板 CSS 的字号、颜色、上标、注音或强调。不得因为源样式在成品 CSS 不存在就机械去壳。若建议删除或改它的 class/style，先展示原句、拟议变化及影响的 CSS；用户逐项同意后才改，并重新制定该处样式。无 class 的纯排版 span 可去壳，内部文字和其他行内标签不动。
5. **固定机械清洁仅限明确规定**：全角数字与拉丁字母改 ASCII（保留源中允许的符号规则）；成品 XHTML、OPF、NCX 中的半角 `&` 与全角 `＆` 正确输出为 `&amp;`；无 class 的 span 去壳；内嵌正文图片上方不留紧邻空行段。不要顺带改句子、换标点风格、替换代词或改大小写。
6. **符号规则**在 `config/symbol-rules.json`。默认 `．` 仅 CJK 之间改 `·`，`‧` 数字之间改 `.` / CJK 之间改 `·`，否则请用户决定；`╳`→`×`；`♪` 保留并提醒检查字体；普通中文标点不动。未列出的异常符号只列为候选，不擅自替换。用户可以增删改条目；维护格式与边界见 [计划格式](references/plan-schema.md) 的符号规则节。
7. **源书已有脚注**可转成模板的 `a.duokan-footnote` 引用、`aside` 定义、`ol.duokan-footnote-content` 列表，图标引用每本必带的 `../Images/note.png`。保留原文与编号关系；链接、回链必须可解析。不改注文，不新增注释，也不因为模板有脚注 CSS 就凭空加一个。没有源脚注也仍打包 `note.png`。

## 第五步：构建与验收

```powershell
python scripts/epub_restyle.py build .\work\book\plan.json
python scripts/epub_restyle.py verify .\work\book\plan.json
```

`build` 会先检查：页面和图片等确认是否存在、命名与输出路径是否已确认、隔断符/连续空格闸门、模板确认、模板副封面、CSS 与字体路径、书稿引用和脚注锚点等。拒绝时读具体错误并回到相应确认/计划问题；**不要通过编造确认、删正文、硬套不存在 class 或回退到别的模板来闯关**。

`build` 默认完整嵌入提供的字体，仅显式 `--subset-fonts` 才子集化（需要 `fontTools`）。成品写入你确认过的文件。默认输出名形如 `[作者] 大标题 序号 小标题 [自制] [简/繁] (日翻|台版) [追加特典] -DSH制作.epub`；字段含义与省略见 [计划格式](references/plan-schema.md)。交付名与目录改动后重新预览/确认并重建。

`verify` 通过后才算成品。除了命令退出码和报告，还应实际核对：

- `verify` 的 `status`、`errors`、`warnings`，以及 `build-report.json` 里的 `blank_pages`、`unused_images`、`packaged_images`、字体/子集化警告和模板 CSS 结果。
- 书脊顺序、封面/副封面显示、目录链接、正文标题与隔断符、脚注往返、图片比例/裁切与是否串页。每个 `pius1` 小节各占一页，标题、目录与 `toc.ncx` 的可见文字和空格一致；每个隔断符上下各一个空行段、无残留首尾全角空格。查看生成的 XHTML 是否按层级缩进而不是整页挤成一行。工作目录有 QA 检查图/报告时按它核对，并告知用户**未采用的图片**和未填补的占位内容，别把“能解压”说成“视觉已经完美”。
- 模板页、副封面、目录等生成的骨架若仍是占位文字，不是完成品；按真实源文补齐或先问用户是否省略/待处理。不得把有意留白说成已检查无误。

## 第六步：交付与清理

验证通过后交付成品，报告实际输出路径、作者/书名/卷号、页数与打包图片、警告和未用图。先读 [交付后清理](references/cleanup.md)：只能在**交付之后**运行 `cleanup <plan> --dry-run`，把待删工作目录的完整路径、目录内容和影响给用户，取得明确同意后才加 `--user-said "<用户对本次删除的原话>"` 执行。用户未同意或不回答就保留；不删输入、模板、成品、技能目录或测试目录。

## 常见变更

- 只改副封面、简介排版或某页外观：改对应计划/标题 XHTML/追加 CSS，重新 `build` 和 `verify`；正文文字和已有链接不动。
- 新样式放独立的 `extra_css`，构建后追加写入 `style-extra.css`，不要复制整份模板进去。模板页面里的内嵌 `<style>` 已自动提取到生成的 `template-style-extra.css`；模板 CSS 选择冲突按 `template-conflict` 记下的用户决定处理。模板 CSS 是基础，内置兜底不是默认叠加。
- 修改某个带 class 的 span、把某类段落当隔断符、引入模板未提供的字体或删源脚注，都是需要先解释并取得确认的决定，不是顺手清理。
- 需求超出只读/不改文字范围（翻译、加新注释、润色、改变叙述内容）时说明这超出技能边界，不用样式操作代替书稿改写。

测试与维护技能本身：`python tests/test_smoke.py`；失败时先读失败断言和其临时目录，不要改测试来迎合错误输出。
