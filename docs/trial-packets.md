# 按题分发匿名盲评表并回拼两份独立评审

[试验协议](protocol-v2.md) · [收件复验](trial-rerun.md) · [盲评与裁决](trial-review.md) · [分包工具](../tools/trial_packets.py) · [合成测试](../tests/test_trial_packets.py)

全批收件结案后，协调员先核对 360 题的 2,160 个会话。独立归档员逐栏检查匿名说明，复算员对照原件核实经济内容。两位独立评审各收到同一套空白分包，分别填写。工具只做离线核对和整理，不发题、不执行答卷、不读参考解、不代填判定，也不传送文件。

**只向评审提供 `FORMS/packets/` 下的空白 JSON 副本。** 保管方另按匿名题号提供题面和原定三项判分依据。原件、分配表、工具日志、身份、脱敏记录、整个父目录及另一位评审的表都由协调方隔离保管。

## 1. 核对首次收件

从独立封存渠道取得登记文件摘要 `REGISTRATION_SHA` 和结案快照的账本末端摘要 `LEDGER_TIP`。准备只读收件快照 `STUDY` 和发题前锁定的 `ELIGIBLE` 题级资格文件。快照内容和环境须符合[收件复验要求](trial-rerun.md)。以下命令在源码根目录执行。各次 `--output` 使用互相独立、位于原件之外的新目录，输入目录和文件不使用符号链接。

```sh
python3 -I -S -B tools/trial_packets.py extract "$STUDY" \
  --registration-sha256 "$REGISTRATION_SHA" --ledger-tip "$LEDGER_TIP" \
  --eligibility "$ELIGIBLE" --output "$RAW"
```

工具以 `output=None` 调用 `trial_rerun.rerun`，只读核对注册、排程、账本、资格、原始交付和重建的收件行。核对前后还会比对各份 `receipt.json` 的原始字节摘要。排程必须覆盖每题的两套系统、三种方法。待收、预留未结算、收件文件缺失和摘要不符都会中止。已结案的无效交付、超时等失败保留为原行，不补写缺少的文件。主动弃答 `abstain` 仍属于已提交。

| 私有文件 | 内容 |
| --- | --- |
| `RAW/original.json` | 按不透明会话号排序的全部原始收件对象。原始字节仍保存在只读快照中 |
| `RAW/seal.json` | 注册、账本末端、排程和资格摘要，逐行原件摘要，题号映射，原始批次 `raw_batch`，筛查提示及文件摘要 |
| `RAW/changes.template.json` | 未签认的逐栏改动清单，带筛查命中位置和原文 |

终端给出 `source_sha256`、总行数和命中栏数。由保管方将该摘要另行锁定，作为下一步的 `SOURCE_SHA`。每个阶段最后写入 `seal.json`。没有完成封存的目录须保留调查，不用于下一步。仅从待检目录现场取得摘要无法证明它未被整体替换。

## 2. 归档员手工脱敏

将 `RAW/changes.template.json` 复制到私有工作文件 `CHANGES`，原模板和原始收件批次保持只读。逐项检查所有已提交行的主体、约束、产权、方程、信息、结论与追问。筛查只提示部分明显的工具、系统、分组、文件路径、计时、代码和身份线索。即使命中数为零，也要检查间接线索与原文是否一致。

- 保留模板的 `schema` 和 `raw_batch`。填写归档员代号 `archivist`，限 1 至 48 个英文字母、数字、下划线或短横线。全部核查完毕后才能将 `reviewed_all` 设为 `true`。
- 每个改动在 `changes` 中占一行。手工补录漏检项。只允许 `agents`、`constraints`、`ownership`、`equations`、`information`、`conclusion` 六栏。每个会话的同一栏最多改一次。`before` 与原件逐字一致，`after` 填匿名全文。逐栏说明 `reason` 和定位原件的 `evidence`。无需改动时保留空数组。
- 只消除身份和实现线索。保留原来的定量值、经济错误、遗漏、追问和不确定性。不能补假设、修正答案或删去失败行。若说明与实际计算冲突，按协议由复算员核对依据，归档员如实重制匿名摘录，另存改动记录并重新送审。
- 以下合成样例刻意保留错误算式，演示 `changes` 中的一项。

```json
{
  "run": "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa",
  "field": "constraints",
  "before": "Python。约束为 2 + 2 = 5。",
  "after": "约束为 2 + 2 = 5。",
  "reason": "删除工具名，保留原算式。",
  "evidence": "首份提交的约束栏第 1 至 2 句。"
}
```

```sh
python3 -I -S -B tools/trial_packets.py prepare "$RAW" "$CHANGES" \
  --source-sha256 "$SOURCE_SHA" --items-per-packet 12 --output "$FORMS"
```

本步比对原始封存、逐栏核验改动并重新筛查。含明显线索的说明仍会被拒绝。程序不能鉴定人工作者的独立性或判断经济含义是否被改写。复算员须在分发前完成逐份核对。

