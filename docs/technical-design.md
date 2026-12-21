# 关键技术设计

## 代码分块

为定位具体代码，`chunks_for` 对 Python 使用 AST 的类和函数边界，对 Markdown/RST 使用标题，对 YAML/JSON 使用顶层键；JavaScript、TypeScript、Vue、Java 和 C/C++ 采用按行分块，尚未使用语法树解析。超过 1600 字符预算的块按行分割并重叠两行，单条超长行保留；结果记录路径、行号、名称和上下文。文件类型受扩展名白名单限制，嵌套块可能重叠；已有项目需更新索引以纳入新增文件类型。[源码](../backend/core/rag/index.py)

## 混合检索

BM25 适合标识符匹配，Dense 可捕捉语义。两路各保留前 max(5 × top_k, 20) 项，以 `1/(60 + rank)` 累加融合；同文件重叠比例达到 0.8 的块去重，然后可由 Cross Encoder 重排。该方案无需统一分数尺度，但重排增加推理成本，尚未证明效果提升。向量不可用或模型变动时 hybrid/vector 抛错，需显式使用 BM25；重排也需可用模型。[源码](../backend/core/rag/index.py)

## 增量索引

`build_index` 使用 SHA-256 判断文件变化，复用未变文件块；模型指纹相同时复用已有向量，否则重算。新增和修改文件重新分块，删除文件不进入新索引。构建时保存文档词频、文档频率与长度统计；路径或语言过滤时按子集计算统计。旧索引可继续使用，更新后才获得缓存。Dense 跳过 BM25；NumPy 可用时使用矩阵点积。索引和向量作为 JSON 存在 SQLite 一行，更新需重写。[索引](../backend/core/rag/index.py) · [存储](../backend/core/rag/projects.py)

## Agent Runtime

`run_agent` 将工具 Schema 发送模型，将工具结果作为 tool 消息回传。默认最多 12 次模型轮次、每工具调用超时 15 秒、连续同名同参数调用 3 次；再重复时终止。只读 Agent 服务将工具超时设为 120 秒以容纳冷启动和重排。参数经 Pydantic 校验，未知工具、超时及部分执行异常返回结构化错误。服务负责取消、失败处理和状态保存；超时不能保证后台线程已停止。详见 [runtime](../backend/core/agent/runtime.py)、[工具](../backend/core/agent/read_tools.py)、[服务](../backend/core/agent/service.py)。

## 上下文与工程

未绑定项目使用流式对话；绑定项目统一交由 Agent，模型按需选择只读工具。Agent 接收最近最多 20 条、总计 24000 字符的会话历史和当前任务，再逐轮追加模型消息与工具结果。知识工具复用现有检索，由调用方指定模式、重排、Top-K 上限和降级策略；Auto 使用确定性规则选择 BM25、Dense 或 Hybrid，手动模式优先。候选规模固定为 max(5 × Top-K, 20)，模型不可用时允许降级的请求返回原始及实际模式和原因。当前没有完整 Token 预算、压缩或长期记忆管理；Agent 最终回答目前非流式。模型客户端支持多模型配置和调用日志；项目和会话保存在 SQLite。[模型](../backend/core/llm/client.py) · [会话](../backend/core/rag/conversations.py)
