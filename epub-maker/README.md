# epub-maker

一个给 DeepSeek Harness 用的中文 EPUB 模板重排 skill：把已有的中文 EPUB，或 TXT + 图片 + 字体散件，换成你自己成品书里的版式。

## v1.00 已落地规则

- 只有 `p.pius1` 是小标题；`p.biaoti1`/`p.biaoti2` 都是隔断符 class。小标题生成时去掉首尾空白（含全角空格），最终清除 `p.pius1` 及后记/特典 `h4` 上下紧邻的空行段。
- 普通正文/后记段首最多去两个 `　`，**段尾全部 `　` 去掉**。清理后普通段落里仍存在连续多个 `　` 时 `build` 拒绝，先给用户看原文与建议；用户接受保留时才用 `confirm <plan> whitespace_layout --user-said "<原话>"` 记录。
- 符号处理规则来自可修改的 `config/symbol-rules.json`：`．`/`‧` 按上下文改间隔号，`╳`→`×`，`♪` 保留并提示字体；其余中文标点不自动改。清单可自行添加、删除、修改。
- 小标题没有时按没有处理：不追问不编造，标题与文件名只用 `大标题 序号`。

**只换版式，不改写书稿文字。** 不翻译、不润色、不补写、不凭空生成后记/特典；不主动读取/对照日文原版。源书自身已有的脚注、星号分隔、正文插图等排版标记会按模板重排。正文与后记另有固定的机械排版清洁（见 v8）；日文样式建议在用户明确提供原档后只读对照其**正文样式**，逐项提议换行、加粗、上标、大写，每一处都必须用户确认。

## v18 最新修复

- **& 全部用 HTML 实体**：成品 XHTML、`content.opf`、`toc.ncx` 的文本和属性中，半角 `&` 与全角 `＆` 都输出为 `&amp;`；全角 `＆` 因此显示为半角 `&`（按用户确认）。已有实体不会重复转义。
- **正文插图上方不留空行段**：只清理正文内嵌图片紧邻上方的 `<p><br /></p>`（包括多个连续空行）；封面、彩页、目录图、章节隔页等独立图片页不受影响，图片下方规则不变。`verify` 同步检查。

## v17 最新调整

- **首次确认必须展示全部拼图。** 发出第一条确认消息前检查 `<work>/qa-previews/`；有图就把目录中每一张拼图都作为可见图片嵌入消息，并注明文件名、对应的候选/页面和待确认问题。不能只发路径，不能省略任何一张；后续新增或修改的拼图也要展示。无拼图目录时照常用报告候选图。
- **确认一律用纯文字。** 向用户发编号的文字问题，让用户自由文字回复；不得调用 `ask_user_question` 或使用选项控件确认（用户环境没有选项提示音）。问题发出后结束本轮，等真实回复才记录确认。

## v15 最新修复

- **带缩进的 `──……` 不再误判为装饰分隔符。** 分隔符判定改为在清理原始文本前完成并记录在各块上；`normalize_section_text` 去掉段首两个 `　` 后，渲染阶段不再仅凭剩余全为符号而重新判成 `biaoti1`。`<p>　　──……</p>` 最终只输出普通 `<p>──……</p>`；真正的未缩进分隔符/显式装饰 class 仍生成 `biaoti1` 及上下空行段。

## v13 调整

- **正文段首只去最多两个 `　`。** 只处理 `Section*.xhtml` / `Postscript.xhtml` 的 `<p>` 开头：1 个去 1 个，2 个或更多只去最前 2 个，余下及句中/句尾 `　` 全部保留；段首半角空格不删。`summary.xhtml` / `contents.xhtml` 的旧规则不变。

## v12 调整

