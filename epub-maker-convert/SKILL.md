---
name: epub-maker-convert
description: Use when 用户要把一本已有的中文 EPUB 做简繁转换（简转繁、繁转简、转台湾正体或香港繁体），或要检查、交付这样的转换成品。通过 OpenCC 转换书里呈现给读者的文字，保留原有排版、目录链接和图片；默认把用户原字体整份嵌入，仅显式 --subset-fonts 才按转换后的用字子集化；不改写、不翻译、不重新排版，也不覆盖原书。
---

# epub-maker-convert：EPUB 简繁转换

使用 OpenCC 把一本中文 EPUB 的文字在简体、繁体及台湾/香港用字之间转换。**这是转换，不是改写、翻译、校对或重新排版。**

## 每次按以下编号顺序执行

每次使用本技能，依次完成第 1 至第 8 步。不得跳步、倒序或把多步合并成一次操作；每完成一步先用一句话汇报结果，再进入下一步。凡要求用户确认的步骤，发出问题后立刻停下，等用户真实回复后才继续。

1. 确认输入 EPUB、转换方向（`--config`）和原则：转换不是改写或翻译。
2. 新建本次 `<work>`，执行只读预览，检查方向、统计、样例和 warnings。
3. 若需用户确认输出路径或文件名，发出完整候选路径并等待回复；未回复前不写 `--out`。
4. 请用户提供原字体；原样保存到 `<work>/fonts/`，不改用户字体。只有用户明确要求精简字体时才加 `--subset-fonts`。
5. 运行转换并写 `report.json`；脚本报错的完整输出原样发给用户，不隐藏、不擅自回退。
6. 验证 `report.json`、原书 SHA-256 与 ZIP 结构，并向用户报告输出文件、统计与警告。
7. 交付成品 EPUB，说明原书保留、转换产物和中间文件分别在哪里。
8. 询问是否删除本次临时文件。问题必须同时包含删除的影响和完整待删清单；用户同意才删清单中全部文件，不同意则全部保留，不删任何文件。

## 原则

1. **原书只读。** 脚本只读输入 EPUB；只有显式给 `--out <新的.epub>` 才写出另一份新文件。输出路径不能等于原书，也不能是已经存在的文件。
2. **不碰版式。** 不改 XHTML 结构、class/style、目录链接、CSS、图片、音频或其他非文字文件；没改动的 ZIP 条目字节保持不变。仅转换面向读者的文本。字体默认整份嵌入用户提供的原字体；仅用户明确要求时才按转换后的用字更新内嵌字体子集：
   - XHTML/HTML、NCX、OPF、SVG 中的文本节点（标题、正文、目录、注释、书名、作者、简介等）；
   - `alt`、`title`、`aria-label`、`placeholder` 属性中的可见文字。
   - 不转换脚本/样式代码、注释、CDATA、标签名、属性名，以及 `id`/`class`/`href`/`src`/`data-*` 等非可见属性。
3. **只走 OpenCC。** 不手工改字、不替换同义句、不把结果交给翻译模型润色。`s2twp`、`tw2sp` 会额外转换部分地区用词，不只是字形；用户没指定且在意用词时先说明并让用户选。
4. **先预览、再转换。** 始终先不带 `--out` 运行预览，读 `files`、`text_nodes_converted`、`attributes_converted` 和 `warnings`。`changed_files=0` 时不要盲目重跑，先判断方向选错、书已经是目标字形，还是文件类型不受支持。
5. **字体必须由用户提供。** 本技能不自动识别、选择或下载字体。要在 `--out` 输出新书，必须从用户了解原始字体目录并用 `--fonts-dir <目录>` 指定；只有预览不需要字体。脚本按 EPUB 中嵌入字体的路径或唯一文件名找原字体。**默认整份嵌入（`font_mode=full`）**，不改字形、不检查缺字、不要求 `fontTools`；只有用户明确要求并传入 `--subset-fonts` 才调用 `pyftsubset` 按转换后实际用字子集化。仅替换成品副本，不改用户字体。
6. **真实报错交给用户。** 安装依赖、读字体、缺字、读取/解码/写入或子集化的任何错误，都不要隐藏或自行回退；把 `ERROR:`、缺字/字体名和完整报错贴给用户，停止并说明可执行的下一步。

## 环境

需要 Python 3 和 OpenCC 的 Python 包 `opencc-python-reimplemented`（含 `opencc` 模块）。脚本其余部分只用标准库；`fonttools` 只在使用可选的 `--subset-fonts` 时需要。

```powershell
python -c "import opencc; print(opencc.__file__)"
```

如果上一句失败（缺少 `opencc`）并且用户同意安装依赖，再运行：

