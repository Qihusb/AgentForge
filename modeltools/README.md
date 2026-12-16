# 模型工具

本目录保存 AgentForge 检索使用的本地模型。模型由运行后端的机器加载。

- `bge-m3/`：BAAI/bge-m3 Embedding 模型，将问题与项目片段转换为多语言语义向量，供向量检索和混合检索使用。来源：[Hugging Face 模型页](https://huggingface.co/BAAI/bge-m3)。
- `bge-reranker-v2-m3/`：BAAI/bge-reranker-v2-m3 重排模型，对问题与候选片段计算相关性分数，改善候选结果顺序。来源：[Hugging Face 模型页](https://huggingface.co/BAAI/bge-reranker-v2-m3)。

需要安装项目的可选依赖 `pip install -e ".[rag]"`。启用时在项目根目录 `.env` 中设置模型目录：

```dotenv
RAG_EMBEDDING_MODEL=./modeltools/bge-m3
RAG_RERANKER_MODEL=./modeltools/bge-reranker-v2-m3
```

路径相对于后端启动时的工作目录；建议从项目根目录启动后端。修改配置后重启后端并更新索引。Embedding 设备由 `RAG_DEVICE` 控制，Reranker 设备由 `RAG_RERANKER_DEVICE` 控制。文件片段向量在索引构建时生成或复用，查询时生成查询向量；大型项目的索引和匹配仍可能耗时。模型文件体积较大，部署时应确保后端机器可以读取这些目录。

模型准备和加载并不代表混合检索的完整端到端测试或效果对照已经通过。需要启用时，请按上方说明配置 `.env` 并重启后端。
