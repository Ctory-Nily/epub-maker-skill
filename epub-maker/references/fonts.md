# 字体确认与提供（分）

#### 字体确认（由用户提供）

模板 CSS 通常需要 `OEBPS/Fonts/illus1.ttf`（除副封面外，目录、正文标题、简介、制作信息、后记等通用字体）和副封面用的 `title1.ttf`；封面里出现第二、第三种字形时依次用 `title2.ttf`、`title3.ttf`…；正文小标题等另有需求时再用 `illus2.ttf`、`illus3.ttf`…（由用户决定是否需要、用在哪）。以成品 CSS 的 `@font-face` 为准。**本技能不再自动识别或选择字体；要求用户自己提供原字体文件。** 可以提醒用户用 [LikeFont](https://www.likefont.com/) 识别字形、用[超级字体整合包 XZ](https://pan.acgrip.com/?dir=%E8%B6%85%E7%BA%A7%E5%AD%97%E4%BD%93%E6%95%B4%E5%90%88%E5%8C%85%20XZ) 查找，或让用户自己另行寻找；是否下载、授权和能否嵌入由用户决定。不得上传书稿、未公开图片或把系统字体当模板字体。

1. 将 `fonts_required_by_css` 列出的槽位、现有字体文件的 SHA-256/大小/证据、缺什么告诉用户，请用户把对应字体以槽位名放进 `<work>/fonts/`（如 `illus1.ttf`、`title1.ttf`、`title2.ttf`、`title3.ttf`、`illus2.ttf`、`illus3.ttf`），或告诉用户该槽位不需要。未得到用户确认的候选不得写入、下载或改成 `plan.fonts_dir` 的字体。模板卷带入的字体只是一份待用户确认的参考；不得静默当作用户选定字体。
2. 用户可按槽位名把原字体放进 `<work>/fonts/`（如 `illus1.ttf`、`title1.ttf`、`title2.ttf`、`title3.ttf`、`illus2.ttf`…）；文件名对不上时可先征得用户同意后把**工作副本**改名为对应槽位名，原文件不动。`build` 默认把用户提供的每个槽位字体**整份原样嵌入**成品对应路径，不删字形、不调用 `pyftsubset`、不检查缺字、不因缺 `fontTools` 失败；原字体与用户原文件字节相同。只有用户明确要求精简时才加 `--subset-fonts`，此时才会按该字体实际用到的字符子集化，缺字/字体损坏/子集失败时停止并把具体字体、字符、原始错误交用户查看，不得改正文迁就。
5. 构建报告里的 `fonts_required_by_css`、`font_classes_added`、`font_warnings`、`font_subsetting`、`fonts_embedded` 要核对：确认新增的 `titleN`/`illusN` 槽位都来自用户，额外字体类实际被副封面/用户指定位置引用；`font_classes_added` 只证明 CSS 类已添加，不会自动把 `illus2.ttf` 套到某段文字上，使用位置需你按用户确认写进 `title_xhtml`/`extra_css`/模板。默认 `font_subsetting.mode="full"`、`enabled=false`、`kept_full` 是正常的：表示完整原字体嵌入，报告 `fonts_embedded` 的字节数与 SHA-256 应与用户原字体一致。只有显式 `--subset-fonts` 才看 `subsetted`/`characters_by_font`/`missing_chars`；出现错误或非零退出时必须把具体字体、字符和原始错误反馈给用户。
