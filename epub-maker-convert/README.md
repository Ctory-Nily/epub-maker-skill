# epub-maker-convert

`epub-maker` 的配套简繁转换 skill。通过 [OpenCC](https://github.com/BYVoid/OpenCC) 的 Python 实现 `opencc-python-reimplemented`，把一本已有 EPUB 中呈现给读者的文字转换成繁体/简体或台湾/香港用字，同时保留原来的排版、目录链接、图片与 ZIP 结构。**默认把用户提供的原字体整份嵌入**，仅显式加 `--subset-fonts` 才按转换后的实际用字做子集。

它是独立的 skill 调用名：`epub-maker-convert`。如果需要按用户的成品书模板重排整本书，请先用 `epub-maker`；本 skill 只做文字转换，不重新排版。

## 特点

- **原书只读**：不覆盖输入，`--out` 必须是新的路径；已有输出文件会被拒绝覆盖。
- **只改文字（及用户要求的对应字库）**：XHTML/HTML、NCX、OPF、SVG 的文本节点，以及 `alt`、`title`、`aria-label`、`placeholder` 属性经 OpenCC 转换。标签、属性名、`id`/`class`/`href`/`src`/`data-*`、CSS、图片、脚本/样式块和注释都保持不变。默认换成用户原字体的整份字节，只有显式 `--subset-fonts` 才替换为按转换后用字子集化且校验含字的新字库。
- **先预览**：不带 `--out` 时只读检查并打印统计，不生成 EPUB。
- **可复核**：`--report` 输出 JSON，列出每个改动文件、改动计数和转换前后样例；`opencc_version` 也会记录。
- **字体由用户提供才能转换**：`--out` 必须同时给 `--fonts-dir <目录>`；脚本按嵌入字体的原路径或文件名找用户的原始字体。默认整份嵌入（`font_mode="full"`），不看缺字、不调用 `pyftsubset`、不需要 `fontTools`；字体缺失会报错且不生成半成品。仅用户明确要求 `--subset-fonts` 时才检查每个转换后非空白字符都有字形并调用 `pyftsubset`（`python -m fontTools.subset`），缺字、工具不可用或子集失败会报错。预览不需要字体；原书与原字体不被修改。
- **无隐藏改写**：只使用 OpenCC 的词典/字形规则；不调用翻译或润色，不手改书中文字。

## 安装

需要 Python 3 和 `opencc-python-reimplemented`：

```powershell
python -m pip install opencc-python-reimplemented
```

把整个 `epub-maker-convert` 文件夹放到你的 Agent harness 的 skills 目录（例如 `~/.dsh/skills/epub-maker-convert`；Windows 对应 `%USERPROFILE%\.dsh\skills\epub-maker-convert`）后即可调用 `epub-maker-convert`。其余均为 Python 标准库。只有用户明确要求 `--subset-fonts` 时才需要 `fonttools`（`python -m fontTools.subset` / `pyftsubset`）：

```powershell
python -m pip install fonttools
```

## 用法

在 skill 根目录执行：

```powershell
# 只读预览：不写 EPUB
python scripts/epub_convert.py "原书.epub" --config s2t --report "work/preview.json"

# 写入新的 EPUB，不覆盖原书；先请用户提供原字体目录（默认整份嵌入）
python scripts/epub_convert.py "原书.epub" --config s2t --fonts-dir "work/fonts" --out "work/原书_繁体.epub" --report "work/report.json"

# 可选：仅用户明确要求精简字库时加 --subset-fonts
python scripts/epub_convert.py "原书.epub" --config s2t --fonts-dir "work/fonts" --subset-fonts --out "work/原书_繁体.epub" --report "work/report.json"
```

参数：

| 参数 | 说明 |
|---|---|
| `input` | 输入 EPUB；只读 |
| `--config` / `-c` | 必填。OpenCC 配置名 |
| `--out` / `-o` | 可选。新 EPUB 输出路径；省略时仅预览 |
| `--fonts-dir` | 转换时（给了 `--out`）必填。用户提供的原字体目录；按 EPUB 内字体条目的路径或唯一文件名匹配，缺字体会报错 |
| `--subset-fonts` | 可选。仅用户明确要求时使用：调用 `pyftsubset` 按转换后用字子集化，验证含字；缺字/缺工具/失败会报错 |
| `--report` | 可选。报告 JSON 路径；不能与输入或输出相同 |
| `--help` | 显示帮助 |

### OpenCC 配置

| 配置 | 方向 |
|---|---|
| `s2t` / `t2s` | 简体 → 通用繁体 / 通用繁体 → 简体 |
| `s2tw` / `tw2s` | 简体 ↔ 台湾 |
| `s2hk` / `hk2s` | 简体 ↔ 香港 |
| `s2twp` / `tw2sp` | 简体 ↔ 台湾，包含地区用词转换 |
| `t2tw` / `t2hk` | 繁体 → 台湾用字 / 繁体 → 香港用字 |

`opencc-python-reimplemented` 0.1.7 实际可用的配置以 `opencc.OpenCC` 报错时的列表为准；没有日语转换配置。

## 报告

`report.json` 的字段：

- `tool`、`schema`、`opencc_version`、`config`、`mode`（`preview` 或 `convert`）
- `input`、`output`（绝对路径；预览时 `output=null`）
- `markup_files_scanned`、`changed_files`
- `text_nodes_converted`、`attributes_converted`
- `files[]`：`path`、计数与最多 3 个 `samples`（`kind` 为 `text` 或 `attribute`，`before`/`after`）
- `fonts_dir`、`font_mode`（`full` 或 `subset`）、`fonts[]`、`fonts_embedded`、`fonts_subsetted`：用户字体目录、默认整份嵌入或可选子集、每个字体的嵌入路径/原始文件/原字节数等；子集模式另有子集字节数/实际用字数
- `warnings`：如没有转换任何文字时会提醒

预览时不会写任何 EPUB 或报告以外的文件；`--report` 也不硬性要求。

## 错误处理

- 缺少 `opencc` 模块：脚本会返回退出码 2，并提示安装包。
- 缺少 `--fonts-dir`（给了 `--out`）、字体目录不存在、找不到对应原字体：返回退出码 2，输出完整 `ERROR:`；请连同字体名/原字体目录需求反馈给用户。**只有用户指定 `--subset-fonts` 时**原字体缺转换后的字符、`fontTools`/`pyftsubset` 不可用或子集失败才报错；请连同原始报错反馈给用户，不要自行退回整份字体或改正文糊弄过去。默认整份嵌入不校验缺字。
- 未知 `--config`、非 EPUB、缺少 `mimetype`、损坏 ZIP、解码/写入失败：打印 `ERROR: ...` 到标准错误，退出码 2。请把完整报错反馈给用户。
- 输出路径与输入相同或输出已存在：拒绝写入，不会删除/覆盖用户文件。
- 不处理 DRM/加密 EPUB；会报错，不绕过保护。

## 测试

测试用合成的小 EPUB，不依赖网络或用户书稿：

```powershell
python tests/test_convert.py
```

应看到 `Ran 9 tests ... OK`。测试验证原书未被修改、输出 ZIP 顺序与未改条目字节保留、注释/脚本/样式/非可见属性不被误转、报告计数确定、t2s 反向转换、错误输入不留下输出、字体必须由用户提供、默认整份嵌入且不需要 `fontTools`、显式 `--subset-fonts` 按转换后实际用字子集、缺字/缺字体/子集化错误会被报告等。


## 模块布局（v11）

`SKILL.md` 是总入口（8 步顺序与硬原则），命令和细节在 `references/workflow.md`。`scripts/epub_convert.py` 只保留兼容入口；实际模块在 `scripts/epubmaker_convert/`：`markup.py`、`fonts.py`、`convert.py`、`cli.py`、`common.py`。命令参数与输出行为不变。
