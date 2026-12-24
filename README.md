# epub-maker-skill

面向中文 EPUB 制作的三个 Agent Skill。请只处理你有权使用的 EPUB、图片与字体；仓库不分发任何书籍或字体。

| Skill | 用途 |
| --- | --- |
| [`epub-maker`](epub-maker/) | 把已有的中文 EPUB、TXT＋图片散件，或同系列尚未排版的新卷，按用户自制成品的样式重排。可选对照用户提供的日文原档，逐项确认后调整正文样式。 |
| [`epub-maker-convert`](epub-maker-convert/) | 使用 OpenCC，在保留版式、目录链接、图片和字体的前提下，对已有 EPUB 做简繁转换。默认整份嵌入用户的原字体，仅显式传入 `--subset-fonts` 时才按用字精简字库。 |
| [`epub-maker-jp-span`](epub-maker-jp-span/) | 对已有 EPUB 的正文和后记中出现的日语，按用户确认的范围和 CSS class 插入 `<span>` 标记。覆盖脚注 `li`、上标与 `<ruby>` 的 `rt` 注音；只加标签，不改任何文字、版式或资源。 |

## 安装

把需要的技能文件夹放入 Agent harness 的 skills 目录。以 DeepSeek Harness 为例：

```text
~/.dsh/skills/
├── epub-maker/
├── epub-maker-convert/
└── epub-maker-jp-span/
```

Windows 上 `~` 对应 `%USERPROFILE%`。安装后可用 `/epub-maker`、`/epub-maker-convert` 或 `/epub-maker-jp-span` 调用。

## 依赖

- Python 3。
- `epub-maker` 的核心功能只用 Python 标准库；只有在用户明确要求字体子集化并传入 `--subset-fonts` 时才需要 `fontTools`。
- `epub-maker-convert` 需要 `opencc-python-reimplemented`：

  ```powershell
  python -m pip install -r epub-maker-convert/requirements.txt
  ```

- `epub-maker-jp-span` 只用 Python 标准库，不需要额外安装字体处理库或 OpenCC。

## 模板在哪里

- **兜底样式模板**保存在 [`epub-maker/assets/style.css`](epub-maker/assets/style.css)，在没有用户成品卷 CSS 时作为基础样式。
- **版式规范与页面骨架模板**保存在 [`epub-maker/references/template.md`](epub-maker/references/template.md)；可填写的字段见 [`epub-maker/references/plan-schema.md`](epub-maker/references/plan-schema.md)。
- **用户成品卷模板**不固定在仓库里。制作时由用户指定已完成的同系列 EPUB，`use-template` 读取该书的 CSS、目录结构、副封面与固定元素，供新卷沿用。合并后的模板 CSS 写入本次工作目录的 `template-style.css`，来源记录在 `plan.json` 的 `template_clone.css_file` 和 `css_sources`。有成品卷模板时，以它作为成品 CSS 的基础，不再叠加仓库里的兜底样式。
- 转换技能不使用仓库内的书稿模板；它沿用输入 EPUB 的版式与资源。
- `epub-maker-jp-span` 不使用页面模板；它只在原 EPUB 的正文文本节点内插入用户确认过的 `span`，不改 CSS、版式或资源。

## 固定元素在哪里

| 固定元素 | 保存位置 | 处理规则 |
| --- | --- | --- |
| 默认样式表 | [`epub-maker/assets/style.css`](epub-maker/assets/style.css) | 仅在没有成品卷模板时作为样式来源；成品中的 CSS 会压缩为紧凑格式。 |
| 注释图标 | [`epub-maker/assets/Images/note.png`](epub-maker/assets/Images/note.png) | 每本成品书都原样打包到 `OEBPS/Images/note.png`，不更名、不改字节；仅在正文实际引用脚注时显示在页面中。 |
| 输出空白规则 | [`epub-maker/SKILL.md`](epub-maker/SKILL.md)、[`epub-maker/scripts/epub_restyle.py`](epub-maker/scripts/epub_restyle.py) | CSS 不保留多余空行；成品 XHTML 标签之间只保留一个空行。正文首块必为小标题 `p.pius1` 或 `biaoti2`；源书缺少类似标题时必须先询问用户，不得自行合并段落或编造标题。 |
| 使用者自己的书稿资源 | 输入 EPUB、字体的 `--fonts-dir`、模板副本等 | 不写入本仓库；制作产物和中间文件放在本次工作目录，不混入技能目录。 |

## 使用要点

1. 三个技能都先检查输入并交付需要确认的内容，收到用户真实回复后再制作、转换或标注；生成新文件，不覆盖原书，不改写、翻译或润色正文。
2. `epub-maker` 完成后要运行 `verify` 并交付成品 EPUB。随后必须运行 `cleanup --dry-run`，把删除影响和完整待删文件清单一起发给用户；用户同意才删除，否则全部保留。
3. `epub-maker-jp-span` 先扫描候选；向用户确认要使用的 CSS class、原句、改后样式和日文范围，并等用户逐项确认后才能应用。不要修改任何日文内容，也不要把有歧义的日语范围静默自动应用。
4. 具体流程见 [`epub-maker/SKILL.md`](epub-maker/SKILL.md)，使用说明见 [`epub-maker/README.md`](epub-maker/README.md)。简繁转换见 [`epub-maker-convert/SKILL.md`](epub-maker-convert/SKILL.md) 和 [`epub-maker-convert/README.md`](epub-maker-convert/README.md)。日文 span 标注见 [`epub-maker-jp-span/SKILL.md`](epub-maker-jp-span/SKILL.md) 和 [`epub-maker-jp-span/README.md`](epub-maker-jp-span/README.md)。

## 测试

```powershell
cd epub-maker
python tests/test_smoke.py

cd ../epub-maker-convert
python tests/test_convert.py

cd ../epub-maker-jp-span
python tests/test_jp_span.py
```

测试只使用合成书稿和最小字体，不访问网络。
