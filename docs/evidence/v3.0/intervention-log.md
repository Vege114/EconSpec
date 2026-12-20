# 空车返站补贴研究的干预与复算记录

日期为 2026 年 12 月 20 日，时间均为 UTC，以会话时钟及预检事件时间为准。以下命令和路径保留原计算现场的布局。发布时将事前文件放入 `design/`，生成器同步调整了读取目录。原 `research/` 保存在 `portable.zip` 的 `study/` 下。错误栈只移除了本机工作目录前缀。当前复算步骤见[研究入口](../../shuttle.md)。建模者、出题与确认者是分别承担角色的 AI。建模者只读取获准资料、公开命令行接口和本次生成的文件。未读取引擎或研究包工具源码，未联网，未更改引擎，没有替代求解器。本记录区分建模者的现场复算与其他人随后进行的独立复核。

## 事前阶段

- 07:41–07:44 阅读 question.md、docs/dynamic.md、docs/research-package.md 和 examples/dynamic_ramsey.json，写成 proposal.md。未编写声明、选值、试算或查看结果。
- 07:46 原题作者在 approval.md 确认 A1–A10、20 个场景、参数单位、配对方向、绝对容差与失败处理。收到主代理进入计算阶段的指令。全文和确认记录嵌入 study.json。
- 07:46:51–07:47:09 复读确认和提案，通过下列公开接口确认版本、命令行选项和 dynamic.system 输入模式。使用标准库解析 tools 的 JSON 输出，只提取动态声明字段，确定 process.initial、values、transition 及其类型。

~~~sh
venv/bin/python -I -m econspec --help
venv/bin/python -I tools/research_package.py --help
venv/bin/python -I -m econspec --version
venv/bin/python -I -m econspec compile --help
venv/bin/python -I -m econspec solve --help
venv/bin/python -I -m econspec tools
~~~

## 声明与求解

**07:50:27，首次编译。** 无计算结果。首版 generate_study.py 直接写入完整利润式。G0 独立到站无补贴的原始声明保存在 [g0_low_base.json](attempts/g0_low_base.json)。报错代码 invalid_expression，字段 model.agents[0].objective，信息为 “Expression has too many terms.”。错误原文在 [compile-01.stderr](attempts/compile-01.stderr)。无可用候选。

~~~sh
mkdir -p attempts
venv/bin/python -I generate_study.py --probe --output attempts/g0_low_base.json
venv/bin/python -I -m econspec compile attempts/g0_low_base.json > attempts/compile-01.json 2> attempts/compile-01.stderr
~~~

**07:50:53–07:50:59，拆分公司利润。** 当时未见任何候选。把净载客收入 receipts 与扣除合格补贴的空驶成本 cost 列为**公司自己的控制量**，新增公司私人等式 netreceipts 与 netcost。任意可行车次都唯一决定二者，反过来消去二者可恢复原始目标。准备期这两个量不进入目标，原有负平方项不变。这一变换在整个可行域都成立，不依赖候选是否触界。未删除任何票价、车源、非负或时序限制。

[第二版声明](attempts/g0_low_base-02.json)编译成功，31 个历史、713 个未知量。求解时，去程、返程载客初猜各 0.20，空驶初猜各 0.01。第 1 次迭代报告 “Singular Jacobian.”，残差 1.0600000000000005，状态 not_converged，无候选。[求解原件](attempts/solve-02.json)保留，不能据此推断不存在解。

~~~sh
venv/bin/python -I generate_study.py --probe --output attempts/g0_low_base-02.json
venv/bin/python -I -m econspec compile attempts/g0_low_base-02.json > attempts/compile-02.json 2> attempts/compile-02.stderr
venv/bin/python -I -m econspec solve attempts/g0_low_base-02.json > attempts/solve-02.json 2> attempts/solve-02.stderr
~~~

**07:51:07，修改初猜。** 此前只看过编译和失败诊断，尚无候选。将四个派车初猜同时设为零，从非负边界启动求解。没有把这些流量固定为零。继承车队、库存初猜、其他变量、经济参数、目标和约束均未改。新声明[原件](attempts/g0_low_base-03.json)和[首个候选](attempts/solve-03.json)保留。第 10 次迭代收敛，核验通过。随后把零初猜写回 generate_study.py。

~~~sh
venv/bin/python -I -c 'import json;d=json.load(open("attempts/g0_low_base-02.json")); [v.update(initial="0") for v in d["variables"] if v["id"] in ("qo","qi","eo","ei")];json.dump(d,open("attempts/g0_low_base-03.json","x"),ensure_ascii=False,indent=2)'
venv/bin/python -I -m econspec solve attempts/g0_low_base-03.json > attempts/solve-03.json 2> attempts/solve-03.stderr
~~~

**07:51:30–07:51:40，全部预检。** 已见第一个 G0 候选。使用同一版技术设置跑完预先指定的全部 20 个场景。各场景逐条调用冻结 CLI，时间、命令、退出码、收敛和诊断见 [events.ndjson](attempts/all-03/events.ndjson)。原始声明及输出均在同目录。所有场景均为 candidate 并通过核验。用标准库 Decimal 对期初 riders 目标做配对预览，未改经济设定、组别、容差或比较方向。

~~~sh
venv/bin/python -I generate_study.py --preflight attempts/all-03
~~~

## 试建与核算

