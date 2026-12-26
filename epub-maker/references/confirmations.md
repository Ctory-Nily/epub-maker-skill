# 确认闸门与用户回复（分）

**`inspect-*` 成功、报告写好或用户最初给了输入/输出路径，都不是开始定案或构建的许可。** 报告和 `plan.json` 只是草案；确认闸门未通过就停下。

1. 运行 `inspect-epub` 或 `inspect-loose` 后，先读报告、打开候选图，整理出页面识别、图片角色、特典/后记与命名，以及“是否制作副封面、是否采用模板样式只换文字/模板中的英文名、副标题、书名、卷数、作者、画师等字段如何填”、字体槽位、是否有日文原档等待确认问题（其中日文原档在流程一开始就应先问）。**第一次确认消息先展示 `<work>/qa-previews/` 中全部拼图（见下节 v17），再用纯文字编号清单发给用户；不得用 `ask_user_question`，发出后立即结束本轮，等真实回复。**
2. 收到用户实际回复之前：**不得编辑 `plan.json`、`blocks/*.json` 或 `title_xhtml`；不得运行 `confirm`、`name --user-said`、`build`。** 只读检查可以做，但不能把自己的推荐、默认值或沉默当成回复。
3. 收到回复后，只记录用户实际回答过的事项；把用户原话逐字交给脚本：

   ```powershell
   python scripts/epub_restyle.py confirm "<work>/plan.json" pages images extras naming --user-said "<用户实际回复原话>"
   ```

   只答了部分事项就只传对应的项（可用项：`pages`、`images`、`extras`、`naming`）；其余保持 `null`，继续问并停下。**绝不能把你的提问、自己的建议、猜测或编造的“用户同意”写进 `--user-said`。** 用户明确授权你决定的事项，才把授权原话记录到对应项。若确认清单或 `build` 预检指出某一节没有源 `pius1`/`biaoti2` 标题，必须单独问“是否允许用该节目录标题生成小标题并移除后面空段”；得到真实回复后运行 `confirm "<work>/plan.json" heading_fallback --user-said "<用户原话>"`，不得静默生成或合并段落。
4. 页面/图片/特典确认后，再按回复修改 `plan.json`、制作副封面。`build` 缺少任何确认都会拒绝；不要手动改 `confirmations`、`output_confirmed` 或校验代码绕过，也不要把“已运行 `name --dir`”当作确认。
5. 文件名与路径是**再一次独立确认**：运行 `name --dir` 只是给候选。把 `FILENAME:`/`OUTPUT:` 原样发给用户后再次结束本轮；收到实际回复后才运行 `name --user-said "<用户实际回复原话>"`。改目录、命名选项或卷号后要重新预览、重新等回复。

## v17 拼图展示与纯文字确认

- **首次确认逐张展示拼图。** 发第一条确认消息前检查 `<work>/qa-previews/`；目录存在时，把其中**全部图片**作为可见图片嵌入消息（不只写路径/文件名），逐张配文字说明：文件名、对应源图/候选编号/页面或要确认的问题。多张要全部列出，不能省略；此后有新增或修改的拼图，下一次确认也要展示并标明更新。目录不存在则照旧用报告中的候选图清单。
- **全部确认问题用纯文字编号消息。** 不调用 `ask_user_question` 或任何选项控件（用户环境没有选项提示音）。用编号和文字选项表述要求，让用户自由文字回复；消息发出后结束本轮，等真实回复。不得把无回复或自己的推荐当成确认。

## v12 追加必确认

- `publisher`：必须是 `dc:publisher` 的内容；有模板时先告诉用户模板中的出版社并问是否沿用。运行 `confirm "<work>/plan.json" publisher --user-said "<用户原话>"`。
- `trailing_divider_naming`：正文末尾有隔页时询问其 `DividerNNN` 命名方式，运行 `confirm "<work>/plan.json" trailing_divider_naming --user-said "<用户原话>"`。
