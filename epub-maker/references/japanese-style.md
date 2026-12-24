# 日文原档正文样式对照（分）

#### 日文原档正文样式对照（可选，默认不读）

1. 进入确认清单时先问用户有没有日文原档。用 `japanese <plan> --user-said "<用户实际回答>"` 记录；若用户说有并给出路径，再加 `--path "<日文原档.epub>"`。`--user-said` 必须是真实回答，不能编造。通用 `confirm` 不接受 `japanese` 主题。
2. 有原档时运行：

   ```powershell
   python scripts/epub_restyle.py inspect-japanese "<work>/plan.json"
   ```

   它只扫描日文原档的正文文章页并写 `<work>/japanese-signals.json`、`<work>/japanese-report.md`；不比较封面、标题副封面、彩插、目录、后记/特典/制作信息，也不翻译。报告会列显式换行 `<br>`、加粗 `<b>/<strong>`、上标 `<sup>`、大写样式（CSS `text-transform:uppercase` 或大写 class），并单独列出 `ruby`、`tcy`、`emphasis` 等日文专有标记为“不自动转嫁”。独立空段落 `<p><br/></p>` 是段落留白，报告只计数，不当作句中换行候选。没有日文原档时记录 `none`，不要读取日文原档。
3. **从证据到提议**：读日文报告，只按语义位置把日文证据对应到中文 flattened 后的正文段落，写 `<work>/style-edits.json`，再运行：

   ```powershell
   python scripts/epub_restyle.py style-edits "<work>/plan.json" "<work>/style-edits.json"
   ```

   每条提议必须有 `section`（0 起，按非 omit 的 sections 计）、`block`（0 起，含标题/图片/空白块在内的展开块索引）、`type`（`linebreak`、`bold`、`superscript`、`uppercase`）、`reason`、非空 `ja_ref`。`linebreak` 用 `offset`（中文段落中插入 `<br/>` 的字符位置，0 < offset < 该段文字长度）；其余用 `start`/`end`（Python 切片，选中该段纯文字中的片段）。目标必须是纯 `para` 且该段原本没有行内标记；不支持改标题、图片或脚注。宁缺毋滥：定位不到、日文 ruby/纵中横/强调点等不在支持类型内的，跳过并告诉用户，不要猜或翻译。
4. `style-edits` 只把提议写进 plan 的 `japanese.edits`（每项有 `E001` 等编号和待确认状态），**不改变书稿**。然后向用户逐项展示：原中文短句、提议后中文样式、对应日文依据、改后效果；必须征得用户真实同意才能记录。用户可只批准部分。
5. 用户回复后逐项运行：

   ```powershell
   python scripts/epub_restyle.py confirm-style "<work>/plan.json" E001 E002 --decision approve --user-said "<用户实际回复原话>"
   ```

   不同意的逐项用 `--decision reject` 记录，或对全部待确认项用编号 `all`；每条记录包含提议指纹和用户原话。不得替用户确认。重新运行 `style-edits` 会替换全部提议并使旧确认失效；有任何待确认项时 `build` 拒绝。
6. 只有全部已批准项才会在 `build` 时应用到**展开后的中文正文块**：`linebreak` 插 `<br/>`，`bold` 用 `<span class="bold">…</span>`，`superscript` 用 `<sup>…</sup>`，`uppercase` 用 `<span class="upper">…</span>`（CSS 仅视觉大写，原文大小写不变）。不新增或改写任何文字，不翻译，不新增脚注/注释正文；`verify` 必须通过文字保持检查。构建后核对 `build-report.json` 的 `style_edits_applied`/`style_edits_rejected` 与报告，确认只应用了批准项、没有任何未经确认的改动。
