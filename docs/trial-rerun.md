# 收件后批量复验

[预分析方案](protocol-v2.md) · [收件规则](trial-submission.md) · [离线执行器](trial-sandbox.md) · [三次复算和人工审计](trial-reproduction.md) · [批量入口](../tools/trial_rerun.py)

复算员在离线工作机上核对首次交付，按原排程逐份复验。入口没有发送请求、重新交卷或修改收件账本的功能，也不读取参考答案。首次响应、程序、组别、日志和复算报告只交给获授权的复算员。盲评人员只接触脱敏材料。

## 准备原件

请保管方提供只读、一致的收件目录快照，含 `registration.json`、`seed.bin`、`allocation.json`、`ledger.sqlite` 和 `sessions/`。另备发题前登记的题级 `eligible.json`。不需要证明适用性评审意见正文。请从独立登记渠道取得注册文件的 SHA-256 和本次快照的账本末端摘要。不要用待复验目录刚刚算出的摘要替代独立登记。

复验脚本使用与收件时相同的公开协议、手册、工具版本和冻结清单。先用以下命令检查原件。示例中的变量由复算员设置。

```sh
python3 -I -S -B tools/trial_rerun.py "$STUDY" \
  --registration-sha256 "$REGISTRATION_SHA" --eligibility "$ELIGIBLE" \
  --ledger-tip "$LEDGER_TIP" --check
```

- 重新生成全部 2,160 个排程，逐字节核对分配表。复原登记文件并校验环境、软件、模板、公开承诺、冻结版 v2.6.0 和账本头。逐题核实布尔判定齐全，文件摘要须与注册时的 `eligibility["eligible.json"]` 一致。
- 以只读方式打开账本，检查序号、事件链、预留、结算、计量和顺序。登记文件中的 `ledger_sha256` 只锁定账本头。`--ledger-tip` 可选，缺少独立末端摘要时，内部一致性检查无法排除整条历史被重写或尾部被截断。
- 对所有已结案会话逐轮核对原始请求、响应或传输失败字节、工具输入、预留单和结算单。只用归档响应和工具结果重建请求历史，从原始响应文本重做首次收件解析，与 `session.json` 和 `receipt.json` 核对。重建历史时不会运行原工具或答卷程序。截止时间落在两次调用之间时，也要能还原相同的超时结果。逐轮耗时只能核对一致性，不能恢复原机时钟。
- 未启动、预留未结算和等待接续的会话计入 `pending`，不会生成答卷、成功行、补测或估算值。账本已结案而缺少原件会阻止整批复验。会话编号与请求摘要可以追溯到收件账本，题面是否与最初封存的发题材料相符仍需保管方核查。

## 复验指定会话或整批

在[登记的专用工作机](trial-sandbox.md)上使用同版本 Python，按冻结清单核实 wheel 并安装到两个独立的只读目录。B、C 组可沿用私有 `runtime.json` 的 `installs`，也可像下方一样同时指定两个本地目录。入口核对包目录摘要。仅复验 A 组时无需安装引擎。适用的 C 组还须在受控的 `PATH` 提供已登记的 Lean 4.24.0。请在隔离工作机上先用有权执行的合成材料验收环境。

```sh
python3 -I -S -B tools/trial_rerun.py "$STUDY" \
  --registration-sha256 "$REGISTRATION_SHA" --eligibility "$ELIGIBLE" \
  --ledger-tip "$LEDGER_TIP" --engine-b "$ENGINE_B" --engine-c "$ENGINE_C" \
  --output "$REPORTS" --run "$RUN"

python3 -I -S -B tools/trial_rerun.py "$STUDY" \
  --registration-sha256 "$REGISTRATION_SHA" --eligibility "$ELIGIBLE" \
  --ledger-tip "$LEDGER_TIP" --engine-b "$ENGINE_B" --engine-c "$ENGINE_C" \
  --output "$REPORTS" --all
```

`--run` 接受排程中的不透明会话号。`--all` 处理当前已结案且未启动复验的会话，不要求 2,160 份全部收齐。两种模式都会先验证全部已结案原件，随后再次核对即将处理的那份交付。复验目录首次创建时必须是原件目录以外的新路径。续跑使用同一目录、脚本版本、注册摘要和单次沙盒时限。新增收件后改用新快照的独立末端摘要，旧报告的账本末端必须仍在当前链上。

每份已求解答卷在单独的新解释器中调用 [`trial_reproduction.reproduce`](../tools/trial_reproduction.py)。工作目录为空，只传递受控的环境变量。B、C 组只从本组核对过的安装目录解析 `econspec`。原程序只交给离线沙盒，三次复算均保留结果、失败原因和时间。适用的 C 组通过冻结引擎重新生成证明。`--timeout` 默认每次 Python 沙盒 10 秒，范围是大于 0 且不超过 60 秒。整份复验进程另设 `3 × (timeout + 120)` 秒的看门时限，覆盖协调、记录回代和适用的证明检查。普通答卷错误由复算器记录。隔离失效或协调进程异常会停止当前批次。

## 续跑与人工核验

| 私有文件 | 含义 |
| --- | --- |
| `batch.json` | 注册、复验脚本、安装包目录和沙盒时限的绑定 |
| `RUN/started.json` | 运行前独占写入。保存会话、题级资格、组别、账本末端和各类原件摘要 |
| `RUN/report.json` | 复算结果和失败原因。未收到可解析的首次答卷时保留收件故障，复算内容为空 |
| `RUN/seal.json` | 开始标记与报告的 SHA-256。续跑时逐项核对 |

已有封存的失败与成功都会跳过。断电、强制中止或落盘失败留下的未封存目录记为 `interrupted`，不会自动重做。标记或摘要损坏时停止，交保管方查明。禁止删除、覆盖、改写记录或另建目录重复执行同一交付。请独立封存报告和摘要，本地摘要本身无法证明文件从未遭整体替换。

终端只打印全局排程、结案和待收件数量、账本末端、既有报告数、本次写入数、未封存数和停止标志。出现 `halted` 或 `interrupted` 时退出码为 1，参数或原件校验失败为 2。退出码 0 不代表试验收齐、答卷正确或已通过人工审查。

每份报告均有 `manual_review_required=true`。复算员须核对原件、预算与组别合规性、结果和程序的关系、独立核验及定理适用范围，再按[人工审计步骤](trial-reproduction.md#从机器报告到审计行)形成审计行。缺失交付按[盲审规则](trial-review.md)登记，不据此自动判定语义、经济结论或独立性。收件尚未结束时只报告进度。

## 离线回归

```sh
python3 -B -m unittest -v tests.test_trial_rerun
```

[测试](../tests/test_trial_rerun.py)只使用公开编号生成的排程、临时账本、合成消息和模拟执行器，覆盖原件及链篡改、截止时间、分批续跑和中断。没有调用模型、实际沙盒或证明器。