- **小标题去重**：用户确认 `heading_fallback` 后，先看本节开头几段；若已有一段文字与标题完全相同，把该段改成唯一的 `p.pius1`，不再生成第二个标题。
- **段首空白（v13）**：正文/后记只去掉 `<p>` 开头最多两个 `　`；更多缩进、段首半角空格、句中与句尾的 `　` 保留。
- **隔页编号跟随后面的 Section**：第 0 个 Section 前叫 `Divider000.xhtml`，第 1 个前叫 `Divider001.xhtml`，即 `DividerNNN.xhtml` 的 NNN = 后面 Section 的编号（从 000 开始，不再加 1）。文末隔页无后继编号，必须让用户确认命名并记录 `trailing_divider_naming`。
- **元数据**：`dc:publisher` 必须向用户确认（有模板时询问是否沿用模板）；`naming.script=繁` 时 `dc:language=zh-TW`，`简` 时为 `zh-CN`。`dc:title`/NCX 标题使用 `大标题 序号 小标题`（无小标题则 `大标题 序号`）；数字序号在文件名/OPF/NCX/目录至少两位，title 副封面上的卷号不补零，罗马序号保持原样。
- **文件名**：`[作者] 大标题 序号 小标题 [自制] [简/繁] (台版/日翻) -DSH制作.epub`（无小标题时省略；只有 `bonus:true` 才追加 `[追加特典]`），不再拼 `~label`。模糊的作者/卷号/小标题向用户确认。

## v10 调整

- **每次严格按 `SKILL.md` 顶部 12 步顺序执行。** 不得跳步、合并步骤或直接跳到构建；每步向用户简报结果，需确认就停下等真实回复。清理询问固定为最后一步，必须说明删除影响，并给出整个工作目录的通配符提示（如 `<work>\*`）。
- **空白规范。** 成品 `style.css` 无多余空行；所有成品 XHTML 任意两标签之间至多一个空行（`\n\n`）。只折叠标签外部空白，不改标签、属性或文字内容。
- **正文页首块必须是小标题。** 正文 `Section*.xhtml` 的第一个内容块应为 `p.pius1` 或 `biaoti2`；若源书缺少类似标题的正文位置，不得自行补标题或合并段落，必须询问用户。确认后可记录 `heading_fallback`，`build` 会据此用已确认的目录标题生成小标题并写 warning；未确认时构建拒绝。
- **模板与固定元素。** 兜底样式在 `assets/style.css`，固定注释图标在 `assets/Images/note.png`；版式规范见 `references/template.md`。用户成品卷的 CSS 合并结果写入工作目录的 `template-style.css`，其来源在 `plan.json` 的 `template_clone.css_file` / `css_sources`。有成品卷模板时只以模板 CSS 为基础，不再叠加兜底样式。

## v9 调整

- **字体默认整份嵌入。** `epub-maker` 与 `epub-maker-convert` 默认都不再调用 `pyftsubset`、不删字形、不因缺 `fontTools` 或缺字而拒绝构建。用户给的字体经确认槽位后，整份原样改名/复制到成品对应槽位；转换技能仍按原书 CSS 引用的内嵌字体名/路径逐一匹配用户的原字体文件。**不自动识别、选择或下载字体**；把需要的槽位/字符交给用户，由其提供原字体。只有用户明确要求精简时才加 `--subset-fonts`，此时才做缺字检查与 `pyftsubset` 子集化；失败、缺字或字体损坏必须把原始错误反馈用户。
- **简介、目录页清洁。** `summary.xhtml` / `contents.xhtml` 的显示文字套用与正文相同的机械清洁：去段首全角空格、句内全角空格改半角、全角数字和拉丁字母改 ASCII；保留标签、段落、目录的 class/style 和链接。模板克隆时只清洁文字节点，目录排版与链接目标不变。
- **空行只清 `pius1`。** 只删除章节标题 `p.pius1` 后紧邻的 `<p><br /></p>`/`<p><br/></p>` 空行段；**`biaoti2` 后空行保持原样**，普通空行、星号分隔、后记不动。

## v8 调整

- **正文与后记的固定机械清洁**：只动 `Section*.xhtml` 与 `Postscript.xhtml`，不动 `Ebook.xhtml`、简介、制作信息等。段落/后记开头的空白按 v13 只去最多两个 `　`，**句中与句尾的全角空格保留**；装饰用 `＊　＊　＊` 分隔符整块保留。排版 `<span>` 外层去掉但保留其中全部文字。全角数字 `０-９` 改为 ASCII 数字，全角拉丁字母 `Ａ-Ｚａ-ｚ` 改为 ASCII 字母（中文标点保留）。章标题 `p.pius1` 后不留 `<p><br /></p>`。图片后若已有空行段（`<p><br /></p>` 或 `<br/>` 写法）就不再补第二个，没有时仍补一个，章节末尾仍不补。
- **验证同步**：`verify` 对正文与后记的比较使用同一规范化后的文字；被明确排除的 `Ebook.xhtml` 等不参与清洗。这些是确定的机械规则，不是润色或改写。

