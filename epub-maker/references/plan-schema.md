# `plan.json` 与散件 `blocks/*.json`

`inspect-*` 会生成一份带合理默认的 `plan.json`，你修改的是这个 JSON，而不是源书。路径可以写绝对路径；相对路径相对 `plan.json` 所在目录解析。写 JSON 时保持 UTF-8。

## 顶层字段

| 字段 | 含义 / 取值 |
|---|---|
| `mode` | `"epub"` 或 `"loose"`；不要改。 |
| `source` | epub：源 EPUB 绝对路径。loose：对象，含 `title`、`author`、`text_files`、`images_dir`、`fonts_dir`。 |
| `confirmations` | 用户对五类事项的实际回复，每项 `null` 或 `{"user_said": "用户原话"}`：`pages`（页面识别/正文顺序/制作信息与简介与副封面去留）、`images`（封面及每张图的角色、顺序、未用图）、`extras`（后记/特典/是否追加特典）、`naming`（作者、书名、卷号、台版或日翻、简繁、自制标签）、`japanese`（有没有日文原档）。前四类只用 `confirm <plan> <topics...> --user-said "<用户实际回复原话>"` 写入；`japanese` 只由 `japanese` 命令写入（通用 `confirm` 拒绝该主题）。`inspect-*` 初始化为全 `null`，五类都有非空记录前 `build` 拒绝。 |
| `japanese` | 可选的日文原档决定。初始 `null`；`japanese <plan> --user-said "<用户实际回答>"` 写为 `{"decision": "none", "source": null, "user_said": "...", "edits": []}`；带用户给出的 `--path` 时为 `{"decision": "yes", "source": "<绝对路径>", "user_said": "...", "edits": []}`。若之后改答或用别的路径要重新记录并重新扫描；`decision: none` 时 `edits` 必须为空，`yes` 时 `source` 必须存在。只有 `yes` 才能跑 `inspect-japanese`；无论如何 `build` 都要求已记录真实回答。 |
| `output` | 成品 `.epub` 的完整路径。**不要手填**：先由 `name --dir` 按 `naming` 和 `output_dir` 生成并打印待确认路径，收到用户回复后才用 `name --user-said "<用户原话>"` 记录确认；不要指向原始书。 |
| `output_dir` | 用户给定的成品存放目录；用 `name --dir` 写入（之后 `name --user-said` 不必再给）。 |
| `output_confirmed` | 用户是否已确认脚本给出的文件名与完整路径。只由 `name --user-said` 设为 `true`；不要手改。 |
| `output_confirmation` | `name --user-said` 写入的路径确认记录：`{"user_said": "用户原话", "output": "确认时显示的完整路径", "filename": "确认时显示的文件名"}`。`build` 要求 `output_confirmed` 为真且本记录存在、非空并与当前 `output`/`naming` 完全一致；不要手改。 |
| `naming` | 命名选项对象，见下。`inspect-*` 会预填作者、书名、卷号，但都必须经用户确认。 |
| `metadata` | `title`、`creator`、`creators`、`language`、`identifier`、`date`、`publisher`、`subjects`、`source`、`rights`、`description`。`publisher` 的内容在构建前必须由用户确认（有模板时先问是否沿用模板的出版社）。默认从 opf 或命令参数取得；不要填假作者，必要时请用户确认。`identifier` 空则 build 自动生成新 UUID。 |
| `cover` | epub：源图路径，如 `"OEBPS/Images/227019.jpg"`；`"blank"` 生成空白封面骨架；`"omit"` 不要封面页。loose：`"auto"` 用 `<work>/images/` 下 `cover.*`；或写已改名的文件名；`"omit"` 不要封面页。 |
| `illustrations` | 有序列表。epub：源图路径数组，build 按顺序复制为 `co1.*`…；loose：已改名图片文件名数组，或 `"auto"`（按 stem 为 `co<数字>` 的图片数字顺序）；`[]` 不生成彩插页。也可用对象 `{"source": "...", "contents_nav": true}`：目录入口先跳到这张单独成页的目录图，未指定 `file` 时固定页名为 `contents-illus.xhtml`（与模板彩页同样保留 `coN.*` 图片），再进入文字 `contents.xhtml`。旧版显式写 `"file": "contents-illus.xhtml"` 仍兼容；最多一张标 `contents_nav`。目录图候选由用户确认，脚本不会自动把普通彩页塞进目录。 |
| `sections` | 正文页数组，按顺序成为 `Section000.xhtml`…；见下。 |
| `postscript` | `null` → 生成空白 Postscript 骨架；`"omit"` → 不生成；对象 → 见下。 |
| `ebook` | `null` 或 `"omit"` → 不生成；对象 → 生成 `Ebook.xhtml`；`"blank"` 也生成空白骨架。 |
| `dividers` | 用户确认为**章节隔页**的源图数组：`[{"source": "OEBPS/Images/break.jpg", "before_section": 1, "starts_chapter": true}]`。`before_section` 是该隔页排在第几个实际生成的 Section 之前（从 0 起；省略按 0）；每项独立生成 `DividerNNN.xhtml`（v14 从 `Divider000.xhtml` 起，`NNN` 与 `before_section`/后面的 Section 编号一致）和 `Images/dividerNN.*`，**不并入正文**。`starts_chapter: true` 表示这一章从该隔页开始：该 Section 在 `contents.xhtml` 和 `toc.ncx` 的链接改指 `DividerNNN.xhtml`（目录标题不变）。未标或 `false` 的隔页不进目录页/NXC。一个 Section 只能有一个起始隔页，且后面必须有对应 Section。`before_section` 等于生成的 Section 总数时排在正文末尾（不能 `starts_chapter`），命名由用户确认。同一源图不能重复当隔页。 |
| `message` | 源书有“制作信息/制作人员”页时，`inspect-epub` 会填 `{"items": [{"type": "text", "source": "源页面路径"}]}`，build 把源页原文逐段套用模板 `p.message`（链接保留为 `<a>`，横线分隔与免责声明套对应样式），不改字、不改字段内容。也可用用户给的字段形式 `{"字段": "值", ...}`（按键顺序生成 `字段：值`，空值跳过）。`"omit"` 或 `null` → 不生成；`{}` → 空白制作信息页。 |
| `summary` | 对象 `{"text": "…", "source": "源简介页路径"}` 或纯字符串 → `summary.xhtml`（每行一个普通段落，`\n` 分段）；`source` 仅记录来源，不影响文字。`"blank"`/`null`/`""` → 空白简介骨架；`"omit"` → 不生成。`inspect-epub` 识别到源书简介页时会保留其段落，没有时回退用 dc:description 纯文本；两种都要用户确认。 |
| `items` | 额外小图列表。epub：`[{"source": "OEBPS/Images/x.png", "name": "item01.png"}]`（`name` 可省，默认 `itemNN.<ext>`）。只有被 `title_xhtml` 或生成的页面实际引用（如 `../Images/item01.png`）时才会打进成品；没被引用的会列在 `unused_images`，不进成品。loose：图片留在 `<work>/images/` 不回拷，`items` 只是备注。小图在此不会自动插进正文，正文位置用块级 image（见下）。 |
| `fonts_dir` | 字体目录路径（默认 `<work>/fonts`）。**v7 起不自动识别、选择或下载字体，要求用户自己提供原字体文件**；把缺少的槽位/缺字/报错交给用户，可提示 LikeFont（https://www.likefont.com/ ）和「超级字体整合包 XZ」供用户查找。`illus1.ttf` 为除副封面外通用（目录、正文标题等）；副封面 `title1.ttf`，封面若需要额外字体依次 `title2.ttf`、`title3.ttf`…；小标题等是否要 `illus2.ttf`、`illus3.ttf`…及用在哪由用户确认。build 只把此目录里存在的字体文件打进 `OEBPS/Fonts/`，对 CSS 没定义的 `titleN`/`illusN` 自动补 `@font-face`/类；**v9 默认把用户提供的每个槽位字体整份原样嵌入**成品对应路径（`font_subsetting.mode="full"`、`enabled=false`、`kept_full`），不删字形、不调用 `pyftsubset`、不检查缺字、不需要 `fontTools`。只有用户明确要求并在 build 显式加 `--subset-fonts` 时才进入子集模式：把成品副本里实际使用的 `titleN.ttf`/`illusN.ttf` 按成品实际用字用 `pyftsubset` 子集化，原字体不改；缺字（`missing_chars`）、无分配字符、工具缺失/子集失败都会 `BUILD REFUSED`，把字体、字符和原始报错交给用户，由其补字或换字体。不能改正文或把整份字体保留冒充成功。 |
| `extra_css`（别名 `title_css`） | 本书追加的样式文件路径（相对 `plan.json` 或绝对路径）。写副封面特有的 position/margin/字号/颜色/额外 `@font-face` 等 class 规则。build 把其内容追加到成品 `OEBPS/Styles/style.css` 末尾。**有成品模板 CSS 时，成品 CSS 只由 `template_clone.css_file`（多个模板 CSS 按顺序合并，模板内部冲突后写优先）构成，不再叠加 skill 自带 `assets/style.css`；没有成品模板时才使用内置兜底 CSS。** 追加的 CSS 位于 `OEBPS/Styles/`，字体 URL 要写 `../Fonts/…`（或正确相对路径）。文件缺失会失败。 |
| `extra_images` | 源书或成品中对应用途不明的额外小图（如 `item.png`）候选，每项须经用户明确确认：`{"source": "源/成品内路径或文件名", "keep": true, "name": "item.png"}` 保留并命名，或 `{"source": "...", "keep": false}` 不保留。`keep: null` 遗漏时 `build` 拒绝；保留项只有被模板页/新增 CSS 真正引用才打包，未用项列入 `unused_images`。`use-template`/`inspect-epub` 会给出 `candidates.extra_images`/报告清单。 |
| `template_clone` | `use-template` 写入：模板路径、按源顺序合并的 CSS 文件名 `css_sources`、合并文件 `css_file`、`fonts_copied`、`title_source`/`title_replacements`、`contents_source`、`contents_xhtml`。模板有 `.css_file` 时 build 只用它做 `OEBPS/Styles/style.css` 的基础，不再叠加内置 CSS。`contents_xhtml` 是带原 class/style/内嵌标签的目录壳，build 只改可见目录文字与链接；模板标题文字可用 `--replace "旧=新"` 改；`template_confirmations.title_mode`/`font_policy` 保存用户真实确认。title 中的书名、卷号、副标题、英文名、作者、画师等字段缺文字时要逐项问用户。 |
| `title_xhtml` | 副封面 XHTML 文件路径。`""` 会生成空白骨架；`"omit"` 才是不生成。页面只能用 `style.css`/`extra_css` 里的 class；inline `style="..."` 和 `<style>` 块会被 build 拒绝。 |
| `metadata` | build 按已确认的 `naming` 同步输出元数据：`title = 书名 + " " + 卷号`、`creator = creators[0] = naming.author`、`language = "zh-CN"`、`subjects = ["轻小说"]`、`rights = "制作者：DSH"`；源书的 `identifier`、`date`、`publisher`、`description`、`source` 保留。别写与用户确认相反的元数据。 |
| `candidates` | 脚本的检查信息，仅供查看；可留可忽略。角色只是候选，**必须让用户看图确认**。`front_images` 是正文前纯图片页；`between_images` 是正文小节之间的纯图片页；`trailing_images` 是正文末尾的纯图片页；`inline_images` 是混在文字里的图片；`all_images` 每项带 `source` 与 `preview` 相对路径；`cover_reason` 说明封面怎么来的；`preview_map` 是 source→`images/<name>`。脚本只按位置分类，不能据此认定哪张是彩页/隔页/正文插图/不用。 |
| `loose_images_dir` | 仅 loose：build 和 `"auto"` 图片查找用的图片文件夹，默认 `<work>/images`（就是脚本拷贝用户散件图片供用户改名的暂存区）。 |

