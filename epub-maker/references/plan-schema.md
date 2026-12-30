# 工作目录与计划格式

## 计划在流程中的位置

`inspect-epub` / `inspect-loose` 生成工作目录及 `plan.json`。它是源书到成品之间的可编辑草稿：

- 不要修改源 EPUB/TXT。需要改正文布局时在计划中写块引用或编辑工作目录里由检查生成的 blocks 副本。
- 不要手写覆盖检查结果里的 `source`、确认记录或内部候选；只改与本次决定相关的字段。JSON 用 UTF-8。
- `confirm`、`name`、`confirm-divider`、`confirm-separator` 与模板命令会写计划文件；改完后重新读，避免覆盖它们的更新。
- `build` 读计划并生成成品；`verify` 对照计划与成品。`plan.json` 是操作记录，不是公开电子书格式。

下面是常用形状和实际字段。内部 `candidates`、`template_clone`、`title_judgment` 等由工具写，不要求手抄；遇到不认识的字段先看报告或代码，不要删了求通过。

## 顶层字段

| 字段 | 作用 |
| --- | --- |
| `mode` | `"epub"` 或 `"loose"`，由检查命令决定。 |
| `source` | 源书路径或散件输入根目录；不在构建时拿别的源替换。 |
| `output_dir`、`output`、`output_confirmed`、`output_confirmation` | `name --dir` 预览后确认的目录、完整成品路径。输出确认保存用户原话及当时解析的路径/文件名，改了命名要重来。 |
| `confirmations` | 用户实际回复：`pages`、`images`、`extras`、`naming`、`publisher`，及可选 `heading_fallback`、`trailing_divider_naming`、`whitespace_layout`（保留正文连续全角空格时）。由 `confirm` 写。`inspect` 报告的连续全角空格按源文件、连续性段分组，须展示整组再问。 |
| `naming` | 本书命名字段，见下。 |
| `metadata` | 实际写入 OPF 的元数据；由命名对齐，并保留源书有依据的字段。 |
| `cover` | 封面资源，通常是 `OEBPS/Images/cover.jpg`（源包内路径或实际格式）；没有图/确认省略才有特殊空态，不能凭空造封面。 |
| `illustrations` | 彩插列表。每项可为图片路径字符串，或 `{source, contents_nav}`；`contents_nav: true` 表示这一张经确认是目录图，生成目录图页。 |
| `dividers` | 独立隔页列表，见下。 |
| `sections` | 正文页列表，顺序即生成/书脊顺序。可 `omit` 单节（只在用户知情时）。 |
| `postscript`、`ebook` | 后记/特典对象（含 `title`、`items` 或 `blocks_file`），没有时为 `null`/`"omit"`。用户未见过的骨架不能当成品。特典存在与否还影响文件名 `bonus`。 |
| `message`、`summary` | 制作信息/简介对象，或省略值；不是模板正文的存放处。简介只生成 `summary.xhtml`，`metadata.description` 不写入 OPF。 |
| `extra_images` | 额外资源决定，每项至少 `source` 和用户确认的 `keep`（布尔）；`keep` 未填不能擅自假定。 |
| `items` | loose 模式整体输入的条目；EPUB 正文读取在 `sections[].items` 等。以生成的为准。 |
| `fonts_dir` | 工作目录或绝对路径指向用户提供的字体目录。 |
| `title_xhtml` | 副封面文件的路径，相对计划目录或绝对值。`title.xhtml` 输出的内容来自这里；缺失则生成空白提醒，不能直接交付。 |
| `extra_css` | 本次新增样式文件路径（相对计划目录或绝对值）；输出落在 `style-extra.css`。 |
| `separator_style` | `confirm-separator` 写的整本选择 `{class: "biaoti1"|"biaoti2"|"none", user_said: "..."}`。 |
| `directory_choices` | 源目录未列出的辅助页是否加入新目录，由 `toc-page <plan> postscript\|ebook include\|exclude --user-said "..."` 写入 `{include, user_said, ...}`。源目录已列的沿用；不加入也不删书脊页。 |
| `template_clone`、`template_confirmations` | `use-template` 导入状态（CSS 路径/来源、是否需独立 extra 取舍、基础与额外 CSS 冲突 `css_conflicts`）及 `template-title`、`template-font`、`template-css`、`template-conflict` 的真实回复（`css_conflicts` 逐项记录）。 |

