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

单路检索也走相同的排名融合代码，但只输入一路。项目对话与 Agent 是不同入口：前者由前端查询后将结果组织到对话；后者由工具调用返回 BM25 知识。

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
      Agent->>Tool: 参数校验后限时执行
      Tool-->>Agent: 结构化结果
    end
  end
  UI->>API: 轮询任务状态
  API-->>UI: 状态、事件和回答
```