```powershell
python -m pip install opencc-python-reimplemented
```

如果安装被环境拒绝、下载失败或之后仍无法导入，把完整输出反馈给用户，不要换外部网页工具静默代替。只有用户明确要求 `--subset-fonts` 且 `fontTools` 不可用时，先征得用户同意再安装 `fonttools`；安装、缺字或子集失败时把完整错误给用户。`--config` 不受支持时脚本会报 `unknown OpenCC config`；常用取值为下表。

| `--config` | 方向 | 备注 |
|---|---|---|
| `s2t` | 简体 → 繁体 | 通用字形转换，首选默认 |
| `t2s` | 繁体 → 简体 | 通用字形转换，首选默认 |
| `s2tw` / `t2tw` | 简体 ↔ 台湾正体 | 只按字形/地区字形转换 |
| `s2hk` / `t2hk` | 简体 ↔ 香港繁体 | 香港字形 |
| `tw2s` / `hk2s` | 台湾正体 / 香港繁体 → 简体 | |
| `s2twp` / `tw2sp` | 简体 → 台湾正体 / 台湾正体 → 简体 | 包含地区用词转换 |

用户只说“转成繁体/简体”时，可用通用的 `s2t` / `t2s`；若用户的目标是台湾版、香港版或明确提到词汇（如軟體/軟件）差异，再问清楚是否是 `s2tw`/`s2twp`/`s2hk` 等。不要替用户把原来的章节名、人名等手工改写。

## 给 Agent 的工作流

所有命令都在本 `SKILL.md` 所在目录运行。`<work>` 是这次新建的工作目录（例如当前工作区下的 `convert-work/<书名>`）；不要把报告或输出写进源书，更不要改原 EPUB。

```powershell
python scripts/epub_convert.py --help
```

### 1. 定原文和方向

先确认用户给的输入 EPUB 路径与转换方向。用户已经明确时不必重复问。若只说“简繁转换”而没说正转还是反转，或要求台湾/香港版本而范围不清，先问清楚再跑。

### 2. 只读预览（不改书）

```powershell
python scripts/epub_convert.py "<输入.epub>" --config s2t --report "<work>/preview.json"
```

没有 `--out` 时只读、只打印统计；不会生成 EPUB。看 `preview.json`：

- `mode` 为 `"preview"`，`output` 为 `null`，输入文件没被改。
- `files` 是发生变化的文件，`samples` 是少量转换前后样例（最多每文件 3 条）；核对方向正确。
- `markup_files_scanned`、`changed_files`、`text_nodes_converted`、`attributes_converted` 是统计值；它们不是对内容正确性的保证。
- 有 `warnings` 或 `changed_files=0` 时按上面的原则处理：可能方向选错、已经转换过，或者 EPUB 使用脚本未覆盖的容器/格式。不要强行改 `plan.json` 或脚本，也不要改书来凑。

如果需要先让用户确认新文件名/存放位置，在此停止并把候选路径发给用户。不要把 Agent 自己假设的路径当成用户确认。

### 3. 准备用户原字体