## `naming` 与成品保存

收尾时向用户确认这些字段，再让脚本给文件名，不要自己拼路径：

| 字段 | 含义 / 取值 |
|---|---|
| `author` | 作者名；不要带外层 `[ ]`（脚本也会去掉一层）。 |
| `title` | 作品名。 |
| `volume` | 卷号，阿拉伯数字或罗马数字；阿拉伯数字在文件名/OPF/NCX/目录至少两位（`3` → `03`；title 副封面显示为 `3` 不补零），罗马数字保持（`XII` 不补零）。无法判断时问用户。 |
| `edition` | 只能 `"日翻"` 或 `"台版"`。 |
| `script` | 只能 `"简"` 或 `"繁"`。 |
| `self_made` | 布尔值；是否在文件名里加 `[自制]`。 |
| `label` | 历史字段，可为空。v12 起自制文件名不再拼接 `~label`。文件名格式见 `workflow.md`。 |
| `bonus` | 布尔值；是否加 `[追加特典]`。必须与 `plan.ebook` 是否实际存在一致：有 `Ebook.xhtml` 才能 `true`；`false` 时不能有实际生成的 `Ebook.xhtml`。 |

脚本拼出的形式（最后由脚本统一加 ` -DSH制作.epub`）：

```
[作者] 作品名 00 [简] (日翻)
[作者] 作品名 00 [简] (日翻) [追加特典]
[作者] 作品名 00 [自制] [简] (日翻~天使)
[作者] 作品名 00 [自制] [简] (日翻~天使) [追加特典]
[作者] 作品名 00 [简] (台版)
[作者] 作品名 00 [简] (台版) [追加特典]
[作者] 作品名 00 [自制] [简] (台版~天使)
[作者] 作品名 00 [自制] [简] (台版~天使) [追加特典]
```