## v4 新增

- **日文原档对照（可选）**：先问用户有没有日文原档；有则请用户给出 EPUB 路径并明确说明会按其正文样式逐项提议排版（不翻译、不改文字、其他页不参与对照）。`japanese` 记录回答，`inspect-japanese` 只读扫描日文正文并写 `japanese-report.md`/`japanese-signals.json`。提案用 `style-edits` 生成，`confirm-style` 逐项记录用户批准/拒绝，`build` 只应用已批准且仍匹配原文的改动。支持 `linebreak`/`bold`/`superscript`/`uppercase`，不新增注释文字；ruby、纵中横、强调点等不自动转嫁。
- **可扩展字体槽位**：除固定的 `illus1.ttf`（除副封面外通用）与副封面 `title1.ttf` 外，封面若识别出第三种字体要补 `title2.ttf`、`title3.ttf`…；脚本会自动为任何用户提供的 `titleN.ttf` 补 `@font-face` 与 `.titleN` 类。除副封面外若小标题等需要额外字体，必须先问用户**是否需要、用哪个字体、用在哪**，再放入 `illus2.ttf`、`illus3.ttf`…；脚本自动补字体类，应用位置由用户决定。不自行判断或提供字体。槽位字体默认整份嵌入；只有 `--subset-fonts` 才做子集化（见 v9）。
- **`note.png` 每本必带**：`OEBPS/Images/note.png` 保留模板原名和原始字节，每本书都打包；只在源书或用户新内容实际有脚注时于页面引用。不因没有脚注而省略该文件。
- **字体子集化与报错（v5.1；v9 改为可选）**：仅在显式 `--subset-fonts` 时 `build` 才调本地 `python -m fontTools.subset`（`pyftsubset`）把每个实际提供的 `titleN`/`illusN` 字体写成仅含成品用字的副本。默认不检查缺字、不删除字形、不需要 `fontTools`，整份嵌入文件字节与原字体相同。手动启用子集化时，失败、字体无字形、缺字、放错槽位导致没有分配到字符，都会列出字体/字符/原始报错并停止；必须反馈给用户查看并由用户补字或换字体，不改原字体、不改正文。

## v6 新增

- **清理工作目录**：`inspect-epub` / `inspect-loose` 会给工作目录写 `.epub-maker-workdir.json` 标记，`verify` 会把本次通过结果写入 `verify-report.json`（输出 EPUB 的绝对路径、SHA-256、字节数）。制作或修改 EPUB 完成后必须运行 `cleanup --dry-run`，把**删除影响**和**`CLEANUP TARGET: <work>\*`** 同时发给用户并等待回复。`*` 只是显示上的目录通配符，不再逐个列文件；用户明确同意才可把原话交给 `cleanup --user-said` 删除整个工作目录；不同意或未回复时保留全部文件，不做任何删除。脚本只删带标记的工作目录，拒绝删成品 EPUB、未通过或过期的验证记录、被改过或已不存在的输出、未标记目录。原书、成品和别的目录不受影响。
- **名字**：skill 的调用名现在是 `/epub-maker`，脚本文件名仍是 `scripts/epub_restyle.py`。

## 配套 Skill：简繁转换

需要把已有中文 EPUB 转为繁体、简体或台湾/香港用字时，使用独立的 `epub-maker-convert` skill。它只通过 OpenCC 转换页面上的文字，不重排版式、不覆盖原书；要求用户提供原字体文件（`--fonts-dir`），默认整份嵌入对应槽位，只有 `--subset-fonts` 才按转换后的用字子集化。先产出并 `verify` 排版成品，再对这个成品的新副本做简繁转换。

```powershell
# 只读预览（不生成 EPUB）
python scripts/epub_convert.py "成品.epub" --config s2t --report "convert-work/preview.json"

# 另存为转换后的新 EPUB（需先请用户提供原字体目录）
python scripts/epub_convert.py "成品.epub" --config s2t --fonts-dir "convert-work/fonts" --out "convert-work/成品_繁体.epub" --report "convert-work/report.json"
```

常见配置：`s2t`/`t2s`（通用简繁互转）、`s2tw`/`t2tw`、`s2hk`/`t2hk`。`s2twp`/`tw2sp` 还会把部分地区用词一并转换，需先向用户说明。该 skill 依赖 `opencc-python-reimplemented`。

