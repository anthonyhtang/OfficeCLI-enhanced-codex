# OfficeCLI DOCX Skill 增强说明

## 背景

这次增强的对象是 `OfficeCLI` 仓库自带的 `officecli-docx` skill。它原本主要面向 Claude 一类代理工具，已经具备以下能力：

- 用 `officecli` 读取、分析、修改 `.docx`
- 提供文档编辑工作流说明
- 提供常见命令、注意事项和回退到原始 XML 的建议

但它有一个明显缺口：

- 它说明了“创建 Word 的 Track Changes 往往需要原始 XML”
- 但它并没有把这件事封装成一个可直接调用的脚本或稳定流程

因此，原 skill 虽然“知道这件事要怎么做”，却没有把它变成一个真正可重复执行的工具接口。

这次增强的核心目标，就是把“创建带修订痕迹的 Word 修改”从零散的 XML 操作，整理成一个 skill 内部可直接复用的 CLI 流程。

---

## 这次增强解决了什么问题

### 1. 把“创建 Track Changes”从说明文字变成可执行脚本

原版 skill 里只有这类结论：

- 可以 accept/reject 已有修订
- 如果要创建 tracked changes，需要用 raw XML

这意味着代理仍然要临时手写 OOXML。

这次增强后，新增了一个脚本：

- `scripts/apply_tracked_revisions.py`

它把以下操作统一封装起来：

- 打开 `.docx`
- 读取 `word/document.xml`
- 找到目标段落
- 比较原文和修订文本
- 按 `w:ins` / `w:del` 写入修订
- 保留作者和时间戳
- 自动创建备份
- 重打包并保持文档可校验

这样，代理以后不需要再次手工拼接整套 XML，只要准备“哪些段落改成什么文本”的计划文件即可。

### 2. 把修订粒度控制到“词和短语优先”

脚本不做整段整体替换，而是：

1. 对原段落和目标段落做 token 切分
2. 做 token 级差异比较
3. 生成 `ins` / `del` 修订

这使得修订更接近人工审阅习惯，也更适合在 Word 中阅读。

### 3. 自动处理作者和时间戳

脚本支持：

- `--author`
- `--start-time`
- `--min-delay`
- `--max-delay`

可用于生成带作者名和时间间隔控制的修订记录。

### 4. 自动备份

脚本执行前会生成：

- `<原文件名>.before-trackchanges.docx`

### 5. 保证文档可验证

在实现过程中，重点处理了 OOXML 重打包时的命名空间和根节点声明问题，最终可通过：

```bash
officecli validate doc.docx
```

---

## 新增了哪些文件

### 脚本

- `skills/officecli-docx/scripts/apply_tracked_revisions.py`

### 示例

- `skills/officecli-docx/examples/tracked-revisions-example.json`

### 文档补充

- `skills/officecli-docx/editing.md`

---

## 推荐工作流

1. 用 `officecli view doc.docx text` 读取正文
2. 只为需要修改的段落生成 JSON 修订计划
3. 执行：

```bash
python scripts/apply_tracked_revisions.py doc.docx --revisions-json revisions.json --author HT
```

4. 再执行：

```bash
officecli validate doc.docx
```

5. 最后在 Word 中检查修订显示效果

---

## 这个 fork 的定位

这个 fork 的目的不是替换上游 OfficeCLI，而是在上游 skill 结构上补充一层更适合 Codex/Claude 直接复用的代理工作流能力，尤其是：

- 可执行脚本
- 可复用示例
- 更明确的代理调用路径