流程：先确认内容与命名选项 → 把命名选项填进 `naming`，并向用户要到存放目录 → 运行 `name "<work>/plan.json" --dir "<目录>"`（脚本写 `output_dir`、`output` 和 `output_confirmed: false`，打印 `FILENAME:`/`OUTPUT:`）→ 把完整路径原样发给用户，**结束本轮等用户实际回复** → 之后才运行 `name "<work>/plan.json" --user-said "<用户原话>"`（不传 `--dir`，脚本写入 `output_confirmed: true` 和 `output_confirmation`）→ `build`。改任何命名项、卷号或目录都会使旧预览失效，要重新 `name --dir ...` 并再次等确认；`build` 会拒绝未确认的、确认记录缺失或陈旧的、与 `naming` 不一致的或要覆盖源书的路径。

## 用户确认闸门

`inspect-*` 输出是**候选草案**，不是可执行工单。运行后读报告、打开候选图，把待确认事项（页面/图片/特典/命名、字体槽位与是否有日文原档）一次性发给用户并结束本轮；用户实际回复之前不得改 `plan.json`、`blocks/*.json`、`title_xhtml`，也不得运行 `confirm`、`name --user-said`、`build`。用户最初只给输入书/存放目录，不等于确认了页面识别、图片角色、特典取舍、命名选项、字体或有日文原档，也不等于确认了脚本给出的最终路径。