## v7 调整

- **title 必须先问模板。** 无论是否用成品模板，制作副封面之前都要先问用户：是否采用模板样式、只替换文字内容？模板 title 中可能含书名、卷 / 卷号、副标题、英文名或小标题、作者名、画师名等，逐项确认；书中没有对应文字时问用户，不能编。`template_confirmations.title_mode` 缺失时 `build` 拒绝。
- **有成品模板时以模板 CSS 为准。** 模板 Styles 下的多个 CSS 合并为 `template_clone.css_file`，成品只以它为样式基础，不再叠加内置 `assets/style.css`；模板内部冲突按合并顺序后写优先；本书 `extra_css` 最后追加。没有成品模板时才用内置兜底样式。
- **字体由用户提供。** 不自动识别、选择或下载字体；把模板 CSS 的槽位交给用户，请用户自己提供原字体。用户可用 LikeFont 和「超级字体整合包 XZ」查找；下载授权由用户决定。默认整份嵌入 `titleN`/`illusN` 字体；仅显式 `--subset-fonts` 才按实际用字子集化，失败或缺字时把原始错误交给用户。
- **没有简介要提醒目录可能是图片。** 用单页 `contents-illus.xhtml`（对应一个 `illustrations` 条目，设置 `"contents_nav": true`）承接“目录”入口，点击后跳到文字 `contents.xhtml`；不要编造简介。
- **额外小图先问用户。** 源书或成品中的 `item.png` 等小图逐个确认是否保留。

## v5 新增：成品卷作模板

- `use-template <plan.json> <成品.epub> [--replace "旧字=新字" ...]`：从已做好的同系列书沿用样式来制作未排版新卷（如用《书名 1》的样式做《书名 3》《书名 4》…）。脚本读成品 `content.opf` 和 `contents.xhtml`，**保留目录的 class、style、标签结构，只替换为新书的目录文字并重写章节链接**；空模板不覆盖新书自动生成的目录。成品 Styles 目录里的多个 CSS 按 manifest/引用顺序合并到 `template_clone.css_file`（v7 起是成品唯一的基础样式文件，不再叠加内置 `assets/style.css`；模板内部冲突后写优先，`extra_css` 最后追加）。`template-report.md` 的 `css_sources`/`css_file`、`contents_template` 等字段要核对。脚本在 `title.xhtml` 壳子中提出标题文字替换候选；标题把字拆进多个 `<span>` 时，用可重复的 `--replace` 只替换可见文字，保留标签/属性/class/style/CSS。正文、简介、制作信息、彩页/章节隔页、命名仍来自新书源；替换后要在预览确认新卷号/作者。
- **额外的源书/成品小图**：如 `item.png` 或其他非封面/彩页/隔页/正文插图引用的小图，`inspect-epub`/`use-template` 的 `report.md` 会列入 `extra_images`；必须逐张问用户是否保留。用户在 `plan.json` 的 `extra_images` 给每张填 `keep: true`（可给 `name`）或 `keep: false`；任一未确认时 `build` 拒绝。保留图只有被页面或生成 CSS 真正引用才进入成品，未用项写 `unused_images`。
- `template-title`、`template-font` 记录用户对标题页和字体策略的实际回复；缺失时 `build` 拒绝。成品字体通常缺新卷的字，向用户列出缺的字体槽位/字符，请用户自己提供字体。

## v3 新增与修正

