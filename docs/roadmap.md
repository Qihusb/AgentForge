# Roadmap

状态反映当前实现，不代表发布版本。

- [x] Foundation：模型适配、流式响应、配置和日志。交付与验证：可调用兼容服务并记录请求结果。
- [x] Code Intelligence 基础：分块、增量索引、检索与可选重排。质量对照评测仍待完成。
- [ ] Agent Runtime：完善只读运行、错误与恢复测试；完成判定为固定任务可重复执行并可追踪终止状态。
- [ ] Context Engineering：增加 Token 预算、筛选和压缩；以超限和长任务测试验证。
- [ ] Memory：设计长期记忆的检索、更新和遗忘；以跨会话测试验证。
- [ ] Planning：任务拆分、依赖和动态重规划；以任务集验证。
- [ ] Agent Execution：代码修改、补丁与测试反馈；以受控环境集成测试验证。
- [ ] Agent Harness：权限、隔离、恢复与完整追踪；通过安全与故障测试。
- [ ] Evaluation：固定数据、自动化指标和失败分析；发布可复现实验。
- [ ] Production：部署、监控、稳定性和成本控制；以实际负载和运维验证。

已实现机制及限制见[功能审查](project-status.md)和[技术设计](technical-design.md)。
