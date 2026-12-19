# 政策工具、筹资和家庭分配

这四个实验采用不同的家庭结构和制度。以下记录均可在仓库根目录复算。示例政策和冲击属于反事实假设。

| 要核实的结论 | 记录与数据 | 复核命令，在 `python3 -m econspec` 后输入 |
| --- | --- | --- |
| 改变比较基准后，组合政策的福利变化由正转负 | [制度、参照与原始核验](instrument_mix.json) | `replay docs/evidence/v1.2/instrument_mix.json` |
| 收紧算力上限使两项补贴的福利排序发生变化 | [报告](portfolio/index.html) · [样本](portfolio/points.csv) · [账目](portfolio/accounts.csv) · [记录](portfolio/record.json) | `verify-report docs/evidence/v1.2/portfolio` |
| 用数据所得税筹集补贴后，五档容量中有四档的福利变化由正转负 | [报告](funding/index.html) · [税率网格](funding/points.csv) · [记录](funding/record.json) | `verify-report docs/evidence/v1.2/funding` |
| 人口加权福利上升，承担较多税款的家庭福利下降 | [家庭与预算](households.json) | `replay docs/evidence/v1.2/households.json` |

[模型推导](../../instruments.md) · [比较政策](../../portfolio.md) · [改换筹资](../../financing.md) · [异质家庭](../../households.md) · [网页说明](../../policies-web.md)
