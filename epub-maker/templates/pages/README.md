# 可编辑页面模板

## 参考模板逐页拆分

下列八页是 `templates/book/epub-template.epub` 内 `OEBPS/Text/` 的原始页面，与此前修改过的参考模板逐字节一致：

- `cover.xhtml`：`div.cover.illus` 与 `img.coverborder`。
- `title.xhtml`：副封面的完整排版；页内 `<style>` 保留 `.tco1`–`.tco3` 的颜色、阴影和原始行内间距。
- `message.xhtml`：制作信息；保留真实类名和示例外链的写法。
- `summary.xhtml`：简介的结构示例。
- `illus1.xhtml`：彩插页的结构示例。
- `contents.xhtml`：文字目录的结构示例，含 `br` 换行与 `a.no-d`。
- `Section000.xhtml`：正文结构示例，含 `p.pius1` 标题、`p > br` 空行、正文内嵌图和 `p.biaoti1` 隔断符。
- `Postscript.xhtml`：后记结构示例，含 `p.pius1` 标题与末尾 `p.right` 署名。

这些文件只示范版式，页面里的标题、署名、简介和链接都是占位内容，**不是新书书稿**。制作时按用户提供的源书填写真实内容，不要复制示例文字。整书模板优先用 `use-template` 导入；导入会把 `title.xhtml` 的嵌入 CSS 提取到 `template-style-extra.css`，必要时按冲突确认流程处理，最终由构建写入成品的 `style-extra.css`。

## 通用兜底骨架

`tmp-*.xhtml` 是简化过的通用页面骨架，供参考模板没有覆盖的自排页面或内置样式兜底时修改。它们不是参考模板的逐页拆分，也不覆盖上面的八页。
