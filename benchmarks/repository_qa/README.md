# 仓库级评测：初步工具

`citations.py` 对固定 Git commit 中的显式引用验证文件、行号和 Python 符号范围；不会把工具返回的参考资料自动视为最终引用。证据支撑性与完整性尚未实现，不能由路径或关键词命中代替。无引用时准确率为 null。

```bash
python -m pytest -q public_tests/test_repository_qa_citations.py
```

本目录尚无冻结的仓库任务集、真实模型对照实验或任务成功率；当前工具不能用于宣称引用正确率。
