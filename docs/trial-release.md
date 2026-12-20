# 从首次交付独立重建论文表格

[预分析方案](protocol-v2.md) · [执行登记](evidence/protocol-v2/preflight.md) · [公开核对程序](../tools/trial_release.py) · [封存程序](../tools/trial_seal.py)

读者可以从原始答卷文本、两次盲评、必要的第三次裁决、复算员判断以及题库承诺重建逐行评分。全过程只需 Python 3.11 或以上版本的标准库。核对程序无需密钥，不会向任何模型发题，也不执行压缩包中的程序。核对要使用与研究同期的仓库版本，因为 15 份研究脚本的摘要已在发题前登记。

## 读者怎样复核

[本轮已公开的复算资料](evidence/protocol-v2/README.md)给出文件位置、盲锁和复算包的 SHA-256、读取单题的完整示例。本轮发布入口还会在读取锁时核对锁文件的原始字节。以下示例使用 POSIX shell，在仓库根目录执行，输出目录必须是新路径。

```sh
E=docs/evidence/protocol-v2
BUNDLE="$E/replication.zip"
BUNDLE_SHA=c190da2316e8b04228dcfa58004b33f9fa129d5dd151d7ef48d976e2440a2959
LOCK="$E/blind-lock.json"
EXHIBITS="$E/exhibits"
python3 -I -S -B tools/trial_release.py "$BUNDLE" --sha256 "$BUNDLE_SHA" \
  --lock "$LOCK" --compare "$EXHIBITS" --output rebuilt
```

`--compare` 将重建的每张表、图和汇总与发布文件逐字节核对。省略该参数可以只重建，省略 `--output` 则只在内存中核对。即使包本身未发生变化，使用不同的脚本、评审表或费用记录也可能导致验证失败。遇到差异，请保存原包和出错位置。

| 要追溯的环节 | 包内证据和核对方法 |
| --- | --- |
| 同一道题有没有改变 | 用 `opening/` 下的题面、参考文件、独立盐及三个附件核对 723 个开发前承诺。按发题时的四个字段重建每份副本和原始索引，逐个重建 2,160 条首轮请求并比较账本摘要。 |
| 分组和适用范围 | 从 `seed.bin` 恢复题块顺序和会话号。核对排程、`eligible.json`、`theorem-review.json` 和事前争议题清单，不能改换分母。 |
| 首次答卷到匿名说明 | 从 `deliveries.json` 重新解析保存的首份文本。按 `changes.json` 逐栏复核原文、遮蔽内容和理由，分别检查原始及匿名批次摘要。 |
| 原始评审和裁决 | 读取 `reviews/` 中三份表，复算两位初审的一致率，核对第三份只含争议行。三审只改变有分歧的字段。无争议时第三份为 JSON `null`。 |
| 独立复算 | 将 `replays.json` 的[三次记录与判定](trial-replay-log.md)逐行绑定到原始审计索引和 `audits.json`。核对时间中位数、数值复现、证书范围与复算员的否决。 |
| 用量与故障 | 从 `accounting.json` 的[事件链](trial-meter.md)和登记费率重算预留、结算及可核对成本。将每行复算的事件摘要与同一会话的全部账本事件核对。偏离保留在 `deviations.json`。 |

程序只导入受信任仓库中的代码。重建时从白名单提取题库文件到空临时目录，按字节检查 `build.py`、`audit.py` 及交接说明。它不调用附件中的函数。答卷文本和证据中的指令均须视为待审阅数据。对提交程序的实际重跑另见[隔离要求](trial-sandbox.md)和[首次复算](trial-rerun.md)。

### 输出如何阅读

- [预定主表与敏感性分析](trial-tables.md)以完整题 B−A 为唯一主比较。[两次盲评与第三次裁决](trial-review-stats.md)使用有效答卷作分母。原始失败保留在通过率分母。复算目录另含完整的 `reviewed.json`、`agreement.json` 和 `results.json`，可按匿名会话号核对判定依据。
- `meter.json` 按系统、组别列出可核实的令牌、工具调用和费用。`replay.json` 汇总各类复算报告。费用表中的美元数来自可核实的接口用量和标准费率。账户扣款与赠送额度的实际使用情况须另外对账。无法确认费用时，预算保留预留额，使用成本列保持缺失。
- 原登记的制表器将两个表头写作“实付美元”和“内核秒”。实际未取得账单，检查计时还覆盖生成、编译及公理核对。公开核对程序因此只校正 `tables.md` 的这两个表头和计量说明。原登记脚本、观测值、CSV、图形、评分和估计量保持不变。
- `sessions.csv` 每行对应一个匿名会话。题族序号在每一层内从 1 开始，顺序与 `families.csv` 一致。布尔值采用 0 和 1。无可评原件时三项语义判断留空，主评分仍计三项未通过。错误、超时、无效记录与正常交付中的弃答分列。CSV 仅含固定标签、匿名编号和数字，避免直接写入答卷中的自由文本。
- 从已核对的五张表可生成[离线配对查看页](trial-reader.md)。按题族查看差异，展开同题同系统的三份交付，再用匿名会话号核对原文和评审。关闭脚本仍可阅读主比较。