收到用户回复后，才把**用户实际说过的话**按回答覆盖的类别原样记录（可一次记多类；未回答的继续为 `null` 并追问）：

```powershell
python scripts/epub_restyle.py confirm "<work>/plan.json" pages images extras naming --user-said "<用户实际回复原话>"
```

不要把 agent 自己的提问、推荐、猜测或“用户同意了”写进 `--user-said`。用户明确委托你决定的事项，把其授权原话记到该类。五类 `confirmations`（含 `japanese`）都有实际记录后仍要单独预览并等用户确认成品路径；`name --dir` 不算确认，`name --user-said` 才是。缺任何一类 `confirmations`（报错 `missing user confirmations: ...`）、未确认路径或 `output_confirmation` 缺失/陈旧（报错 `output path was not confirmed by the user: ...`）时 `build` 返回非零；不得手改记录或改校验来绕过。

除固定的模板 `note.png` 外，脚本只打包最终页面实际引用的图片。EPUB 模式下源书所有图片中没被引用的、`items` 中没被引用的、loose 图片目录里没被引用的，都不会进成品，并写入 `<work>/build-report.json` 的 `unused_images`；`packaged_images` 是实际打包列表。模板的 `note.png` **每本书都必带**：始终打进 `OEBPS/Images/note.png`，保留原名和原始字节，不替换、不改名、不省略。必须把 `unused_images` 告诉用户。

