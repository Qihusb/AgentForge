# 项目定位
- 面向真实软件研发任务的自主智能体系统（AI Coding Agent + Agent Harness + Agent Evaluation）

每个阶段都必须完成五件事：学习技术原理、实现关键代码、集成进 AgentForge、进行测试验证、形成可展示的技术成果。


## 阶段0
- 知识梳理讲解：参见本地学习资料。




# 项目目录结构

```text
├── frontend/                 # Vue3 + TypeScript 控制台
├── backend/
│   ├── api/                  # FastAPI 接口
│   ├── core/
│   │   ├── llm/              # 模型调用与网关
│   │   ├── rag/              # 代码知识检索
│   │   ├── agent/            # Agent Loop / LangGraph
│   │   ├── tools/            # 本地工具与 MCP
│   │   ├── context/          # Context / Memory
│   │   ├── harness/          # 执行环境与生命周期
│   │   └── security/         # 安全控制
│   ├── services/             # 业务服务
│   ├── models/               # 数据模型
│   └── database/             # 数据持久化
├── evaluation/
│   ├── datasets/             # 评测数据集
│   ├── evaluators/           # 评测器
│   ├── experiments/          # 对照实验
│   └── reports/              # 实验报告
├── sandbox/                  # 隔离执行环境配置
├── tests/                    # 单元/集成/E2E 测试
├── scripts/                  # 数据处理与维护脚本
├── deploy/                   # Docker / 部署配置
└── docs/                     # 设计文档与学习笔记
```

## 模型调用日志

后端启动后，模型调用日志默认写入项目根目录的 `logs/llm.jsonl`，也会输出到终端。每条记录为 JSON，包含请求 ID、模型、耗时、状态、Token 用量和异常信息；服务未返回用量时记为 `null`。可通过 `.env` 的 `LOG_DIR` 修改目录。单文件达到约 5 MiB 后自动另存旧文件并新建日志，旧文件不会自动删除。该轮转方式适用于单进程部署；多进程部署应使用集中式日志收集。

## 多模型配置

默认仍使用 `LLM_BASE_URL`、`LLM_API_KEY` 和 `LLM_MODEL` 的单模型配置。需要多个模型时，在 `.env` 中设置单行 JSON 数组 `LLM_MODELS`；每项包含唯一的 `id`、界面显示的 `name`、服务地址 `base_url`、密钥 `api_key` 和服务商模型名 `model`。示例见 `.env.example`。可用 `LLM_DEFAULT_MODEL` 指定默认模型的 ID，留空时使用列表第一项。设置了 `LLM_MODELS` 后，列表替代单模型配置；不要将真实密钥写入示例文件或提交版本库。修改配置后重启后端并刷新页面。

当前模型使用 OpenAI Chat Completions 兼容协议；服务需要支持本项目发送的推理参数，以及流式调用的 `stream_options.include_usage`。协议或参数不兼容的服务需要单独适配。模型列表接口只返回 ID、显示名称和默认 ID，不返回地址或密钥。

## 会话与向量持久化

会话、置顶、项目关联和项目索引保存在 `data/projects.sqlite3`。首次加载时，浏览器中已有会话会导入数据库；相同 ID 内容不同的记录保留为“本地备份”，不会覆盖数据库版本。浏览器本地仍保留副本；连接数据库失败时会显示提示。请定期备份数据库文件，备份时先停止后端。

项目索引更新时，如果已在 `.env` 配置 `RAG_EMBEDDING_MODEL`，系统会在索引阶段生成并保存向量。文件未变化且模型指纹相同时复用已有向量；新增或修改文件只计算相关向量，删除文件在下一次更新后从索引移除。更换模型目录或模型文件后应点击“更新索引”，使用向量或混合检索前须等待向量索引就绪。模型不可用时文件索引仍可使用 BM25（关闭重排），面板会显示原因。

此 SQLite 方案适合单机开发；项目片段和向量保存在索引 JSON 内，大型项目会占用较多空间，更新需要重写索引记录，不适合高并发或多服务器部署。旧索引需手动更新才能生成向量。

## Embedding 推理设备

项目默认 `RAG_DEVICE=auto`：PyTorch 可使用 CUDA 时，Embedding 采用 GPU，否则使用 CPU。可在 `.env` 设置 `RAG_DEVICE=cpu` 强制 CPU，或设置 `RAG_DEVICE=cuda` 要求 CUDA；CUDA 不可用时会显示错误。当前 Reranker 仍使用 CPU，避免两套模型同时占满显存。Embedding 在 GPU 上采用批次大小 2；显存不足时提示关闭其他 GPU 程序或切换 CPU。

当前机器的 CUDA 版 PyTorch 和兼容依赖安装在现有 `.venv` 内的独立目录，由 `.venv/Lib/site-packages/00-agentforge-cuda.pth` 加入搜索路径；原 CPU 包仍保留。切换 Python 包或更新驱动后请重新执行 `python -m pip check`、CUDA 可用性及模型推理测试。模型加载、文本长度和硬件都会影响耗时，首次查询包含模型加载开销。
