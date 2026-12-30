# epub-maker 1.05

给 DeepSeek Harness 的中文 EPUB 模板重排技能：把已有中文 EPUB，或 TXT + 图片 + 字体散件，换成用户自制成品卷的版式。**只排版，不改写书稿文字。**

## 安装与调用

把整个文件夹放在 `%USERPROFILE%\.dsh\skills\epub-maker`，在 DeepSeek Harness 中用 `/epub-maker` 调用。技能入口是 [SKILL.md](SKILL.md)。手工作为离线命令运行时在技能目录执行下列 `python scripts/epub_restyle.py ...`；通常运行 Python 3，无第三方依赖。只有用户明确要求 `--subset-fonts` 时才需要 `fontTools`。

三种素材请分开准备：

| 素材 | 用途 |
| --- | --- |
| 待排版的中文 EPUB，或 TXT + 图片散件 | 新书的书稿文字、图片与元数据来源。 |
| 用户自制成品 EPUB | **首选模板**：CSS、字体槽、目录/副封面结构、版式 class。不会把旧卷正文/简介/彩页当新书内容。 |
| 用户提供的原字体 | 成品实际使用的完整原件；默认完整原样嵌入。模板/参考卷内的字体多为子集，**不复用、不复制**，需按槽位另行提供。 |

没有自制成品时，流程照旧；页面布局优先参照仓库整书模板 [templates/book/epub-template.epub](templates/book/epub-template.epub)。[templates/pages](templates/pages) 下同时提供仓库模板 `OEBPS/Text/` 的**八个 `tmp-*.xhtml` 逐页拆分文件**，可单独查看参考页面的实际标签、类名、行内样式和内嵌 CSS。仓库模板提供页面结构、基础 CSS、副封面排版及自带配色；它不是新书文字内容的来源，字体仍需用户提供，副封面文字、页面取舍和文件名仍要确认。它是排版参考，不是可替代目检的自动成书器。

## 制作流程

先读 [SKILL.md](SKILL.md) 的边界，再在每一步按需查阅对应手册：

| 阶段 | 做什么 | 详细说明 |
| --- | --- | --- |
| 1. 检查 | `inspect-epub` / `inspect-loose` 建立工作目录；读报告、实际看全部图片，分清源书已有内容和要生成的成品页。 | [制作流程 §1](references/workflow.md)、[报告读法与计划](references/plan-schema.md) |
| 2. 确认 | 先内嵌工作目录 `images/` 的全部图片预览，再用纯文字编号提问。页面、图片角色、额外小图、命名、出版社按真实回复记录；缺一部分就停下等。 | [确认规则](references/confirmations.md) |
| 3. 模板与字体 | 先问是否有自制成品，有就 `use-template` 并沿用真实页面 DOM、class 与布局，只换内容文字；成品字体不复制，仍需用户给完整原字体。没有成品时问是否用 `templates/book/epub-template.epub`，再按需 `use-template`。读报告确认副封面、字体策略、模板 CSS。 | [模板与成品结构](references/template.md)、[字体与图片](references/fonts.md) |
| 4. 制作 | 编辑 `plan.json`，按源书顺序生成页面、副封面、目录、隔断符、正文、后记、特典；只做已允许的机械清洁。 | [计划格式](references/plan-schema.md)、[模板 CSS/class](references/template.md) |
| 5. 构建验收 | `name` 预览经用户确认 → `build` → `verify`；读警告，核对封面/副封面、目录、链接、脚注、图片和字体。 | [制作流程 §5–6](references/workflow.md)、[确认规则](references/confirmations.md) |
| 6. 交付与清理 | 报告实际成品、页数、图片/字体、警告和未用图。交付后才可 `cleanup --dry-run`，展示影响和完整路径，用户明确同意才删除工作目录。 | [交付后清理](references/cleanup.md) |

六份手册是一套：**规则以当前命令和模板为准，不靠历史版本描述。** 任何确认都必须来自用户实际回复，`--user-said` 是流程闸门，不是伪造许可的工具。