## `japanese` 与 `style-edits.json`

是否询问/记录日文原档是强制的：先问用户“有没有日文原档”，说明只会按其**正文样式**提议排版（不翻译、不改中文文字、每处都要用户确认、不比较封面/彩图/目录/附录等），有则让用户给出 EPUB 路径。

```powershell
# 没有日文原档
python scripts/epub_restyle.py japanese "<work>/plan.json" --user-said "<用户实际回答>"
# 用户说有并给出路径
python scripts/epub_restyle.py japanese "<work>/plan.json" --path "<日文原档.epub>" --user-said "<用户实际回答>"
python scripts/epub_restyle.py inspect-japanese "<work>/plan.json"
```

`inspect-japanese` 只读扫描原档 TOC/正文页（排除后记等附属部分），写 `<work>/japanese-signals.json` 和 `<work>/japanese-report.md`，不改 plan。每个显式信号有 `id`（`J0001`…）、`type`（`linebreak`/`bold`/`superscript`/`uppercase`）、`page`、`block`、日文上下文和原文；`linebreak` 带 `before`/`after`。`unsupported_counts` 记录 `ruby`、`tcy`、`emphasis`（如 `em-sesame` 强调点）和 `blank_paragraphs`（独立 `<p><br/></p>`，只是段落留白，不是句中换行候选）；这些只供说明，不自动套到中文。

Agent 按语义位置把证据映射到中文正文，写 `style-edits.json`，调用 `style-edits` 提案；**绝不能直接改中文正文来“对齐”**。这是 list，每项字段：

| 字段 | 要求 |
|---|---|
| `section` | 0 起，按非 `omit` 的 `sections` 计。 |
| `block` | 0 起，按 build 展开的块索引（包含题目/图片/空行块；纯 `para` 才可作为目标）。 |
| `type` | `linebreak`、`bold`、`superscript`、`uppercase` 之一。 |
| `reason` | 为什么要这样映射（非空）。 |
| `ja_ref` | 非空；引用 `japanese-signals.json` 的 `id` 和证据，如 `J0003 bold：強調`。 |
| `offset` | 仅 `linebreak`：在中文 `para` 纯文字第几个字符前插 `<br/>`，要求 `0 < offset < len(文本)`。 |
| `start` / `end` | 仅样式三种：Python 切片起止，选中纯文字片段；`0 <= start < end <= len(文本)`。 |

`style-edits` 校验失败（定位不存在/非纯正文/目标含原行内标记/重叠/越界等）会拒绝且不覆盖已有提案。成功后每条有 `id`（`E001`…）、待确认 `status: pending`、`original` 原文片段、`target_sha256`、`fingerprint`；同时清空旧确认。`linebreak` 在片段前显示 `before`/`after` 让用户看效果。`style-edits` **只提议，不改稿**。

逐项把原中文短句、日文依据、拟改结果展示给用户；收到实际回复后才运行：

```powershell
python scripts/epub_restyle.py confirm-style "<work>/plan.json" E001 E003 --decision approve --user-said "<用户实际回复原话>"
python scripts/epub_restyle.py confirm-style "<work>/plan.json" E002 --decision reject --user-said "<用户实际拒绝的原话>"
```

