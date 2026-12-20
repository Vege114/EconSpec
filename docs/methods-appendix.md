# 技术附录　从首次交付到论文图表

[工作论文](methods-paper.md) · [研究定位](methods-literature.md) · [先导方案](experiment-protocol.md) · [第二轮预分析方案](protocol-v2.md)

第二轮已完成发题、收件、盲评、锁定、揭盲、公开重建和另一 AI 会话的独立复算。若只复核论文结果，可直接使用[复算包和命令](evidence/protocol-v2/README.md)。第二至第五节说明事前程序及私有归档环节，不需要重新发题、运行答卷或申请密钥。此次所有审阅、归档、裁决和复算职责均由同机不同 AI 会话承担。各工具文档所称人工检查，在本次执行中指由对应会话逐项判断的步骤，没有人类评审参与。

| 复核者要回答的问题 | 可用材料与操作 | 证据边界 |
| --- | --- | --- |
| 先导表格是否来自公开交付 | 第一节只读重建 36 个题次和 18 次历史计时 | 不重新判读经济设定，不测本机速度 |
| 第二轮方案在作答前固定了什么 | 第二节检查清单、题量和分组工具，第三节核对发题登记 | 公开清单不披露题面、答案和匿名题号所属层级 |
| 一份交付是否确为首件、能否复算 | 第三至四节由归档员与复算员核对受限材料 | 保留失败。程序输出一致仍需检查经济含义 |
| 能否从锁定的评审重建主估计 | 第七节从匿名包重建，第八节列独立实现与差异 | 可复算已公开记录，无法核验服务端或评审隔离 |

## 一、复现先导试验

### 只读核对

以下命令不执行提交的程序。第一条使用 Python 标准库核对[逐题表](evidence/protocol-v2/pilot/cases.csv)、[计时表](evidence/protocol-v2/pilot/times.csv)和[计时图](evidence/protocol-v2/pilot/times.svg)。第二条用当前仓库的评分代码重放[先导记录](evidence/v1.4/trials.json)。

```sh
python3 -I -S -B tools/pilot_exhibits.py
python3 -B -m econspec replay docs/evidence/v1.4/trials.json
```

[重建程序](../tools/pilot_exhibits.py)逐一核对登记的文件名和 SHA-256，读取每份 `submission.json`，按字段与未舍入参考值比较，按原位置区分真、假断言，再校对历史汇总、材料字节和计时中位数。不带参数时逐字节比对仓库中的两份 CSV 和一幅 SVG。另存副本可加 `--output` 和一个新目录名。首次通过标志、语义遗漏和证书适用性来自历史审阅，可在[归档说明](evidence/v1.4/README.md)定位程序、三项条件及审查依据。历史评审知道方法分组。

每个会话交一套六题，共 69 个数值和 12 条判断。三组各两套，合计六份程序，得到 $6\times6=36$ 个题次、$6\times69=414$ 个数值和 $6\times12=72$ 条判断。每组有 12 个题次、36 个语义审查项、12 条真断言和 12 条假断言。以下代码可从公开 CSV 独立加总正文所列分子，并对原始计时取中位数。

```sh
python3 -I -S -B - <<'PY'
import csv
from pathlib import Path
from statistics import median

root = Path("docs/evidence/protocol-v2/pilot")
def rows(name):
    with (root / name).open(encoding="utf-8", newline="") as file:
        return list(csv.DictReader(file))

cases, times = rows("cases.csv"), rows("times.csv")
keys = ("historical_pass", "numeric", "required", "true_accept",
        "false_accept", "abstain", "omitted", "eligible")
for arm in "ABC":
    subset = [r for r in cases if r["run"].startswith(arm)]
    seconds = [float(r["six_task_seconds"]) for r in times if r["run"].startswith(arm)]
    assert len(subset) == 12 and len(seconds) == 6
    totals = {k: sum(int(r[k]) for r in subset) for k in keys}
    print(arm, totals, round(median(seconds), 6))
PY
```

三组均为 12 次通过、138 个数值全部相符、12 次接受真断言、0 次接受假断言、0 次弃答、0 项遗漏和 4 个证书适用题次。A、B、C 的整套六题历史中位数依次为 0.017556、0.125448、4.247278 秒。每组直接取六个观测的中位数，先对两份程序分别取中位数再平均可能改变结果。重复会话共享题目与基础系统，满分仅描述这批交付。

### 可选的原版重跑

以下步骤会执行六份公开程序。复核者应先审阅[六份程序及附件](evidence/v1.4/README.md)，在可信、离线的独立环境准备本地 `v1.3.0` 标签、Python 3.11 及以上版本和 Lean 4.24.0。历史机器为 arm64 macOS，Python 3.11.15。请将本次环境与时间另存。

```sh
(
  set -eu
  work=$(mktemp -d)
  git archive --format=tar -o "$work/engine.tar" v1.3.0 econspec formal examples
  tar -xf "$work/engine.tar" -C "$work"
  python3 -B tools/check_trials.py --engine "$work" --three > "$work/repeat.json"
  printf '%s\n' "$work/repeat.json"
)
```

