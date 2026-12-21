# 系统架构

系统总体图及 Agent 流程见 [README](../README.md)。下图将离线索引和在线检索分开；重排是可选步骤。

```mermaid
flowchart TD
  subgraph Index[索引构建]
    A[扫描与过滤文件] --> B[结构化分块]
    B --> C[哈希与旧索引比较]
    C --> D[生成或复用 Embedding]
    D --> E[(SQLite 索引 JSON)]
  end
  subgraph Query[在线查询]
    E --> F[BM25 排序]
    E --> G[向量相似度排序]
    F --> H[RRF]
    G --> H
    H --> I[重叠去重]
    I --> J[可选 Rerank]
    J --> K[Top K 片段]
  end
```

单路检索也走相同的排名融合代码，但只输入一路。未绑定项目的普通对话使用流式聊天；绑定项目的对话统一进入只读 Agent，模型按需选择工具。独立检索接口保留用于评测和调试。

```mermaid
flowchart TD
  UI[对话界面] --> API[FastAPI]
  API --> S[Agent Service]
  S --> A[Agent Runtime]
  A --> L[LLM Client]
  A --> T[Tool Registry / Runtime]
  T --> F[文件与代码只读工具]
  T --> R[知识检索工具]
  R --> P[检索策略 Auto / 手动]
  P --> I[独立 RAG 索引与检索]
  S --> E[运行事件与状态]
  E --> UI
```

```mermaid
sequenceDiagram
  participant UI as Frontend
  participant API as Backend
  participant Agent as Agent Runtime
  participant LLM as LLM
  participant Tool as Tools
  UI->>API: 创建只读任务
  API->>Agent: 启动并记录状态
  loop 未达到限制
    Agent->>LLM: 消息和工具 Schema
    LLM-->>Agent: 工具请求或最终回答
    opt 工具请求且未重复超限
    Agent->>Tool: 参数校验、只读路径限制及限时执行
      Tool-->>Agent: 结构化结果
    end
  end
  UI->>API: 轮询任务状态
  API-->>UI: 状态、事件和回答
```
