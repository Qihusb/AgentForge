# 测试与评测

运行 `python -m pytest -q`；前端使用 `npm run build` 和 `npx vitest run`。本地被忽略的 tests 目录不能代表公开测试覆盖。

已有 20 条内部问题的 BM25 基线，固定语料、代码及逐条结果见 [benchmark](../benchmarks/retrieval/README.md)。本次单次运行 Hit@1 0.45、Hit@5 0.60、MRR@10 0.554；P50 8.74 ms、P95 10.33 ms，不含索引构建。小样本延迟不稳定，查询与标注由项目内部构造。Dense、Hybrid 和 Hybrid + Rerank 尚未比较，也没有 Agent 任务成功率，不能推断质量提升。

建议固定代码版本并排除标注和说明文档，至少标注 20 条跨类型查询及目标文件、函数或行范围。比较 BM25、Dense、Hybrid、Hybrid + Rerank，保留逐查询结果并记录模型、参数、设备和冷热启动。Hit@k 为前 k 条是否存在命中；MRR@10 为前 10 条首次命中的倒数排名均值；P50/P95 为稳定查询延迟的分位数。此类内部小样本仅反映该样本。

Agent 后续评测应事先定义任务及独立成功判据，并记录 Task Success Rate、Tool Call Accuracy、Average Steps、Token Consumption、端到端延迟、Invalid Tool Call Rate 和 Loop Termination Rate；区分模拟模型单元测试与真实模型任务评测。
