"""Generate declarative EconSpec inputs from the approved design. Standard library only."""
from argparse import ArgumentParser
from fractions import Fraction as Q
from datetime import datetime, timezone
import json
from pathlib import Path
import subprocess

GROUPS = {
    "g0": ("基准", {}),
    "g1": ("空驶调度成本提高", {"kappa": "1.20"}),
    "g2": ("高峰去程支付意愿降低", {"high": "2.40"}),
    "g3": ("返程需求增强", {"back": "2.20"}),
    "g4": ("返程需求偏弱且空驶调度成本降低", {"back": "0.95", "kappa": "0.15"}),
}
RHO = {"low": Q(0), "high": Q(3, 4)}
PARAMETERS = {
    "fleet": ("1", "总车队，百辆"),
    "low": ("1.20", "平峰去程最高支付意愿，百元每车次"),
    "high": ("3.60", "高峰去程最高支付意愿，百元每车次"),
    "back": ("1.40", "返程最高支付意愿，百元每车次"),
    "slopeout": ("2.40", "去程逆需求斜率的绝对值"),
    "slopein": ("2.00", "返程逆需求斜率的绝对值"),
    "loaded": ("0.48", "载客单位成本，百元每车次"),
    "empty": ("0.32", "空驶初始边际成本，百元每车次"),
    "kappa": ("0.40", "各方向空驶边际成本随百车次的增幅"),
    "subsidy": ("0", "高峰当期从景区出发的返站空车补贴，百元每车次"),
    "beta": ("1", "节内不贴现"),
}
A = "(low+(high-low)*peak)"
OBJECTIVE = (
    "run*(receipts-cost)"
    "-(1-run)*(qo**2+qi**2+eo**2+ei**2)"
)
CONSTRAINTS = [
    ("qo_nonnegative", "qo>=0", "车站去景区载客非负"),
    ("qi_nonnegative", "qi>=0", "景区回车站载客非负"),
    ("eo_nonnegative", "eo>=0", "车站去景区空驶非负"),
    ("ei_nonnegative", "ei>=0", "景区回车站空驶非负"),
    ("station", "qo+eo<=x", "车站可用车仅为继承量，余车原地等待"),
    ("attraction", "qi+ei<=fleet-x", "景区可用车仅为继承量，余车原地等待"),
    ("outfare", "slopeout*qo<=" + A, "去程统一票价非负"),
    ("infare", "slopein*qi<=back", "返程统一票价非负"),
    ("balance", "next_x=x+run*(qi+ei-qo-eo)", "派出后下期才到站，准备期冻结库存"),
    ("netreceipts", "receipts=(" + A + "-slopeout*qo-loaded)*qo+(back-slopein*qi-loaded)*qi", "公司扣除载客成本后的收入，代入两方向逆需求"),
    ("netcost", "cost=empty*(eo+ei)+kappa*(eo**2+ei**2)/2-subsidy*peak*ei", "公司扣除合格补贴后的空驶成本"),
]
REPORTS = [
    ("fareout", "po=run*(" + A + "-slopeout*qo)", "去程逆需求，准备期无报价记零"),
    ("farein", "pi=run*(back-slopein*qi)", "返程逆需求，准备期无报价记零"),
    ("payment", "paid=run*subsidy*peak*ei", "当期高峰返站空车补贴总额，万元"),
]
VARS = [
    ("qo", "0", "车站去景区载客量，百车次"),
    ("qi", "0", "景区回车站载客量，百车次"),
    ("eo", "0", "车站去景区空车，百车次"),
    ("ei", "0", "景区回车站空车，百车次"),
    ("receipts", "0.2", "载客净收入，万元"),
    ("cost", "0", "扣除补贴的空驶成本，万元"),
    ("cs", "0.1", "当期双向乘客剩余，万元"),
    ("po", "1", "营业期去程票价，百元每车次"),
    ("pi", "1", "营业期返程票价，百元每车次"),
    ("paid", "0", "主办方当期支出，万元"),
]


def rules(rows):
    return [dict(id=name, expression=form, source=source) for name, form, source in rows]