路径可以是工作目录相对值或绝对路径；最终写入成品的图片名由计划指定/归一化。不要让用户系统临时路径成为不该打包的相对资源。

## `naming`：名字与元数据

```json
{
  "author": "作者名",
  "title": "大标题",
  "volume": "03",
  "subtitle": "可选的小标题",
  "script": "简",
  "edition": "日翻",
  "self_made": true,
  "label": "",
  "bonus": true,
  "compact_volume": false
}
```

- `author`、`title`、`volume`、`script`、`edition` 要非空；`script` 为 `简`/`繁`，`edition` 为 `日翻`/`台版`。这两项是用户已确认的书稿属性的元数据表示，不自动把繁体原文转成简体或反过来。
- `volume` 接受 1–4 位阿拉伯数字或大写/小写罗马数字。文件名/OPF 的阿拉伯卷号至少两位，`3`→`03`、`13`→`13`；三位/四位保持；罗马数字规范化为大写。**副封面上的展示卷号不补零**（`3` 仍显示为 `3`）。
- `title` 是已去除卷号的大标题。`subtitle` 可选；没有就是正常情况，文件名和显示标题不留空括号/额外空格，metadata 只含实际有依据的部分。
- `self_made: true` 时文件名含 `[自制]`，否则不含；`bonus: true` 时含 `[追加特典]`，而且必须与计划确实有 `ebook` 内容一致（`ebook` 存在则 bonus 必须 true，反之 false）。`label` 仅为命名记录，不拼在文件名里；未自制时须空。
- 文件名组成：`[作者] 大标题 卷号 小标题 [自制(可选)] [简/繁] (日翻/台版) [追加特典(可选)] -DSH制作.epub`。卷号紧随大标题：终句标点结尾（`！!？?。 」』）)` 等）默认不额外插入空格；`compact_volume` 可显式改。小标题仍是另一个的空格分隔字段。
- 显示标题（`dc:title`、`toc.ncx` 的 `docTitle` 等）由大标题 + 卷号（+ 小标题）组成，不包含 `[自制]` 等文件标签。语言 `简`→`zh-CN`、`繁`→`zh-TW`，作者进入 creator，`subjects`/`rights` 等按实现写入。出版社必须确认，不能从模板默默沿用。
- 使用 `name` 预览并确认，而不是只把上表当确认。若用户给的信息无法映射到格式（例如无卷号单卷或特殊版本），不要编数字；问用户期望的命名，并把不得自动猜的字段记录在确认原文中。当前格式器要求卷号，因此确实不适用时应先问如何命名。

## 页面内容对象

### 正文 `sections`

EPUB 示例：

```json
{
  "title": "第一章 开始",
  "items": [
    {"type": "text", "source": "OEBPS/Text/ch1.xhtml"}
  ]
}
```

`items` 以生成的计划形状为准，通常引用源 XHTML 整页或段落；`source` 只有确实属于那一章的内容才引用。章节头部由源书已有的标题生成；`title` 可用于目录等，但不能把不在原地的段落硬当标题。如果源缺标题、要由 `title` 回退补一个，须先问并记录 `heading_fallback`。

Loose 示例：

```json
{
  "title": "第一章 开始",
  "blocks_file": "blocks/Section000.json"
}
```

`inspect-loose` 生成的 `blocks/SectionNNN.json` 是段落块数组；典型 `{kind:"heading", level, text, html}`、`{kind:"para", text, html}`。只按用户确认的边界重排块；不重写 `text`/`html` 里的句子。插图等更复杂块保留生成器给的字段。后记、特典和制作信息的 loose 对象同理可有 `blocks_file`。

### 隔页 `dividers`

```json
{
  "source": "OEBPS/Images/divider1.jpg",
  "before_section": 1,
  "starts_chapter": true
}
```

- `before_section` 是**生效正文节列表**（不算 `omit`）的 0 基插入点：`0` 是正文最前，`1` 是第一节后/第二节前，…，等于节数表示最后一节后。
- `starts_chapter: true` 表示它是某章前的章首隔页，参与 NCX 的该章入口；页面为自动编号的 `DividerNNN`，与紧随其后的 `SectionNNN` 编号一致。有多个章前隔页时生成各自的 Divider 页。
- `starts_chapter: false`（或未指定为 true）的隔页仍独立成页，但必须问清位置、成品图名和 XHTML 名，用：

  ```powershell
  python scripts/epub_restyle.py confirm-divider .\work\book\plan.json 0 --before-section 1 --image-name map.jpg --xhtml-name Map.xhtml --user-said "<用户原话>"
  ```

  `index` 是该对象在 `dividers` 数组的 0 基索引。图片名是安全 basename，保留支持的图片扩展名，不能含路径/`..`；XHTML 名是安全 basename，不能与保留页名或自动编号页冲突。程序把确认写入 `naming_confirmation`，目前不会替你验证用户真说过这些话；助手负责问真实问题。改变位置/名字要重新确认。
