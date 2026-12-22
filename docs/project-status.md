# 项目功能审查

以当前工作区代码为依据；验证指本地已有测试或静态代码检查，不能推断线上可用性。

| 模块与状态 | 入口与调用路径 | 验证及限制 | 展示建议 |
| --- | --- | --- | --- |
| LLM Gateway：已实现 | API → [ModelRegistry](../backend/core/llm/registry.py) → [LLMClient](../backend/core/llm/client.py) | 本地模型客户端测试；需兼容协议和真实服务 | 多模型与流式 |
| Agent Runtime：部分实现 | API → [service.start](../backend/core/agent/service.py) → [run_agent](../backend/core/agent/runtime.py) | 本地模拟测试；无完整规划、无自动恢复 | 有界多轮工具调用 |
| Tool Calling：已实现基础 | run_agent → [ToolRegistry.invoke](../backend/core/agent/tool_runtime.py) → [read_only_registry](../backend/core/agent/read_tools.py) | 公开 Mock 测试及合成项目真实模型运行；线程超时不是隔离，答案和来源需人工评定 | 校验、降级和终止限制 |
| Code Understanding：部分实现 | 项目 API/工具 → [chunks_for](../backend/core/rag/index.py)、[read tools](../backend/core/agent/read_tools.py) | 本地分块和路径测试；AST 仅 Python，工具只读 | 定位与结构分块 |
| RAG / Rerank：已实现 | API → [search](../backend/core/rag/index.py) → [semantic](../backend/core/rag/semantic.py) | 本地索引测试；独立检索失败须手动切换；Agent 可显式降级；已完成首轮内部对照 | 检索机制，勿声称提升 |
| Context：部分实现 | 前端对话/Agent → [LLMClient](../backend/core/llm/client.py) | 近期历史有字符和条数限制；无完整 Token 预算与压缩 | 上下文注入 |
| Memory：部分实现 | API → [conversations](../backend/core/rag/conversations.py) | 本地持久化测试；不是长期记忆 | 会话持久化 |
| Planning：规划中 | 无独立规划模块 | 多轮调用不等于任务规划 | 暂不作为已完成亮点 |
| Harness：部分实现 | [service](../backend/core/agent/service.py)、[runtime](../backend/core/agent/runtime.py) | 状态、事件和限制存在；无完整 Trace 或沙箱 | 如实介绍限制 |
| Sandbox：规划中 | 无隔离执行入口 | 工具限制不是隔离 | 不作为已完成亮点 |
| Evaluation：部分实现 | [检索评测](../benchmarks/retrieval/README.md) | 内部 20 条查询的四组对照；合成任务已有真实模型运行记录，尚无经人工确认的任务成功率 | 如实说明小样本限制 |
| Frontend：部分实现 | [App.vue](../frontend/src/App.vue) 与组件 → API | 已统一项目会话入口；工具事件和参考资料随助手消息保存；真实浏览器验收待验证 | 项目和会话交互 |