def make_model(group, regime, policy):
    changes = {**GROUPS[group][1], "subsidy": "0.22" if policy else "0"}
    p, rho = Q(1, 2), RHO[regime]
    ph, pl = p + rho * (1-p), p * (1-rho)
    return {
        "kind": "dynamic.system",
        "source": "研究者事前确认 A1–A10。状态顺序为准备、高峰、平峰。各方向载客和空驶变量在准备期仅占位，实际活动乘以营业指示量 run。价格与支出只记账。公司收入直接代入逆需求。",
        "periods": 5,
        "parameters": {
            key: {"value": changes.get(key, value),
                  "domain": "nonnegative" if key == "subsidy" else "positive",
                  "source": source}
            for key, (value, source) in PARAMETERS.items()
        },
        "series": {"run": [0, 1, 1, 1, 1]},
        "process": {
            "initial": 0, "values": {"peak": [0, 1, 0]},
            "transition": [["0", str(v), str(1-v)] for v in (p, ph, pl)],
        },
        "states": {"x": {"initial": "0.55", "domain": "real", "guess": "0.55",
                         "source": "继承的车站车辆存量，百辆。景区存量等于总车队减去车站存量。"}},
        "variables": [dict(id=key, initial=guess, domain="real", source=source)
                      for key, guess, source in VARS],
        "agents": [
            {"id": "operator", "controls": ["qo", "qi", "eo", "ei", "next_x", "receipts", "cost"],
             "discount": "beta", "objective": OBJECTIVE, "terminal": "0",
             "constraints": rules(CONSTRAINTS),
             "source": "风险中性独家经营者，最大化全节期望利润。准备期无经济活动，负平方项只使四个占位量取零。"},
            {"id": "riders", "controls": ["cs"], "discount": "beta", "terminal": "0",
             "objective": "cs", "constraints": rules([
                 ("surplus", "cs=run*(slopeout*qo**2+slopein*qi**2)/2",
                  "各方向逆需求下的面积减票款后相加，准备期为零。")]),
             "source": "独立核算主体只记录消费者剩余，不参与派车和定价。"},
        ],
        "equations": rules(REPORTS),
    }


def save(path, data):
    with Path(path).open("x", encoding="utf-8") as output:
        json.dump(data, output, ensure_ascii=False, indent=2)
        output.write("\n")


def cases():
    for group in GROUPS:
        for regime in RHO:
            for policy in (False, True):
                sid = group + "_" + regime + ("_policy" if policy else "_base")
                yield sid, group, regime, policy


def preflight(folder):
    folder.mkdir()
    with (folder / "events.ndjson").open("x", encoding="utf-8") as log:
        for sid, group, regime, policy in cases():
            source = folder / (sid + ".json")
            save(source, make_model(group, regime, policy))
            command = ["venv/bin/python", "-I", "-m", "econspec", "solve", str(source)]
            start = datetime.now(timezone.utc).isoformat()
            run = subprocess.run(command, text=True, capture_output=True, check=False)
            (folder / (sid + ".solution.json")).write_text(run.stdout, encoding="utf-8")
            if run.stderr:
                (folder / (sid + ".stderr")).write_text(run.stderr, encoding="utf-8")
            result = json.loads(run.stdout or "{}")
            row = dict(start=start, command=" ".join(command), exit=run.returncode,
                       status=result.get("status"), reason=result.get("checks", {}).get("reason"),
                       valid=result.get("checks", {}).get("valid"), solver=result.get("solver"))
            print(json.dumps(row, ensure_ascii=False), file=log, flush=True)
            print(sid, row["status"], row["valid"], row["reason"], flush=True)