- **目录从章节隔页开始**：确认某张隔页属于该章起始页后设 `dividers[].starts_chapter = true`，`contents.xhtml`/`toc.ncx` 中该章链接指向 `DividerNNN.xhtml`；未标记的隔页不进目录，仍独立成页、不并入正文。
- **星号分隔**：源段落的 `＊　＊　＊` 转成 `<p class="biaoti1">…</p>`，前后各一个 `<p><br /></p>` 空行块。
- **正文插图**：图片独占块 `<div class="illus duokan-image-single"><img alt="NNN" src="../Images/NNN.jpg"/></div>`，后面还有正文时留一个 `<p><br /></p>`；在章节最底部时不补空行。
- **源书已有的脚注**：转成模板脚注标记（`a.duokan-footnote` → 固定 `note.png` 图标、`aside[epub:type=footnote]` → `ol.duokan-footnote-content`/`li.duokan-footnote-item`）。每页独立编号；同一条 note 被多次引用时引用锚点 id 仍各自唯一；不新增源书没有的注释。
- **字体处理**：用户提供字体。v9 起默认整份嵌入 `titleN.ttf`、`illusN.ttf` 等，只写成品副本、不改原字体；只有用户明确要求时才用 `--subset-fonts` 子集化，具体见 v9。不自动识别、选择或下载字体，必须由用户提供原件；可让用户用 LikeFont（https://www.likefont.com/ ）识别、超级字体整合包 XZ 查找。两处都不保证匹配或授权准确。
- **元数据补齐**：按已确认的 `naming` 统一设置输出元数据：`title` 为书名+卷号（含小标题）、`creator`/`creators` 为作者、`language` 按简繁确认写 `zh-CN`/`zh-TW`、`subjects=["轻小说"]`、`rights="制作者：DSH"`；`publisher` 必须单独向用户确认，源书其余 `source`/`description`/`date` 等保留。
- **每本书增量 CSS**：新增 `extra_css`（别名 `title_css`），build 追加到成品 `OEBPS/Styles/style.css` 末尾，不修改原 `assets/style.css`。副封面必须用 class，禁止 inline `style=`/`<style>`。
- **制作信息/简介**：按内容识别（制作信息 → `message.xhtml`，简介 → `summary.xhtml`），制作信息按模板分段、保留可点 `<a>`、不写书名；简介不改文字。这些与旧版一致，文档已补充。

## 里面有什么

```
epub-maker/
├── SKILL.md                 使用流程（agent 入口）
├── README.md                本说明
├── assets/
│   ├── style.css            你参考成品的样式，末尾新增 `.upper`（经确认的大写显示）
│   └── Images/note.png      模板自带的注释图标（每本必带）
├── references/
│   ├── workflow.md          分：逐阶段操作与命令
│   ├── confirmations.md     分：确认闸门与用户回复
│   ├── fonts.md             分：字体确认与提供
│   ├── japanese-style.md    分：日文原档正文样式对照
│   ├── cleanup.md           分：交付后的清理询问
│   ├── template.md          细则：成品目录、页面骨架、类名、副封面与脚注
│   └── plan-schema.md       细则：plan.json 与散件 blocks 字段
├── scripts/
│   ├── epub_restyle.py      兼容入口（命令与参数保持不变）
│   ├── template_clone.py    模板克隆兼容入口
│   └── epubmaker/           源码模块：common/source/inspect/confirm/japanese/render/fonts/template/build/verify/cleanup/cli
├── tests/test_smoke.py      合成小书的自动冒烟测试
└── test-work/               本地演练产物（不随分发包，不属于正式成品）
```

**字体**：模板 CSS 需要 `illus1.ttf`（除副封面外通用）、副封面用的 `title1.ttf` 以及按封面字形实际所需的 `title2.ttf`、`title3.ttf`…；除副封面外的小标题等若需要专门字体，先问用户是否要、用哪个、用在哪，再放 `illus2.ttf`、`illus3.ttf`…。**本技能不自动识别、选择或下载字体，要求用户自己提供原字体文件**；把 `fonts_required_by_css` 的槽位交给用户，可用 LikeFont 识别、超级字体整合包 XZ 查找（授权由用户判断）。**v9 默认整份嵌入**用户原字体、不删字形；只有显式 `--subset-fonts` 才会调 `pyftsubset`，此时缺字、工具缺失或子集报错会拒绝构建，必须反馈给用户补字或换字体。

## 十一个命令

```powershell
# 1) 检查中文源 EPUB，生成 report.md + plan.json（只读源书）
python scripts/epub_restyle.py inspect-epub "<源书.epub>" --out "<work>"

# 或：TXT + 图片 + 字体散件
python scripts/epub_restyle.py inspect-loose --title "<书名>" --author "<作者>" `
  --text "<正文.txt>" --images "<图片目录>" --fonts "<字体目录>" --out "<work>"

# 2) 先看报告并打开候选图，把待确认项交给用户后结束本轮等回复
#    收到真实回复后记录用户原话（只记录用户实际答过的项）
python scripts/epub_restyle.py confirm "<work>/plan.json" pages images extras naming --user-said "<用户实际回复原话>"

