---
name: epub-maker
description: 把中文 EPUB 或 TXT+图片散件按用户自制成品样式重排为 EPUB，只做版式与已确认的排版清洁，不改写书稿文字。
---

# epub-maker 1.00

把已有中文书稿换成用户指定的模板版式。**只排版，不改写内容**：不翻译、不润色、不补写、不编造，不读取或对照日文原档。

## 输入与模板

- 输入可以是中文 EPUB、TXT + 图片 + 字体散件，或同系列新卷。
- 用户提供的自制成品卷是首选模板。先读其 CSS、目录、封面骨架和固定元素；`use-template` 等命令可把模板带入工作目录。
- `templates/pages/tmp-*.xhtml` 是可直接编辑的页面骨架；`templates/book/epub-template.epub` 是仓库参考书，用户没有另给成品卷时可参考。模板 CSS 来自成品或 `assets/style.css`。
- 固定资源：`assets/Images/note.png` 原名原字节进入成品；新样式只写 `OEBPS/Styles/style-extra.css`，并由 `style.css` 顶部 `@import`。
- `config/symbol-rules.json` 是用户可增删改的符号清单。默认：`．` 仅 CJK 之间改 `·`、`‧` 数字之间改 `.`/CJK 之间改 `·`，否则请用户确认；`╳`→`×`；`♪` 保留并提醒确认字体；其他普通中文标点不动。未列出的异常符号只列为候选，不擅自替换。

## 强制流程

1. **检查**：`python scripts/epub_restyle.py inspect-epub <book.epub> --out <work>`（散件用 `inspect-loose`）。读报告，准备全部图片候选拼图到 `<work>/qa-previews/`。
2. **展示并询问**：在回复中嵌入全部拼图并标编号，再用**纯文字编号问题**请用户确认页面、图片角色、简介/制作信息、特典、命名、出版社及适用选件。不得使用选项式提问，不把沉默当确认，不把提问或猜测写进 `--user-said`。用户只答一部分，就只记录那部分并停下。
3. **记录确认**：收到真实回复后 `python scripts/epub_restyle.py confirm <work>/plan.json <topics> --user-said "<原话>"`。主题：`pages images extras naming publisher`；按情况还有 `title_mode`、`template_title`、`template_css`、`whitespace_layout` 等。
   **隔断符**：先展示全部候选行和实际 Class 效果。只有一个候选就确认该写法；多个候选就请用户选全书统一的 `biaoti1` 或 `biaoti2`（或说明它们都按普通段落处理）；没有候选不运行。收到明确回复后 `confirm-separator <work>/plan.json <biaoti1|biaoti2|none> --user-said "<原话>"`，未确认时 `build` 会拒绝含候选的书稿。
4. **逐项制作**：按用户确认编辑 `blocks/*.json` 与页面字段；标题与正文只按下面规则清理。带 class 的 span 可能受模板 CSS 影响，默认保留，不得机械删除；对其样式修改必须先展示原句、建议、CSS 作用，再等用户逐项确认。无 class 的纯排版 `<span>` 可去壳，内部文字不动。
5. **命名确认**：`name <work>/plan.json --dir <目录>` 只生成预览；把 `FILENAME:`/`OUTPUT:` 原样给用户，等回复后再 `name <plan> --user-said "<原话>"`。目录或命名改变需重新确认。
6. **构建**：`python scripts/epub_restyle.py build <work>/plan.json`；默认整份嵌入用户原字体，仅用户明确要求时才加 `--subset-fonts`（需 `fontTools`）。
7. **验证并交付**：`python scripts/epub_restyle.py verify <work>/plan.json` 通过后交付成品 EPUB。**之后**先 `cleanup <plan> --dry-run`，把删除影响与完整路径发给用户；得到明确同意才加 `--user-said "<原话>"` 执行，不同意则全部保留。

缺任何确认、输出路径未确认、构建预检失败时必须停下询问，不能绕过闸门。

## 版式规则

- `p.pius1` 是唯一的小标题 class；`p.biaoti1`、`p.biaoti2` 都是隔断符 class，不是标题。正文小标题渲染前去掉首尾空白（含 `　`），最终只在 `p.pius1` 及后记/特典 `h4` 上下清除空行段。
- 普通正文与后记段落：段首最多去两个 `　`，**段尾全部 `　` 去掉**。清理后普通段落中仍有连续多个 `　` 时构建拒绝：先展示原文与建议给用户；按真实回复修改，或用户明确同意保留时用 `confirm ... whitespace_layout --user-said "<原话>"`。
- 书名没有小标题是正常可选情况：不追问、不编造，文件名与 metadata 只用 `大标题 序号`。
- 全书只使用用户选定的一个隔断符样式；无法识别的隔断符不自行猜测。`biaoti1`/`biaoti2` 是隔断符 class，不是标题；没有候选就不处理。
- 正文固定机械清洁：全角数字/字母改 ASCII、全角 `＆` 与半角 `&` 在全部成品 XML 中统一输出 `&amp;`、无 class 的 span 去壳、正文插图上方不留空段。不改句子、标点风格或书稿内容。
- 简介/目录只做机械清洁：去段首全角缩进、句内全角空格改半角、全角字母数字改 ASCII；目录标签/链接不变。
- 正文（`Section*.xhtml`、`Postscript.xhtml`）首块须为可确认的小标题；若源书缺类似位置，先询问是否允许由目录标题生成小标题，未确认不编造。
- 字体槽：`title1.ttf`、`title2.ttf`、`title3.ttf`…用于副封面；`illus1.ttf` 用于其余页面，额外 `illus2.ttf`… 的用途由用户决定。槽位由字体文件命名确定，不自行替换或同名字体重命名。
- 成品 XHTML 标签间只留一个空行；CSS 去空行；新规则在 `style-extra.css`，不把整份模板重复塞进该文件。
- 文案与结构以用户确认和源书为准。`templates/pages` 是骨架参考，不是内容来源；`templates/book` 是仓库最小示例，用户自制卷模板优先。

## 常见后续调整

用户要求改封面/副标题、目录、备份或额外 CSS 时，仅改对应页面或 `style-extra.css`，保持正文 URL 和书稿文字不变。新增样式自己命名并加入 manifest，不覆盖他人的规则。破坏文字的“美化”必须先拒绝并说明。
