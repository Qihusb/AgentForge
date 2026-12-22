# AgentForge

<img src="frontend/src/assets/agentforge-mark.svg" alt="AgentForge 标志" width="56">

**An extensible AI coding agent framework for code intelligence, tool-augmented reasoning, and verifiable software engineering workflows.**

AgentForge 是一个面向真实软件工程任务、持续演进的 AI Coding Agent 项目。它探索智能体如何理解代码仓库、组织任务上下文、调用工具，并结合执行与验证反馈逐步完成研发任务。项目的长期目标是打通需求理解、规划、代码修改、测试和修正的工作流；当前已建立代码索引、混合检索和只读 Agent 执行基础。

**Under Active Development** · Python · FastAPI · Vue 3 · TypeScript · SQLite

[![CI](https://github.com/Qihusb/AgentForge/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/Qihusb/AgentForge/actions/workflows/ci.yml)

[快速开始](#quick-start快速开始) · [系统架构](#architecture系统架构) · [技术设计](docs/technical-design.md) · [检索实验](benchmarks/retrieval/README.md) · [Agent 评测](benchmarks/agent/README.md) · [研发路线](docs/roadmap.md)

![AgentForge 智能体工作区](docs/assets/screenshots/workspace-current.png)

## Project Overview｜项目定位

软件工程任务通常跨越大量文件和多轮决策：Agent 需要在上下文窗口有限的情况下定位证据，选择合适的工具，观察结果并决定下一步。AgentForge 将 **Code Intelligence、Agent Runtime、Context Engineering、Tool Runtime 和 Evaluation** 作为相互协作的模块来建设，以可复用的只读能力为后续执行与验证奠定基础。

当前项目会话进入 Agent Runtime，由模型选择直接回答或调用工具；未绑定项目时使用普通流式对话。工具提供项目文件列表、读取、精确搜索与知识检索，独立检索接口也可用于实验和调试。

## Demo｜运行演示

以下以 LeetCode Hot 100 仓库的历史会话为例，在当前界面展示项目文件、检索与模型复用。截图中的检索过程来自统一入口之前的会话，并非 Agent 工具调用演示。

<details>
<summary>查看检索、重排和模型复用界面</summary>

**检索与重排**

![知识检索和重排过程](docs/assets/screenshots/retrieval-rerank-current.png)

**模型复用**

![已加载模型复用及检索过程](docs/assets/screenshots/retrieval-cached-current.png)

</details>

[本地演示指南](docs/demo-guide.md)

## Why AgentForge｜核心问题

| 工程问题 | 当前探索方向 |
| --- | --- |
| 仓库超过上下文窗口，如何找到证据？ | 结构化分块、增量索引和多路检索 |
| 面对不同问题，何时检索或读取源码？ | 模型选择工具，知识工具内部再选择检索策略 |
| 如何把模型决策与工具结果组织成多轮任务？ | Agent Loop、标准工具 Schema 和结果回传 |
| 如何约束并观察工具执行？ | 参数校验、只读权限、执行预算、任务状态与事件 |
| 如何验证系统效果？ | 固定语料检索实验、合成任务与可复现测试 |
| 如何走向完整工程任务？ | 逐步建设上下文预算、规划、隔离执行与验证反馈 |

## Core Capabilities｜核心能力

- **Repository Intelligence**：Python AST 分块；文档与配置按结构分块，其他受支持代码类型按行分块。通过文件哈希和 Embedding 指纹复用索引结果。
- **Agentic Retrieval**：Agent 可按需调用知识工具；支持 BM25、Dense、Hybrid、RRF 和可选 Cross-Encoder 重排。Auto 使用确定性规则选择底层检索方式，配置允许时记录降级。
- **Agent & Tool Runtime**：模型通过兼容 OpenAI Chat Completions 的工具协议发起调用；注册表负责工具定义和参数校验，运行时负责多轮反馈、预算与终止。
- **Context & Evidence**：携带有限历史消息和工具结果，提供真实工具返回的文件、行号与片段作为参考资料；会话设置和运行事件随会话保存。
- **Evaluation**：保留真实检索对照、合成 Agent 任务记录及无需外部模型的公开测试。详细状态与运行边界见下文。

## Architecture｜系统架构

### 当前执行架构

![AgentForge 统一对话与检索架构](docs/assets/agent-architecture.png)

### 目标能力版图

实线节点表示已有基础能力，浅色节点表示部分建设，虚线节点表示规划；图描述技术方向，并不代表所有连接已经实现。

```mermaid
flowchart TD
    UI["Interaction Layer"] --> Orchestration["Agent Orchestration"]
    Orchestration --> Context["Context Engineering"]
    Orchestration --> Reasoning["Planning & Reasoning"]
    Orchestration --> Tools["Tool Runtime"]
    Tools --> Code["Code Intelligence"]
    Code --> Retrieval["Retrieval Engine"]
    Context -.-> Memory["Long-term Memory"]
    Tools -.-> Sandbox["Execution Sandbox"]
    Sandbox -.-> Verify["Verification & Feedback"]
    Verify -.-> Orchestration
    Orchestration --> Observe["Observability"]
    Observe --> Evaluation["Agent Evaluation"]
    classDef implemented fill:#e8f2eb,stroke:#57916a,color:#163e29
    classDef partial fill:#fff2d9,stroke:#bc8732,color:#533900
    classDef planned fill:#f4f4f4,stroke:#888,stroke-dasharray:5 5,color:#333
    class UI,Tools,Code,Retrieval implemented
    class Orchestration,Context,Reasoning,Observe,Evaluation partial
    class Memory,Sandbox,Verify planned
```

**图例**：绿色为已实现基础；浅黄色为部分实现；灰色虚线为规划。Planning 目前仅有模型在工具循环中的决策，尚无独立任务规划器。

## Agent Workflow｜智能体执行流程

![Agent 任务与工具调用时序](docs/assets/agent-sequence.png)

项目请求携带检索配置与近期历史，经 Agent Service 创建任务。Runtime 将工具 Schema 与上下文交给模型；模型请求工具时，Tool Runtime 校验参数并执行，将结果按调用 ID 回传，直至模型回答或达到终止条件。检索策略决定知识工具使用的算法，不替代模型对工具的选择。

## Technical Highlights｜关键技术设计

| 设计 | 实现与取舍 | 源码 |
| --- | --- | --- |
| 结构化与增量索引 | Python 使用 AST 提取结构，文件哈希与模型指纹用于复用；其他多种语言仍按行分块。 | [index.py](backend/core/rag/index.py) · [semantic.py](backend/core/rag/semantic.py) |
| 多路检索与 Auto | BM25 和向量候选通过 RRF 融合，可选择 Cross-Encoder；Auto 根据查询形态及索引状态路由，规则效果仍需独立验证。 | [index.py](backend/core/rag/index.py) · [retrieval_policy.py](backend/core/agent/retrieval_policy.py) |
| 有界多轮执行 | 模型循环与工具注册分离，使用模型轮次、工具次数、超时、输出及连续重复调用限制。工具错误可反馈模型，线程中的同步工作不能保证立即停止。 | [runtime.py](backend/core/agent/runtime.py) · [tool_runtime.py](backend/core/agent/tool_runtime.py) |
| 按需检索与证据 | 四个只读工具共享当前项目范围；知识工具复用检索引擎，实际工具结果提供路径、行号及片段。参考资料不等同于模型已验证引用。 | [read_tools.py](backend/core/agent/read_tools.py) |
| 配置与运行事件 | 会话继承检索默认值并保存独立设置；服务记录运行状态与事件，前端展示工具过程。 | [settings.ts](frontend/src/services/settings.ts) · [service.py](backend/core/agent/service.py) · [AgentTimeline.vue](frontend/src/components/AgentTimeline.vue) |

## Benchmarks & Evaluation｜实验与评测

以下是**历史版本**在固定的 181 个代码块、20 条内部查询上的检索实验。各组预热后重复两轮，使用相同语料和标注；P50/P95 为查询耗时，不含索引构建。

| 方案 | Hit@1 | Hit@5 | MRR@10 | P50 ms | P95 ms |
| --- | ---: | ---: | ---: | ---: | ---: |
| BM25 | 0.45 | 0.60 | 0.554 | 13.08 | 82.28 |
| Dense | 0.90 | 1.00 | 0.929 | 97.29 | 269.70 |
| Hybrid | 0.60 | 0.90 | 0.732 | 108.22 | 263.06 |
| Hybrid + Rerank | 0.80 | 1.00 | 0.883 | 3724.77 | 7216.74 |

Dense 在此样本上优于 Hybrid；一种待验证的解释是等权 RRF 将部分关键词排名带入前列，降低了原本更相关的语义结果排名。融合能提高候选多样性，但不保证每条查询都改善。重排相对 Hybrid 提高了 MRR，却增加了明显延迟且仍低于 Dense；部分延迟测量受到并发依赖安装干扰，需要复测。Auto 因而提供按查询选择策略的探索入口，其收益尚未被独立留出集证明。检索质量、延迟与计算成本需要结合任务共同评估。

实验使用 BGE-M3、BGE-Reranker-v2-M3 与 RTX 3060 Laptop GPU；样本少、标注由项目内部构造，结果不能推广为通用性能结论。模型加载、参数、逐查询结果和复现步骤见[检索评测](benchmarks/retrieval/README.md)。

[合成 Agent 任务集](benchmarks/agent/README.md)的一次真实模型运行中，10 次运行均返回 completed，36 次工具调用返回 success；这**不是任务成功率**，答案和来源仍需人工核对。Mock 测试、真实模型运行及最终任务完成必须分别衡量。

## Quick Start｜快速开始

需要 Python 3.10+、Node.js 和兼容 OpenAI Chat Completions 的模型服务。复制 `.env.example` 为 `.env` 并填写模型配置，不要提交密钥。

```bash
python -m venv .venv
# 激活虚拟环境后
python -m pip install -e ".[dev]"
python -m uvicorn backend.api.main:app --host 127.0.0.1 --port 8000
```

另开终端：

```bash
cd frontend
npm ci
npm run dev
```

向量检索和重排需要安装 `.[rag]` 并配置本地模型；Windows 启动脚本、模型配置与常见问题见[快速启动](docs/quickstart.md)。

```bash
python -m pytest -q public_tests
# 前端目录
npm run build
npx vitest run
```

## Development Roadmap｜研发路线图

| 阶段 | 状态 | 方向 |
| --- | --- | --- |
| LLM Infrastructure | 已实现基础 | 模型适配、普通流式对话及调用配置 |
| Code Intelligence & Retrieval | 持续开发 | 结构分块、增量索引、混合检索及评测 |
| Agent Runtime & Tool Calling | 持续开发 | 只读多轮工具调用、执行约束与事件 |
| Context Engineering | 持续开发 | 历史和证据组织；推进 Token 预算与压缩 |
| Memory & Task Planning | 规划中 | 长期记忆、任务分解与重规划 |
| Editing & Sandbox | 规划中 | 受控代码修改、隔离执行和权限管理 |
| Verification & Self-Correction | 规划中 | 测试反馈、失败分析与修正 |
| Long-Horizon & Multi-Agent | 规划中 | 长程任务状态管理及多智能体协作 |

可观测性、安全控制和评测贯穿各阶段。[完整路线图](docs/roadmap.md)

**运行边界**：目前工具只读，执行约束不构成沙箱；常见敏感文件过滤与简单脱敏无法识别所有凭据。项目会话最终回答目前非流式，历史上下文尚无完整 Token 预算；SQLite 与 JSON 索引面向单机。真实模型的任务成功率和引用准确率尚待人工评定。

## Documentation｜技术文档

[架构说明](docs/architecture.md) · [技术设计](docs/technical-design.md) · [实现状态](docs/project-status.md) · [测试与评测](docs/evaluation.md) · [运行诊断](docs/runtime-diagnostics.md) · [发布候选](docs/release-notes-v0.1.0.md)

源码入口： [Agent Service](backend/core/agent/service.py) · [Agent Runtime](backend/core/agent/runtime.py) · [Tool Runtime](backend/core/agent/tool_runtime.py) · [Retrieval](backend/core/rag/index.py) · [LLM Client](backend/core/llm/client.py) · [API](backend/api/main.py)
