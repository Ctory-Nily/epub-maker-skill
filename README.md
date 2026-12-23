# epub-maker-skill

用于中文 EPUB 自制与重排的两个 Agent Skill。请只使用你有权处理的 EPUB、字体和图片；仓库不包含书籍或字体。

| Skill | 作用 |
| --- | --- |
| [`epub-maker`](epub-maker/) | 将已有的中文 EPUB、TXT + 图片散件，或同系列未排版的新卷，按用户自制成品的样式重排。也支持以成品卷为模板，并可选参考日文原档正文样式。 |
| [`epub-maker-convert`](epub-maker-convert/) | 用 OpenCC 对已有 EPUB 做简转繁、繁转简或台湾/香港用字转换；保留版式、目录链接、图片与字体。默认整份嵌入用户提供的字体，仅显式 `--subset-fonts` 才精简字库。 |

## 安装

将两个文件夹分别复制到 Agent harness 的 skills 目录；以 DeepSeek Harness 为例：

```text
~/.dsh/skills/
├── epub-maker/
└── epub-maker-convert/
```

Windows 对应 `%USERPROFILE%\.dsh\skills\`。安装后可直接调用 `/epub-maker` 或 `/epub-maker-convert`。

## 依赖

- Python 3。
- `epub-maker` 核心只用 Python 标准库，默认不需要安装字体处理库。只有显式使用 `--subset-fonts` 时才需要 `fonttools`。
- `epub-maker-convert` 需要 `opencc-python-reimplemented`：

  ```powershell
  python -m pip install -r epub-maker-convert/requirements.txt
  ```

## 说明

- 两个技能都先读取、检查和确认，再生成新的 EPUB；不覆盖原书，不改写、翻译或润色书稿文字。
- 详细流程、字段和模板见各技能目录内的 `SKILL.md`、`README.md` 与 `references/`。
- 测试只使用合成书稿和测试用最小字体，不访问网络；运行方式见各技能的 `README.md`。

## 测试

```powershell
cd epub-maker
python tests/test_smoke.py

cd ../epub-maker-convert
python tests/test_convert.py
```