#    日文原档（可选，先问用户）：没有或无日文原档；有则附上用户给的路径
python scripts/epub_restyle.py japanese "<work>/plan.json" --user-said "<用户实际回答>"
python scripts/epub_restyle.py japanese "<work>/plan.json" --path "<日文原档.epub>" --user-said "<用户实际回答>"

#    有原档时：只读扫描日文正文样式；按证据写 style-edits.json 后生成待确认提议
python scripts/epub_restyle.py inspect-japanese "<work>/plan.json"
python scripts/epub_restyle.py style-edits "<work>/plan.json" "<work>/style-edits.json"
#    逐项展示原句/日文依据/拟改结果；收到真实回复后逐项记录批准或拒绝
python scripts/epub_restyle.py confirm-style "<work>/plan.json" E001 E002 --decision approve --user-said "<用户实际回复原话>"

#    然后按确认结果编辑 <work>/plan.json；做 <work>/title.xhtml（class-only）与 extra CSS

# 3) 收尾时填写 naming，请用户给存放目录；脚本拼出文件名和完整路径
#    把 FILENAME:/OUTPUT: 发给用户后停下等回复，再记录用户原话
python scripts/epub_restyle.py name "<work>/plan.json" --dir "<用户指定的存放目录>"
python scripts/epub_restyle.py name "<work>/plan.json" --user-said "<用户实际回复原话>"

# 4) 构建（缺少用户确认或未确认命名/路径时会拒绝）
python scripts/epub_restyle.py build "<work>/plan.json"

# 5) 必须通过验证
python scripts/epub_restyle.py verify "<work>/plan.json"