`FORMS/receipts.json` 仅有获准的摘要栏可能变化。所有原始元数据均保留，包括收件当时可能存在的 `needs_redaction`、`summary_redacted` 等标记。请用私有的 `FORMS/changes.json` 追溯本次实际修改。`FORMS/blind.json` 由原版 `trial_review.prepare` 产生，只投影匿名编号、题号、状态、六栏说明和空白评审字段。其 `batch` 绑定脱敏后收件对象，原始 `raw_batch` 和本次 `batch` 一并锁在 `FORMS/seal.json`。两者可能相同。

`--items-per-packet` 取 1 至 360，默认上限为 12 题，得到 30 包，每包 72 行。工具按匿名题号排序，使用满足上限的最少包数，任意两包相差至多一题。每题六行按不透明会话号排序，缺交行也在原题下。分包沿用同一个盲评批次号，文件名仅有顺序号。独立封存终端输出的 `prepared_sha256` 作为 `PREPARED_SHA`。

## 3. 独立回收与拼接

协调员可使用[本地阅读器](../tools/trial_ballots.py)将已核对的空白分包及五字段题面分别放到两个全新私有目录。仅在复算员确认摘录后分发。两名评审分别使用同一份[审阅说明](trial-ballots.md)，不能访问对方的目录。第三位只收到裁决表中涉及的题目与匿名行。

```sh
python3 -I -S -B tools/trial_ballots.py room-one stage "$FORMS/packets" "$BRIEFS" R1
python3 -I -S -B tools/trial_ballots.py room-two stage "$FORMS/packets" "$BRIEFS" R2
```

`BRIEFS` 由保管方制作。每题按键序 `id, prompt, fields, claims, criteria` 保存。前四项直接取自原题，最后一项为参考中的三条 `assumptions`，保留原序。以无缩进、无多余空格、不转义中文且无末尾换行的 UTF-8 JSON 编码。取每份文件的 SHA-256，以匿名题号为键，再按题号排序、以同一紧凑编码计算清单摘要。总摘要为 `120a43bd61b58aad199e9876e863465bc5bc39c199ca71e1fdc5cc5966492d55`。分发时核对清单。揭盲后用承诺核对过的原题和参考重建同一摘要。

阅读器仅显示题面、判据、匿名行号、作答状态及六栏摘录。每次录入显式判断和证据，禁止重复或遗漏。返回目录为各自的 `returned/`。独立保管同级的 `sealed.json` 文件和摘要。阅读器不作经济判断，不能保证同一账号下目录之间的访问隔离。

协调员分别发放空白副本。两位评审按[盲评规则](trial-review.md)各自在隔离目录 `FIRST` 和 `SECOND` 填写所有同名分包。同一人每包填写相同的 `reviewer` 代号，规则同归档员。三人的代号忽略大小写后必须互异。只提交这些 JSON 文件，勿附说明、备份或额外字段。

已提交行的 `checks` 三项、`wrong_model` 和 `unfounded` 必须为布尔值。`evidence` 给出判分理由和匿名定位。`guess` 可留为 `null` 或在完成判定后填 A、B、C。`missing` 行须原样保留。不得交换、拆包、换题或修改匿名底稿。

```sh
python3 -I -S -B tools/trial_packets.py join "$FORMS" "$FIRST" "$SECOND" \
  --prepared-sha256 "$PREPARED_SHA" --output "$JOINED"

python3 -B tools/trial_review.py compare "$STUDY/allocation.json" \
  "$FORMS/receipts.json" "$JOINED/first.json" "$JOINED/second.json" \
  --output "$COMPARISON"
```

回拼先按独立摘要核验封存的收件、改动、整批空表和各个空白分包。再分别核对每位评审的文件集合、批次、代号、题号、会话唯一性、匿名正文和判定完整性。包内行序可以不同。输出按原整批空表的会话号顺序排列，保留每人提交的原始字段值。两份都通过原版比较器后才写出 `first.json`、`second.json` 和 `seal.json`。封存原始回件、`joined_sha256` 和偏离记录。身份代号及本地摘要均不能代替独立保管或人员资格核验。

比较后仅把 `COMPARISON/adjudication.json` 单独交给第三位盲审。保管方继续隔离分歧统计和先前判定。按[原合并规则](trial-review.md)核对独立复算、裁决并锁定后方可揭盲。分包数量、命中栏数和回拼成功均不表示通过率。

有分歧且使用阅读器时，协调员在初审回拼和比较后单独运行下方命令。第三份原表为 `room-three/returned/third.json`。裁决只覆盖有分歧的字段，其他字段沿用前两位的一致判定。

```sh
python3 -I -S -B tools/trial_ballots.py room-three stage \
  "$COMPARISON/adjudication.json" "$BRIEFS" R3 --third
```

## 合成回归

```sh
python3 -B -m unittest -v tests.test_trial_packets tests.test_trial_review
```

测试自造 360 个题号和 2,160 份收件，用替身隔离原始注册和交付核验。覆盖批次错配、脱敏记录、保留错误、缺交、分包均衡、底稿和回件篡改、别名复用及原比较器回读，不产出正式评审结果。
