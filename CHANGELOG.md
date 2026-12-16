# Changelog

## Unreleased

### Documentation

- 重写项目介绍，明确当前能力和限制，补充架构、技术设计、启动、审查与研发路线。

### Added

- 接入只读 Agent 任务服务、状态查询与取消接口，并在前端提供只读 Agent 模式。
- 提供固定代码版本的内部 BM25 检索基线及逐查询结果。

### Changed

- 重复工具调用检查先规范化 JSON 参数。

### Testing

- 增加无需外部模型的基础单元测试和 GitHub Actions 工作流；修正前端测试数据格式。
