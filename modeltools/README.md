# 模型工具

本目录保存 AgentForge 检索使用的本地模型。模型由运行后端的机器加载。

- `bge-m3/`：BAAI/bge-m3 Embedding 模型，将问题与项目片段转换为多语言语义向量，供向量检索和混合检索使用。来源：[Hugging Face 模型页](https://huggingface.co/BAAI/bge-m3)。
- `bge-reranker-v2-m3/`：BAAI/bge-reranker-v2-m3 重排模型，对问题与候选片段计算相关性分数，改善候选结果顺序。来源：[Hugging Face 模型页](https://huggingface.co/BAAI/bge-reranker-v2-m3)。

需要安装项目的可选依赖 `pip install -e ".[rag]"`。启用时在项目根目录 `.env` 中设置模型目录：

```dotenv
RAG_EMBEDDING_MODEL=./modeltools/bge-m3
RAG_RERANKER_MODEL=./modeltools/bge-reranker-v2-m3
```

路径相对于后端启动时的工作目录；建议从项目根目录启动后端。修改配置后重启后端。目前实现使用 CPU，每次检索重新编码片段，大型项目可能较慢。模型文件体积较大，部署时应确保后端机器可以读取这些目录。

## 下载与验证状态

- `bge-m3`：已离线加载并完成一次向量推理，向量维度为 1024。
- `bge-reranker-v2-m3`：权重已下载，SHA-256 与官方元数据一致；已通过 CPU 离线加载及相关／无关文本对的排序测试。

模型下载与加载测试不代表项目混合检索的完整端到端测试已经通过。需要启用时，请按上方说明配置 `.env` 并重启后端。
