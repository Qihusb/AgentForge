# 测试与评测

安装 `python -m pip install -e ".[dev]"` 后，公开测试运行 `python -m pytest -q public_tests`；前端执行 `npm ci`、`npm run build` 和 `npx vitest run`。公开测试涵盖纯单元、临时 SQLite 和 ASGI 接口、Mock 模型调用；不要求密钥、GPU 或本地模型。Windows 未开放符号链接权限时，一项符号链接边界测试会跳过。被忽略的本地 tests 目录是额外测试，不计入公开数量。CI 运行公开测试和前端构建/测试；远程 CI 状态需在 GitHub Actions 查看。覆盖率可额外安装 pytest-cov，执行 `python -m pytest public_tests --cov=backend.core.agent --cov=backend.core.rag --cov-report=term`。

20 条内部问题的四组结果、固定语料、代码、逐条排名及局限见 [benchmark](../benchmarks/retrieval/README.md)。历史 BM25 单次基线仍保留。没有真实 LLM 的 Agent 任务成功率，Mock 成功不能替代真实任务评测。

建议固定代码版本并排除标注和说明文档，至少标注 20 条跨类型查询及目标文件、函数或行范围。比较 BM25、Dense、Hybrid、Hybrid + Rerank，保留逐查询结果并记录模型、参数、设备和冷热启动。Hit@k 为前 k 条是否存在命中；MRR@10 为前 10 条首次命中的倒数排名均值；P50/P95 为稳定查询延迟的分位数。此类内部小样本仅反映该样本。

Agent 后续评测应事先定义任务及独立成功判据，并记录 Task Success Rate、Tool Call Accuracy、Average Steps、Token Consumption、端到端延迟、Invalid Tool Call Rate 和 Loop Termination Rate；区分模拟模型单元测试与真实模型任务评测。

新增[合成项目 Agent 任务集](../benchmarks/agent/README.md)及一次真实模型运行记录。任务完成状态、工具成功率和最终答案正确性分别统计；关键词和来源路径的自动检查需要人工复核，不能代替任务成功率。
