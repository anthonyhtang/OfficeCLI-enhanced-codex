# OfficeCLI-enhanced-codex

`OfficeCLI-enhanced-codex` 是基于上游项目 `iOfficeAI/OfficeCLI` 的本地增强版 fork。

上游项目：

- <https://github.com/iOfficeAI/OfficeCLI>

## 这个 fork 额外增加了什么

当前主要增加的是 `officecli-docx` skill 的增强能力，重点是：

- 为 Word 文档创建 `Track Changes`
- 将修订粒度控制为“词和短语优先”
- 支持指定修订作者
- 支持按随机时间间隔生成修订时间戳
- 提供可直接调用的脚本，而不是只停留在 raw XML 说明层

## 关键新增文件

- `skills/officecli-docx/scripts/apply_tracked_revisions.py`
- `skills/officecli-docx/examples/tracked-revisions-example.json`

## 关键文档增强

- `skills/officecli-docx/editing.md`

新增了 `Create Tracked Revisions` 一节，说明：

- 何时使用该脚本
- 修订计划 JSON 的格式
- 推荐工作流
- 时间戳与作者参数

## 参考说明

如果要了解这次增强的完整设计与实现思路，请查看：

- `docs/officecli_skill_enhancement_notes.md`
