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
12. 运行 `cleanup --dry-run`，把影响说明和整个工作目录的删除通配符（`<work>\*`）发给用户并等待回复；同意才按回复清理，不同意则全部保留。未完成第 11 步不得询问清理。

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
    - 每个正文段落及后记段落只去掉**开头最多两个全角缩进 `　`（U+3000）**（v13）：1 个去 1 个，2 个或更多只去最前面 2 个，其余保留。段首半角空格不删；句子中间和结尾的 `　` 一律保留。装饰用的 `＊　＊　＊` 分隔符整块保留，不改符号或空格。
    - 正文与后记中用于排版的 `<span …>…</span>` 外层标签去掉，只保留标签里面的文字与已有内容，不丢弃也不改写文字。
    - 正文与后记出现全角数字 `０-９` 或全角拉丁字母 `Ａ-Ｚ`、`ａ-ｚ` 时逐个改为对应的半角 ASCII（例如 `１９３１`→`1931`、`ＢＡＣＣＡＮＯ`→`BACCANO`）；中文标点（如 `！`、`？`）保持原样。
    - 章节标题 `p.pius1` 之后的空行只保留排版要求的块间空白，不保留 `<p><br /></p>` 空行段。
    - 正文图片块之后若源文紧接着已有空行段（`<p><br /></p>`，含 `<br/>` 写法），不再自动补第二个空行；没有时才按模板补一个。章节末尾仍不补。
    - 这些清洁是机械的「只删空格/去外层 span/换半角字母数字/去重复空行」，不得顺手改错别字、润色、改写句子或增删内容；`verify` 也按同一规范核对文字保持。
14. **字体默认整份嵌入（v9）；简介/目录也做机械清洁。** 用户提供原字体并经确认槽位后，默认把完整原字体按槽位改名/复制进成品，不删字形、不要求 `fontTools`、不缺字拒绝。只有用户明确要求并传 `--subset-fonts` 时才子集化；缺字或失败把原始报错反馈用户。`summary.xhtml` 和 `contents.xhtml` 只对显示文字节点执行去掉段首全角空格、句内全角空格改半角、全角数字/拉丁字母改 ASCII（模板克隆的目录 class/style、标签、链接目标不变）。空行只清 `p.pius1` 后紧邻的空行段，**`biaoti2` 后的空行保持原样**。
15. **输出空白与无标题正文（v10）。** `build` 在打包前对所有页面执行 `compact_xhtml_markup`，对成品 `style.css` 执行 `compact_css`：前者把标签间多余空行压成恰好一个空行（`\n\n`），后者删除空行与行尾空白；源文字不被修改。正文 `Section*.xhtml` 的第一个正文块应该是 `p.pius1` 或 `biaoti2` 开头的小标题，`body` 后直接进入标题块，不插入凭空的 `<p><br /></p>` 空段。如果源书没有类似小标题的内容，**不得自行用章节名补标题，也不得合并段落**：必须先向用户说明哪一节缺少标题，问清是否允许用已确认的目录标题生成 `p.pius1` 并移除其后的空行段；收到真实回复后用 `confirm <plan> heading_fallback --user-said "<用户原话>"` 记录。用户不同意则不生成标题，保留原结构并继续按用户指定方案处理；`build` 缺少该确认会拒绝。
16. **v12 标题去重、段首空白与序号、元数据、命名。**
    - 自动补标题前检查本节开头几个非空块：若已经有一段纯文字与将生成的标题完全相同，把那一处改成唯一的小标题 `p.pius1`，不再插入第二份；没有重复才在开头生成。只去重，不删其它正文。
    - 正文与后记只去掉段落开头最多两个 `　`（v13）；段首半角空格、更多缩进和中间/结尾的 `　` 都保留。`summary.xhtml`/`contents.xhtml` 的旧清洁规则不变。
    - `DividerNNN.xhtml` 从 `Divider000.xhtml` 开始编号，`NNN` 必须与紧随其后的 `SectionNNN` 一致（第 0 个 Section 前是 `Divider000`，第 1 个前是 `Divider001`）。正文末尾的隔页没有下面的 Section，**不得自行编号**，必须先问用户命名方式并运行 `confirm "<plan>" trailing_divider_naming --user-said "<用户原话>"`。
    - `dc:publisher` 必须向用户确认；有模板时先告知模板中的出版社并问是否沿用。得到真实回复后运行 `confirm "<plan>" publisher --user-said "<用户原话>"`；缺该类确认 `build` 拒绝。
    - `dc:language` 按确认的 `naming.script`：`繁` → `zh-TW`，`简` → `zh-CN`。`dc:title`、`toc.ncx` 的 `docTitle/text` 用 `大标题 序号 小标题`，无小标题用 `大标题 序号`。文件名/OPF/NCX/目录中的数字序号至少两位（`3`→`03`，`13`→`13`）；**title 副封面上的卷号不补零**（`3`）。罗马序号（如 `XII`）保留并放行。
    - 自制文件名格式：`[作者] 大标题 序号 小标题 [自制] [简/繁] (台版/日翻) -DSH制作.epub`；无小标题则省略小标题。不再拼接 `~label`；`[追加特典]` 仅在 `bonus: true` 时追加。序号不是阿拉伯数字/罗马数字或大小标题不清楚时向用户确认，不要猜。