`--decision approve|reject`，编号可逐个给或对全部待确认项给 `all`。确认记录 `confirmation: {"decision": ..., "user_said": ...}` 与指纹；手改 `status` 会被视为 `stale or malformed`。仍有 pending、确认缺失/过期/指纹不符、目标文字变了，`build` 拒绝。所有项已决定后，只应用 `approved`：`linebreak` 在 offset 前插 `<br/>`；`bold` 包 `<span class="bold">…</span>`；`superscript` 包 `<sup>…</sup>`；`uppercase` 包 `<span class="upper">…</span>`（CSS `text-transform:uppercase`，不改原文大小写）。`rejected` 不改。`build-report.json` 的 `style_edits_applied` / `style_edits_rejected` 记录应用/拒绝的 ID，`style_edits` 也可能有变更记录；在最终交付说明核对。退出 `build` 的 `TEXT CHANGED` 应如实调查，不得改校验绕过。不改任何中文字符、不翻译，不新增注释文字；ruby/纵中横/强调点不自动转嫁。

## `sections`

EPUB 模式（build 从源 XHTML 抽取内容）：

```json
{"title": "序章", "items": [{"type": "text", "source": "OEBPS/Text/chapter1.xhtml"}]}
```

`items` 顺序就是页面内容顺序。build 会机械转换源书已有的排版标记，不要为此改写 `text`：源标题/小标题里的脚注引用也保留；星号/符号分隔段转为 `<p class="biaoti1">…</p>` 并在前后各加 `<p><br /></p>`；普通图片转模板图片块，其后还有正文才补一个 `<p><br /></p>`（章节底部不补）；源书已有的 `epub:type="noteref"`/`footnote` 转成模板 `duokan-footnote` 结构（不新增源外注释）。也可以有：

```json
{"type": "image", "source": "OEBPS/Images/227027.jpg"}
{"type": "blocks", "blocks": [{"kind": "para", "text": "……", "html": "……"}]}
```

`type:"image"` 的 source 是 epub 源内图片路径。正文页的 `title` 进目录/ncx；源页自带第一个标题块时使用源标题的 `html`，没有时才用 `title` 补 `p.pius1`。给一项加 `"omit": true` 即跳过（仅用户同意时）；后续 Section 编号自动前移。

脚注格式由 build 生成：`a.duokan-footnote[epub:type=noteref]` + `<sup><img alt="note" class="footnote" src="../Images/note.png"/></sup>`，定义为 `aside[epub:type=footnote] > a[回链] + ol.duokan-footnote-content > li.duokan-footnote-item`。编号每页从 1 开始；同一脚注被多处引用时每个引用锚点 `id` 都唯一（`note_ref1`、`note_ref4`…），`href` 指同一个 `#noteN`，回链到第一次引用的锚点。缺定义或找不到引用的源书脚注不会静默删除；先问用户/修映射。

章节隔页放顶层 `dividers`，不要写进某个 `sections[].items`，否则会成为正文插图并随正文合并。若源书把隔页图混在正文页里，用户确认后把该图加入 `dividers`；build 按合并后的源图路径把它从所属章节条目里取出，并生成独立 `DividerNNN.xhtml`。`illustrations` 是彩页（`coN.*` → `illusN.xhtml`），二者不能混用。

loose 模式（build 从 blocks 文件读取）：

```json
{"title": "第一章 起点", "blocks_file": "blocks/Section000.json"}
```

也可用内联 `"blocks": [...]` 代替 `blocks_file`。同样支持 `"omit": true`。

`postscript` 与 `ebook` 对象形式：

```json
// EPUB
{"title": "后记", "items": [{"type": "text", "source": "OEBPS/Text/afterword.xhtml"}]}

// loose：inspect-loose 会自动写 blocks/Postscript.json
{"title": "后记", "blocks_file": "blocks/Postscript.json"}
```

`ebook` 的 loose 用法：把对应文字从已有 blocks 里分出/新建 `<work>/blocks/Ebook.json`，然后设

```json
"ebook": {"title": "特典名", "blocks_file": "blocks/Ebook.json"}
```

（如果特典目前是 `sections` 中的一章，需先从 `sections` 去掉它，并确认它是源书里的特典而不是普通章节。）若没有，保持 `null`。

## loose 的 `blocks/*.json`

数组，按顺序渲染。`inspect-loose` 的初始内容：