先问用户提供原字体文件，并说明本技能不再自动识别或下载字体。可以把需要补齐的字体槽位/报错发给用户，提示可用 [LikeFont](https://www.likefont.com/) 识别字形、用[超级字体整合包 XZ](https://pan.acgrip.com/?dir=%E8%B6%85%E7%BA%A7%E5%AD%97%E4%BD%93%E6%95%B4%E5%90%88%E5%8C%85%20XZ)查找，或由用户自己另找。下载与嵌入授权由用户决定；不要上传书稿或未公开图片。

把用户提供的原字体放到本次工作目录，例如 `<work>/fonts/`，按书内嵌入字体的相对路径或唯一文件名组织（如 `OEBPS/Fonts/illus1.ttf` 对应 `<work>/fonts/OEBPS/Fonts/illus1.ttf`，或直接放 `<work>/fonts/illus1.ttf`）。同名多个不同文件会报错，此时按书内路径整理。**原字体只读，脚本不改原文件。** 默认整份嵌入，**不检查缺字**，所以简繁字形是否齐全由用户的原字体决定；如缺字体，把需要的字体条目路径/文件名告诉用户请其补齐。只有显式 `--subset-fonts` 时才要求原字体覆盖转换后的字符并调用 `pyftsubset`，此时缺字、字体或子集工具失败会把完整错误反馈给用户。

### 4. 输出新的 EPUB

用户确认后用同一个 `--config`：

```powershell
python scripts/epub_convert.py "<输入.epub>" --config s2t --fonts-dir "<work>/fonts" --out "<work>/<新文件名>.epub" --report "<work>/report.json"
```

- `--out` 必须是新路径；不会覆盖原书或已有成品。若已存在，脚本报错退出，改用一个新名称，不要删文件。
- 成功后标准输出第一行是 `CONVERTED OpenCC[s2t]: ...`，下一行 `output: ...`；报告 `mode` 为 `"convert"`、`output` 为新文件绝对路径。
- 脚本会先写同目录临时文件再原子改名；失败时不会把半成品当成成功输出。
- 默认命令就是上面这条，**不传** `--subset-fonts`：报告 `font_mode` 为 `"full"`，`fonts_dir` 是用户字体目录，`fonts_embedded` 是整份嵌入的字体数，`fonts_subsetted` 为 0，`fonts[]` 列出每个字体条目的 `path`/`original`/`original_bytes` 等。缺字体会报错，不得声称转换成功。
- 只有用户明确要求精简字体后，才给同一条命令加 `--subset-fonts`：此时 `font_mode` 为 `"subset"`，`fonts_subsetted` 是子集化的数量，`fonts[]` 还带 `subset_bytes`/`characters`。缺字、缺 `fontTools`/`pyftsubset` 或子集报错会以 `ERROR:` 返回；原样反馈给用户并停止，**不要擅自退回整份字体冒充成功**。

### 5. 验证并交付

1. 确认退出码为 0、`report.json` 存在且 `mode="convert"`、`config` 与刚才预览一致、`changed_files>0`（除非用户就是要转换一本已经全是目标字形的书；这时要明确报告没有改动并解释，不要谎称转换成功）。
2. 对比转换前后原书的 SHA-256 相同（源文件必须没变）。检查 `--out` 存在、非空、`mimetype` 是第一个 ZIP 条目且内容为 `application/epub+zip`，ZIP `namelist()` 与源书一致。默认 `font_mode="full"` 时，字体条目应与用户提供的原字体字节相同（整份嵌入）；`font_mode="subset"` 时才检查 `fonts_subsetted`/`fonts[]` 的新字节数。ZIP 可读性可用 `python -m zipfile -t "<成品.epub>"`。如果原书没有嵌入字体，会有 `warnings` 说明未用字体目录，要告诉用户。
3. 如果系统有 EPUBCheck 可再跑；本工具自身不会帮你修包结构，因为原书结构原样保留；如果原书本来不合法，预览/转换不会“修好”它，要报告。
4. 向用户报告：方向/配置、输入和输出的绝对路径、统计数字、抽查样例、任何警告/错误。强调这是另一个文件，原书保留。不要在没实际运行验证时声称通过。
5. 交付后必须列出本次 `<work>` 中所有可删除的临时文件完整路径和删除影响：删除 `preview.json`、`report.json`、字体副本、解压/试验文件后无法回溯检查，需要时得重新提供字体并重跑；若输出 EPUB 也放在 `<work>` 中并要保留交付，必须把它从待删清单排除。等待用户回复：只同意时删除清单中全部文件，列出命令和逐个结果；不同意、未回复或只同意部分时全部保留、不删除。

## 与 epub-maker 的关系

本 skill 是独立的简繁转换工具，不调用排版脚本，也不修改 `epub-maker` 的任何源文件、模板、字体。需要排版时先用 `epub-maker` 产出最终成品；再对本成品副本调用本 skill，输出仍是新文件，默认整份嵌入用户原字体，只有显式 `--subset-fonts` 才按转换后的用字更新其中的字体子集。回退方式是保留源 EPUB，不用覆盖即可（本工具不破坏源文件）。

## 随身文件

- `scripts/epub_convert.py`：唯一的转换脚本，Python 标准库 + OpenCC；`fontTools` 仅用于可选的 `--subset-fonts`。
- `tests/test_convert.py`：离线的合成 EPUB 测试（9 个），覆盖转换、预览、不覆盖原书、未知参数/坏输入、实体/注释/script/style/非可见属性保留、ZIP 顺序与原字节、用户原字体默认整份嵌入、显式 `--subset-fonts`、缺字/字体子集错误等。
- `README.md`：这个 skill 的说明和安装方法。

## 不要做的事

- 不翻译、不润色、不增加注释、不合并或拆分段落；不把转换结果再交给别的工具二次改写。
- 不修改原 EPUB，不覆盖已有成品，不修改未要求处理的中间工作目录。
- 不修改 CSS、图片或布局，不改变字体字形设计；默认整份嵌入用户提供的原字体，仅用户明确要求时用 `--subset-fonts` 按转换后的实际用字更新内嵌字体子集。不自动识别、选择、下载字体。不把 OpenCC 未覆盖的文本手工改掉。
- 不在用户不知情时安装系统工具或联网上传书稿；遇到权限/安装错误就汇报给用户。
