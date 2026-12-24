# 交付后的清理询问（分）

### 7. 交付后必须询问是否清理工作目录

制作或修改 EPUB 完成并通过 `verify` 后，必须执行以下清理确认流程，不得省略、不得把询问合并到其他问题里，也不得先删除再问：

1. **生成清单。** 在工作目录运行：

   ```powershell
   python scripts/epub_restyle.py cleanup "<work>/plan.json" --dry-run
   ```

   脚本会输出 `CLEANUP DRY RUN`（目录、文件数、字节数）、`CLEANUP IMPACT` 和 `CLEANUP TARGET: <work>\*`。`*` 只是显示用的通配符，表示这个经过验证的工作目录下的全部文件，不再逐行打印文件。
2. **把影响说明和删除提示一起发给用户。** 把 `CLEANUP IMPACT` 的影响说明原文和 `CLEANUP TARGET: <work>\*` 一起发给用户，并明确问：“是否删除 `<work>\*` 下的全部临时文件？”影响至少包括：删除后无法回溯本工作目录里的中间产物（`plan.json`、`blocks`、候选图、报告、临时字体/CSS 等），以后如需改版或重建必须重新 `inspect`、重新生成；已交付的成品 EPUB、原书、用户原字体和其他目录不受影响。
3. **停下等回复。** 发出清单后结束本轮，等待用户真实回复；不得自行代表用户同意，也不得在未回复时删除。
4. **按回复执行。**
   - 用户明确**同意**删除清单中的全部文件：把用户原话作为 `--user-said` 交给脚本，由脚本校验并删除整个工作目录：

     ```powershell
     python scripts/epub_restyle.py cleanup "<work>/plan.json" --user-said "<用户实际同意删除的原话>"
     ```

   - 用户**不同意**、只同意保留部分，或回复意思不明确：**不删除任何文件**，保留全部内容。部分同意如何处理应由用户明确说明；未明确前按“不删除”处理。

`inspect-*` 会在工作目录写 `.epub-maker-workdir.json`，`verify` 会写 `verify-report.json`（`status`、成品绝对路径、SHA-256、字节数）。`cleanup` 只删 `inspect-*` 标记过的工作目录，拒绝未标记目录、成品位于目录内、`verify-report.json` 非 `PASS`、成品路径或 SHA-256 与验证记录不符的情况；删除时必须有真实的 `--user-said`。它只删除工作目录，保留原书、成品 EPUB、用户原字体和其他目录。删除前核对 `CLEANUP TARGET` 是用户同意删除的目录通配符；不得用其他命令删除未获同意的文件。
