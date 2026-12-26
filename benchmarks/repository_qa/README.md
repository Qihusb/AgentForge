# 仓库级评测：初步工具

`citations.py` 对固定 Git commit 中的显式引用验证文件、行号和 Python 符号范围；不会把工具返回的参考资料自动视为最终引用。证据支撑性与完整性尚未实现，不能由路径或关键词命中代替。无引用时准确率为 null。

```bash
python -m pytest -q public_tests/test_repository_qa_citations.py
```

本目录尚无冻结的仓库任务集、真实模型对照实验或任务成功率；当前工具不能用于宣称引用正确率。

## 真实仓库检索试运行

`repositories.json` 固定 AgentForge、Click 和 Requests 的提交、来源与许可证。运行 `python benchmarks/repository_qa/prepare.py`，在 Git 忽略的 `data/repository-benchmark/` 中准备外部仓库；如已有检出有修改或版本不符，脚本会停止，不会覆盖。AgentForge 从当前仓库读取固定提交。第三方仓库不纳入本仓库。

`python benchmarks/repository_qa/pilot_bm25.py` 读取固定提交的 Python 源码，构建临时索引并对 `pilot.json` 的 12 个符号定位问题运行 BM25。标签用 AST 确认符号所在文件和行范围；这是用于验证流程的简单诊断集，不包含已审核的问答标准答案，也不是独立测试集。查询与目标符号同名，不能用于估计自然语言检索质量。

一次运行的逐题记录见 `pilot-bm25-results.json`：12 条中 Hit@1 为 11/12、Hit@10 为 12/12。每题仅计时一次且未统一预热，因此耗时不作为性能结论。命中规则是文件相同且片段与符号范围相交；大型类或长函数可能使此规则高估证据质量。Dense、Hybrid、重排、Auto 及三组端到端对照均尚未在此试运行中执行。
