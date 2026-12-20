# 揭盲后复核用量和费用

[预分析方案](protocol-v2.md) · [原始预算账本](trial-budget.md) · [收件复验](trial-rerun.md) · [逐行审计](trial-audits.md) · [核算代码](../tools/trial_meter.py)

收齐全部原件并完成审计和盲审后，归档方在[锁定环节](trial-release.md)生成用量记录，揭盲后才公开。会话顺序、时间、费用和工具次数可能泄露分组，不能交给盲审人员。这里仅核对正式收件的 57 美元账本。另有最多 3 美元的预检额度，两账合计上限为 60 美元。预检实耗、账户其他用量及服务商最终扣款须另行核对。

## 由保管方生成投影

从两个独立封存记录取得登记文件原字节的 SHA-256 和最终账本末端摘要。使用原登记版本的程序，在可信工作区向导出函数提供只读、一致的[收件快照](trial-rerun.md)和已登记的题级资格索引。函数只返回内存对象，没有发布或保存入口。

```python
from pathlib import Path
from tools import trial_meter, trial_review

meter = trial_meter.export(
    Path(study),
    registration_sha256=registration_sha256,
    ledger_tip=ledger_tip,
    eligibility=Path(eligibility),
)
meter_sha256 = trial_review.digest(meter)
```

导出先调用冻结的登记与账本检查，再逐份重建请求历史和首次收件。2,160 个排定会话都须结案。超时、无效答卷、传输错误和中途停发均保留。缺行、悬挂预留、额外会话、手工重发、摘要或归档不符会阻止导出。重建只使用归档中的数据，不执行答卷、模型工具或证明。

公开对象 `econspec.trial.meter.v2` 只含版本、登记摘要、末端摘要和以下三项。发布前按 `trial_review.digest` 的规范 JSON 编码将整份投影摘要独立写入交接清单，同时锁定排程、审计行和收件行。必要时在保管方重新导出并逐字节比对。

| 字段 | 可复核的内容 |
| --- | --- |
| `events` | 按账本原顺序排列的预留、结算与轮间停止事件。每项通过固定字段和类型检查。保留匿名会话号、本地随机票号、纳秒时刻、登记模型或固定异常标签、请求和证据的 SHA-256、计量、工具次数、结果和金额。票号由本地预算程序生成 |
| `turns` | 每个结算事件顺序对应一行，含相同的 `ticket`、原始 `http_status`、传输 `error` 和 `reasoning_tokens`。无 HTTP 响应时状态为空，传输错误为 `transport` 或 `timeout`。有响应时错误为空。推理数从已核对响应的 `usage.output_tokens_details.reasoning_tokens` 提取，须为不超过本轮输出的非负整数，缺失或无效时留空 |
| `turns_sha256` | 对 `turns` 数组计算的规范 JSON 摘要，用于发现行序或计数变化 |

**证据边界。** 冻结账本以响应或故障记录的原字节摘要绑定证据，结算事件直接包含本地工具调用次数和计费计数。HTTP 状态和推理明细没有单独进入哈希链。公开者可凭预先封存的整份投影摘要检查这些字段在交接后是否发生变化。仅凭账本末端和投影内自带摘要，无法证明原始推理量或 HTTP 状态，保管方须保留原件供独立核查。服务商标识、请求与响应正文、题面、程序、密钥、本地路径及环境均不进入投影。

## 用公开数据复核

从独立登记取得原登记文件摘要和最终 `ledger_tip`，从独立发布清单取得 `meter_sha256`。在进入下例前核对各文件字节和版本，解析 JSON 时拒绝重复键。传入已验证的登记字典、按原顺序排列的分配表数组、逐行审计数组和收件数组。核算只需标准库和登记的原版工具在内存中运算，无需 SQLite 文件、原工作机、凭据或网络。

```python
from tools import trial_meter, trial_review

if trial_review.digest(meter) != meter_sha256:
    raise ValueError("Published meter mismatch")
summary = trial_meter.verify(
    meter, registration=registration, plan=plan, audits=audits,
    ledger_tip=ledger_tip, receipts=receipts,
)
```