17. **v14 临时目录、浏览器与正文识别边界。**
    - 所有临时产物（工作目录、preview、候选报告、临时字体/CSS、测试副本）一律放在当前会话工作区的 `_epub-maker-data\` 下，不再写到系统临时目录、技能安装目录或用户桌面的随意位置。`inspect-epub`/`inspect-loose` 不指定 `--out` 时默认创建 `<当前目录>\_epub-maker-data\epub\<时间-任务>`。仍然遵守：同意清理才删除。
    - 不随手安装、打开或调用用户的浏览器、应用商店或无关程序。需要浏览器时，只有已安装的 `dsh-ego-browser` 可以按任务使用；没有或需要安装别的工具时，先向用户说明原因并询问，得到同意再继续。不要关闭或改动用户的浏览器标签页、登录状态或设置。
    - 源书的无标题正文页且不在原 TOC 里，若位于第一个正式章节正文之前，通常应独立成文，放在正文最前（`Section000.xhtml` 起，后续 Section/Divider 编号顺延），并建议列入目录后由用户决定显示标题；这只是候选，必须向用户确认标题、序号与是否纳入目录，不得擅自合并或丢弃。详见 `references/workflow.md`。
- `<p>` 以全角空格缩进且内容只有 `──`/`…` 等符号时，是正文叙述或停顿，不得因为字符都是装饰符就改成 `biaoti1` 分隔符；只有明确 class 或未缩进的独立装饰符才算分隔符（v15 修复）。例如 `<p>　　──……</p>` 只清掉段首两个 `　` 后成为普通 `<p>──……</p>`，不添加 `biaoti1` 或上下空行段。分隔符判定必须对清理前原文作出并随归一化块保留，不能在清理后重新判定。

## v16 补充规则（优先于上文旧描述）

- **非章节起始隔页必须逐张确认位置和两个名字。** `dividers[].starts_chapter: false` 的图片，不论在正文前、正文中还是正文末尾，都不得使用默认 `dividerNN`/`DividerNNN`。先向用户展示源图、预览和候选位置，并明确问：①放在正文最前、第几个 Section 之前还是正文最后；②成品 `OEBPS/Images/` 图片文件名；③成品 `OEBPS/Text/` XHTML 文件名。得到真实回复后运行：

  ```powershell
  python scripts/epub_restyle.py confirm-divider "<work>/plan.json" <0-based index> --before-section <N> --image-name "<map.jpg>" --xhtml-name "<Map.xhtml>" --user-said "<用户原话>"
  ```

  `before_section=0` 是正文最前，等于启用 Section 数时为正文最后。命令会把三个值和用户原话写入该隔页的 `naming_confirmation`；缺字段、缺记录或记录与当前值不符时 `build` 拒绝。旧的 `trailing_divider_naming` 确认已被此规则取代。`starts_chapter: true` 的章节起始隔页仍自动用与后续 `SectionNNN` 对应的 `DividerNNN.xhtml`，不需要这个确认。
- **多张目录图**：`illustrations[].contents_nav` 可标多张。两张及以上时，按 `illustrations` 的顺序生成 `contents-illus001.xhtml`、`contents-illus002.xhtml`…，全部连续放在文字 `contents.xhtml` 前；用户必须确认是否都做成目录图页、顺序如何。NCX/guide 的「目录」只指向第一张。只有一张且已确认是目录图时仍叫 `contents-illus.xhtml`。用户拒绝多张时按回复只选一张或全部改为普通彩页。
- **新增 CSS 独立成 `style-extra.css`。** 有模板时基础是模板的 `style.css`（多个普通 CSS 仍合并到这里）；没有模板时基础是内置 `assets/style.css`。本书新增的 `extra_css`、副封面/其他页专用规则、自动补的 `@font-face`/`.font` 规则，先与基础 CSS（以及保留的模板 `style-extra.css`）逐条规范化去重；相同规则不重复写。其余新增规则写入成品 `OEBPS/Styles/style-extra.css`，并把 `@import url("style-extra.css");` 放在成品 `style.css` 开头（`@charset`/已有 `@import` 之后、普通规则之前）。无新增则不创建空文件、不添加导入。`@import` 位置使模板规则在同优先级冲突中优先。
- **模板已有 `style.css` 和 `style-extra.css` 时**，先看 `template-report.md` 并询问用户分别是否保留两份内容；回复后运行：

  ```powershell
  python scripts/epub_restyle.py template-css "<work>/plan.json" --style keep|drop|builtin --extra keep|drop --user-said "<用户原话>"
  ```

  - 都保留：成品保留两份，确保 `style.css` 顶部有效导入，新增规则追加到已有 `style-extra.css` 并去重。
  - 保留 `style.css`、不保留 `style-extra.css`：从成品 `style.css` 删除指向它的 `@import`，移除模板 `style-extra.css`；若之后有全新规则，再创建只含新规则的 `style-extra.css` 并恢复导入。
  - `--style builtin --extra keep`：必须再向用户确认后使用，表示不用模板 `style.css`，以技能内置 `style.css` 为基础并导入保留的模板 `style-extra.css`。不得自动选择这个分支。
  - 两份都不保留：--style drop --extra drop，使用内置兜底 CSS。只删成品/工作副本，不改原模板 EPUB。缺该确认时 `build` 拒绝。
  - 只有 `style.css` 的模板无需问此问题；只有 `style-extra.css` 的模板按普通 CSS 合并为 `style.css`；模板导入缺失文件或其他异常会在模板报告列出，先问用户处理方式，不静默删无关导入。

## 确认闸门（强制，先于任何编辑）

**`inspect-*` 成功、报告写好或用户最初给了输入/输出路径，都不是开始定案或构建的许可。** 报告和 `plan.json` 只是草案；确认闸门未通过就停下。

1. 运行 `inspect-epub` 或 `inspect-loose` 后，先读报告、打开候选图，整理出页面识别、图片角色、特典/后记与命名，以及“是否制作副封面、是否采用模板样式只换文字/模板中的英文名、副标题、书名、卷数、作者、画师等字段如何填”、字体槽位、是否有日文原档等待确认问题（其中日文原档在流程一开始就应先问）。**把清单发给用户（可用 `ask_user_question`）后立即结束本轮，等真实回复。**
2. 收到用户实际回复之前：**不得编辑 `plan.json`、`blocks/*.json` 或 `title_xhtml`；不得运行 `confirm`、`name --user-said`、`build`。** 只读检查可以做，但不能把自己的推荐、默认值或沉默当成回复。
3. 收到回复后，只记录用户实际回答过的事项；把用户原话逐字交给脚本：

   ```powershell
   python scripts/epub_restyle.py confirm "<work>/plan.json" pages images extras naming --user-said "<用户实际回复原话>"
   ```

   只答了部分事项就只传对应的项（可用项：`pages`、`images`、`extras`、`naming`、`publisher`）；其余保持 `null`，继续问并停下。**绝不能把你的提问、自己的建议、猜测或编造的“用户同意”写进 `--user-said`。** 用户明确授权你决定的事项，才把授权原话记录到对应项。`publisher` 必须问清出版社文字或是否沿用模板；有正文末尾隔页时还要问清其命名并记录 `trailing_divider_naming`。若确认清单或 `build` 预检指出某一节没有源 `pius1`/`biaoti2` 标题，必须单独问“是否允许用该节目录标题生成小标题并移除后面空段”；得到回复后运行 `confirm "<work>/plan.json" heading_fallback --user-said "<用户原话>"`。
4. 页面/图片/特典确认后，再按回复修改 `plan.json`、制作副封面。`build` 缺少任何确认都会拒绝；不要手动改 `confirmations`、`output_confirmed` 或校验代码绕过，也不要把“已运行 `name --dir`”当作确认。
5. 文件名与路径是**再一次独立确认**：运行 `name --dir` 只是给候选。把 `FILENAME:`/`OUTPUT:` 原样发给用户后再次结束本轮；收到实际回复后才运行 `name --user-said "<用户实际回复原话>"`。改目录、命名选项或卷号后要重新预览、重新等回复。

## 随身文件

- `scripts/epub_restyle.py`：命令入口。实现拆在 `scripts/epubmaker/`，各命令与参数保持不变。
- `scripts/epubmaker/common.py`：异常和公共工具；`source.py`：源书读取；`inspect.py`：检查报告；`confirm.py`：确认与命名；`japanese.py`：日文样式证据与逐项确认；`render.py`：排版；`fonts.py`：字体；`template.py`：成品模板克隆；`build.py`：构建；`verify.py`：验证；`cleanup.py`：清理；`cli.py`：命令分发。
- `assets/style.css`：末带 `.upper` 的兜底模板（仅在没有成品模板 CSS 时使用）。普通书的新增样式写到 `extra_css`，构建时追加到成品副本。用成品卷作模板时，成品卷自己的全部 CSS 按 manifest/引用顺序合并到 `template_clone.css_file`，这份模板 CSS 就是成品 `OEBPS/Styles/style.css` 的唯一基础，不再叠加 `assets/style.css`；模板多 CSS 内部冲突按文件顺序后写优先，本书 `extra_css` 最后追加。`assets/Images/note.png` 每本必带、原名原字节不改；其他用途不明的小图（如 `item.png`）逐项向用户确认是否保留。
- 成品 `style.css` 会压缩成紧凑 CSS（去空行）；各生成 XHTML 去掉标签间多余空行，只保留一个空行（`\n\n`）。

## 模块索引（总 → 分 → 细则）

每次使用本 skill，先读本文件；再按当前步骤读取对应“分”文档。读取后方可执行该步骤，不得跳步或合并步骤。

| 阶段 | 何时读 | 文档 |
| --- | --- | --- |
| 确认闸门 | 任何编辑、确认记录或构建前 | [`references/confirmations.md`](references/confirmations.md) |
| 完整工作流 | 每本书，按阶段顺序 | [`references/workflow.md`](references/workflow.md) |
| 字体确认 | 确认字体槽位、缺字、嵌入或子集化前 | [`references/fonts.md`](references/fonts.md) |
| 日文样式对照 | 用户给出日文原档路径后 | [`references/japanese-style.md`](references/japanese-style.md) |
| 模板与页面（细则） | 写 plan、副封面、目录、脚注、克隆模板时 | [`references/template.md`](references/template.md) |
| 字段契约（细则） | 读写 plan.json、blocks、报告字段时 | [`references/plan-schema.md`](references/plan-schema.md) |
| 交付后清理 | build 成功、verify 通过、交付说明完成后 | [`references/cleanup.md`](references/cleanup.md) |

命令都在本 SKILL.md 所在目录执行；核心只用 Python 3 标准库。默认不运行字体子集化，也不需要 `fontTools`；只有用户明确要求时给 `build` 加 `--subset-fonts`，此时需要 `fontTools` 提供 `pyftsubset`，失败或缺失就停止并把完整错误交给用户查看。`<work>` 是为这本书新建的工作目录，放在当前工作区下，不要写进源书文件、不要覆盖原始 EPUB。
