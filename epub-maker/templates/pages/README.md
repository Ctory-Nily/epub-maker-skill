# 可编辑页面模板

本目录的八个 `tmp-*.xhtml` 是 `templates/book/epub-template.epub` 内 `OEBPS/Text/` 的逐页拆分原件，与归档里的页面逐字节一致；制作成书时仍使用归档内的原文件名和相对路径：

| 可编辑拆分页 | 对应的成书页面 | 结构重点 |
| --- | --- | --- |
| `tmp-cover.xhtml` | `cover.xhtml` | `div.cover.illus` 与 `img.coverborder` |
| `tmp-title.xhtml` | `title.xhtml` | 副封面完整排版；页内 `<style>` 保留实际字体、`.tco1`–`.tco3` 配色、阴影和原始行内间距，导入时提取为 `style-extra.css` 来源 |
| `tmp-message.xhtml` | `message.xhtml` | 制作信息；保留真实类名和示例外链的写法 |
| `tmp-summary.xhtml` | `summary.xhtml` | `div > h4 + p` 简介结构 |
| `tmp-illus1.xhtml` | `illus1.xhtml` | `div.illus.duokan-image-single > img` 彩插结构 |
| `tmp-contents.xhtml` | `contents.xhtml` | 文字目录，含 `br` 换行与 `a.no-d`；`.contents`、`.mulu`、`.back`、`.bg` 的页面专用规则写在页内 `<style>`，不要留在基础 `style.css` |
| `tmp-section000.xhtml` | `Section000.xhtml` | `p.pius1 > span.title` 标题、`p > br` 空行、正文内嵌图和 `p.biaoti1` 隔断符 |
| `tmp-postscript.xhtml` | `Postscript.xhtml` | `p.pius1 > span.title` 后记标题与末尾 `p.right` 署名 |

这些文件只示范版式，页面里的标题、署名、简介和链接都是占位内容，**不是新书书稿**。制作时按用户提供的源书填写真实内容，不要复制示例文字。整书模板优先用 `use-template` 导入；导入会把副封面与目录页内嵌 CSS 提取到 `template-style-extra.css`，必要时按冲突确认流程处理，最终由构建写入成品的 `style-extra.css`。模板不携带字体文件；按页内 `@font-face` 实际引用的槽位向用户索取完整原字体。模板是版式参考，不提供可搬用的旧卷文字或图片。
