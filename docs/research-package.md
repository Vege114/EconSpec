# 离线研究包

[单文件工具](../econspec/research_package.py)把题设、允许材料、假设与确认过程、完整模型、命题和计算证据放在一起。研究者可以从一句结论查到左右两项的原值、方程位置、假设来源与求解记录。复算者只需已安装的同版 EconSpec wheel、同一份可信工具和研究包，无需仓库、网络、浏览器服务或额外 Python 依赖。

## 生成、交付和复算

生成方在装好冻结版本的环境里，准备下文所述的 `study.json`。`--output` 必须指向新目录，父目录须已存在。

```bash
python -m econspec study build study.json --output bundle
python -m econspec study verify bundle
```

v3.0 起上述命令随安装包提供。[打包命令](portable-study.md)把已复算的目录、当前版本的独立检验工具和确认过摘要的 wheel 合并为一个离线 ZIP。已有 v2.6.0 实验仍用原冻结版本，参见[接驳车实验](shuttle.md)。

保留终端输出的 `manifest_sha256`，通过独立可信渠道交给复算者。交付目录 `bundle/`，另行提供可信的工具文件和冻结 wheel。工具文件在包外，复算时不会执行研究包中的代码。

复算者在空环境中准备一份 wheel 和一份可信的 `research_package.py`。下面的安装命令假定当前目录只有一个匹配的 wheel。已安装冻结版本时可以直接运行第二行。

```bash
python -m pip install --no-index --no-deps ./econspec-*-py3-none-any.whl
python -I research_package.py verify bundle
```

如有外部留存的清单摘要，追加 `--manifest-sha256` 和 64 位小写十六进制值。建议先核验，再打开 `bundle/index.html`。若单独审查一个常规大小的场景，可在装好同版 EconSpec CLI 后运行 `econspec replay bundle/records/base.json`。研究包工具使用 Python API 逐条重放。

`verify` 会检查引擎版本、外部工具的 SHA-256、文件集合、字节数和哈希。随后只使用内嵌的 `study.json` 原件，在独立临时目录重新编译、求解并生成全部文件。每份存档实验必须与新结果逐字节一致，且工具名为 `run_model`，才会交给 [EconSpec 重放器](records.md)。最后再次核对整个目录。程序不采纳清单提供的文件路径，也不会照档案中的任意工具名调用其他命令。

命令成功时退出码为 0。`status: reproduced` 只说明成功复算，原先的无解、失败和未判定可以原样复现。输入、完整性或重放错误返回 2。版本、工具字节或浮点计算环境不一致可能造成严格核对失败。保持冻结 wheel 和同一运行环境，避免用手改结果的方式消除差异。

## 用已有算例生成一个可编辑输入

下面仅核对库内 [Cournot 算例](../examples/cournot.json)已有的数量结果。示例不替研究者作确认。在仓库根目录运行一次即可生成 `study.json`。`open("x")` 会保护已有文件。

```python
import json
from pathlib import Path

model = json.loads(Path("examples/cournot.json").read_text(encoding="utf-8"))
study = {
    "title": "Cournot 公开算例复算",
    "question": "核对公开算例中企业 A 的产量是否为 3。",
    "roles": {"modeler": "公开算例维护者", "reviewer": "待指定"},
    "sources": [{
        "id": "example",
        "citation": "EconSpec examples/cournot.json",
        "text": "采用算例内的逆需求、边际成本和产能约束。模型原件随场景附上。"
    }],
    "assumptions": [{
        "id": "capacity",
        "statement": "企业 A 的产能上限为 3，双方各自把对手产量当作给定。",
        "sources": ["example"]
    }],
    "confirmations": [],
    "interventions": [],
    "extra_programming": [],
    "limitations": ["只核对指定候选值，未证明均衡唯一。"],
    "scenarios": [{
        "id": "base", "label": "原算例",
        "assumptions": ["capacity"], "model": model
    }],
    "claims": [{
        "id": "quantity", "statement": "企业 A 的产量为 3。",
        "left": {"scenario": "base", "path": ["values", "x"]},
        "op": "eq", "right": {"value": "3"}, "tolerance": "1e-9",
        "assumptions": ["capacity"],
        "equations": {"base": ["stationarity.A.x", "A.capacity", "system.price"]}
    }]
}
with Path("study.json").open("x", encoding="utf-8") as out:
    json.dump(study, out, ensure_ascii=False, indent=2)
```

上例的 `numeric_status` 为 `supported`，但假设尚未确认，因此 `status` 为 `undetermined`。把诊断和假设交给研究者审阅后，按实际反馈补录角色与决定。真实确认后，若候选值不变，结论为 `candidate_supported`，仍然只限于候选。

## 输入约定

