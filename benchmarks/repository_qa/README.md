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

## 真实模型试运行

`python benchmarks/repository_qa/pilot_agent.py --real` 使用配置的模型，对每个仓库前两条符号定位查询分别运行直接回答、BM25 固定检索回答和 BM25 Agent。每种方法每题一次；Agent 最多四轮、八次工具调用。脚本在忽略目录创建仅包含固定版本 Python 源码的隔离语料，原始回答及轨迹只存本地 `data/repository-benchmark/pilot-agent-results.jsonl`，中断后依据任务和方法继续；避免提交其中可能包含的第三方代码片段。调用真实模型可能产生费用。

`python benchmarks/repository_qa/summarize_pilot.py` 仅发布脱敏统计，不包含原始回答。一次使用 deepseek-flash 的试运行中，三组各 6 条：直接回答、固定检索均返回 6 次 completed，但分别出现 1、3 条空回答；Agent 返回 5 次 completed，另一次因模型输出截断失败。运行状态不能视为答案正确。脚本提取可识别的 `路径.py:行号` 格式并检查固定版本的文件及行号；它不能识别所有引用格式，无法验证论断支撑性，未识别引用不应被视为不存在引用。正确率、引用精度、证据覆盖率和合理拒答率尚未评定，六条单次运行也不能支持方法优劣结论。