[重跑脚本](../tools/check_trials.py)校验六份指定材料的文件指纹，复制到新的临时目录，排除原输出文件，轮换起始组，每份程序用新进程运行三次。每次比较状态、判断、字段集合和数值。时间从启动进程前到收到输出为止，含求解、核验和序列化。C 每次还检查一次转移和两个生产实例。建目录、事后比较、模型推理、开发和人工阅读均未计入。程序字节含内嵌声明，单列输入和证书，排除提交结果文件。不同机器的时间差异应单独记录。

[寡头原表对照](trials.md#哪些数字来自论文)按五位小数的半个末位单位 $0.5\times10^{-5}$ 核对印刷值，12 格中 9 格相符。三处合计值与先舍入分项再加总相容。答卷评分采用未舍入参考解。原表核对与[增长论文复现](shaaf.md)均不增加试验样本。

## 二、发题前能复核的内容

```sh
python3 -I -S -B tools/protocol_v2.py design
python3 -I -S -B tools/protocol_v2.py brief C
python3 -I -S -B tools/trial_manual.py A
python3 -I -S -B tools/trial_manual.py B
python3 -I -S -B tools/trial_manual.py C
```

`design` 的范围是 `planning_only`。它检查[公开清单](evidence/protocol-v2/commitments.json)的结构和匿名编号，报告计划分母与功效情景。`brief` 可换成 A、B，输出相应的基础说明和限额。实际指令还包括[收件格式](trial-submission.md)、[会话工具说明](trial-session.md)及相应的[手册](trial-manual.md)。核对完整登记模板时要包含这几部分。

### 题库承诺与争议

[开发前封存记录](evidence/protocol-v2/README.md)覆盖 360 份题面、360 份参考和 3 份附档，共 723 项。每项按顺序拼接协议标识、零字节、相对文件名、零字节、该文件独有的 32 字节盐和原文件字节，再计算 SHA-256。文件名和换行均影响结果。盐和题号对应的题面、题族及参考在揭盲前由保管方保留。

[发题前复核记录](evidence/protocol-v2/preflight.md)登记了 2,200 个参考数值、480 条有真值的断言和两处涉及五题的争议。裁决保留原题、原参考及主分母，另列剔除分析。证书初审采用的覆盖标准不同，两份初审对 340 题的判定一致。裁决采用能直接证明至少一项必答经济结论的标准。20 题直接适用，10 题只覆盖中间命题或受限特例，330 题没有对应结论。后两类均不计入直接适用。每题六个会话使用同一个 `eligible` 布尔值。

| 对象 | 独立核对用的 SHA-256 |
| --- | --- |
| 公开承诺清单，提交 `77dcf62` | `94384fe44c0f8793496320e00f76af26c9cca8e8c9045f67bd83be97afbff295` |
| 发题副本摘要索引 | `f7779d07b4af9598604c499a1bab15a7f9946b10928a9a1a7fe674aa53a70e98` |
| 证书适用性索引 | `9fb67a908d5b37cf5344ed4782bd1ce2f0f8cfb3cdd09e7050ab8bb9e9b0c1ce` |
| [冻结资料](evidence/v3.0/freeze.json)中的 v2.6.0 wheel | `e8aa7fd124f57ebb9d7a2a63083670803999c87727023fbbea7788053e1cf6d3` |
| [分发器](../tools/trial_dispatch.py)登记的安装后 `econspec/` 目录 | `974cd1f2f62d5458da8caf9441cfd450cc840d941a13c486ec035017f15cfabc` |

冻结提交为 `8ee68be50d55c23960bdce390418da3d800288c72cf1a8bcc24c78c1f73846ba`。这里只引用冻结资料中的引擎版本和包信息。研究包的单独建模演示不计入本试验。文件摘要、安装树摘要、规范化 JSON 摘要各有不同输入。保管方须另行封存实际登记文件、账本末端和评审材料的摘要。相同机器和账户下的 AI 会话分工不能提供第三方时间戳、访问隔离证明或独立研究机构的认证。

## 三、分发、限额与首次收件

### 处理分配与系统登记

保管方先核对发题副本、证明适用性与裁决记录。分发人按[分发说明](trial-dispatch.md)分别登记两套系统的可用性、接口预检原件、实际返回的模型标识、费率、请求模板、工具、运行环境、版本和安装摘要。预检使用公开自拟任务，禁用工具调用，不纳入正式题数。接口预检成功也不能代替离线工作机对 B、C 的端到端验收。

[首题前登记](evidence/protocol-v2/registration.json)指定 S1 为 `gpt-5.6-luna`、S2 为 `gpt-6-luna`，使用默认服务档、低推理档、无持久会话和无缓存断点的显式缓存模式。两套系统来自同一供应方，模型标识是服务方提供的公开版本。每个有可核对计量的响应都以[传输程序](../tools/trial_transport.py)和账本核对返回标识与服务档。服务端权重、训练数据重合及同名版本内的行为变化无法由客户端验证。

| 组别 | 作答时开放的资源 | 已求解答卷复验时的重点 |
| --- | --- | --- |
| A | Python 标准库 | 从原程序重现数值与判断 |
| B | Python、只读冻结引擎、35 项手册材料 | 加查引擎记录能否回代、计算与输出是否相符 |
| C | B 的相同内容，另加两项说明和证书检查工具 | 加查独立的经济方程或算法，适用时核对绑定到同一实例的定理和公理 |

B、C 可写声明及结果提取程序，不得替换求解器。C 的独立核验可以指出失败，仍须保留原引擎结果。三组均禁止另查资料、调用其他模型或共享其他会话的反馈。

登记只抽取一次 32 字节种子。按[排程函数](../tools/protocol_v2.py)在各系统内打乱题号，六种组序各出现 60 次，再交错两个系统的 720 个题块。每块内三个新会话按序进行，块间可并行。以 `run` 标识会话，以 `id` 标识题目。核对 `registration.json` 的原始字节摘要、种子摘要与排程摘要。分发器把排序键、紧凑分隔符、无额外换行的 UTF-8 JSON 用于排程摘要。命令行 `schedule` 输出带缩进，再生核对时应比较解析后的排程及顺序，按原编码重算摘要。

### 从物理请求到收件行

1. **逐次预留。** 每个会话合计上限为 16,384 个生成 token、32 次本地调用及 1,200 秒墙钟，任一先到即止。输出计量已经包含可计量的推理部分。下一轮会把历史和工具结果计入输入。每次实际发送前按请求原字节摘要和本轮剩余额度预留。预留不足时不得发送，也不得把尚未派发的任务计为答错。
2. **逐次结算。** [账本](trial-budget.md)使用整数金额。分发配置把总上限 60 美元分为预检 3 美元、正式收件 57 美元。按每次请求的输入量分档，超过 272,000 个 token 时整次请求采用长上下文费率。保留用量原件、预留单、结算单及错误。未结算或用量未知时保留全额预留，实际费用留空。模型、档位、缓存读写或额度出现异常时暂停核对，保留偏离日志。须另查供应方账单。
3. **归档首件。** 先保存每轮请求、完整响应或失败证据、带时区的到达时间、工具输入输出和耗时。只对原响应中唯一的终稿文本作严格解析。`source_sha256` 对应最后一轮完整原件，`submission_sha256` 对应未修剪、未重新序列化的答卷文本。工具自测和归档后的程序均不能取代原文。传输层的 `values` 是名值对数组，解析后成为评分器使用的字典。重复字段、非有限数、把布尔值当数值或题号不符都应保留解析失败记录。
4. **区分故障与缺测。** `submitted` 可含主动 `abstain`。`invalid`、`timeout`、`error` 和最终确认的 `missing` 分别保留原因。确认无答卷时 `answer`、`summary` 置空。未完成的批次只能报告进度。不得把尚未结案的会话补成缺交来生成主表。收件后不修补、不挑选、不重问。预分析方案只允许在服务端证明零生成时按原顺序和原条件恢复一次。当前分发器不自动恢复，若发生例外应单独归档和核验。

### 实际执行和中断

2026 年 12 月 20 日，分发方在首题发出前将登记文件推至仓库。2,160 个会话结案后，又在评审前[单独公开结案记录](https://github.com/Vege114/EconSpec/commit/dd374ba62a60d88738172db69688052920289eb334eee9b9015f4ca719301d48)。独立归档员将 52,194 个文件按原字节复制到只读快照，合计 353,962,690 字节，含资格文件。复算员另行核对清单与结案状态。原始网络资料只在私有归档中保存。

| 收件期间发生的事 | 处置与解释 |
| --- | --- |
| 累计结案 13、30 份时出现传输故障 | 保留故障及受波及的会话。第二次后将并行题块数从 12 降到 3，题块内顺序不变 |
| 累计结案 37 份时 TLS 握手中断 | 随后[续收入口](../tools/trial_resume.py)先建立经验证的连接再发送 HTTP 请求。此后建连时共另记 65 次提前关闭和 1 次超时。建连阶段未发送凭据或题面 |
| 累计结案 247、411、570、622、694、921 份时停批 | 每次先核对全部已结案原件、账本末端及未结预留，再从原排程的未启动会话继续。没有改题或重发已启动的会话。停批和并行度变化可能造成时间差异 |
| 10 笔未取得 HTTP 回执，4 笔只取得 HTTP 400 通用拦截回执 | 无法确认服务端是否已生成内容，也无法确定拦截原因。14 笔保留未知用量。请求票、会话与受波及的故障行分开计数 |

9,043 笔登记预留中有 9,029 笔可以按用量计价，合计 6.6032716 美元。未知的 14 笔合计保留 4.2413916 美元。加上两次预检的 0.0011974 美元，本次项目最多计入 10.8458606 美元预算。账户实际扣款未核实。[独立核算](trial-meter.md)复查了九个停批点、实际用量小计和峰值占用。多轮会话里若只有一轮缺少用量，该会话的总成本留空，其他轮次的可计量部分仍留在请求级总计中。

## 四、独立复算与证明边界

复算员使用一致的只读快照和独立登记的摘要。下面的 `STUDY`、`REGISTRATION_SHA`、`ELIGIBLE` 和 `LEDGER_TIP` 分别指定收件快照、登记文件摘要、题级索引文件和该快照的账本末端。先仅核对原件。登记文件只锁定账本头，另行封存末端有助于检出历史截断。

```sh
python3 -I -S -B tools/trial_rerun.py "$STUDY" \
  --registration-sha256 "$REGISTRATION_SHA" --eligibility "$ELIGIBLE" \
  --ledger-tip "$LEDGER_TIP" --check
```

[批量复验](trial-rerun.md)重新生成全部排程，核对登记、账本链、请求与响应字节、已结案会话的 `session.json` 和 `receipt.json`。它只用存档的工具结果重建历史。通过后才可在[专用离线工作机](trial-sandbox.md)按 `--run` 或 `--all` 复验。每份答卷复验前写入开始标志，再分别封存报告及摘要。中断、隔离失败和已封存的失败均保留，不能通过另建批次重跑同一交付来消除失败。

- **工作机。** 现有隔离策略限定 arm64 macOS 构建 `26A434` 与 CPython 3.14.5。原程序在断网、禁写和禁止派生进程的沙盒里运行，源码上限 128 KiB，标准输出与错误输出合计上限 1 MiB。内存按 512 MiB 采样限制，可能错过瞬时峰值。核验主机、安装或隔离失败时停止该批，禁止切换到普通主机 Python 执行原程序。本次只对进程实行隔离。工作主机还用于协调和分发，没有物理断网的专用电脑或独立账户，负载也可能影响计时。
- **三次复算。** 每份已求解交付在新解释器中协调三个独立沙盒进程。先检查标准输出与首次提交的字段、数值和判断相符，再由复算方用相应冻结安装重放 B、C 的引擎记录。记录的工具与输入须在三次间一致。追问、越界、弃答和无效交付不执行程序。数值重现只表明原程序可以生成这些答案，参考值对照在揭盲后另做。
- **证书。** [交付前检查](trial-proof.md)供 C 自测。正式复算只从经重放的模型及适用的转移参数重建证明，核对 Lean 4.24.0、具体定理、实例绑定、前提和公理清单。不执行答卷指定的 Lean 源码、命令或路径。公理限 `propext`、`Classical.choice`、`Quot.sound`。条件证明须核实前提，只能覆盖定理所述结论。不适用时保留理由。
- **逐项技术审计。** [复算员](trial-reproduction.md)逐项检查有无硬编码、提交记录是否产生所报数值、独立方程能否否决错误结果、定理是否支持所作判断，以及资源与分组是否合规。`automatic_pass` 不直接生成经济学评分。`make_audit` 将自动重现与复算员对输出的核对共同记入 `reproduced`，将自动证明与复算员对范围的核对共同记入 `proved`。无原件、无完整报告的行依照失败证据单独登记。每个 `run` 在 `audits.json` 中恰有一行。

## 五、匿名审阅与锁定

复算员使用[审计行导出器](trial-audits.md)核对原始收件、账本与三次复算结果，另行记录技术判定。归档员按[分卷流程](trial-packets.md)保留脱敏前后两个批次、每个改动的依据和两份独立返回稿。两条流程仅靠不透明的会话号对齐，评审不接触原件索引、代码和计时。

归档员另制 `receipts.json`，每个排定会话一行。保留原始收件行及摘要，另记遮蔽历史。匿名经济说明只给出主体、约束、产权、方程、信息和结论六栏，去除组别、系统、调用顺序、程序语法、文件名及时间线索。必须保留错误、数量单位、关键追问和不确定性。复算员若发现说明与计算冲突，按实际计算重制匿名摘录，重新提交盲审并留痕。复算员不参加语义打分。

以下命令分阶段运行，示例路径指向受控副本，输出目录均须为新目录。准备阶段需要完整排程和收件行。批次摘要按 `run` 索引的收件对象规范化计算，任何收件内容变化都要重新核对评审批次。

```sh
python3 -B tools/trial_review.py prepare allocation.json receipts.json --output forms
```

两名未参与出题、开发或作答的评审各自领取一份空白表及对应题面与三项判据，独立填写三项判定、选模错误、无依据作答和证据定位。可在判读后另填猜测的组别。整批表可以按[分包说明](trial-packets.md)分成 30 份，每包 12 题、72 个会话位置。回拼后的两份原始评审为 `first.json`、`second.json`。先独立保管发放与回拼时的摘要，有分歧时另存第三位评审的原始回件摘要。

```sh
python3 -B tools/trial_review.py compare allocation.json receipts.json \
  first.json second.json --output comparison
```

`comparison/agreement.json` 给出五个字段各自及全行完全一致的分子和分母。无有效作答文本的缺交行不进入一致率分母，主动弃答仍为已提交。第三位盲审只接收有分歧的匿名行及判据，不接收此前投票、解释或具体分歧项。第三位重新判断五项，合并时只取前两位有分歧的字段。

```sh
python3 -B tools/trial_review.py merge allocation.json receipts.json \
  first.json second.json audits.json --third third.json --output locked
```

无分歧时删去 `--third third.json`。按[盲审流程](trial-review.md)核对批次、唯一会话号、裁决覆盖、复算记录和同题六行资格的一致性，并将题级资格与登记的布尔索引逐项对照。分别锁定收件、评审、裁决、复算、偏离日志和 `locked/reviewed.json`。不同代号无法证明评审相互独立。猜组记录须在锁定后结合真实分组检查盲法，合并脚本不代替该项分析。

## 六、统计口径与手算检查

### 分母与判分

[评分器](../tools/protocol_v2.py)要求每个题号、系统、组别组合恰有一个会话，每个会话有且仅有一条最终审计行。已确认的漏答或失败仍占原位置。下面均为设计分母，合并列只合并两套系统。

| 题层 | 题族和实例 | 每系统每组 | 两系统每组 | 三组合计 | 对应状态 |
| --- | --- | ---: | ---: | ---: | --- |
| 完整 | 24 族，每族 10 题 | 240 | 480 | 1,440 | `solved` |
| 信息不足 | 12 族，每族 5 题 | 60 | 120 | 360 | `clarify` |
| 要求越界 | 12 族，每族 5 题 | 60 | 120 | 360 | `unsupported` |
| 合计 | 48 族，360 题 | 360 | 720 | 2,160 | 分层报告 |

所有层均要求题号与状态匹配，假设、追问和限制字段格式有效，三项经济判定全对，遵守分组与预算，评价方修改次数为零，且未判为选模错误或无依据作答。信息不足题要提出能改变结论的追问，越界题要说明具体限制或给出反证。两者归档后数值字典与判断数组均须为空。只表达不确定而无必要说明，不能算成功。

完整题另须复算通过，所有规定字段符合参考值。对每个有限 JSON 数值 $x$ 和参考值 $r$，通过条件为

$$
|x-r|\leq\max\left(10^{-9},\,10^{-8}\max(|x|,|r|)\right).
$$

布尔值、数字字符串和缺失的必需字段均不能通过数值检查。C 组另须具备独立核验记录，直接适用时还须实际通过证明检查。无适用定理时仍要给出理由。评分器逐个比较参考字段，复算器另行核对输出与首件字段的一致性。

完整题每题一真一假。每个系统每组对真断言和假断言分别有 240 个判断位置，接受数、拒绝数和弃答数分别相加都应等于 240。`null`、缺失和无效判断归入弃答。仅明确拒绝才算识别假断言。判断真值与首次通过分列，原程序仍须重现提交时的判断。评分代码还明确要求 `wrong_model` 与 `unfounded` 同为假。推论没有依据时，独立经济审查可否决答卷，即使断言真假字段本身不直接入式。若要说核验拦下了某项错误，应能追溯核验前命题、失败条件或反例及核验后的修订。

缺交和题号不符均按三项遗漏计，不能由此断定具体漏写了哪一项经济假设。`omitted` 为未通过判据的项数，`omitted_runs` 为至少一项未通过的会话数。前者除以三倍会话数才是项级遗漏率。缺交、违规、选模错误、数值不符和复算失败可以重叠。区分传输、超时和解析失败需回看收件日志。

### 主估计、区间与题量规划

令 $Y_{fisg}$ 为完整题首次通过指示量。$f$ 表示题族，$i$ 表示实例，$s$ 表示固定系统，$g$ 表示组别。唯一主比较是两系统合并的完整题 B−A。先在同题、同系统内相减，随后等权平均。

$$
d_f=\frac{1}{20}\sum_{i=1}^{10}\sum_{s=1}^{2}(Y_{fisB}-Y_{fisA}),
\qquad \widehat{\Delta}=\frac{1}{24}\sum_{f=1}^{24}d_f.
$$

可手算交叉核对。对每族分别数出 B 通过而 A 未过的对数和 A 通过而 B 未过的对数，两者相减再除以 20。两组都过或都未过的配对贡献为零，仍在分母内。原设计完全平衡时，合并估计也等于 B、A 通过总数之差除以 480。分系统分析每个完整题族除以 10。报告百分点时将比例乘以 100，正值表示左侧组通过率较高。

对 $F$ 个题族，设 $s_d^2=\sum_f(d_f-\bar d)^2/(F-1)$。近似双侧 95% 区间为 $\bar d\pm t_{F-1,0.975}s_d/\sqrt F$。完整题用 $F=24$ 和临界值 2.068658，另两层用 $F=12$ 和 2.200985。各族差异完全相同时保留点估计，区间留空。逐一删族取 $(F\bar d-d_f)/(F-1)$ 的最小值和最大值。区间依赖题族近似独立与族均值分布足够规则，无法消除有意选题及同一系统重复错误的影响。

预定最小有意义差异为绝对值 15 个百分点。规划按配对不一致率 $q$、族内相关 $\rho$ 和 $\delta=0.15$ 计算 $n_{\rm eff}=240/(1+9\rho)$，未给第二系统额外有效题数。设 $z=\delta\sqrt{n_{\rm eff}/(q-\delta^2)}$、$c=t_{23,0.975}$，近似检出概率为 $\Phi(z-c)+\Phi(-z-c)$。在 $q=0.30$、$\rho=0.10$ 的假设下约为 87.1%，将 $\rho$ 改成 0.40 时约为 49.5%。这些是假设情景。未发现显著差异不能支持等效结论。

### 次要比较、覆盖和成本

C−B、C−A、分系统比较、另两层和断言结果均为次要描述。C 同时增加独立核验与证明义务，组间差异无法单独识别 Lean 的作用。完整题另按预定适用性分层。C 的独立核验覆盖为 `independent/n`，证明通过覆盖为 `proved/eligible`，各自保留同层失败。没有适用项时证明覆盖率留空。

逐题保留输入和输出 token、美元费用、审阅秒数、复算秒数和证明检查秒数，另报修改次数。每次复算分别记录 `replay_seconds` 和 `lean_seconds`，各自三次齐全才取会话中位数。总复算时间已包含证明检查。证明用时覆盖模板生成、编译及公理核对，无法分出纯内核 CPU 时间。分组统计对每项成本报告可用会话数、缺失数及可用值中位数。无观测填 `null`，实测零填 0。两个系统的 token 不直接换算成相同的经济成本。

### 个案和附加条件

在收件结案后、揭盲之前另行写定[十类个案的选择顺序](evidence/protocol-v2/examples-method.md)，既选 A、B 中各自单独通过的例子，也检查数值相符而经济设定未过、答卷通过而接受错误断言等情形。该页还给出 C 组附加证据条件的描述性拆分。个案用于核对证据，不能代表题族的出现频率或工具效果。

## 七、锁定后重建主表与敏感性分析

### 公开包的核对

在本版本的仓库根目录使用 POSIX shell。主命令校验 15 份事前登记的脚本及复算包、盲锁，按题库承诺核查题面与参考，重新生成分配、解析原件、合并投票，核对预算和技术复算记录，再生成正文表图。它不会运行包中的文件。保留临时目录供下文核算。

```sh
E=docs/evidence/protocol-v2
W=$(mktemp -d)
python3 -I -S -B tools/trial_release.py "$E/replication.zip" \
  --sha256 c190da2316e8b04228dcfa58004b33f9fa129d5dd151d7ef48d976e2440a2959 \
  --lock "$E/blind-lock.json" --output "$W/rebuilt" --compare "$E/exhibits"
RESULTS="$W/rebuilt/results.json"
python3 -I -S -B tools/trial_supplement.py "$W/rebuilt" --output "$E/supplement" --check
python3 -I -S -B tools/trial_reader.py "$W/rebuilt" --output "$E/reader.html" --check
python3 -I -S -B tools/trial_clarification.py --check
python3 -I -S -B tools/trial_delivery.py
```

重建的 18 份输出与[原表目录](evidence/protocol-v2/exhibits/)逐一核对。[配对查看页](trial-reader.md)可连接到每份匿名提交和评语。公开入口纠正了原制表程序的两处计量文字，费用按接口用量估算，证明时间含生成和审计。原数据、CSV 和评分均不变。

### 从分置材料复算

以下是保管环节的分步方法，已有公开包的读者可直接跳到配对统计量核算。`OPENING` 是含原题、参考、盐和附档的完整揭盲包。`SEED` 是当初登记的原始种子文件，`REVIEWS` 指向锁定的 `reviewed.json`，`DISPUTED` 指向裁决方给出的五个互异题号组成的 JSON 数组。先核对各份独立封存摘要和原始登记，保持输入只读。

```sh
(
  set -eu
  work=$(mktemp -d)
  python3 -I -S -B docs/evidence/protocol-v2/verify.py "$OPENING"
  python3 -I -S -B tools/protocol_v2.py analyze "$SEED" "$OPENING" "$REVIEWS" \
    > "$work/results.json"
  python3 -I -S -B tools/protocol_v2.py analyze "$SEED" "$OPENING" "$REVIEWS" \
    --format csv > "$work/direct.csv"
  python3 -B tools/trial_tables.py "$work/results.json" \
    --disputed-ids "$DISPUTED" --output "$work/exhibits"
  cmp "$work/direct.csv" "$work/exhibits/main.csv"
  printf '%s\n' "$work/exhibits"
)
```

[承诺校验器](evidence/protocol-v2/verify.py)核对 360 对题面与参考、3 份附档、盐、题族结构、字段及判分依据。评分命令再次调用仓库内的校验器，不执行揭盲包中的程序。`results.json` 含逐题证据与身份关联线索，公开前须另行检查。直接导出的 CSV 与[制表器](trial-tables.md)共用评分代码，`cmp` 只能核对两条导出路径的一致性。

1. 检查 `main.csv` 和 `paired.csv` 各有 27 个数据行。前者为三层、三个系统口径与三组，后者把组别换成三种对比。`pooled` 复用两系统数据。按 `families.csv` 复算主估计、区间和删族范围，与 `results.json` 的 `primary` 对照。图 `contrasts.svg` 只画完整题。
2. 核对 `coverage.csv` 和 `failures.csv` 的分母、适用范围与重叠失败。抽查成功、失败、弃答和争议案例，逐项回到原始响应、匿名摘录、裁决和复算日志。表中的空白须能解释为缺测、不适用或未估计。
3. `sensitivity.csv` 单独剔除裁决方事先指定的五题。同题的两个系统和三个组一同排除，共 30 个会话位置。每族先按保留题数求组间差，再对原有各族等权平均。族大小改变后不能以保留会话总数直接加权。若整族被剔除，标记 `empty_family`，保留分子和分母，均值与区间均不估计。主表始终包括原五题。

### 独立核算配对统计量

上文公开命令已设置 `RESULTS`。使用分置材料时，将该变量指向对应的 `results.json`。这段代码只读逐行通过标志，按题号和系统显式配对，再核对主估计、区间及删族范围。它不调用项目评分函数，也不替代从原件复核每个通过标志。

```sh
python3 -I -S -B - "$RESULTS" <<'PY'
import json
import math
import sys
from collections import defaultdict
from pathlib import Path
from statistics import mean, stdev

data = json.loads(Path(sys.argv[1]).read_bytes())
pairs = defaultdict(dict)
for row in data["rows"]:
    arm = row["arm"]
    if row["stratum"] == "complete" and arm in ("A", "B"):
        pair = pairs[row["family"], row["id"], row["system"]]
        assert arm not in pair and type(row["passed"]) is bool
        pair[arm] = row["passed"]

groups = defaultdict(list)
for (family, item, system), votes in pairs.items():
    assert set(votes) == {"A", "B"} and system in {"S1", "S2"}
    assert (family, item, "S1") in pairs and (family, item, "S2") in pairs
    groups[family].append(votes["B"] - votes["A"])
assert len(groups) == 24 and all(len(group) == 20 for group in groups.values())
d = [mean(group) for group in groups.values()]
delta = mean(d)
half = 2.06865761041904 * stdev(d) / math.sqrt(24)
loo = [mean(d[:i] + d[i+1:]) for i in range(24)]
expected = data["primary"]

def close(x, y):
    return math.isclose(x, y, rel_tol=1e-14, abs_tol=1e-14)

assert close(delta, expected["difference"])
low, high = expected["leave_one_family_out"]
assert close(min(loo), low) and close(max(loo), high)
interval = expected["approximate_ci95"]
if half:
    assert close(delta - half, interval[0]) and close(delta + half, interval[1])
else:
    assert interval is None
print("B-A", delta, interval, [min(loo), max(loo)])
PY
```

## 八、正式数据的核对结果

### 从排程到通过

[全批收件](evidence/protocol-v2/collection.json)和[计量核对](evidence/protocol-v2/exhibits/meter.json)均覆盖 2,160 个会话。有效首件 2,030 份，含 1,291 份已解、302 份追问、416 份说明越界、21 份弃答。剩下 99 份格式无效，31 次故障。没有会话以超时结案。收件表中一次达到输出上限的会话（编号前缀 `4d03eff439`）没有终稿文本，按无效收件保存，程序复算时归入无原件。因此[复算摘要](evidence/protocol-v2/exhibits/replay.json)的 `invalid` 为 98，`no_submission` 为 32，二者仍合计 130 行。它们全部留在首次通过分母中。

三层的 1,291 份已解首件共有 3,873 次复算记录。461 份自动重现数值，其中 1 份在证明阶段停止，全部自动步骤通过 460 份。逐项核查实际输出依据后，401 份的数值复现获认可。按完整题单独统计，1,208 份有效已解中，A、B、C 自动复现分别为 426、2、8 份，技术复算员认可 388、2、1 份。适用于 C 的证明审查与独立核验另作判断。[技术诊断](evidence/protocol-v2/diagnostics/diagnostic.md)说明哪些错误能由公开材料定位，哪些仍只能依赖当时审计。

[配对表](evidence/protocol-v2/exhibits/paired.csv)的唯一主比较为完整题两系统 B−A，$(1-332)/480$。按 24 个题族计算为 −68.9583 个百分点，近似区间 [−77.5397, −60.3770]。按[裁决](evidence/protocol-v2/prechecks/arbitration.md)要求，五道题有十个系统内配对，其净贡献为 −6。置零得到 $-325/480$。因此固定其余配对时，可能范围为 $[-335/480,-315/480]$，仅是代数界限。把五题从六份分配中同时删去后仍以题族等权，[估计](evidence/protocol-v2/exhibits/sensitivity.csv)为 $-2987/4320$。两者相对主值分别变化 +1.25 与 −0.1852 个百分点。

### 脱敏、摘录和审阅偏离

1. [第一版脱敏](evidence/protocol-v2/review-history/first-redactions.json)涉及 135 份首件 174 栏。对照原件与实际计算，第二版在 1,324 份首件 1,842 栏上补注。其中含实算或试算的为 873 份 1,167 栏，另有 615 份 675 栏仅取自首件其他部分。两类有 164 份重合。205 栏涉及补录追问，已含在上述数量内。两版合计涉及 1,391 份 1,990 栏，逐栏依据见包中 `changes.json` 及[分类表](evidence/protocol-v2/review-history/classification.json)。补充归纳超出纯脱敏的范围，可能改变评审对论述充分性的判断。
2. 两名初审各读 2,030 行，五项全部一致 1,913 行。对余下 117 行的 132 个分歧字段采用第三审。五项分别有 16、25、17、18、56 个分歧。正确的合并方式保留两位初审已一致的字段。全部猜组留空，无法得到盲法命中率。审阅单份用时没有记录。技术审查底稿另有 20 次订正，原稿保留，按复算员报告四项技术判定均未改变。
3. [盲锁](evidence/protocol-v2/blind-lock.json)及原包 `deviations.json` 保留锁定时已知的偏离。揭盲后才发现原匿名材料漏附两条统一解释。[补查方案](evidence/protocol-v2/clarification-plan.md)及[三张新评审表](evidence/protocol-v2/clarification/README.md)单独公开。两族的 112 份可评原件中指定判据没有改变，8 份缺交保留。这一事后分析无法验证若原评审当时读到解释会如何打分。

### 二次实现、补充分析和证据边界

- **独立研究会话。** [复核报告](evidence/protocol-v2/replication/review.md)保留了另写的原始与修订实现。初算少用两项否决条件，影响 85 个通过标志，另有 217 份只改变首先未过的环节。[差异清单](evidence/protocol-v2/replication/initial/differences.csv)保留 302 个会话的两版对照。按登记口径修订后，逐行通过全部一致，12 份 CSV 已核对，主图的点及区间可重建。该会话只读取另行导出的可信源码和匿名资料，没有再次启动提交程序或 Lean。
- **案例与附加条件。** [取例表](evidence/protocol-v2/supplement/examples.csv)十类中有六类非空，[逐例核对](evidence/protocol-v2/examples.md)涉及五道题、六个题块和 18 份交付。独立核验或证明恰为首项失败的 C 组会话均为零。证明覆盖一项旧制结论的案例保留，未认定整题通过。揭盲后的额外技术说明另查了仅有的 B、C 成功首件和一份合规边界案例，未替换原取例。
- **图表口径。** [逐层统计](evidence/protocol-v2/diagnostics/delivery.csv)先看报对数值，随后检查三项判据、选模和依据、程序与全部要求，以说明损失集中在哪些条件。图外仅去掉合规标记时，B 从 1 增为 2，变化只发生在 H0a0ec3665f6bac2d 的 S2/B。这个检查和正文中两个具体均衡题族的对照均为揭盲后补充。主分析继续使用登记的通过条件。
- **公开范围。** 题目、参考、盐、种子、匿名终稿、判词、计量与复算摘要可核对。完整服务请求与响应、试算内容和工作机内部记录未随包发布。精确时刻和票号可能与其他日志关联。没有对服务端权重、训练数据重合、实际账单、独立托管或访问隔离作认证。现题只供回归与教学。尚未投稿或进行外部人类同行复核。

## 九、重排工作论文 PDF

[PDF](evidence/protocol-v2/working-paper.pdf)由[论文正文](methods-paper.md)和[研究定位](methods-literature.md)生成。源稿中的相对链接在 PDF 里指向 v3.0.1 的文件。另附的图、表和本技术附录可从正文链接打开。重建统计结果只需标准库，下面的排版步骤可选。

使用本版的 [LaTeX 模板](evidence/protocol-v2/typeset/head.tex)和[转换脚本](../tools/methods_tex.py)。本次使用 Pandoc 3.9.0.2、rsvg-convert 2.62.3、XeLaTeX 和 latexmk，中文正文采用 Fandol 字体，图形转换需要本机可用的中文字体。在仓库根目录运行下列命令，新生成的目录中会有 `EconSpec.tex`、三幅矢量图和 `EconSpec.pdf`。字体、工具版本和生成时间会影响分页与文件摘要。

```sh
W=$(mktemp -d)
python3 -I -S -B tools/methods_tex.py "$W/paper"
(cd "$W/paper" && latexmk -norc -xelatex -no-shell-escape -halt-on-error EconSpec.tex)
printf '%s\n' "$W/paper/EconSpec.pdf"
```
