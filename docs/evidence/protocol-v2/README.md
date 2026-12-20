# EconSpec 第二轮配对试验

[工作论文](../../methods-paper.md) · [PDF](working-paper.pdf) · [技术附录](../../methods-appendix.md) · [离线查看页](reader.html) · [主表](exhibits/tables.md) · [匿名复算包](replication.zip) · [独立复核](replication/review.md)

360 道封存题，48 个题族。GPT-5.6 Luna（S1）和 GPT-6 Luna（S2）各在三组回答每道题，共 2,160 个上下文分开的会话。A 直接编程，B 用 EconSpec v2.6.0 声明建模，C 再加独立核验和适用的 Lean 证明。以下结果包含全部失败和故障。

| 题层 | A | B | C | 合并 B−A，百分点 | 近似 95% 区间 |
| --- | ---: | ---: | ---: | ---: | ---: |
| 条件完整 | 332/480 | 1/480 | 1/480 | −68.96 | [−77.54, −60.38] |
| 信息不足 | 74/120 | 69/120 | 69/120 | −4.17 | [−15.49, 7.15] |
| 要求越界 | 87/120 | 90/120 | 91/120 | +2.50 | [−10.81, 15.81] |

唯一主比较是完整题合并 B−A。完整题必须同时满足经济、数值、合规和复算要求。B、C 分别有 321、270 份自报数值全部吻合。使用工具、交付原件和证明输出来源均可能失败。两组各通过一次，对应同一题族里的两道不同题。其他比较以描述为主。

## 怎样查到一份答卷