```json
[
  {"kind": "heading", "level": 1, "text": "第一章 起点", "html": "第一章 起点"},
  {"kind": "para", "text": "第一段。", "html": "第一段。"},
  {"kind": "subhead", "text": "一个小节", "html": "一个小节"},
  {"kind": "para", "text": "含 A & B 和 <尖括号>。", "html": "含 A &amp; B 和 &lt;尖括号&gt;。"}
]
```

- `kind: "heading"` → 正文页第一处的 `p.pius1`，后续的 heading → `p.biaoti2`；后记/特典页里的 heading → `h4.illus1`。
- `kind: "subhead"` → `p.biaoti2`；`kind: "para"` → 普通 `<p>`。
- `text` 是纯文本，用于校验与目录；`html` 是写进 XHTML 的内联内容（必须对 `& < >` 转义，`text` 和 `html` 的文字必须一致）。识别错标题只改 `kind`，不要改文字。
- 正文插图由**用户**先改名并指定位置，然后在对应 blocks 数组的段落之间插入（文件名写 `<work>/images/` 下的 basename，不是源照片的路径）：

```json
{"kind": "image", "src": "001.jpg"}
```

  构建会渲染成模板的插图块并保持该文件名引用，例如 `../Images/001.jpg`；多个文件按 `001.jpg`、`002.jpg`… 自定。图片后面还有内容时 build 会在块后补一个 `<p><br /></p>` 空行块；图片在文章/章节最底部时不补。`build` 不会移动 block 的位置，也不会自动往正文塞图片。给用户的建议名是：封面 `cover.*`、彩页 `co1.*`…、章节隔页 `divider01.*`…、正文图 `001.*`…、小图 `item01.*`…。模板的 `note.png` 由 skill 每本固定原样带入，**不需要用户准备、改名或替换**；散件这里也不为用户提供 note 选项。

## 常见判断