**07:52:45–07:52:48，研究包试建。** 已见预检结果。依据首次编译和求解输出确认 23 个方程标识、期初目标坐标 utilities/riders。先编制 [study-01.json](attempts/study-01.json)，[试建](attempts/build-01.stdout)得到 20 份记录和 10 条比较，没有失败场景或未定命题。

~~~sh
venv/bin/python -I generate_study.py --output attempts/study-01.json
venv/bin/python -I tools/research_package.py build attempts/study-01.json --output attempts/test-bundle > attempts/build-01.stdout 2> attempts/build-01.stderr
~~~

**07:54:34–07:54:45，修正核算脚本。** 已见计算结果。首次运行把 unknowns_per_history 的变量名列表直接同 23 比较，产生 “ValueError: g0_low_base dimensions”。[首版脚本](attempts/check_study-01.py)与[错误栈](attempts/audit-01.stderr)已留存。读取编译记录后修正为比较名单长度，维持每节点 23 个未知量的检查。此处没有调用求解器，也没有调整声明、经济参数或通过条件。第二次回算全部通过，含 620 个节点。核对了与 CLI 预检逐份声明和求解结果的一致性。

~~~sh
venv/bin/python -I check_study.py attempts/test-bundle --preflight attempts/all-03 --output attempts/audit-01 > attempts/audit-01.stdout 2> attempts/audit-01.stderr
cp check_study.py attempts/check_study-01.py
venv/bin/python -I check_study.py attempts/test-bundle --preflight attempts/all-03 --output attempts/audit-02 > attempts/audit-02.stdout 2> attempts/audit-02.stderr
~~~

**07:55:11–07:55:30，正式生成和复算。** 已见完整结果。正式输入只在 interventions 中补录试建及回算修正，在 assumptions 中把容差表述改为“严格越过容差”。逐一比较试建与正式输入，scenarios 和 claims 完全一致。正式工具报告 [built](attempts/build-final.stdout)，使用构建时另行记录的摘要执行 [verify](attempts/verify-final.stdout)，状态 reproduced，20 条记录全部重放，10 条命题无未定项。再次运行[独立核算](attempts/audit-final.stdout)，确认报告输出与试建相同，包内外 study.json 字节一致。

~~~sh
venv/bin/python -I generate_study.py
venv/bin/python -I -c 'import json; a,b=[json.load(open(path)) for path in ("attempts/study-01.json","study.json")]; assert a["scenarios"]==b["scenarios"] and a["claims"]==b["claims"]; print([key for key in a if a[key]!=b[key]])'
venv/bin/python -I tools/research_package.py build study.json --output research > attempts/build-final.stdout 2> attempts/build-final.stderr
venv/bin/python -I tools/research_package.py verify research --manifest-sha256 d73a30cd0ce97d30d81ac4ed235e8bea2935d7182e8703ce115cff7b93914d39 > attempts/verify-final.stdout 2> attempts/verify-final.stderr
venv/bin/python -I check_study.py research --preflight attempts/all-03 --output audit > attempts/audit-final.stdout 2> attempts/audit-final.stderr
cmp attempts/audit-02.stdout attempts/audit-final.stdout
cmp study.json research/study.json
~~~

**07:55:44 起，撰写报告。** 使用标准库读取 audit 下的 CSV，摘录全节分项、政策差额和首期高峰节点。表格以元或万元计价，车次由百车次乘以 100 后显示，采用未舍入数字先比较再格式化。短命令仅摘录、校对和排版，未更改任何求解输入或复算记录。

**07:58:17，重复生成测试。** 已有全部结果。重新生成输入，与正式 study.json 字节相同。独立核算不提供预检目录时，仍逐字节生成相同的四张 CSV。检查了报告和日志中 25 个相对文件链接，均可访问。另核对首次成功声明与最终 G0 独立无补贴模型逐字段相等，清单摘要与构建值相同。

~~~sh
venv/bin/python -I generate_study.py --output attempts/study-recreated.json
cmp study.json attempts/study-recreated.json
venv/bin/python -I check_study.py research --output attempts/audit-recreated > attempts/audit-recreated.stdout
cmp audit/effects.csv attempts/audit-recreated/effects.csv
cmp audit/summary.csv attempts/audit-recreated/summary.csv
cmp audit/history.csv attempts/audit-recreated/history.csv
cmp audit/periods.csv attempts/audit-recreated/periods.csv
~~~

## 如何单独复算

保留原件，用冻结版解释器和独立可信工具重新验证。研究包的清单 SHA-256 为 d73a30cd0ce97d30d81ac4ed235e8bea2935d7182e8703ce115cff7b93914d39。复核时应通过独立渠道核对摘要。复算包不执行本目录的生成和核算脚本。如果希望检查额外核算表，可在本目录另用下列命令，输出路径须为新目录。

~~~sh
venv/bin/python -I tools/research_package.py verify research --manifest-sha256 d73a30cd0ce97d30d81ac4ed235e8bea2935d7182e8703ce115cff7b93914d39
venv/bin/python -I check_study.py research --output audit-copy
venv/bin/python -I generate_study.py --output study-copy.json
cmp study.json study-copy.json
~~~

当前版本的生成脚本只生成最终零派车初猜的声明。前几次探查命令记录的是当时版本，复现原失败应直接把 attempts 内对应的原始 JSON 交给冻结 CLI。无已知失败场景待重算。当前结果不提供一般符号命题、全局最优性或乘子唯一性的形式证明。