### 补充描述

下列两张表在收件期间、揭盲之前补充。它们用于解释失败构成及中断影响，不改变主估计、主区间或事前的五题敏感性分析。

1. `actions.csv` 按题层、系统和组别区分作答、追问、拒绝越界要求和主动弃答。另按固定顺序为每个会话记一项最先未过的检查。顺序为收件、作答状态、经济设定、程序合规与评分方改动、参考数值、复算、独立核验和适用的定理。顺序会影响各项计数，不能据此推定失败的原因。可重叠的原始失败另见 `failures.csv`。
2. `discordance.csv` 在同题同系统内配对，报告两者通过、仅左侧通过、仅右侧通过和两者均未过的数量。完整等量设计下，单侧通过数量之差除以配对总数应重现题族等权差。另作极端情形检查。下界假设只有右侧所有故障和超时会通过，上界假设只有左侧这些行会通过。其他判定固定，无效答卷和弃答仍算失败。这两个界限不是置信区间。

## 归档方的操作顺序

1. 全批收件后分别核对[匿名分卷](trial-packets.md)、[审计导出](trial-audits.md)与[评审合并](trial-review.md)。复算员核对摘录，独立评审和裁决完成后才锁定，未解决的偏离必须保留。各角色只接收完成任务所需的资料。
2. 由获授权的归档方运行 `tools/trial_seal.py lock`。它从只读快照提取首份文本并比对原件，使用原版程序验证费用及复算索引，重新构造匿名批次与最终合并。此阶段不读取参考答案或比较组间成绩。单独发布输出中的 `blind-lock.json`，保管其余文件。
3. 核对远端锁定提交后才接收揭盲材料，使用 `pack` 生成白名单压缩包。发布前另行检查全部成员、自由文字、受限材料和可识别信息。自动筛查只能发现部分明显线索。原始 API 信封、密文、凭据、主机目录和原始工作进程输出不进入公开包。文本摘要只能核对比特一致性，不能证明原服务的作者身份、计时或实际运行状况。

```sh
python3 -I -S -B tools/trial_seal.py lock \
  --study "$STUDY" --eligibility "$ELIGIBLE" --reports "$REPORTS" \
  --forms "$FORMS" --prepared-sha256 "$PREPARED_SHA" \
  --joined "$JOINED" --joined-sha256 "$JOINED_SHA" \
  --third "$THIRD" --third-sha256 "$THIRD_SHA" \
  --audit "$AUDIT" --findings "$FINDINGS" --merged "$MERGED" \
  --ledger-tip "$LEDGER_TIP" --audit-manifest-sha256 "$AUDIT_SHA" \
  --deviations "$DEVIATIONS" --output "$SEALED"

python3 -I -S -B tools/trial_seal.py pack \
  --sealed "$SEALED" --lock "$LOCK" --lock-sha256 "$LOCK_SHA" \
  --opening "$OPENING" --seed "$SEED" --eligibility "$ELIGIBLE" \
  --theorem-review "$SCOPE" --disputed-ids "$FIVE" --output "$BUNDLE_DIR"
```

`PREPARED_SHA` 和 `JOINED_SHA` 分别来自[分包与回拼](trial-packets.md)完成时独立留存的摘要。`THIRD_SHA` 是第三位评审交回时记录的文件原字节摘要。无分歧时同时省略 `--third` 和 `--third-sha256`。`AUDIT` 指向审计导出的目录，`AUDIT_SHA` 是其 `manifest.json` 的独立封存摘要。`MERGED` 是原合并命令的输出目录。

锁定时重验空白分包、遮蔽记录、收件和回拼后的两份原表，保留评审交接摘要与评审原表字节。猜组不影响主判分，改动猜组也会使交接核对失败。归档、复算、两次初审及第三次裁决须使用不同代号。若需进一步检查每个原始回件，应将评审独立保管的逐包摘要与回拼清单中的 `first_returns`、`second_returns` 逐项比对。公开包不含内部交接目录，无法单凭公开文件证明各角色相互独立、交接时间真实或同机权限完全隔离。

揭盲后，打包程序在写出前先完整重建一次，检查发题副本格式和首轮请求。隐私筛查同时检查交付文本中的 JSON 转义，不能据此免去人工审阅。完成这些步骤后，仍需未参与开发的研究者复算、检查失败案例和记录差异。

## 离线自测

```sh
python3 -B -m unittest tests.test_trial_release tests.test_trial_breakdown \
  tests.test_trial_meter tests.test_trial_replay_log tests.test_trial_review_stats
python3 -B -m unittest tests.trial_release_rehearsal
```

全链演练在临时目录创建独立的合成承诺、2,160 个模拟会话和模拟评审，覆盖超时与裁决。它禁止连接模型和执行交付程序，退出即清理测试材料。任何合成结果都不可作为论文证据。