复核会重建账本头，按每次事件的原规范编码和前一摘要重算整条链。每次预留前核对题块内顺序、剩余输出限额、时间窗口、工具次数和所有并发占用。结算按该次请求的输入长度选择费率，核对计费、释放差额和封账。计算使用整数 picoUSD。达到 272,001 个输入令牌时整次请求改用长价。推理令牌已包含在输出中，不再加收。每个 `run` 的输入、输出和美元数与审计行 `cost` 逐项核对。提供可选 `receipts` 时，另核对每行 `receipt_status` 和末次物理请求的 `source_sha256`。最后一个事件若为轮间停止，使用前一结算的证据摘要。核算不判断答卷、评审理由或复算计时。

## 怎样读汇总

`overall`、`by_arm`、`by_system` 和 `by_system_arm[系统][组别]` 分别汇总全部会话、三组、两系统和六个交叉组。金额为美元十进制字符串。不同系统的令牌总数仅作记录核查。

| 字段 | 含义 |
| --- | --- |
| `sessions`、`requests`、`local_calls` | 独立会话数、实际登记的物理请求数、已处理的本地工具调用次数。工具返回内容占用续轮输入，无法从账本单独拆出其令牌数 |
| `metered_requests`、`metered_usd` | 计量可确认的请求数与按登记价计算的金额。即便会话末轮失联，也保留此前可确认的轮次。没有任何已计量请求时金额为空 |
| `unknown_requests`、`unknown_sessions`、`unknown_reserved_usd` | 用量不明的请求、所涉会话数及仍占用的全额预留。禁止当作实付或填成零用量 |
| `breach_requests`、`breach_sessions`、`breach_reserved_usd`、`breach_usd` | 封账异常的请求、会话、原预留和按账本保留的较高风险金额。封账后可用余额为零，不能据此推算实际账单 |
| `usd`、`committed_usd` | 每轮均有确认计费时给出整组费用，否则 `usd` 留空。占用额合计已计量金额、未知用量预留和封账风险金额 |
| `input_tokens`、`output_tokens`、`reasoning_tokens` | 整组总数，任一轮缺测即留空。对应的 `observed_` 前缀给出有记录轮次的小计，无观测时留空。`missing_` 前缀给出缺失轮数。输入输出沿用冻结账本的成对完整性规则 |

顶层 `cap_usd`、`committed_usd`、`available_usd`、`locked` 和 `peak_reserved_and_charged_usd` 分别给出正式额度、最终占用、余额、封账标记及事件链上预留与已入账费用合计的最高值。历史预留会在结算后部分释放，不能把每轮预留直接相加当成总费用。

## 公开记录与中断复核

全批结案时先公开[收件记录](evidence/protocol-v2/collection.json)，再由单独的核算会话在内存中生成首次计量投影。原件快照重新导出的投影与首次核算逐字节一致。两份材料在锁定评审和读者复核时各自检查。

| 材料 | SHA-256 |
| --- | --- |
| 结案时公开的 `collection.json` | `e9f3a71c250ae020a89144bb992bd91ecb328055897e3c55b6b41fe9741ae0aa` |
| 规范编码的 `accounting.json` | `83222039e34f2074bc74c96b97ff7394d35df32b100c330b37d5abe74f373f41` |

[公开复算](trial-release.md)按事件顺序重建各次中断的账本末端，逐个核对累计结案量、已计量金额、未知用量预留和未结预留。先前公布的九个末端均依序出现在同一条 18,103 事件的链上。每次续收前未结预留均为零。另核对预检估值、结案总额及用量不明时的 HTTP 状态分布。账本可以核对预留和结算，不能独立证明连接故障的具体原因。

登记请求共 9,043 笔。其中 9,029 笔有用量，14 笔缺测。可观测的小计为输入 24,886,241 个 token、输出 3,645,550 个 token，其中推理占 834,711 个。账本还记录了 7,737 次本地工具调用。正式收件期间已计量金额与各项预留之和最高为 12.1578381 美元，结案后为 10.8446632 美元，均在 57 美元上限内。这些数字未计入本地机器成本或审查工作量，也不能代表服务商实际扣款。

## 离线测试

```sh
python3 -B -m unittest -v tests.test_trial_meter
```

[测试](../tests/test_trial_meter.py)只在临时目录创建合成承诺、2,160 行分配、模拟响应和账本。它验证逐轮和逐行核算、预留重叠、分档边界、工具续轮、轮间停发、计量缺失、原件与公开记录被改写等情形。合成材料不计入正式试验。
