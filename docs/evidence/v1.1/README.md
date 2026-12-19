# 两种政策实验的复查入口

这两份报告使用相同的[创新部门算力补贴模型](../../policy.md)。本目录保留计算输入、每个抽样点、对照样本、未决范围和独立复算摘要。报告可以下载后直接打开。

| 问题 | 离线报告 | 输入与结果 | 数据 | 独立复算 |
| --- | --- | --- | --- | --- |
| 固定 25% 补贴，在哪些参数下共享和福利同时改善？ | [区域图](regions/index.html) | [361 个样本](regions/record.json) | [网格](regions/points.csv) · [55 个变号区间](regions/boundaries.csv) · [51 段临界折线](regions/contours.csv) | [两种共享口径](regions-audit.json) |
| 预算为 0.2，考虑两种额外扰动后，补贴率如何变？ | [方案对比](choice/index.html) | [选优记录](choice/record.json) | [抽样与候选](choice/points.csv) | [63 项核对](choice-audit.json) |

在仓库根目录重放两份报告并独立核对数值。

```sh
python3 -m econspec verify-report docs/evidence/v1.1/regions
python3 -m econspec verify-report docs/evidence/v1.1/choice
python3 -m econspec.controls.policy_audit docs/evidence/v1.1/regions/record.json
python3 -m econspec.controls.policy_audit docs/evidence/v1.1/choice/record.json
```

`verify-report` 重新运行对应实验，并逐文件对比从记录生成的 HTML、CSV 和 JSON。独立复算检查网格、选中的候选及预算或共享约束边界端点，详见[核验范围](../../policy-audit.md)。相邻点变号区间、有限情景中的最佳候选与连续域上的定理需要分别判断。
