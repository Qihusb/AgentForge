# AgentForge

An extensible AI coding agent for repository understanding, hybrid retrieval and tool-augmented reasoning.

AgentForge 面向软件研发场景，提供项目索引、代码检索、模型对话与只读工具调用。当前重点是辅助理解代码；自主编辑、沙箱执行与系统化 Agent 评测仍在规划中。

**Python · FastAPI · Vue 3 · TypeScript · SQLite**

[![CI](https://github.com/Qihusb/AgentForge/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/Qihusb/AgentForge/actions/workflows/ci.yml)

![AgentForge 项目工作区和知识库界面](docs/assets/screenshots/overview.png)

[快速启动](docs/quickstart.md) · [架构](docs/architecture.md) · [技术设计](docs/technical-design.md) · [Implementation Status](docs/project-status.md) · [评测](docs/evaluation.md) · [路线图](docs/roadmap.md) · [发布候选](docs/release-notes-v0.1.0.md)

## Overview｜项目概览

仓库可能超过模型上下文窗口。系统对受支持文件分块与索引，通过关键词或语义搜索定位候选片段；混合模式使用 RRF 融合并可选重排。绑定项目的会话统一由只读 Agent 决定是否调用列文件、读取文件、精确搜索或知识检索；未绑定项目的会话继续使用流式模型对话。

## Demo｜运行效果

以上截图展示项目工作区、已索引文件和向量索引状态。以下以 LeetCode Hot 100 代码仓库为例，展示检索、重排序及模型复用过程：

**检索与重排过程**：界面显示模型准备、向量化、候选匹配、重排及回答。

![知识问答中的检索和重排过程](docs/assets/screenshots/retrieval-rerank.png)

**复用已加载模型**：界面显示模型复用、向量化与候选匹配过程。

![知识问答中的模型复用和检索过程](docs/assets/screenshots/retrieval-cached.png)

截图来自统一入口之前的知识问答界面。[演示指南](docs/demo-guide.md)介绍本地运行方式。

## Features｜核心能力

- **仓库索引**：按 Python AST、文档标题和配置键分块；JavaScript、TypeScript、Vue、Java 与 C/C++ 采用按行分块。保存路径与行号，通过文件哈希和模型指纹复用结果。
- **检索**：Auto、BM25、Dense 和 Hybrid；按排名融合、去重及可选 Reranker。Auto 基于查询形态和索引状态选择算法，手动模式优先；Agent 支持显式降级。
- **只读 Agent**：工具 Schema、参数校验、超时、重复调用和模型轮次限制；知识工具复用检索模块，支持用户选择检索方式和可选重排，模型只能在用户的 Top-K 上限内请求。模型不可用时标明实际模式和降级原因。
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

索引构建和查询流程、代码分块、缓存失效及运行边界见[技术设计](docs/technical-design.md)和[架构说明](docs/architecture.md)。

| 模块 | 职责 | 入口 |
| --- | --- | --- |
| Agent Runtime / Tool Registry | 循环、注册、校验与限制 | [runtime.py](backend/core/agent/runtime.py) |
| Read Tools | 文件和知识只读工具 | [read_tools.py](backend/core/agent/read_tools.py) |
| Retrieval | 分块、索引、检索融合 | [index.py](backend/core/rag/index.py) |
| Tool Runtime | 工具注册、参数校验与执行 | [tool_runtime.py](backend/core/agent/tool_runtime.py) |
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
```

Windows 下先在 `frontend` 目录运行一次 `npm ci`，然后在项目根目录运行 `.\start.cmd`。脚本会分别打开前后端窗口，并自动激活后端虚拟环境。

Linux/macOS 下激活虚拟环境并运行 `python -m uvicorn backend.api.main:app --host 127.0.0.1 --port 8000`，另开终端运行：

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
| 混合检索与重排 | 已实现 | 已完成首轮内部检索评测 |
| 只读 Agent | 部分实现 | 无文件修改、命令执行或完整规划 |
| 长期记忆、沙箱、自动评测 | 规划中 | 尚无完整实现 |

## Testing & Evaluation｜测试与评测

```bash
python -m pytest -q
cd frontend && npm run build
```

以下为优化前的历史实验：固定语料、20 条查询，每组预热后重复两轮：

| 方案 | Hit@1 | Hit@5 | MRR@10 | P50 ms | P95 ms |
| --- | ---: | ---: | ---: | ---: | ---: |
| BM25 | 0.45 | 0.60 | 0.554 | 13.08 | 82.28 |
| Dense | 0.90 | 1.00 | 0.929 | 97.29 | 269.70 |
| Hybrid | 0.60 | 0.90 | 0.732 | 108.22 | 263.06 |
| Hybrid + Rerank | 0.80 | 1.00 | 0.883 | 3724.77 | 7216.74 |

结果仅适用于本项目小型内部数据集；实验中本地依赖安装与部分重排测量重叠，延迟应在空闲机器上复测。Embedding 和 Reranker 在本机经过真实模型推理；Agent 与检索工具连接经 Mock 测试，尚无真实 LLM 端到端任务成功率。[实验环境、复现命令和案例分析](benchmarks/retrieval/README.md) · [测试说明](docs/evaluation.md) · [Troubleshooting](docs/runtime-diagnostics.md)

合成项目的 10 条真实模型任务记录见 [Agent 评测](benchmarks/agent/README.md)，工具执行状态与答案正确性需分别判断。

![四组检索质量对比](benchmarks/retrieval/figures/retrieval-quality.svg)

## Limitations｜当前限制

单机 SQLite 与 JSON 索引不适合高并发或大型仓库；新增语言当前采用按行分块。Agent 会携带有限的会话历史，但没有完整 Token 预算和上下文压缩；项目会话的模型回答目前非流式。截图展示旧版知识问答，真实 Agent 仅在合成项目做过小规模测试。工具调用约束不构成沙箱；文件名过滤和简单脱敏不能识别所有凭据。

## Roadmap｜后续规划

**已实现**：多模型与流式对话、仓库索引与增量向量化、混合检索与重排、只读 Agent、工具约束、会话持久化、检索评测和自动化测试。

**当前研发重点**：真实 Agent 端到端验证、检索评测改进、执行过程展示。

**近期规划**：上下文预算与压缩、长期记忆、任务规划和 Agent 任务评测。

**长期方向**：自主代码编辑、沙箱执行、测试驱动自我修正、Agent Harness 和生产部署。详见[路线图](docs/roadmap.md)。

## Project Structure｜项目结构

`backend/api` 提供 HTTP 接口；`backend/core` 包含模型、检索和 Agent；`frontend` 是交互界面；`modeltools` 说明本地模型准备；`docs` 保存项目文档。