## 命令速查

先看真实帮助，别凭记忆拼参数：

```powershell
python scripts/epub_restyle.py --help
python scripts/epub_restyle.py <子命令> --help
```

常用调用（在技能目录的 PowerShell 示例，路径/文件名按实际替换）：

```powershell
# 检查
python scripts/epub_restyle.py inspect-epub .\书稿.epub --out .\work\book
python scripts/epub_restyle.py inspect-loose --help

# 用户回复后记录已覆盖的主题
python scripts/epub_restyle.py confirm .\work\book\plan.json pages images extras naming publisher --user-said "<用户实际回复>"
# 隔断符默认 biaoti1，无需记录；仅在用户明确换样式时：
python scripts/epub_restyle.py confirm-separator .\work\book\plan.json biaoti2 --user-said "<用户选择全书隔断符样式的原话>"

# 用户指定模板时
python scripts/epub_restyle.py use-template .\work\book\plan.json .\成品参考.epub
python scripts/epub_restyle.py template-title .\work\book\plan.json --value template --user-said "<用户原话>"
python scripts/epub_restyle.py template-font .\work\book\plan.json --value "<字体策略>" --user-said "<用户原话>"
# 仅当模板另带独立的 style-extra.css、需要选保留方式时
python scripts/epub_restyle.py template-css .\work\book\plan.json --style keep --extra keep --user-said "<用户原话>"
# 报告列出 CSS 冲突且用户选定后（逐项或明确整批同边）
python scripts/epub_restyle.py template-conflict .\work\book\plan.json --set C1=extra --user-said "<用户选择保留额外 CSS 值的原话>"
python scripts/epub_restyle.py template-conflict .\work\book\plan.json --all base --user-said "<用户明确每个冲突都用基础值的原话>"

# 预览并确认成品文件名/位置；省略 --dir 时默认建议 .\Dists\
python scripts/epub_restyle.py name .\work\book\plan.json
python scripts/epub_restyle.py name .\work\book\plan.json --user-said "<用户确认 FILENAME/OUTPUT 的原话>"

# 构建与验收
python scripts/epub_restyle.py build .\work\book\plan.json
python scripts/epub_restyle.py verify .\work\book\plan.json

# 交付后且再次展示影响、征得同意后
python scripts/epub_restyle.py cleanup .\work\book\plan.json --dry-run
python scripts/epub_restyle.py cleanup .\work\book\plan.json --user-said "<用户同意本次清理的原话>"
```

其他专用操作：`confirm-divider` 记录用户已确认的非章首隔页命名；`template-title`、`template-font`、`template-css`、`template-conflict` 的含义和允许值见 [确认规则](references/confirmations.md) 与 [模板](references/template.md)。用户未回复或只回复一部分时停止等用户，不拿脚本闸门替代理解。

## 当前规则（1.05）