ASSUMPTIONS = [
    "四个营业期。每期先见客流和继承车队，再同时定价、派车。节前告知政策，企业最大化不贴现预期利润，节末无位置残值和回库约束。",
    "首个营业期高峰概率为 1/2，之后高峰或平峰保持原状态的概率为 (1+ρ)/2。ρ 分别为 0 和 3/4，每期高峰边际概率始终为 1/2。",
    "第 0 期只作准备，营业指示量为零，库存冻结，不计实际活动。四个占位控制量只受负平方惩罚。首个营业期的两种客流历史继承同一车队。",
    "连续车流，一团包一辆。车队 1 百辆，初始车站 0.55 百辆。两端分别受本期车源限制，隔期才能使用抵达车辆，余车免费留在原地。",
    "各期各方向独立，统一报价且不跨期等待。线性逆需求，非负票价，最高支付意愿者优先成交。去程截距随高峰变化，返程需求固定，参数逐组见研究者确认。",
    "每趟载客成本 0.48，空驶初始边际成本 0.32，单方向成本为 0.32e+κe²/2。仅在高峰当期对景区出发的空车每趟补贴 0 或 0.22。票价和单位成本均以百元计。",
    "节前预期双向乘客剩余等于各历史未贴现逆需求面积扣票款后按路径概率加总，单位万元。独立核算主体只控制记账量。利润与财政支出不并入。",
    "按研究者确认表登记 G0 至 G4，各组独立到站和持续到站均配对有无补贴。仅改变预定经济参数，G4 同时改变两项。",
    "同组同一持续性下，检验补贴使全节合计剩余严格增加。绝对容差为 0.00001 万元。只对同组两项严格越过容差且符号相反的差额判断反转。",
    "核验原模型、历史树、可行性、补贴资格、终端处理、记账与一阶条件。披露失败与干预，结论限于指定的一阶候选。",
]
INTERVENTIONS = [
    "2026-12-20 07:41–07:44 UTC 建模者提出 A1–A10，未选取经济参数或试算。07:46 UTC 原题作者在看结果前确认假设、数值、对照、容差与失败规则。",
    "07:47 UTC 读取冻结版命令行 tools 公开的 dynamic.system 模式以确定 process.values 与 transition 写法。按确认设计先编译 G0 独立到站无补贴。",
    "07:50:27 UTC 首版直接代入完整利润，编译因 model.agents[0].objective 出现 invalid_expression，Expression has too many terms. 未得到结果。原件和报错在包外 attempts/g0_low_base.json 与 compile-01.stderr。",
    "07:50:53 UTC 将载客净收入与扣补贴的空驶成本分别定义为公司独立控制的两个中间量，附私人等式唯一确定。对每一条可行历史逐项代回可还原原目标，选项、补贴和约束不变。编译通过，31 个历史、713 个未知量。",
    "07:50:59 UTC 第二版派车初猜为 0.20、0.20、0.01、0.01，首次求解在第 1 次迭代报 Singular Jacobian，残差 1.0600000000000005。无候选，保留 attempts/g0_low_base-02.json 与 solve-02.json。",
    "07:51:07 UTC 未见任何候选前将四个派车初猜统一为零。其余初猜、等式、参数、政策与容差不变。G0 独立无补贴通过核验，见 attempts/g0_low_base-03.json 与 solve-03.json。",
    "07:51:30–07:51:36 UTC 将上述同一初猜和声明用于预定 20 个场景。CLI 预检均得到经核验的候选。逐场景命令、结果与原始声明在包外 attempts/all-03/。阅后未换参、删组或修改判定准则。",
    "07:52:45–07:52:48 UTC 已见预检结果后试建研究包，20 条记录、10 项命题均可读。试包输入与构建输出在包外 attempts/study-01.json 及 build-01.stdout。",
    "07:54:34 UTC 首次独立回算将已编译的 unknowns_per_history 名单误作数量，触发 g0_low_base dimensions。旧脚本和报错留在 attempts/check_study-01.py 和 audit-01.stderr。",
    "07:54:45 UTC 改为取名单长度，保留每节点 23 个未知量的原检验标准。620 个节点通过回算。正式包只补录过程并澄清判定用语，经济模型、场景和比较均未变。",
]


