# epub-maker-skill

面向中文 EPUB 制作的 Agent Skill。请只处理你有权使用的 EPUB、图片与字体；仓库不分发书籍或字体。

当前版本：**1.00**。仓库只保留 `epub-maker` 一个技能。

## 安装与调用

把 `epub-maker` 文件夹放入 Agent harness 的 skills 目录。DeepSeek Harness 的 Windows 路径为 `%USERPROFILE%\.dsh\skills\epub-maker`，安装后使用 `/epub-maker`。

依赖：Python 3。核心只用标准库；只有用户明确要求并传入 `--subset-fonts` 时才需要 `fontTools`。

## 模板位置

| 内容 | 位置 | 说明 |
| --- | --- | --- |
| 兜底样式 | `epub-maker/assets/style.css` | 用户没有成品模板时使用；成品会把与基础重复的规则去掉，把本书新增规则放入 `style-extra.css` 并通过 `@import` 引入。 |
| 页面模板 | `epub-maker/templates/pages/tmp-*.xhtml` | 逐页面骨架：`tmp-message*.xhtml`、`tmp-summary*.xhtml`、`tmp-title*.xhtml` 等，可直接修改。 |
| 整套参考书模板 | `epub-maker/templates/book/epub-template.epub` | 仓库内的完整参考 EPUB。用户另给成品书时优先参考该书，不自动使用仓库模板；可询问是否同时参考。 |
| 版式规范 | `epub-maker/references/template.md` | 页面结构、class 和排版规则。 |
| 字段规则 | `epub-maker/references/plan-schema.md` | `plan.json` 和 `blocks/` 字段。 |
| 符号替换清单 | `epub-maker/config/symbol-rules.json` | 用户可自行增删改；`．`、`‧` 按上下文，`╳`→`×`，`♪` 保留并提示检查字体。 |

用户指定的成品卷模板不存仓库：`use-template` 将参考内容带入本次工作目录，来源记在 `plan.json` 的 `template_clone`。

## 固定元素位置

| 元素 | 位置 | 规则 |
| --- | --- | --- |
| 兜底样式 | `epub-maker/assets/style.css` | 只在没有成品模板 CSS 时作为基础。 |
| 注释图标 | `epub-maker/assets/Images/note.png` | 每本必带，原名、原字节进入 `OEBPS/Images/note.png`。 |
| 新样式文件 | 成品 `OEBPS/Styles/style-extra.css` | 只放模板中没有的新增规则；由 `style.css` 顶部的 `@import` 引入；没有新增时不创建。 |
| 正文结构 | `epub-maker/SKILL.md`、`references/template.md` | `p.pius1` 是唯一小标题 class；`p.biaoti1`、`p.biaoti2` 是隔断符 class。正文插图上方不留 `<p><br /></p>`。 |

## 使用原则

- 先检查并实际展示 `<work>/qa-previews/` 中全部拼图，再用**纯文字编号问题**请用户确认，不发选项式提问、不把沉默当确认。
- 只换版式与已确认的排版清洁，不改写、翻译、润色或编造书稿文字。全部成品 XHTML、`content.opf`、`toc.ncx` 的半角 `&` 与全角 `＆` 都输出为 `&amp;`。
- 每本可选择一个隔断符样式；没有就不处理，有多个时由用户选择。符号清单可编辑。
- 完成后运行 `verify` 并交付成品。之后必须先说明删除影响和完整路径，并询问是否清理；同意才删，不同意全部保留。

## 测试

```powershell
cd epub-maker
python tests/test_smoke.py
```

测试只用合成书稿和临时生成的最小字体，不访问网络。