# 6) 工作目录清理：dry-run 会打印删除影响和整个目录的通配符提示
#    必须把影响说明和 `CLEANUP TARGET: <work>\*` 一起发给用户，暂停并等待真实回复
python scripts/epub_restyle.py cleanup "<work>/plan.json" --dry-run
# 仅在用户明确同意删除清单中的全部文件后，才把用户原话交给脚本
python scripts/epub_restyle.py cleanup "<work>/plan.json" --user-said "<用户实际同意删除的原话>"
```

**确认闸门是强制的。** `inspect-*` 只生成候选报告；把待确认清单（页面识别、图片角色、后记/特典、字体、命名，以及第一项“有没有日文原档”）发给用户后要停下等回复。收到用户实际说过的话才用 `confirm ... --user-said "..."` 逐类记录；`japanese` 主题必须用专用 `japanese` 命令记录（通用 `confirm` 会拒绝）。`confirmations` 中任一类为 `null` 时 `build` 会以 `BUILD REFUSED: missing user confirmations` 拒绝；不要手改记录，也不要把自己的提问或猜测当回复。若预检发现某个正文小节没有 `p.pius1`/`biaoti2` 标题，先向用户确认来源与是否可用目录标题生成；收到真实回复后运行 `confirm "<work>/plan.json" heading_fallback --user-said "<用户原话>"`。未确认时 `build` 拒绝，不会自动合并段落或编造标题。

**日文样式提议**只在用户明确说有原档并给出路径后产生。`inspect-japanese` 只读日文正文文章，不比较其他页；报告里的证据不等于中文修改清单。每条 `style-edits.json` 项必须定位到中文纯正文段落并带日文依据；`style-edits` 只提议。必须逐项把原句、拟改效果、依据发给用户，收到真实回答后仅对获批准的编号运行 `confirm-style ... --decision approve`，不同意用 `--decision reject`；仍有待确认项时 `build` 拒绝，重新 `style-edits` 会使旧确认失效。只有已批准项才应用：`linebreak` → 中文段落对应位置 `<br/>`；`bold` → `<span class="bold">`；`superscript` → `<sup>`；`uppercase` → `<span class="upper">`（CSS 视觉大写，不改原文字母大小写）。不新增注释正文，不翻译；`ruby`/`tcy`/`emphasis` 等只计数、不自动转嫁。

收尾时必须让用户明确给出成品存放目录，并确认命名选项：`日翻` 或 `台版`、`简` 或 `繁`、是否 `[自制]`（及 `~` 后的来源标签）、是否 `[追加特典]`（必须与实际有特典页一致）。脚本按 `[作者] 作品名 00 ...` 拼好后一律追加 ` -DSH制作.epub`。`name --dir` 只预览并清空旧的路径确认；把 `FILENAME:`/`OUTPUT:` 原样发给用户，再停下等真实回复，之后才运行 `name --user-said "..."`（不再传 `--dir`）。改命名选项、卷号或目录后必须重新预览、重新等回复。未确认、确认记录缺失或命名与路径不一致时，`build` 都会以 `BUILD REFUSED` 拒绝。

构建产出到 `plan.json` 的 `output`（用户确认过的目录+文件名）、EPUB2 风格的内容包、`toc.ncx`、`contents.xhtml`。**最终交付必须是这个打包好的 `.epub` 文件**（不是散开的 XHTML 文件夹）。除模板固定必带的 `note.png` 外，只打包最终页面实际引用到的源书/用户图片；源书/成品多出来的小图（`extra_images`）必须逐张让用户确认是否保留，没被用到的图片不进入成品，脚本会在 `build-report.json` 的 `unused_images` 和终端 `UNUSED IMAGES` 中列出，必须提醒用户哪些没用上。

构建完后查 `build-report.json`：`blank_pages`、`fonts_missing`、`font_warnings`、`packaged_images`、`unused_images`、`dividers`（含 `starts_chapter`）、`font_subsetting`（默认 `mode="full"`/`enabled=false`/`kept_full`；显式 `--subset-fonts` 时为 `subsetted`/`missing_chars`/`characters_by_font`）、`fonts_embedded`、`fonts_required_by_css`、`font_classes_added`、`style_edits_applied`、`style_edits_rejected`、`metadata`、`extra_images`、`template_css`、`template_title`、`notes`、`blank_whitespace`（空白压缩结果）、`heading_fallback`（自动补的小标题与确认状态）、`heading_fallback_confirmed`。`VERIFY: PASS` 会核对 EPUB 容器结构、manifest/spine、内部链接、脚注锚点与回链、固定 `note.png`、隔页顺序、源图片字节、字体引用以及正文与脚注文字一致性（去除已确认样式标签/空白后比对）。v4/v5/v7/v8/v9/v10/v12 的日文样式确认、可扩展 `titleN`/`illusN` 字体、默认完整字体嵌入、显式 `--subset-fonts`、模板 CSS 唯一样式来源与合并顺序、title 询问、目录原 class/style 保留与链接重写、额外图片确认、简介/目录机械清洁、仅段首空白的保留规则、小标题去重、隔页编号与文末隔页确认、publisher 确认、简繁 language、文件名/标题序号规范由 `tests/test_smoke.py` 的独立断言检查，也要自己核对 build-report 或成品。

每次制作或修改 EPUB 完成后，都必须先运行 `cleanup <work>/plan.json --dry-run`，把打印的 `CLEANUP IMPACT` 和 `CLEANUP TARGET: <work>\*` 一起发给用户，说明删除后无法回溯 `plan.json`、`blocks`、候选图、报告、临时字体/CSS 等中间产物，如需改版或重建须重新 `inspect`；成品 EPUB、原书、用户原字体和其他目录不受影响。然后暂停等用户真实回复：明确同意才运行 `cleanup <work>/plan.json --user-said "<用户实际同意删除的原话>"`；不同意、只同意保留部分或意思不明时，保留全部文件、不做删除。脚本拒绝删除没有 `inspect-*` 标记的目录、把成品放在工作目录内部的输出、`verify-report.json` 不是 PASS、输出路径不符或成品哈希与已验证值不一致的情况，也不会碰原书和其他目录。不要把 `--user-said` 写成 agent 自己的建议。

具体工作流（看候选图、确认封面/彩页/章节隔页/正文插图、确认自动识别的制作信息/简介、请用户提供字体、确认副封面是否采用模板、处理空白骨架页）都写在 [SKILL.md](SKILL.md)。字段细节见 [references/plan-schema.md](references/plan-schema.md)，模板与 class-only 副封面/脚注示例见 [references/template.md](references/template.md)。

## 怎么安装

把整个 `epub-maker` 文件夹复制到你的 Agent harness 的技能目录（用户自行操作）。以 DeepSeek Harness 为例：

```
~/.dsh/skills/epub-maker/
```

Windows 的对应位置是 `%USERPROFILE%\.dsh\skills\epub-maker\`。带上 `SKILL.md`、`scripts/`、`assets/`、`references/` 即可；`test-work/` 与 `tests/` 不必装。之后用 `/epub-maker` 或直接让它处理 EPUB。默认不需要 `fontTools`：字体整份嵌入。只有显式 `--subset-fonts` 才会使用 `python -m fontTools.subset`；缺失或失败会把错误交给你看。

## 已做的验证

- `python tests/test_smoke.py`：合成 EPUB 模式 + 散件模式 + 日文样式确认模式 + 模板克隆模式全部通过。覆盖确认闸门、图片角色、制作信息/简介、目录图片入口 `contents-illus.xhtml`、字体打包、note.png 原字节必带、unused_images、`extra_images` 必须确认；隔页 `starts_chapter` 的目录/NXC、星号分隔、正文图片空行规则、源书脚注格式、重复引用的唯一锚点/有效回链、`extra_css` 追加、元数据按命名统一；v4 的日文原档回答记录与正文限定扫描、日文证据提议、逐项 `confirm-style` 批准/拒绝、文字/脚注不变；v5.1 的模板卷 CSS 合并/冲突优先级、目录 class/style/内嵌标记保留与链接重写、模板 `--replace` 只改可见文字、源书额外小图确认；v7 的 title 必问模板、模板 CSS 覆盖内置样式、用户字体提示；v8 的去前导全角空格、句内全角空格转半角、span 去壳保字、全角字母数字转半角、标题后不留空行、图片后已有空行不重复；v9 的默认完整原字体嵌入（无 fontTools 也可）、显式 `--subset-fonts`、简介/目录机械清洁及仅 `pius1` 后空行清理（保留 `biaoti2` 后空行）。
- v6：工作目录标记、`verify` 写入的验证报告、`cleanup --dry-run` 的删除影响说明与工作目录通配符提示，以及拒绝未标记目录、未验证/输出不符/被改过的成品、缺用户确认的清理安全断言。
- 用参考成品的真实中文成品（已有制作信息页与简介页）重跑 `inspect-epub`：识别出制作信息、简介、六章正文与图片角色候选；只验证检查报告，不把参考成品当交付书。

测试脚本不联网（生成测试用的最小字体文件靠本地生成），也不修改你的三本原书。


模块化说明：v11 把脚本实现拆到 `scripts/epubmaker/`，文档按“总（SKILL.md）→ 分（references/workflow.md 等）→ 细则（template.md、plan-schema.md）”组织。旧入口 `scripts/epub_restyle.py` 保留，命令行与产物不变。`epub-maker-convert` 同理拆为 `scripts/epubmaker_convert/`，细则在 `references/workflow.md`。

## v16 最新调整（隔页命名、多目录图、style-extra.css）

- **非章节起始隔页**：包括正文前、正文中、正文末的单独图片隔页，`starts_chapter:false` 时必须向用户确认：放在哪里（`before_section`，0 为正文最前、等于启用 Section 数为正文最后）、`OEBPS/Images/<image_name>`、`OEBPS/Text/<file>`。回复用 `confirm-divider <plan> <index> --before-section N --image-name NAME --xhtml-name NAME.xhtml --user-said "<原话>"` 记录；缺失或不一致 `build` 拒绝。章节起始隔页仍自动用与后续 Section 同号的 `DividerNNN.xhtml`。
- **多张目录图**：`illustrations[].contents_nav` 可标多张；两张及以上按顺序生成 `contents-illus001.xhtml`、`contents-illus002.xhtml`……，连续放在 `contents.xhtml` 前；NCX/guide 的「目录」指向第一张。单张仍为 `contents-illus.xhtml`。
- **新增 CSS 分离**：基础 `OEBPS/Styles/style.css` + 本书新增 `OEBPS/Styles/style-extra.css`。新增规则（`extra_css`、自动 `@font-face`/字体类等）先与基础规则规范化去重，剩余的才写入 `style-extra.css`，并在 `style.css` 顶部（`@charset`/已有 `@import` 后）加入 `@import url("style-extra.css");`。无新增不建文件、不加导入。
- **模板自带双 CSS**：模板有 `style.css` 和 `style-extra.css` 时，`use-template` 报告会列出两者，必须询问用户分别是否保留并运行 `template-css <plan> --style keep|drop|builtin --extra keep|drop --user-said "<原话>"`。拒绝 `style-extra.css` 时成品删除该文件及 `style.css` 中对应 `@import`；后续确有新规则才重新创建。`--style builtin --extra keep` 只有用户另行确认才可用：以技能内置 `style.css` 为基础并导入模板 extra。模板原件不修改。