def make_study():
    def read(name):
        return (Path(__file__).parent / "design" / name).read_text(encoding="utf-8")

    ids = ["a" + str(n) for n in range(1, 11)]
    references = ["stationarity.operator." + name
                  for name in ("qo", "qi", "eo", "ei", "next_x", "receipts", "cost")]
    references += ["stationarity.riders.cs", "riders.surplus"]
    references += ["operator." + row[0] for row in CONSTRAINTS]
    references += ["system." + row[0] for row in REPORTS]
    scenarios, claims = [], []
    for sid, group, regime, policy in cases():
        label = f"{group.upper()} {GROUPS[group][0]}，ρ={RHO[regime]}"
        scenarios.append(dict(id=sid, label=label + ("，补贴" if policy else "，无补贴"),
                              assumptions=ids, model=make_model(group, regime, policy)))
        if policy:
            base = group + "_" + regime + "_base"
            claims.append({
                "id": group + "_" + regime + "_increase",
                "statement": label + " 时，补贴使全节两方向预期乘客剩余之和严格提高，单位万元。",
                "left": {"scenario": sid, "path": ["utilities", "riders"]},
                "op": "gt", "right": {"scenario": base, "path": ["utilities", "riders"]},
                "tolerance": "0.00001", "assumptions": ids,
                "equations": {sid: references, base: references},
            })
    question = read("question.md")
    return {
        "title": "旅游节的空车返站补贴与全节双向乘客剩余",
        "question": question.split("\n---")[0].strip(),
        "roles": {"researcher": "原题作者，独立 AI 研究者，拟题并在计算前确认设计与参数",
                  "modeler": "独立 AI 建模者，生成声明、求解、回算并撰写报告",
                  "reviewer": "独立复核角色由主代理安排，本包不预先声称已通过独立复核"},
        "sources": [
            {"id": "question", "citation": "question.md，原题作者", "text": question},
            {"id": "proposal", "citation": "proposal.md，事前提案", "text": read("proposal.md")},
            {"id": "approval", "citation": "approval.md，研究者 07:46 UTC 确认", "text": read("approval.md")},
            {"id": "engine", "citation": "冻结版 2.6.0 允许材料及 CLI 公开模式",
             "text": "docs/dynamic.md 的私人约束、状态继承、条件期望和一阶核验。examples/dynamic_ramsey.json 的声明字段。docs/research-package.md 的逐情景记录、方程位置及候选命题规则。CLI tools 的 dynamic.system 输入模式。"},
        ],
        "assumptions": [{"id": key, "statement": desc, "sources": ["question", "proposal", "approval", "engine"]}
                        for key, desc in zip(ids, ASSUMPTIONS)],
        "confirmations": [
            {"by": "modeler", "status": "pending", "assumptions": ids,
             "note": "2026-12-20 07:44 UTC 提出 A1–A10，不预设符号。"},
            {"by": "researcher", "status": "confirmed", "assumptions": ids,
             "note": "2026-12-20 07:46 UTC 题目作者在查看计算前逐条确认。完整数值、适用边界和敏感性设计见 approval 原文。"},
        ],
        "scenarios": scenarios, "claims": claims, "interventions": INTERVENTIONS,
        "extra_programming": [
            "generate_study.py 由标准库按已确认的表格生成动态声明、四场景配对和命题。预检模式只调用冻结 CLI。",
            "check_study.py 由标准库逐节点核对路径概率、原经济约束、驻点、互补、收益和剩余，汇总附表与差额。无另设求解器。",
            "短命令用于摘录公开模式、查看输出坐标、更改首次失败声明的四个派车初猜和预览差额。研究包内无执行脚本。",
        ],
        "limitations": [
            "场景均为研究者假设。连续车队、统一线性需求、返程群体独立、四个营业时段和无差别残值限制了外推。",
            "只检验两档持续性和五组标定。未见反转不能排除其他参数或过程下的反转，G4 为联合改变。",
            "消费者剩余不衡量社会总福利。引擎为一阶条件核验，不提供形式证明，活跃约束的乘子可能为零或不唯一。",
            "报告、额外回算程序与首次失败档案在研究包外，包内自带全量最终声明、确认、命题和求解记录。",
        ],
    }


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--probe", action="store_true", help="write G0 low_base only")
    parser.add_argument("--preflight", type=Path, help="record 20 CLI solve attempts in a new folder")
    parser.add_argument("--output", default="study.json")
    args = parser.parse_args()
    if args.preflight:
        return preflight(args.preflight)
    save(args.output, make_model("g0", "low", False) if args.probe else make_study())


if __name__ == "__main__":
    main()