- 末尾隔页没有自然的后继节号，须先确认命名；不要把尾部页随意并进最后节或冒充正文插图。不要交换章节顺序来适配隔页编号。

### 制作信息 `message`、简介 `summary`

`message` 可为 `{ "items": [{"type":"text","source":"OEBPS/Text/colophon.xhtml"}], ... }`，建议直接引用真实源制作信息页。设计只把对应字段/段落套模板样式：保留链接（为普通 URL 生成可点击链接时只在明确可识别的文本内，不改字）、横线分隔、免责声明和阅读提醒各自的布局；不要把整本标题当制作信息，也不要替源页乱补字段。使用内置整书模板时，`message.xhtml` 固定包含 `p.meg` 的「制作信息」标题、`p.message` 的横线及原样 TSDM 阅读声明（[准确固定块](template.md#固定制作信息声明)），不改成 `h4`、不删除声明；源书真实制作信息按同一模板结构排入。若检查报告提示 `message_title_only`，要问用户原件是否齐全、是否暂缺或省略。

`summary` 可为 `{ "text": "第一段\n第二段", "source": "OEBPS/Text/zwji.xhtml" }`。`text` 必须是源书真正简介或用户提供的简介，换行分段；没有就空着并询问，绝不用模型概括正文代替。简介机械清理仅在其自身页面适用（去行首缩进、全角字母数字转 ASCII、空白行清理），不套用正文的整段清理。简介只在 `summary.xhtml`；`metadata.description` 可由检查阶段保留旧值作来源记录，但 `build` 不把它写入 `content.opf`，也不得新增 `dc:description`。使用内置模板时 OPF 元数据按模板的字段类型与顺序排列，不带模板的示例出版社、出处或简介。

### 后记、特典

`postscript` 与 `ebook` 对象通常 `title` + `items`（引用真正的后记/特典源 XHTML）或 `blocks_file`（散件）。省略是用户确认后的计划决定。Ebook 存在则 `naming.bonus` 必须准确。不要把正文章节挪进后记页冒充；也别忘了后记/特典各自的标题样式为小标题 `h4`，只清它上下空行。正文每个 `pius1` 小标题及其后续内容独立成一个 `SectionNNN.xhtml`；`sections[]` 仍按源稿逻辑节填写。`build-report.json` 的 `section_pages` 记录每一节拆出的一个或多个实际页面；不要为目录/导航私自治标题。正文标题、`contents.xhtml` 与 `toc.ncx` 的可见标题一致，原有全角或半角空格照用。

## 模板确认与资源目录

- `use-template <plan> <template.epub>` 把模板信息写入 `template_clone`、在工作目录放标题候选（`template-title-…xhtml`）、目录候选（`template-contents-…`）、样式副本与 DOM 原型（`prototypes` 记录来源与角色），并写 `template-report.md`。它**不复制任何模板字体**，`fonts_copied` 恒为空；`reference_font_files` 只告知不要使用的引用文件，`font_slots` 是最终 CSS 实际引用到的槽位。计划 `title_xhtml` 指到候选；只改它的可见文字，别修改模板原书。
- `template_confirmations.title_mode` 和 `.font_policy` 是含 `value` 与 `user_said` 的记录。通过 `template-title`、`template-font` 或使用 `use-template --title-mode --font-policy --user-said` 写入。`value` 可按实际答复描述，通常副封面用 `template`（沿用模式）或 `custom`（另排）；不要只因为程序接受任意非空字符串就乱写。
- `template_confirmations.css` 含 `style`、`extra`、`user_said`，由 `template-css` 写入。选项与报告影响见 [模板与成品结构](template.md)。模板 CSS 选择是路径闸门，也要实际核对模板报告中的样式效果。
- `extra_css` 是**本次书**追加文件，不是模板复制件。你可以在其中定义副封面方案、对模板原类不合适的局部样式等；build 把有效新规则追加到成品 `style-extra.css`。不要整份重贴模板 CSS，以免重复规则/字体名冲突。模板自带的页内 `<style>` 在导入时自动提取为额外 CSS 来源；若模板另有独立 `style-extra.css`，其处理看 `template-css` 确认结果，不能与本次新规则混为一谈。若 `template_clone.css_conflicts` 有 `C1`…，用 `template-conflict` 逐条记录用户选择；未处理时 build 拒绝，处理只修改生成的副本中的对应声明。

## 模板原型与成品页面

- 有用户自制成品或已确认使用仓库模板时，生成器优先复用原型中的页面 DOM、类和布局，只替换为新书真实内容与资源；仅在用户确认后局部改写。`template-report.md` 与 `build-report.json` 的 `template_prototypes` 逐页记录来源、状态与替换项：`cloned` 为实际克隆，`cloned-by-contents-builder` 为沿用目录原型，`fallback` 为尝试沿用但目录条目对不上而回退通用生成（`reason` 记录原因），`no-prototype` 为参考没有对应原型而采用通用生成。未沿用原型的页面也须向用户说明，不能声称已沿用参考版式。
- 模板报告中的字体文件名只是说明，不是可复制的字体。成品所用槽位均须用户在 `fonts_dir` 提供完整原字体；缺失时 `build` 拒绝，不能拿参考卷子集改名充数。
- 模板克隆的页面、内置参考页与普通生成页都使用可读缩进：每个 XHTML 元素按层级分行。正文页由 `pius1` 切分后，原有正文顺序、每页唯一小标题、成品后记/特典紧邻段落的空行清理及隔断符上下各一个 `<p><br /></p>` 的规则不变；`verify` 检查结构、资源引用、脚注锚点与清理规则。

## 符号规则

文件 `config/symbol-rules.json` 的顶层为 `version`、`description`、`rules[]`。每条 `char` 必填，可按三种形状写：

```json
{"char": "．", "replace": [{"when": "between_cjk", "with": "·"}], "otherwise": "ask"}
{"char": "╳", "action": "replace", "replacement": "×", "when": "always"}
{"char": "♪", "action": "keep", "when": "always", "warn": true}
```

- `action`: `replace` 或 `keep`；缺省也可由 `replace`/`replacement` 规则表示。`when`: `always`、`between_cjk`、`between_digits`。`otherwise`: `ask` 或 `keep`。各条可含 `note`。
- CJK 判定包含汉字、假名及相应区段；数字条件检查前后是数字。`replace` 是有序的条件列表，第一条命中生效；未命中时不会擅自替换。`ask` 条目实际也保留原字符，没有自动弹窗；助手在构建前读到未解的候选时应把段落给用户确认，不能把配置当成自动许可。`♪` 的 `warn` 只提醒检查字体字形，不改字。
- 可以新增/删除/改某条规则，但每次改动都保存为 UTF-8 JSON。重新运行检查/构建会载入新规则；若改变源文可读写法，要说明并让用户知道规则的效果。普通中文标点不在清单里，绝不趁清理改写。
- 默认规则：`．` 仅 CJK 间→`·`；`‧` 数字间→`.`、CJK 间→`·`；`╳`→`×`；`♪` 原样并提醒。`otherwise` 或未知符号需要用户决定时，给原文和语境，不自己补规则再构建。

## 确认字段的读取方式

`confirmations.<topic>.user_said` 或专用字段必须是用户真实答复的非空内容。`separator_style` 存独立 `{class, user_said}`；不要只写 `separator_style` 而遗漏确认。`output_confirmation` 是 `name --user-said` 才写的预览确认。`output_confirmed` 等布尔值不是替代用户同意的证据。若发现旧计划字段、缺项或不确定之处，先读生成代码/报告并问用户；不要手工伪造结构过关。

## 内置、已知边界

- 当前入口按标准库实现；默认不改源文件，输出新 EPUB。字体子集化取决于用户明确 opt-in 与 `fontTools`，默认完整嵌入。
- 成品使用 `OEBPS/content.opf` + `toc.ncx`；EPUB2 风格的包结构足以给常见阅读器，不应当作严格 EPUB3/可访问性认证。
- 模板是“版式参考”，不是可抄袭内容；遇到源信息缺失或与模板不一致，以用户确认和真实源书为准。工具验证 XML/引用/锚点等有限项，不等于目检通过或法律意义上的授权证明。
