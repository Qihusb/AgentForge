# 本地演示与截图指南

仓库已收录用户提供的知识问答运行截图，见 [README](../README.md)。只读 Agent 的真实工具调用截图仍待补充；浏览器自动控制在当前环境未能建立安全连接，本指南供手动演示。截图时不要展示私人会话、绝对路径、密钥或其他不适合公开的项目。

## 启动隔离演示

先按 [快速启动](quickstart.md) 安装依赖、准备 `.env` 与本地模型。启动命令在项目根目录运行；下面指定独立 SQLite 文件，不覆盖日常数据。PowerShell：

```powershell
.\.venv\Scripts\python.exe -c "from pathlib import Path; from backend.core.rag import projects; projects.DATA=Path('data/demo.sqlite3'); import uvicorn; uvicorn.run('backend.api.main:app', host='127.0.0.1', port=8000)"
```

Linux/macOS 激活虚拟环境后将前缀换为 `python`。另开终端执行 `cd frontend`、`npm ci`、`npm run dev`，按终端输出访问本地地址。检查模型目录与兼容的 LLM 服务；实际 API 调用可能收费，请先检查账户配置。

## 演示操作

1. 新建会话，导入有权读取的 AgentForge 仓库，等待索引完成。检查项目名、文件列表及索引状态，截取 `project-indexing.png` 和 `overview.png`。
2. 选择知识问答、配置 Hybrid 与 Rerank，提问：定位混合检索实现并解释 BM25、向量、RRF 和 Reranker 的顺序。检查检索片段和实际输出，截取 `retrieval-comparison.png`；该截图不是四组对照实验。
3. 新建项目会话并选择只读 Agent，分别提问：
   - 分析前端、后端、Agent Runtime 和 RAG 的职责，列出关键源码。
   - 追踪模型请求工具后参数解析、工具执行、结果回传及下一轮调用。
   - 结合源码说明重复工具调用与默认终止条件。
4. 检查工具名称、步骤、检索模式、耗时及降级原因；分别截取 `repository-understanding.png`、`agent-tool-calling.png`、`agent-execution.png`。
5. 核对每张图确实来自运行界面且无敏感内容，再保存到 `docs/assets/screenshots/`。失败或未运行的任务不要补造截图。录屏同样需要检查上述内容。

检索设置用于 Agent 模式时控制模式、重排和 Top-K 上限；实际返回的工具事件会显示是否降级。模型回答仍需人工核对源码。