| 字段 | 内容 |
|---|---|
| `title`、`question` | 标题和完整原始题设。保留原有问题，避免事后只留下符合结果的猜想 |
| `roles` | 从角色名称到实际承担者的映射。明确谁出题、建模、确认和复核 |
| `sources` | 每条给出 `id`、`citation`、`text`。嵌入允许复用的原文或资料说明，注明页码、数据版本或模型字段。程序不会抓取链接 |
| `assumptions` | 每条给出 `id`、`statement`、`sources`。列明出处，额外补设的假设也应披露 |
| `confirmations` | 按时间顺序追加包含 `by`、`status`、`assumptions`、`note` 的决定。`by` 是角色键，状态用 `pending`、`confirmed`、`declined`。以最后一次记录为准，未记录时默认待确认 |
| `interventions`、`extra_programming`、`limitations` | 三份文本列表，依次写明人工干预、冻结后新增程序及未解决的问题。无记录时保留空列表 |
| `scenarios` | 任意多个 `{id, label, assumptions, model}`。每个场景都嵌入完整的模型 JSON 对象。反事实也要写全，注明改变的字段与固定条件 |
| `claims` | 每项包含 `id`、`statement`、`left`、`op`、`right`、`tolerance`、`assumptions`、`equations` |

标识符以小写英文字母开头，后接小写字母、数字、下划线或连字符，最长 48 字符。同一列表内不能重复，不能使用系统保留文件名。模型和编译方程中的原有标识符保持原样。命题的有效假设包含命题显式列出的假设和所用各场景的全部假设。任何一项缺少确认，保留条件下的数值比较，最终结论标作未判定。确认记录按提交内容呈现，工具不能鉴定现实中谁授权了哪些决定。

### 选择数值和方程

左右各给一个场景坐标或一项数值常量，至少一侧来自场景。坐标从 `record.result.solution.candidate` 开始，依次读取对象键和从 0 起的非负整数下标。路径不会作为代码或文件名求值。

- [跨期系统](../examples/dynamic_ramsey.json)的首个历史节点消费写作 `{"scenario":"base","path":["nodes",0,"values","c"]}`。节点编号和日历时期未必相同。
- [自定义系统](system.md)中的变量写作 `{"scenario":"base","path":["values","x"]}`。比较两个场景时，把另一侧改为 `{"scenario":"policy","path":["values","x"]}`，并在 `equations` 中为 `base` 和 `policy` 分别列明方程。
- 常量写作 `{"value":"1/3"}` 或 `{"value":0}`。数值可用十进制或分数，不能用布尔值。两个旧式模型 `exchange.cobb_douglas` 和 `static.competitive` 直接从 `solution` 的价格、配置、收入或企业字段读取。每个量的实际起点保存在 `root`。

方程以编译后的 `id` 为准。例如 `system.price` 的前缀也是标识符的一部分。动态系统的 `"stationarity.family.c"` 匹配每个历史节点，`{"id":"stationarity.family.c","node":0}` 只匹配指定节点。`locations` 保存相对 `record.result.compiled` 的全部位置。部分旧编译器输出按名称分组的 `equations`，可以使用其键。若没有这一字段，可引用实际存在的 `matrix`、`rhs`、`stationarity`、`constraints`、`recovery` 或 `verification` 编译块。核验器检查引用确实存在，经济学上的相关性仍需审查。

### 判定和证据等级

以归档数值的十进制或分数写法作有理数比较。记左右差为 $d$，非负绝对容差为 $\epsilon$。`eq` 在 $|d|\leq\epsilon$ 时得到数值支持，超出则反驳。`gt` 在 $d>\epsilon$ 时得到支持、$d<-\epsilon$ 时得到反驳。`lt` 方向相反。两种严格比较落在容差带内均未判定。

| 证据 | 如何解释 |
|---|---|
| `numerically_verified` | 给定场景通过数值核验。`supported` 或 `refuted` 仅针对指定量和容差 |
| `first_order_candidate` | `dynamic.system`、`economy.system` 或候选状态的结果只给 `candidate_supported`、`candidate_refuted` 或 `undetermined`。`sufficient_if_exact` 的充分性依赖精确满足条件 |
| `profitable_deviation` | 已找到可获利偏离。保留原始数字和诊断，命题不予判定 |
| `multiple_candidates` | 完整保存各候选及其核验，不以首个候选代表全部解 |
| `failed` | 保留未收敛、未通过核验的记录。模型被拒绝而没有实验记录时，保留模型和错误位置，其他场景继续计算 |

路径无法取到数值、编译方程缺失等也会在 `reasons` 中说明。`formal_proof` 在本工具中始终为 `false`。数值比较与一阶核验都不能提供形式证明。

## 目录及信任边界

| 文件 | 用途 |
|---|---|
| `study.json` | 逐字节保存输入，包括原始题设和过程记录 |
| `models/<id>.json`、`records/<id>.json` | 可单独编辑的模型与完整实验记录。解析失败的场景只有模型和错误说明 |
| `results.json`、`claims.csv` | 可追溯的逐场景结果与逐命题比较。CSV 对可能被表格软件当作公式的命题文本加保护前缀，原文留在 JSON 中 |
| `index.html` | 无脚本、无外部资源的中文报告。展开每项命题可查方程与来源 |
| `manifest.json` | 格式版本、引擎版本、外部工具摘要，以及其他文件的字节数和 SHA-256 |

工具拒绝路径中的 `..`、目录或包内成员的符号链接、意外文件及既有输出目录。不要把 wheel、工具、缓存或额外材料塞进研究包。调整输入时从原件另建一个包。清单提供改动检测，若整份原件和结果被一致替换，须凭包外留存的摘要识别。重放成功也不能替代对题设完整性、假设合理性和数据真实性的审查。

[生成与核验实现](../econspec/research_package.py) · [跨场景、候选、失败和篡改测试](../tests/test_research_package.py)
