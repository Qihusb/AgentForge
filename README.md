# AgentForge

An extensible AI coding agent for repository understanding, hybrid retrieval and tool-augmented reasoning.

AgentForge 面向软件研发场景，提供项目索引、代码检索、模型对话与只读工具调用。当前重点是辅助理解代码；自主编辑、沙箱执行与系统化 Agent 评测仍在规划中。

**Python · FastAPI · Vue 3 · TypeScript · SQLite**

[快速启动](docs/quickstart.md) · [架构](docs/architecture.md) · [技术设计](docs/technical-design.md) · [功能审查](docs/project-status.md) · [评测](docs/evaluation.md) · [路线图](docs/roadmap.md)

## Overview｜项目概览

仓库可能超过模型上下文窗口。系统对受支持文件分块与索引，通过关键词或语义搜索定位候选片段；混合模式使用 RRF 融合并可选重排。只读 Agent 可选择列文件、读取文件、精确搜索和知识检索，在有限轮次内结合工具结果回答。

## Demo｜运行效果

真实运行截图尚待验证后补充。可尝试提问：定位混合检索函数，说明 BM25、向量检索和 RRF 如何协同工作。

## Features｜核心能力

- **仓库索引**：按 Python AST、文档标题和配置键分块，保存路径与行号，通过文件哈希和模型指纹复用结果；当前不索引 Vue、TypeScript 文件。
- **检索**：BM25、Dense 和 Hybrid；按排名融合、去重及可选 Reranker。向量不可用时需手动选择 BM25 并关闭重排。
- **只读 Agent**：工具 Schema、参数校验、超时、重复调用和模型轮次限制；知识工具当前固定使用 BM25。
- **工程基础**：OpenAI Chat Completions 兼容模型配置、流式对话、SQLite 会话与索引持久化、模型调用日志。

## Architecture｜系统架构

```mermaid
flowchart TD
  UI[Vue 控制台] --> API[FastAPI]
  API --> Agent[只读 Agent Runtime]
  API --> Projects[项目与会话管理]
  API --> Search[检索]
  Agent --> LLM[模型适配器]
  Agent --> Tools[只读工具注册表]
  Tools --> Search
  Search --> BM25[BM25]
  Search --> Dense[Embedding]
  BM25 --> Fusion[RRF 融合]
  Dense --> Fusion
  Fusion --> Rerank[可选重排]
  Projects --> DB[(SQLite)]
  Search --> DB
```

```mermaid
flowchart TD
  A[任务输入] --> B[模型与工具 Schema]
  B --> C{模型请求工具?}
  C -->|否| D[返回回答]
  C -->|是| E[检查重复调用]
  E --> F[参数校验与限时调用]
  F --> G[工具结果加入消息]
  G --> H{达到轮次限制?}
  H -->|否| B
  H -->|是| I[返回限制状态]
  E -->|超过重复上限| I
```

## Technical Design｜关键技术设计

索引构建和查询流程、代码分块、缓存失效及运行边界见[技术设计](docs/technical-design.md)和[架构说明](docs/architecture.md)。支持混合检索不代表已证明其优于 BM25。

| 模块 | 职责 | 入口 |
| --- | --- | --- |
| Agent Runtime / Tool Registry | 循环、注册、校验与限制 | [runtime.py](backend/core/agent/runtime.py) |
| Read Tools | 文件和知识只读工具 | [read_tools.py](backend/core/agent/read_tools.py) |
| Retrieval | 分块、索引、检索融合 | [index.py](backend/core/rag/index.py) |
| Semantic | Embedding 和重排模型 | [semantic.py](backend/core/rag/semantic.py) |
| Projects | 项目管理与索引持久化 | [projects.py](backend/core/rag/projects.py) |
| Conversations | 会话存储 | [conversations.py](backend/core/rag/conversations.py) |
| LLM | 模型请求、流和用量 | [client.py](backend/core/llm/client.py) |

## Quick Start｜快速启动

需要 Python 3.10+ 和 Node.js。复制 `.env.example` 为 `.env`，填写兼容服务的模型配置，切勿提交密钥。详细说明见[快速启动](docs/quickstart.md)。

```bash
python -m venv .venv
# 激活虚拟环境后
python -m pip install -e ".[dev]"
uvicorn backend.api.main:app --host 127.0.0.1 --port 8000
```

另开终端：

```bash
cd frontend
npm ci
npm run dev
```

按 Vite 输出地址访问。向量检索和重排需安装 `.[rag]` 并配置本地模型目录。

## Development Status｜开发进度

| 模块 | 状态 | 边界 |
| --- | --- | --- |
| 模型对话、项目索引、会话保存 | 已实现 | 面向单机使用 |
| 混合检索与重排 | 已实现 | 依赖本地模型，效果待评测 |
| 只读 Agent | 部分实现 | 无文件修改、命令执行或完整规划 |
| 长期记忆、沙箱、自动评测 | 规划中 | 尚无完整实现 |

## Testing & Evaluation｜测试与评测

```bash
python -m pytest -q
cd frontend && npm run build
```

内部 20 条查询的 BM25 基线和逐查询结果见[评测说明](docs/evaluation.md)；尚无 Dense、Hybrid 对照指标或 Agent 任务成功率。

## Limitations｜当前限制

单机 SQLite 与 JSON 索引不适合高并发或大型仓库；检索仅覆盖指定文件类型。工具调用约束不构成沙箱；会话持久化不构成长期记忆；多轮工具调用不等于任务规划。模型调用日志不是完整 Agent Trace。

## Roadmap｜后续规划

研发目标及完成判定见[路线图](docs/roadmap.md)。

## Project Structure｜项目结构

`backend/api` 提供 HTTP 接口；`backend/core` 包含模型、检索和 Agent；`frontend` 是交互界面；`modeltools` 说明本地模型准备；`docs` 保存项目文档。

## License

尚未指定开源许可证；使用和再分发权限由项目所有者确定。