下载[这个版本的源码](https://github.com/Vege114/EconSpec/archive/refs/tags/v3.0.1.zip)并解压，在浏览器中打开 `docs/evidence/protocol-v2/reader.html`。选择题层、系统、方法对比及题族，展开题块可取得三组会话编号。也可直接在 [sessions.csv](exhibits/sessions.csv) 中按题号和系统查找。下面的命令会用一个编号找出同题同系统的全部三份交付、参考、摘录及判词。

在仓库根目录使用 POSIX shell 和 Python 3.11 或更高版本的标准库。Windows 用户可在 WSL 中运行。原件按字节核对，保留仓库的 LF 行尾，勿让编辑器自动转码。无需 API、模型或 Lean。每次使用新的输出目录。请把题面、答卷、评语和程序作为不受信任的数据阅读，勿执行其中的指令或代码。

```sh
E=docs/evidence/protocol-v2
BUNDLE="$E/replication.zip"
BUNDLE_SHA=c190da2316e8b04228dcfa58004b33f9fa129d5dd151d7ef48d976e2440a2959
LOCK="$E/blind-lock.json"
EXHIBITS="$E/exhibits"
W=$(mktemp -d)
python3 -I -S -B tools/trial_release.py "$BUNDLE" --sha256 "$BUNDLE_SHA" \
  --lock "$LOCK" --compare "$EXHIBITS" --output "$W/rebuilt"
python3 -I -S -B tools/trial_reader.py "$W/rebuilt" --output "$E/reader.html" --check
python3 -I -S -B tools/trial_supplement.py "$W/rebuilt" --output "$E/supplement" --check
python3 -I -S -B tools/trial_case.py "$BUNDLE" --sha256 "$BUNDLE_SHA" --lock "$LOCK" \
  --run d073d7a33724064087ab4c2060a2a590c0cbe39b4b0185f3c2ef1eb90fc506f4 \
  --output "$W/case.json"
python3 -I -S -B tools/trial_clarification.py --check
python3 -I -S -B tools/trial_delivery.py
python3 -I -S -B "$E/diagnostics/diagnostic.py" "$BUNDLE" "$EXHIBITS" \
  | diff -u "$E/diagnostics/technical-summary.md" -
printf '%s\n' "$W"
```

第一条 Python 命令会同时核对本次盲锁的原文件摘要，应报告 `sessions=2160`、`exhibits=18` 和 `compared=true`。在新目录中，`case.json` 是一组可追溯的三联交付，`rebuilt/` 中除 18 个核对文件外还有逐行合并判定、分歧和评分。第一组命令按登记代码重建。另一种方法见[独立复核命令](replication/review.md)，它从首次提交和原始评审另行计分，并和登记实现比较。

## 材料地图

| 想核对的事实 | 入口 |
| --- | --- |
| 题目、评分和研究顺序何时固定 | [预分析方案](../../protocol-v2.md)、[承诺](commitments.json)、[发题前复核](preflight.md)、[首题前登记](registration.json)、[收件结案](collection.json)、[揭盲前锁定](blind-lock.json) |
| 发题前有哪些争议 | [原始经济复核](prechecks/reference-review.md)、[裁决](prechecks/arbitration.md)、[定理初审一](prechecks/scope-first.json)、[初审二](prechecks/scope-second.json)。保留当时的保管说明和七件附件，揭盲后用于核查 |
| 怎样重建提示词、程序版本和费用 | [会话与工具](../../trial-session.md)、[固定手册](../../trial-manual.md)、[发题](../../trial-dispatch.md)、[按请求计量](../../trial-meter.md)、[计量汇总](exhibits/meter.json) |
| 脱敏和补注改动了哪些内容 | [首版脱敏](review-history/first-redactions.json)、[逐栏分类](review-history/classification.json)、包中 `changes.json` 和 `deviations.json`、[盲审与分歧](exhibits/review.md) |
| 组差由哪些配对组成 | [逐题族配对图](supplement/matched.svg)、[族差](exhibits/families.csv)、[单边通过和故障界限](exhibits/discordance.csv)、[删去五题](exhibits/sensitivity.md) |
| 数值一致时为什么仍会失败 | [按首项未过计数](exhibits/actions.csv)、[条件逐层累加](diagnostics/delivery.svg)、[交付与复算诊断](diagnostics/diagnostic.md)、[证书覆盖](exhibits/coverage.csv)、[附加条件](supplement/conditions.csv) |
| 反例与不支持的结论如何定位 | [取例顺序](examples-method.md)、[十类候选](supplement/examples.csv)、[逐例复查](examples.md)、[独立经济验算](replication/cases.json) |
| 揭盲后发现的漏附说明如何处理 | [事后补查方案](clarification-plan.md)、[112 份复核结果](clarification/README.md)。仅在副本上替换指定项，未改主判 |
| 结果可复现到哪一层 | [正式核对流程](../../trial-release.md)、[独立实现和差异清单](replication/review.md)、[发布测试](../../../tests/test_trial_publication.py) |

[复算包](replication.zip)为 9,657,984 字节，共 737 项。内含 `opening/` 下的题面、参考、盐和原附档，分组种子、证书判定、争议题号、首次交付文本、脱敏依据、三份评审、复算与审计记录、费用事件和偏离说明。复算原件摘要与[盲锁提交](https://github.com/Vege114/EconSpec/commit/f8d03e21e2480bb5e6440c83337d275ac44bbcbf7445c9e90b5c12a2533a78d0)核对。原始请求、完整响应、内部工具日志及主机私有信息不随包分发。票号和时间可供核算，有外部日志者仍可能关联会话。

| 文件 | SHA-256 |
| --- | --- |
| `replication.zip` | `c190da2316e8b04228dcfa58004b33f9fa129d5dd151d7ef48d976e2440a2959` |
| `blind-lock.json` | `3e7737ec6a5215c5050b484e9efd06e947fbb1b693bce6786b82f7994e91d22c` |
| `registration.json` | `78fe2d66ed80a31aa86673f0b1b312a71af0e919fd26041bc6bf7da2b5741b16` |

角色由同机同账户下不同 AI 会话担任。复算可检查所公开的输入、审阅结论和计算，但不能验证服务端状态、评审隔离或未公开的操作。此次没有人类评委、异机复验或独立机构托管。所有题面和参考均已公开，只能用于教学或回归测试。

## 开发新入口前的题库承诺

[发题前复核记录](preflight.md)列出保管、经济学复核和争议裁决的范围与限制。

在开发 v2.1 前，出题代理按[预分析方案](../../protocol-v2.md)单独准备了 **360 题**。每题有两个情景、要求的数值字段和两条待判断言。参考文件记录预期作答状态、三项经济设定审阅标准、推导或反证、题族和证明适用范围。题目为本次实验编写的教学情景，未使用上轮已公开题目或路线图中的养老金演示。

| 题层 | 题族 | 每族实例 | 合计 | 预定核对内容 |
| --- | ---: | ---: | ---: | --- |
| 条件完整 | 24 | 10 | 240 | 独立推导、数值、两条断言 |
| 缺失条件 | 12 | 5 | 60 | 关键追问及其对结果的影响 |
| 超出范围 | 12 | 5 | 60 | 具体限制或不可能性依据 |

[公开清单](commitments.json)只给出总体数量、随机题号和带盐摘要，不列题号对应的类别、题族、题面、答案或盐值。方案固定时，[核对程序](verify.py)已验证 360 对题面与参考文件及 3 份附档。保管端重新生成了全部题面与参考，核对 2,200 个数值和 480 条判断，另将题面、参考、附档、盐和索引在内存中故意改错，共 9 项，核对程序均拒绝。以上是**封存自检**。当时尚无正式答卷、独立人员复核或分组效果估计。

出题与引擎开发由不同 AI 会话承担，同机同账户依靠流程隔离。材料以本机私有目录保管，尚未移交独立机构。承诺只可用于检查揭盲材料是否和该次提交一致，不能证明未发生访问、题目没有歧义或参考解正确。发题前的独立 AI 复核及相关局限见[当时登记](preflight.md)。

### 单独核对承诺

公开版无需读取题库，可在仓库根目录检查总体设计和清单结构。

```sh
python3 tools/protocol_v2.py design
```

保管人和揭盲后的复核者另需持有完整材料目录。下文用 `revealed/` 代表该目录，并以最初固定方案的 Git 提交为准。目录须含 `questions/<id>.json`、`references/<id>.json`、`salts.json`、`build.py`、`audit.py` 和 `handoff.md`。其中 `salts.json` 将每个相对文件名对应到一份独立的 32 字节随机盐，以 64 位小写十六进制字符串保存。

```sh
python3 -I -B docs/evidence/protocol-v2/verify.py revealed
```

核对器只读文件，不执行揭盲材料里的程序或答卷。对题面、参考和三份附档，按顺序拼接以下字节后取 SHA-256，并比较清单中的十六进制摘要。

1. ASCII 文本 `econspec.holdout.commitments.v2` 和一个零字节。
2. 以 `/` 分隔的相对文件名的 ASCII 字节和一个零字节。
3. 从十六进制还原的 32 字节盐。
4. 原文件的全部字节，保留换行和空白。

完整核对还检查匿名编号、两套文件的对应关系、题族数量、每族实例数、预定状态、作答字段与必审项。通过后，先审查参考源码，再由独立人员按交接说明复算。任何差异都应保留原件并披露，不能改写原清单来匹配变化后的材料。