- **小标题独立成页**：每个 `p.pius1` 小标题连同其后的内容单独生成一个 `SectionNNN.xhtml`，不能把两个小标题及其正文堆在同一页。小节顺序不变；注释定义随所属页输出。`build-report.json` 的 `section_pages` 记录原稿节号与实际页面；标题、文字目录和 `toc.ncx` 使用同一个可见标题，书名与标题内原有的全角 / 半角空格照原样保留，不能只在目录里换成另一种空格。
- **标题 / 隔断符**：只有 `p.pius1` 是小标题，写时去首尾全角空白；`p.biaoti1`、`p.biaoti2` 是全书隔断符样式，默认采用 `biaoti1`，不强制逐本追问。只有用户明确要求 `biaoti2` 或 `none` 时才用 `confirm-separator` 覆盖；不改符号文字、不编造。隔断符清掉首尾全角空格；最终成品中每个隔断符段落上方和下方都**有且仅有一个** `<p><br /></p>` 空行段（无论源稿原有几个），相邻空白仍带原来缩进。`p.pius1` 和后记/特典标题 `h4` 只清上下紧邻的空行段。
- **普通段落空白**：正文/后记段首最多去掉两个全角空格 `　`；段尾全角空格清掉。清理后普通段落中仍有连续多个 `　` 时 `build` 拒绝，检查报告按相邻段落分组并给出源 XHTML；一次把该组原文和建议都给用户，按回复改或用户明确同意保留才记录 `whitespace_layout`。
- **模板保真与字体**：有自制成品时，正文、后记、特典、简介、制作信息和目录应按参考真实页面克隆 DOM/class/布局，只换内容与资源；字体槽位从所选 CSS 的实际引用识别，模板内嵌字体一律不复制，必须由用户给全套完整原字体。没有成品时先问是否使用内置参考模板。详见 [模板](references/template.md) 和 [字体](references/fonts.md)。
- **模板制作信息与 OPF**：使用内置整书模板时，`message.xhtml` 必须原样包含模板的固定阅读声明、`p.meg` 的「制作信息」标题与 `p.message` 的横线，不删改或换成 `h4`；模板的标题/横线结构照用，源书中已确认的制作信息字段仍替换为本书内容。简介只写 `summary.xhtml`，不写进 `content.opf` 的 `dc:description`；使用模板时 OPF 的元数据排列与字段取舍按模板，不携带其 `dc:description`，模板里的出版社、出处等示例值也不冒充新书事实。
- **目录与默认路径**：源目录没有列出的后记/中记/特典，按页询问是否加入新书目录（`toc-page`）；不加入也仍留在书脊。`name` 省略 `--dir` 时默认建议运行目录下的 `Dists\`，实际预览仍需确认。
- **展示方式**：给用户看的图片直接内嵌在当前对话/确认消息；**绝不为了预览、确认或验收调用 `dsh-ego-browser`、Edge 或其他浏览器，也不启动本地预览或验收服务。** 助手需要自行看图时用图像读取工具。检查报告也不再把“打开 `images/`”当作步骤。
- **可读的 XHTML**：生成的正文、目录、简介、制作信息等页面按元素层级换行并缩进，不把整页标签挤在同一行；CSS 仍可紧凑。排版清理不修改书稿文字，只处理已确认的结构、空白与格式边界。
- **带 class 的 span**：不自动去壳或删 class；可能承载模板样式。修改前展示原句、拟议改动和影响的 CSS，逐项取得同意。无 class 的纯排版 span 可去壳。
- **符号清单**：[config/symbol-rules.json](config/symbol-rules.json) 可自行增删改。默认上下文规则为 `．`/`‧` 的间隔号或点号转换、`╳`→`×`、`♪` 保留并提醒检查字体，未列出的异常符号只提示、不擅改。普通中文标点原样保留。
- **源书已有脚注**：可按模板用 `a.duokan-footnote` 引用 + `aside` 定义 + `duokan-footnote-content` 列表，图标是每本必带的 `../Images/note.png`；不改注文、不新增注释。没有脚注仍打包 `note.png`。
- **模板内嵌 CSS**：`use-template` 会扫描模板所有 XHTML 页面，把 `<style>` 块提取并合并到生成的 `template-style-extra.css`，从生成的副封面/目录工作副本移除该块，保留行内 `style` 属性，不改模板原件。构建把内嵌 CSS 与模板独立 extra、本次 `extra_css` 一起放入 `style-extra.css`，由基础 CSS 顶部 `@import`。仅有内嵌 CSS 时不需要 `template-css` 的整份保留问答。
- **模板 CSS 冲突**：若内嵌/额外 CSS 与基础 `style.css` 在同作用域、同完整选择器、同名属性上的最终值不同，报告列出 `C1`、`C2`…和两边值。先逐项展示并询问用户选用哪边，再用 `template-conflict` 记录；`base` 保留基础侧、从生成 extra 副本移除冲突声明，`extra` 保留额外侧、从生成基础副本移除冲突声明。未记录前 `build` 拒绝，模板原件不改。这是保守的静态结构检查，不替代完整 CSS 层叠/视觉检查。
- **独立额外样式文件**：只有模板另带独立 `style-extra.css` 才用 `template-css` 选整份保留方式；保留基础时以用户模板为准，不叠加内置 CSS。
- **小标题可选**：用户说没有就不追问不编造；文件名中用「大标题 + 序号」即可。文件名预览的字段格式见 [计划格式](references/plan-schema.md)。
- **字体**：默认原样完整嵌入；`--subset-fonts` 是用户明确同意后的可选项，只在成品副本上按槽位子集化，缺字或失败时报告，不通过改字/换字来凑。槽位、模板字体确认与失败处理方法见 [字体与图片](references/fonts.md)。
- **XML 与排版输出**：全部成品 XHTML、OPF、NCX 的 `&` 和全角 `＆` 输出为 `&amp;` 且不重复转义；XHTML 按结构缩进、标签分行，CSS 紧凑。全角拉丁字母数字按已规定边界改 ASCII，不改正文意义。
- **已移除的功能**：没有日文原档对照、简繁转换或日文 span 标注流程。要超出只排版范围的内容改写，说明越界，不用样式操作替代。

## 模板与资源位置

| 内容 | 位置 |
| --- | --- |
| 强制流程与规则 | [SKILL.md](SKILL.md) |
| 制作流程手册 | [references/workflow.md](references/workflow.md) |
| 确认问题、记录命令、闸门 | [references/confirmations.md](references/confirmations.md) |
| 计划与块的字段形状 | [references/plan-schema.md](references/plan-schema.md) |
| 成品目录、模板、副封面、CSS、脚注 | [references/template.md](references/template.md) |
| 字体与图片 | [references/fonts.md](references/fonts.md) |
| 交付后清理 | [references/cleanup.md](references/cleanup.md) |
| 兜底基础样式 | [assets/style.css](assets/style.css) |
| 参考模板逐页拆分 | [templates/pages](templates/pages)：`tmp-cover.xhtml`、`tmp-title.xhtml`、`tmp-message.xhtml`、`tmp-summary.xhtml`、`tmp-illus1.xhtml`、`tmp-contents.xhtml`、`tmp-section000.xhtml`、`tmp-postscript.xhtml`；与整书模板内的页面逐字节一致，对应归档内的原文件名见该目录说明 |
| 仓库整书参考模板 | [templates/book/epub-template.epub](templates/book/epub-template.epub)：无用户自制成品时优先用它；副封面页内嵌 `tco1`–`tco3` 配色 |
| 符号清单 | [config/symbol-rules.json](config/symbol-rules.json) |
| 注释图标 | [assets/Images/note.png](assets/Images/note.png)：原名、原字节进入每本成品 `OEBPS/Images/note.png` |
| 新增样式 | 成品 `OEBPS/Styles/style-extra.css`，基础 CSS 顶部 `@import`；没有新增则不创建 |

用户提供的成品卷/原字体/原书属于用户，不写入技能目录。工作目录和中间产物放运行目录的 `_epub-maker-data/epub/<task>/`（具体用 `--out` 或打印的路径）。

## 验证后清理

只在 `verify` 通过且成品已交付之后，才展示 `cleanup --dry-run` 的删除影响和完整待删路径，询问是否删除本次**工作目录**。用户明确同意才执行；拒绝或不答就全部保留。已交付成品、输入原书/模板、用户字体、技能目录和其他目录都不删；删后要重建必须重新 inspect。完整边界、回退说明与失败处理见 [交付后清理](references/cleanup.md)。

## 测试与维护

```powershell
python tests/test_smoke.py
```

测试只用合成书稿与临时最小字体，不访问网络；测试工作目录保留在 `test-work/`。失败时先读失败断言和对应临时目录，不要改测试来迎合错误输出。维护技能先改工作副本、跑完整测试，再同步仓库与技能安装目录。