- 想删页：`"omit"`。`null` 在很多字段意味着“空白骨架/未设定”，不等于删页——以表格为准。
- `postscript: null` 来自“脚本没识别到”，不是“书里没有”；必须问用户。`ebook: null` 也是默认不生成，而不是替用户判定没有。
- `summary`：识别到源书简介页时保留源段落（去掉标题）；没有源页时 dc:description 只是纯文本回退。两种都必须让用户确认内容来源和去留；不要自己写简介。`message` 识别到源书制作信息页时也是原文重排，必须请用户检查识别结果、漏段和链接。
- 运行 `build` 后看 `<work>/build-report.json`：`blank_pages` 列出的都还没完成；`fonts_required_by_css` 是原 CSS + `extra_css` 要求的字体槽位；`font_classes_added` 列出自动为 `titleN`/`illusN` 添加的 `@font-face`/类（这只证明 CSS 已加，是否使用要看 `title_xhtml`/extra CSS/模板中用户确认的位置）；`fonts_missing`/`font_warnings` 表示模板字体不全或缺字；v9 默认 `font_subsetting.mode="full"`/`enabled=false`/`kept_full` 表示用户原字体整份嵌入、不调用 `pyftsubset`、不需要 `fontTools`。只有用户明确要求且 build 带 `--subset-fonts` 时 `font_subsetting` 才给出 `subsetted`/`characters_by_font`/`missing_chars`/`errors`；此时缺工具、缺字或子集报错会 `BUILD REFUSED`，把完整报错交给用户，不能把失败当成功。`fonts_embedded` 列出实际整份嵌入的槽位。`style_edits_applied`/`style_edits_rejected` 是已批准应用/拒绝的提议 ID；`unused_images` 是源书/散件中没被成品用到的图片（也看终端 `UNUSED IMAGES` 并转告用户）；`packaged_images` 是成品实际带上的图片；`extra_images` 是额外小图确认清单；`template_css` 记录模板 CSS 的来源/合并文件/是否与内置一致；`dividers` 显示各隔页的 `before_section` 与 `starts_chapter`；`metadata` 是写进 OPF 的元数据；`notes` 是提示。
- `verify` 检查容器/OPF 引用/链接/文本与脚注一致性、固定 `note.png`、隔页顺序和字体引用；经批准样式忽略样式标签后的可见文字应不变（脚注定义另核）。它**不**完整验证目录起始隔页、`extra_css`、模板克隆的目录 class/style/链接重写、额外图片确认、元数据同步或字体嵌入/子集化。v9 默认整份嵌入，显式 `--subset-fonts` 才有子集；这些要看 `build-report.json`/成品，并由 `tests/test_smoke.py` 的独立断言覆盖；不能只凭 `VERIFY: PASS` 就认为 v9 各项合格。
- 不要手改 `confirmations`、`output`、`output_dir`、`output_confirmed`、`output_confirmation` 来绕过确认；不要自己给成品起名、代答确认清单或擅自选存放目录。未确认时 `build` 会打印 `BUILD REFUSED` 并返回非零。
- `verify` 比较正文用去空白的 canonical 文本（排版空白不算文字差异）；内容或段落词的差异会报 `TEXT CHANGED` / `TEXT MISMATCH`。不要通过修改校验或源文来消除报错。
- `verify` 成功时在工作目录写 `verify-report.json`（含 `status`、输出 EPUB 的绝对路径、SHA-256、字节数）；之后成品被修改或重新验证失败，旧报告不能作为清理凭据。`inspect-epub` / `inspect-loose` 还在工作目录写 `.epub-maker-workdir.json`，供 `cleanup` 识别由本工具创建的目录。
- `cleanup <plan.json> --dry-run` 不删任何东西；它打印工作目录绝对路径、文件数、占用空间、`CLEANUP IMPACT` 删除影响，并在 `FILES TO DELETE (N):` 后逐个列出所有待删文件的完整绝对路径。制作或修改 EPUB 完成后，必须把删除影响和完整文件清单一起发给用户，并暂停等待真实回复。仅用户明确同意删除清单中的全部文件时，才把用户原话传给 `cleanup <plan.json> --user-said "<用户原话>"`；不同意、只同意保留部分或未回复时保留全部文件，不执行删除。它拒绝未带标记的目录、工作目录内含成品、缺失/非 PASS 验证报告、输出路径不符或成品哈希与已验证值不同；原书、成品、用户原字体与工作目录之外的文件不受影响。清理后工作目录内的 `plan.json`/`blocks/`/图片等中间产物都会消失，成品仍在原输出路径。

## v16 字段补充

- `dividers[i]` 的 `starts_chapter:false` 必须是 `{"source":"...","before_section":N,"starts_chapter":false,"image_name":"map.jpg","file":"Map.xhtml","naming_confirmation":{"user_said":"用户原话","before_section":N,"image_name":"map.jpg","file":"Map.xhtml"}}`。通过 `confirm-divider <plan> <i> --before-section N --image-name map.jpg --xhtml-name Map.xhtml --user-said "..."` 写入。位置可取 0..启用 Section 数；文件名必须安全 basename、唯一、不冲突。`naming_confirmation` 缺失或与当前字段/starts_chapter 不符时 `build` 拒绝。
- `illustrations[].contents_nav:true` 可多张：按 `illustrations` 顺序为 `contents-illus001.xhtml`、`contents-illus002.xhtml`…；`build-report.json` 的 `contents_illustrations` 为列表，`contents_illustration` 为第一张（兼容旧字段）；NCX/guide 指第一张。
- `template_clone.css_extra_file`、`css_extra_sources` 记录模板独立的 `style-extra.css`；`template_confirmations.css` 记录 `style`（keep/drop/builtin）、`extra`（keep/drop）、`user_said`。`build-report.json.style_split` 记录 `file`、`rules_added`、`duplicate_rules_skipped`、`template_extra_kept`。`build-report.json.style_split`/`template_css` 可核对。
- `extra_css` 现在写入 `OEBPS/Styles/style-extra.css`（若模板/基础已有完全相同规则则跳过），不再直接追加到 `style.css`；无任何新增时不产生该文件、不添加 `@import`。
