# epub-maker-skill

面向中文 EPUB 制作的 DeepSeek Harness Agent Skill。把已有中文 EPUB，或 TXT + 图片 + 字体的散件，按用户自制成品的版式重排。**只排版，不改写书稿文字。**请只处理你有权使用的书籍、图片与字体。

当前版本：**1.05**。仓库只保留 `epub-maker` 一个技能；不包含简繁转换、日文对照或日文 span 标注工具，也不分发书籍或字体。

## 安装与调用

把 [epub-maker 技能目录](epub-maker) 放入 Agent harness 的 skills 目录。DeepSeek Harness 的 Windows 路径为 `%USERPROFILE%\.dsh\skills\epub-maker`，安装后使用 `/epub-maker`。只依赖 Python 3 标准库；只有用户明确要求并传入 `--subset-fonts` 时才需要 `fontTools`。

## 开始使用

- 技能入口与硬性边界见 [SKILL.md](epub-maker/SKILL.md)。
- **逐步制作流程**：[workflow.md](epub-maker/references/workflow.md)。从检查书稿、展示图片、提出确认，到模板选择、编辑计划、构建和验收的完整操作顺序。
- 其余操作手册：[确认规则](epub-maker/references/confirmations.md) · [计划格式](epub-maker/references/plan-schema.md) · [模板](epub-maker/references/template.md) · [字体与图片](epub-maker/references/fonts.md) · [交付后清理](epub-maker/references/cleanup.md)。
- 命令、模板位置与当前规则速查见 [epub-maker README](epub-maker/README.md)。
- [templates/pages](epub-maker/templates/pages) 是仓库参考模板的八个逐页拆分文件，统一命名为 `tmp-*.xhtml`（如 `tmp-title.xhtml`、`tmp-message.xhtml`、`tmp-section000.xhtml`），与整书归档内的页面逐字节一致。无用户成品时优先参照仓库整书模板 [epub-template.epub](epub-maker/templates/book/epub-template.epub)。用户提供的自制成品卷仍是首选模板。
- 有自制成品时，成品的页面布局、class 与结构原样沿用，只换为新书真实内容；字体不取自参考卷，须由用户提供完整原件。图片预览直接嵌在当前对话：**禁止为预览或验收调用 `dsh-ego-browser`、Edge 或其他浏览器，也不启动本地预览服务。** 模板的 OPF 结构、固定制作信息声明、标题与隔断符规则见 [当前规则](epub-maker/README.md#当前规则105)。
- 可编辑的符号清单在 [symbol-rules.json](epub-maker/config/symbol-rules.json)。
- 测试：`python epub-maker/tests/test_smoke.py`（在仓库根目录运行）。
