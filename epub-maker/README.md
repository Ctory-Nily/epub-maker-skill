# epub-maker 1.00

给 DeepSeek Harness 的中文 EPUB 模板重排技能：把已有中文 EPUB，或 TXT + 图片 + 字体散件，换成用户自制成品卷的版式。**只排版，不改写书稿文字。**

## 安装

把此文件夹放入 `%USERPROFILE%\.dsh\skills\epub-maker`，用 `/epub-maker` 调用。只依赖 Python 3 标准库；只有用户明确要求 `--subset-fonts` 时才需要 `fontTools`。

## 使用

按 `SKILL.md` 的强制流程：检查 → 在回复内嵌全部 `qa-previews` 拼图并纯文字编号询问 → 记录用户真实回复 → 逐项制作 → 预览并经用户确认成品名与目录 → `build` → `verify` → 交付后询问是否清理工作目录。

常用入口：

```powershell
python scripts/epub_restyle.py inspect-epub <中文书.epub> --out <work>
python scripts/epub_restyle.py confirm <work>/plan.json pages images extras naming publisher --user-said "<用户原话>"
python scripts/epub_restyle.py confirm-separator <work>/plan.json <biaoti1|biaoti2|none> --user-said "<用户原话>"
python scripts/epub_restyle.py name <work>/plan.json --dir <目录>
python scripts/epub_restyle.py name <work>/plan.json --user-said "<用户对 FILENAME/OUTPUT 的原话>"
python scripts/epub_restyle.py build <work>/plan.json
python scripts/epub_restyle.py verify <work>/plan.json
python scripts/epub_restyle.py cleanup <work>/plan.json --dry-run
```

散件用 `inspect-loose`；模板操作有 `use-template`、`template-title`、`template-font`、`template-css`。任何确认缺失、用户只说一部分或输出未确认时都必须停下等回复，不臆造 `--user-said`。

## 当前规则（1.00）

- 只有 `p.pius1` 是小标题；`p.biaoti1`、`p.biaoti2` 都是隔断符 class。小标题生成时去首尾空白（含 `　`），最终只清除 `p.pius1` 和后记/特典 `h4` 上下紧邻的空行段。
- 隔断符逐本确认并在全书统一：把候选和样式给用户看，再用 `confirm-separator` 记录选定的一个 class；未确认时含候选的 `build` 拒绝。也可以明确选择都不加 class。
- 普通正文与后记：段首最多去两个 `　`，**段尾全部 `　` 去掉**。清理后普通段落中仍有连续多个 `　` 时 `build` 拒绝；把原文与建议展示给用户，按真实回复修改，或用户明确同意保留时 `confirm <work>/plan.json whitespace_layout --user-said "<原话>"`。
- 小标题可选：用户说没有就不追问不编造，metadata 与文件名只用 `大标题 序号`。
- 无 class 的 span 去壳；**带 class 的 span 不自动删除**，可能承载模板 CSS 样式，要修改则逐项展示并确认。
- 符号清单：`config/symbol-rules.json`，可自行增删改。`．`/`‧` 按上下文改间隔号，`╳`→`×`，`♪` 保留并提醒检查字体；其他普通中文标点不动。
- 没有日文原档对照流程，也不提供简繁转换或日文 span 标注工具。
- 全角字母数字改 ASCII；全部成品 XHTML、OPF、NCX 的 `&` 与 `＆` 统一为 `&amp;`。成品 XHTML 标签间保留一个空行，CSS 紧凑。

## 模板与资源位置

| 内容 | 位置 |
| --- | --- |
| 兜底样式 | `assets/style.css` |
| 可编辑页面骨架 | `templates/pages/tmp-cover.xhtml`、`tmp-title.xhtml`、`tmp-message1.xhtml`、`tmp-message2.xhtml`、`tmp-summary1.xhtml`、`tmp-contents.xhtml`、`tmp-postscript.xhtml`、`tmp-ebook.xhtml` |
| 最小整书参考 EPUB | `templates/book/epub-template.epub` |
| 符号清单 | `config/symbol-rules.json` |
| 注释图标 | `assets/Images/note.png`（原名、原字节进入每本成品 `OEBPS/Images/note.png`） |
| 新增样式 | 成品 `OEBPS/Styles/style-extra.css`，由 `style.css` 顶部 `@import`；无新增则不创建 |

用户提供的自制成品卷优先作为模板，仓库模板只是没有指定时的参考。用户书籍、图片、字体和中间产物不写入技能目录。

## 交付后清理

只有 `verify` 通过且明确交付成品后，才展示 `cleanup --dry-run` 的删除影响和完整待删路径，询问用户是否删除本次工作目录。用户同意才执行；不同意则全部保留。已交付成品和输入原书不受影响。

## 测试

```powershell
python tests/test_smoke.py
```

测试只用合成书稿与临时最小字体，不访问网络；测试工作目录保留在 `test-work/`。
