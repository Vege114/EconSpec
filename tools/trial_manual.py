"""A closed, in-memory reference for the protocol-v2 offline modeling sessions.

No filesystem discovery, package introspection, requests, or solved examples.
The only model inputs are the small, hand-authored declarations below.
"""

import argparse
import hashlib
import json

# A JSON object per example, never a record or an expected output. Tokens
# @network and @data expand to the exact same sandbox-safe input objects.
_NETWORK = """
{"kind":"network.competitive","numeraire":"cloth",
 "factors":["time","land"],"goods":["yarn","cloth"],"markets":["time","land","yarn","cloth"],
 "resources":{"time":13,"land":7},
 "households":[{"id":"home","endowment":{"time":13,"land":7},"shares":{"yarn":0.2,"cloth":0.8}}],
 "firms":[
   {"id":"spin","output":"yarn","productivity":1.6,"inputs":{"time":0.4,"land":0.3},"owners":{"home":1}},
   {"id":"weave","output":"cloth","productivity":1.2,"inputs":{"time":0.3,"yarn":0.4},"owners":{"home":1}}]}
"""
_DATA = """
{"kind":"data_compute.xie_wei_li_2026",
 "parameters":{"eta1":0.33,"eta2":0.42,"chi_s":1.3,"chi_c":1.7,"gamma":2.8,"N":1.2,"theta":0.6,"phi":0.24}}
"""

# stem -> Chinese search terms, built-in verifier suffix, declaration
_EXAMPLES = {
    "system": (
        "自定义主体 博弈 互补 出清 KKT",
        "system",
        """
{"kind":"economy.system","parameters":{"fee":{"domain":"positive","value":1.7}},
 "variables":[{"id":"q","domain":"real","initial":1},{"id":"rent","domain":"positive","initial":2}],
 "agents":[{"id":"shop","controls":["q"],"objective":"rent*log(1+q)-fee*q",
 "constraints":[{"id":"floor","expression":"q>=0"}]}],
 "equations":[{"id":"quote","expression":"rent=4-q/2"}]}
""",
    ),
    "dynamic": (
        "自定义跨期 状态树 Euler",
        "dynamic",
        """
{"kind":"dynamic.system","periods":3,
 "parameters":{"beta":{"domain":"unit_interval","value":0.91}},
 "states":{"stock":{"initial":6.4,"domain":"positive","guess":4}},
 "variables":[{"id":"use","initial":1.5,"domain":"positive"}],
 "agents":[{"id":"home","controls":["use","next_stock"],"discount":"beta",
 "objective":"log(use)","terminal":"0.7*log(stock)",
 "constraints":[{"id":"flow","expression":"use+next_stock=stock"}]}],"equations":[]}
""",
    ),
    "optimization": (
        "单主体 线性约束 最大化",
        "optimization",
        """
{"kind":"optimization.separable",
 "variables":[{"id":"x","start":1,"lower":0},{"id":"z","start":2,"lower":0}],
 "objective":{"x":{"log":3},"z":{"sqrt":1.4}},
 "constraints":[{"id":"limit","coefficients":{"x":2,"z":1},"sense":"<=","rhs":11}]}
""",
    ),
    "exchange": (
        "纯交换 禀赋 转移",
        "equilibrium",
        """
{"kind":"exchange.cobb_douglas","goods":["ink","paper"],"numeraire":"paper",
 "agents":[{"id":"east","shares":{"ink":"4/7","paper":"3/7"},"endowment":{"ink":8,"paper":3}},
           {"id":"west","shares":{"ink":"2/9","paper":"7/9"},"endowment":{"ink":2,"paper":11}}]}
""",
    ),
    "static": (
        "平方根生产 所有权",
        "equilibrium",
        """
{"kind":"static.competitive","numeraire":"tea","goods":["hours","tea"],
 "markets":["hours","tea"],"resources":{"hours":16,"tea":0},
 "households":[{"id":"home","endowment":{"hours":16,"tea":0},
 "preferences":{"kind":"cobb_douglas","shares":{"hours":0.3,"tea":0.7}}}],
 "firms":[{"id":"farm","owners":{"home":1},
 "technology":{"kind":"sqrt","input":"hours","output":"tea","productivity":"7/4"}}]}
""",
    ),
    "network": ("多要素 中间品 生产网络", "network", _NETWORK),
    "capacity": (
        "劳动 产能上限",
        "capacity",
        """
{"kind":"equilibrium.capacity",
 "parameters":{"time":11,"productivity":1.3,"consumption_share":0.61,"capacity":4.7}}
""",
    ),
    "climate": (
        "碳税 返还 损害",
        "climate",
        """
{"kind":"climate.network","base":@network,
 "carbon_tax":0.09,"emissions_intensity":{"yarn":0.42,"cloth":0.15},"population":{"home":3}}
""",
    ),
    "ramsey": (
        "有限期 储蓄 遗赠",
        "ramsey",
        """
{"kind":"growth.ramsey","parameters":{"alpha":0.32,"beta":0.93,"delta":0.12,"sigma":1.8,
 "initial_capital":2.3,"bequest_weight":0.8},"baseline_productivity":[1,1,1],"productivity":[1,1.2,1]}
""",
    ),
    "olg": (
        "世代交叠 养老金",
        "olg",
        """
{"kind":"olg.diamond","periods":4,"parameters":{"productivity":1.7,"alpha":0.31,"beta":0.84,
 "depreciation":0.63,"population_growth":0.04,"initial_capital":0.48,"baseline_tax":0.03,"payroll_tax":0.09}}
""",
    ),
    "solow": (
        "储蓄率 资本网格",
        "solow",
        """
{"kind":"growth.solow","parameters":{"productivity":1.3,"alpha":0.37,"depreciation":0.08,
 "population_growth":0.01,"efficiency_growth":0.02,"baseline_saving_rate":0.23,"saving_rate":0.31},
 "capital":[0.8,1.7,2.9]}
""",
    ),
    "romer": (
        "人力资本 研发 专利",
        "romer",
        """
{"kind":"growth.romer","parameters":{"alpha":0.21,"beta":0.46,"human_capital":3.2,"labor":2.6,
 "research_productivity":0.14,"discount_rate":0.04,"risk_aversion":1.8,"durable_cost":1.2,
 "designs":9,"subsidy":0.17}}
""",
    ),
    "knowledge": (
        "知识 积累 政策时点",
        "knowledge_growth",
        """
{"kind":"growth.knowledge_compute","periods":3,"parameters":{"beta":0.92,"sigma":2,"alpha":0.4,
 "productivity":1.1,"innovation_efficiency":0.38,"depreciation":0.06,"initial_knowledge":1.4},
 "policy":{"rate":0.08,"delay":1,"duration":1,"timing":"announced_temporary"}}
""",
    ),
    "aiyagari": (
        "异质家庭 借贷 资产网格",
        "aiyagari",
        """
{"kind":"households.aiyagari","parameters":{"beta":0.93,"alpha":0.34,"productivity":1.1,
 "depreciation":0.07,"baseline_borrowing_limit":0,"borrowing_limit":0.18},
 "income":{"efficiency":[0.6,1.4],"transition":[[0.82,0.18],[0.23,0.77]]},
 "grid":{"asset_max":26,"intervals":32}}
""",
    ),
    "nk": (
        "新凯恩斯 调价 脉冲响应",
        "new_keynesian",
        """
{"kind":"dsge.new_keynesian","periods":5,
 "parameters":{"beta":0.98,"sigma":1.6,"chi":1.2,"phi_pi":1.4,"phi_x":0.4,"persistence":0.66,
 "shock":0.003,"baseline_reset_probability":0.32,"reset_probability":0.45}}
""",
    ),
    "factors": (
        "两国 两要素 贸易",
        "factor_trade",
        """
{"kind":"trade.heckscher_ohlin","numeraire":"oil",
 "goods":[{"id":"grain","capital_share":0.27,"productivity":1.1,"demand_share":0.6},
          {"id":"oil","capital_share":0.57,"productivity":1.5,"demand_share":0.4}],
 "countries":[{"id":"east","labor":13,"capital":6},{"id":"west","labor":7,"capital":12}]}
""",
    ),
    "melitz": (
        "异质厂商 出口门槛",
        "melitz",
        """
{"kind":"trade.melitz","parameters":{"labor":47,"partners":3,"sigma":3.2,"shape":4.1,"minimum":1.1,
 "fixed_labor":1.6,"export_labor":2.7,"entry_labor":9,"exit_rate":0.09,"baseline_iceberg":1.34,"iceberg":1.2}}
""",
    ),
    "variety": (
        "垄断竞争 品种 进入",
        "varieties",
        """
{"kind":"varieties.dixit_stiglitz","parameters":{"labor":39,"share":0.45,"sigma":3.1,
 "fixed_labor":0.9,"marginal_labor":0.72,"entry_fee":0.04,"compliance_labor":0.06}}
""",
    ),
    "trade": (
        "算力贸易 数据跨境 关税",
        "trade",
        """
{"kind":"trade.compute_data","numeraire":"north","countries":[
 {"id":"north","labor":10,"compute_productivity":1.4,"service_productivity":1.2,"data":2.4,
 "compute_share":0.43,"home_weight":0.58,"substitution":1.8,"iceberg":1.12,"data_elasticity":0.3,
 "inbound_access":0.5,"origin_ownership":0.73,"outbound_privacy":0.04,"tariff":0.09,"royalty":0.12},
 {"id":"south","labor":17,"compute_productivity":1.1,"service_productivity":1.6,"data":3.1,
 "compute_share":0.38,"home_weight":0.64,"substitution":2.4,"iceberg":1.26,"data_elasticity":0.24,
 "inbound_access":0.3,"origin_ownership":0.6,"outbound_privacy":0.02,"tariff":0.07,"royalty":0.15}]}
""",
    ),
    "automation": (
        "任务 自动化 AI 许可费",
        "automation",
        """
{"kind":"automation.tasks","parameters":{"labor":9,"compute_labor":0.3,"privacy_cost":0.17,
 "worker_profit_share":0.32,"worker_rent_share":0.26},
 "baseline":{"capacity":2,"worker_data_share":0.2},"policy":{"capacity":3,"worker_data_share":0.6},
 "tasks":[{"id":"edit","intercept":11,"slope":1.4,"human_labor":1.5,"ai_compute":1.2,"ai_licenses":0.7}]}
""",
    ),
    "data": ("数据 算力 隐私 规划者", "data_compute", _DATA),
    "innovation": (
        "创新算力补贴",
        "policy",
        """
{"kind":"policy.innovation_compute","base":@data,"rate":0.13,
 "assumptions":{"target":"innovation_compute","financing":"lump_sum",
 "welfare":"log_consumption_less_privacy","comparison":"zero_subsidy","sharing":"higher_quantity"}}
""",
    ),
    "mix": (
        "多工具 补贴 税 容量租",
        "instruments",
        """
{"kind":"policy.instrument_mix","base":@data,
 "subsidies":{"production_compute":0.03,"innovation_compute":0.12,"data_purchase":0.08},
 "data_income_tax":0.06,"household_data_share":0.72,"innovation_capacity":0.4,"public_rent_share":0.25}
""",
    ),
    "incidence": (
        "异质家庭 收入归宿",
        "incidence",
        """
{"kind":"policy.households","base":@data,"rate":0.17,"households":[
 {"id":"urban","population":0.4,"labor_share":0.6,"profit_share":0.27,"tax_share":0.3,"phi":0.39},
 {"id":"rural","population":0.6,"labor_share":0.4,"profit_share":0.73,"tax_share":0.7,"phi":0.18}]}
""",
    ),
}

_PAGES = {
    "commands.md": """
# Python 命令索引
from econspec import call_tool, SpecError
a = {"model": m}  # m 是完整模型字典，含 kind
call_tool("validate_model", a)  # 规范输入与字段检查
call_tool("compile_model", a)   # 方程、来源和闭合资料，按模型而异
s = call_tool("solve_equilibrium", a)  # 原始解
run = call_tool("run_model", a)  # compiled 和 solution
record = call_tool("export_experiment", a)  # 已是完整记录，tool 为 run_model
s = record["result"]["solution"]
call_tool("replay_experiment", {"record": record})  # 重算同一记录
其他可重放命令 name 的完整记录可用
from econspec.records import make_record
record = make_record(name, args, call_tool(name, args))
这里 name 可选 solve_equilibrium、compile_model、counterfactual、comparative_statics、search_counterexample 或 test_proposition。args 必须是该命令的完整实参，record["result"] 是其原始返回。仅编译时没有解。转移与比较详见 syntax/exchange.md、syntax/comparison.md。
遇到 SpecError 看 e.code、e.path、e.message，检查字段是否多余、漏填、越界。
普通模型核验用 call_tool("verify_后缀", {"model":m, "candidate":s["candidate"]})，后缀见 index.md。exchange、static、data 用专页中的参数。
检查 s 的 status、converged、checks 及各分支。某些模型没有前两项。查看键时可在自测中使用 list(s)，候选为空时先检查失败信息。
交付时输出唯一 JSON，保留完整 record 及所要求字段。程序 stdout 的 values 为有限数字典，传输层格式按本次要求。分数字符串可经 float(Fraction(v)) 转换，Fraction 来自 fractions。
手册和示例以文本配发。把按题意修改后的声明直接写入程序。用 len(json.dumps(obj,ensure_ascii=False,separators=(",",":"),allow_nan=False).encode()) 检查字节数，标准输出与错误合计限 1 MiB。不要截断记录。会话自测的回显可能更短。
""",
    "syntax/system.md": """
# economy.system 自定义经济系统
variables 为 {id,initial,domain} 列表。域 real 或 positive，后者初值严格正。弱界放在主体约束。parameters 可选，按名称填 {value,domain}，域另可 nonnegative、unit_interval。
符号以英文字母起，后接字母、数字、下划线，最多 40 字符。避开 Python 关键字、函数名和 mu_ 前缀。每个参数都要使用。标注出处可用 source 字符串。
表达式限 400 字符。变量、参数直接写名称。数值、括号、+ - * / **、log(x)、sqrt(x)、exp(x) 可用。幂指数只用常数或参数，绝对值 ≤64。显式写乘号。
agents 每项 {id,controls,objective,constraints}。objective 为最大化表达式，controls 为本主体控制的变量名列表。每个控制只能归一个主体。求偏导时其他选择和价格固定。
constraints 可省，私有约束为 {id,expression} 列表，表达式用一个 =、<= 或 >=，须含本主体控制。乘子名 mu_主体_约束。
equations 为公共等式 {id,expression} 列表，可为空。每个非控制变量配一条闭合等式。可选 numeraire 指向非控制的正变量，自动占一条价格归一式。另设 check_only:true 的等式只回代。
最多 32 个变量，含私有乘子合计 ≤40，私有不等式 ≤6。starts 可另给至多四个部分初值字典。起点数乘活跃集数 ≤128。
s["candidate"] 内有 values、multipliers。多候选查看 s["candidates"] 各自的 checks。核对可行性、互补性与主体最优性，驻点检查本身不能证明唯一或全局最优。
""",
    "syntax/dynamic.md": """
# dynamic.system 跨期选择与信息
表达式、主体、变量和公共等式沿用 syntax/system.md。periods 是决策期数。states 为 1–8 项的字典，例 {"stock":{"initial":6.4,"domain":"positive","guess":4}}。
stock 是期初给定量，next_stock 是本期决定的下一期状态，自动生成，勿在 variables 重复声明。initial 是首期状态，guess 是后继初值。variables 仅列本期流量，允许 []。
controls 可含流量和 next_状态名。每一非控制流量或下一期状态需一条公共等式。无 numeraire 字段，价格归一时在 equations 声明。后继继承其父节点选择。
每个 agent 可设 discount 为折现参数名（值在 (0,1]，缺省为 1），terminal 为只含状态及参数的终值表达式，缺省为 0。求解器为状态选择生成条件 Euler 关系。
series 可选，按外生变量名给长度 periods 的序列。若有随机状态，process 例 {"initial":0,"values":{"shock":[0.9,1.1]},"transition":[[0.8,0.2],[0.3,0.7]]}。
initial 从零计，values 各向量长度为冲击状态数，每行转移概率非负且和为一。至多 5 个冲击状态、127 个可达历史节点。相同期的不同历史有不同节点。
s["candidate"]["nodes"] 各项含 id、states、values、multipliers。utilities 按主体给出。用 compiled 的节点信息核对时间与分支。检查约束、继承、最末期条件及残差。
""",
    "syntax/optimization.md": """
# optimization.separable 单主体
variables 列 1–4 项 {id,start}，可加 lower、upper。objective 必须逐个变量给系数对象，按变量加总并最大化。linear、quadratic、log、sqrt 分别乘 x、x²、ln(x)、√x。每个对象至少一项。对数及平方根项用正初值。
constraints 包含至多六个仿射约束，例 {"id":"cap","coefficients":{"x":3},"sense":"<=","rhs":17}。缺省系数为零。sense 可 =、<=、>=。无额外约束用 []。
s["candidate"] 的 values 和 multipliers 分别按变量与约束名索引，显式界的乘子名为 lower.变量、upper.变量。看 checks 的可行性、对偶、互补与驻点信息。解释结论时检查目标曲率与求解状态。
equilibrium.capacity 为专用产能模型，参数 time、productivity、consumption_share、capacity。候选字段有 labor、leisure、food、wage、profit、shadow、budget_multiplier。确认题目的技术、约束对象与编译方程一致。
""",
    "syntax/exchange.md": """
# exchange.cobb_douglas 交换与反事实
goods 列 2–12 种不同商品，numeraire 是其中一种，价格归一。agents 列 1–32 个 {id,shares,endowment}。两向量按商品名完整填写。份额严格正且和为一，禀赋非负，个人财富和各品总供给需正。
分数写成字符串如 "4/7"，避免份额舍入。名称不含空白、点、方括号或路径分隔符。s 有 prices[商品]、allocations[主体][商品]、incomes[主体]、checks。
内置回代 call_tool("verify_equilibrium", {"model":m,"prices":s["prices"],"allocations":s["allocations"]})。
交易前转移用 t={"from":"west","to":"east","good":"paper","amount":"2/7"}，非负且不超过转出者持有量，转出后仍须有正财富。
call_tool("counterfactual", {"model":m,"transfer":t}) 给 baseline、after、price_changes、relative_price_changes、model_after。
call_tool("comparative_statics", {"model":m,"transfer":route,"amounts":amounts}) 的 route 只含 from、to、good，不含 amount。amounts 为 1–65 个转移量，每次相对于原模型。结果含 baseline_prices、points。
""",
    "syntax/comparison.md": """
# 有限网格与比较命令
call_tool("test_proposition", args) 返回比较结果，call_tool("export_proposition", args) 返回其完整记录。args 含 model、domain、comparison，仅交换另加带金额的 transfer。
domain 含 parameter、values（1–201 个递增点）、precision（正区间宽度）。comparison 含 quantifier（forall 或 exists）、left、right、metric、relation（gt、ge、eq、lt、le），可加非负 tolerance。精确交换只用零容差。
两商品交换限计价物转移，参数为 recipient_share、donor_share 或 amount，比较 after 与 baseline，指标为另一个商品名。产能比较 equilibrium 与 reference，数据算力比较 planner 与 market。
ramsey、olg、knowledge 三例的模型可比较 policy 与 baseline。参数名选 parameters 中的量。comparison 需加与模型及指标匹配的 observation，如 {"period":0}。出生代用 {"birth":0}，其他观测可选 initial_old、steady、lifetime，具体支持范围由引擎检查。
两商品正额计价物转移也可用 call_tool("search_counterexample", {"model":m,"transfer":t,"grid":g,"claim":c})。g 为 1–17 个互异的开区间 (0,1) 份额。c 含 when 和 effect。
when 可选 any、recipient_share_higher、equal_shares、recipient_share_lower。effect 可选 increases、nondecreasing、unchanged、nonincreasing、decreases。有限网格须说明范围和未求解点。
""",
    "syntax/production.md": """
# 生产、产权、投入产出
static.competitive 的 goods 同时列要素与产品。markets 逐个列全。resources 等于家庭 endowment 的逐品合计。偏好 preferences 用 kind=cobb_douglas、shares。向量列全，份额和为一。
firms 为空时纯交换，偏好份额严格正。生产时仅禀赋共同要素，各厂 technology 用 kind=sqrt，声明 input、output 和正 productivity。owners 按家庭名分配全部利润。s 的 prices、incomes、allocations 与交换相同。生产另有 firms，verify_equilibrium 时额外传 firms=s["firms"]。
network.competitive 分列 factors 与 goods，markets 覆盖两者。resources 和 endowment 按要素，家庭 shares 按产品。每产品一家企业，inputs 按要素或中间品填幂指数，非负且合计在 (0,1]。owners 为家庭份额。
静态生产和网络均可用 parameters 按名声明 {domain,value}，在数量位置用 "$参数名" 引用。network 解看 candidate 的 prices、incomes、allocations、firms。
climate.network 的 base 为两产品网络，计价物选产品。carbon_tax 非负，emissions_intensity 按产品，population 按家庭。可选 transition 须完整列 periods、capital_factor、investment_good、reinvestment_rate、depreciation、initial_carbon、retention、damage_coefficient、productivity_growth、discount、reference_prices（按产品）。
""",
    "syntax/growth.md": """
# 时间与增长模型
示例逐一给出 parameters 及其余顶层字段。先核对跨期目标、冲击和时点，按题意替换所有原始量。
growth.ramsey 的 productivity 与 baseline_productivity 为等长正序列。初始资本 initial_capital，折旧 delta，终值权重 bequest_weight。candidate 可查 capital、consumption、output、investment、saving_rate、wage、rental、gross_return、W。留意终点资本的序号。
olg.diamond 按 periods 给代际路径，区分 baseline_tax 与 payroll_tax。candidate 有 baseline、policy、comparison。核对出生期、初始老年人和稳态各自口径。
growth.solow 的 capital 为非负严格递增网格，区分 baseline_saving_rate 和 saving_rate。candidate 有 rows、steady、comparison。
growth.romer 的 alpha、beta 严格为正且和小于一，subsidy 在 [0,1)。candidate 区分 baseline、planner、policy、comparison。
growth.knowledge_compute 的 policy 包括 rate、delay、duration 和可选 timing（permanent、temporary、announced、announced_temporary）。periods 覆盖切换时点。candidate 含 path、tail、W 等。
households.aiyagari 的 borrowing_limit 为非负债务上限。两档效率低到高。transition 各行严格正且和为一。grid.intervals 在 20–360。核对网格边界与近似误差。
dsge.new_keynesian 按季度设 periods。reset_probability 表示重定价概率，先检查 status 与 diagnostics。候选为空时不可直接提取路径。
""",
    "syntax/trade.md": """
# 开放经济与品种
trade.heckscher_ohlin 需两个国家、两种产品。每品填技术资本份额、生产率与需求份额，需求份额和为一。每国填劳动与资本，numeraire 选产品。candidate 含 prices、countries，另看 autarky、comparison 的适用口径。
trade.melitz 使用对称伙伴，partners 为正整数，sigma>1，Pareto 的 shape>sigma-1，冰山成本不小于一。candidate 按 baseline、policy、comparison 分列。
trade.compute_data 需两个国家，numeraire 填工资计价国的 id。每国都要给出技术、数据、替代弹性、贸易成本和许可参数。candidate 按 countries 索引，另有 open、restricted、duty_free。
varieties.dixit_stiglitz 由 parameters 给出劳动、品种消费份额、替代弹性及成本。entry_fee 和 compliance_labor 分开声明。candidate 中可查 varieties、output_per_firm、price、income、profit_per_firm、W。
""",
    "syntax/policy.md": """
# 数据、算力、分配和自动化
data_compute.xie_wei_li_2026 的 parameters 中 eta1、eta2 在 (0,1)，gamma>1，theta 在 [0,1]，phi 非负，N、chi_s、chi_c 严格正。缺省参数会采用引擎默认，须核对题意。
s 按 market、planner 分开。核验用 call_tool("verify_data_compute", {"model":m,"regime":name,"candidate":s[name]})，name 为其中一个名称，内置检查按 s["checks"][name] 索引。
以下三类的 base 都是完整数据算力模型，示例包含嵌套输入。候选看 s["candidate"]。
policy.innovation_compute 需 rate 和完整 assumptions，sharing 可用 higher_quantity 或 closer_to_planner。先核对指定比较基准和融资。
policy.instrument_mix 按对象区分三项 subsidies、数据收入税、家庭数据权利、创新容量和公共租金份额。留意容量分支和切换附近的精度。
policy.households 的 population、labor_share、profit_share、tax_share 各自跨户加总为一。组别 phi 严格正。核对求解状态与候选数。
automation.tasks 单列 parameters、baseline、policy 和一至三项 tasks。每项命名并填需求截距、斜率、人工劳动、AI 算力及许可用量。s 含 candidate、baseline、capacity_only、rights_only。区分劳动报酬、租金与许可证收入。
""",
}

_CHECKS = {
    "checks/independent.md": """
# 独立核验的交付边界
保留引擎的原始状态、候选和完整记录。另从题意与声明原始量出发，独立写明要回代的方程、可行性、时点、单位、误差度量和判定范围。直接重复引擎调用、读取 checks 或只重放 record 都不能代替独立算法。
核验可指出冲突或否决候选。不要另写替代求解器、改动原状态或用核验值覆盖原解。说明哪些断言来自哪些检查，区分数值残差、经济假设和证明的范围。
求解交付时，程序输出的唯一 JSON 除 values、claims、record 还含 independent（非空核验结果字典）和 lean_request。独立核验依据写在交付字段 independent_method，适用范围或不适用理由写入 lean_scope。证书请求见 checks/lean.md。
""",
    "checks/lean.md": """
# Lean 证书接口
只在工具清单明确提供 lean(request_json) 时调用。request_json 是 json.dumps(request) 生成的字符串。程序交付时 lean_request 必须是同一请求的字典，非字符串。没有适用模板则为 null 并交代理由。
请求为 {"model":m}，转移模板另加 "transfer":t。须与 record["arguments"] 中的模型和转移参数逐项一致。交换用带完整金额的 counterfactual 记录。使用证书接口时先在声明中省去 source、market_sources 等自由注释，只传输入数据，不传程序、命令、证明源码或路径。
由外部协调员在可信环境独立运行内核，留存定理、实例绑定、公理与日志。未执行时不可宣称通过。
模板范围按声明和附加条件核查，具体前提以实际绑定为准。
exchange.cobb_douglas 仅两户两商品的可行计价物转移。EconSpec.certify。
static.competitive 仅单户单厂两商品、无容量界的 sqrt、产品计价、只消费产品且全额分红，正要素禀赋须为有理数平方。EconSpec.Production.certify。
data_compute.xie_wei_li_2026 要求 phi 为零及技术与内点前提。EconSpec.DataCompute.zero_privacy。
policy.instrument_mix 要求有限且约束生效的创新容量、正租金并远离切换点。EconSpec.InstrumentMix.raise_subsidy。
growth.knowledge_compute 的 sigma 约分后分子、分母均 ≤64。EconSpec.KnowledgeGrowth.certify。
olg.diamond 涉及有理输入与代际条件。EconSpec.Pension.old_equivalent。
条件定理只覆盖明确绑定的命题。未绑定的参数、数值根、其他时期与福利外推仍需另作核验。
""",
}

_INDEX = """# EconSpec 离线语法
commands.md 调用、记录、重放、错误与字节上限。常用入口为 call_tool("export_experiment", {"model":m})。
syntax/ 下按主题查 .md 页
system 自定义主体与表达式，dynamic 跨期，optimization 单主体及产能，exchange 交换与转移，comparison 比较与网格，production 生产网络与气候，growth 增长及宏观，trade 贸易与品种，policy 数据与自动化。
下列各行依次为示例短名、模型 kind、检索词、内置检查命令。读取 examples/短名.json 获取完整合成输入。仅示意语法，参数、假设和判断均须以当前任务为准。
"""


def _canonical(value):
    return json.dumps(
        value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False
    ).encode("utf-8")


def manual_manifest(documents):
    """List the byte length and digest of every supplied UTF-8 text in path order."""
    entries = []
    for path, text in sorted(documents.items()):
        data = text.encode("utf-8")
        entries.append(
            {"path": path, "bytes": len(data), "sha256": hashlib.sha256(data).hexdigest()}
        )
    return {"schema": "econspec.trial.manual.v1", "files": entries}


def manual_digest(documents):
    """Recompute the manifest hash for the precise text delivered to a session."""
    return hashlib.sha256(_canonical(manual_manifest(documents))).hexdigest()


def build_manual(arm):
    """Return a fresh {relative POSIX path: text} mapping and canonical manifest SHA-256."""
    if arm not in ("A", "B", "C"):
        raise ValueError("Expected arm A, B or C")
    documents = {}
    if arm != "A":
        lines = [_INDEX.rstrip()]
        for stem, (terms, verifier, declaration) in _EXAMPLES.items():
            text = declaration.replace("@data", _DATA.strip()).replace("@network", _NETWORK.strip())
            model = json.loads(text)
            lines.append(f"{stem} {model['kind']} {terms} verify_{verifier}")
            documents[f"examples/{stem}.json"] = text.strip() + "\n"
        documents["index.md"] = "\n".join(lines) + "\n"
        documents.update({path: text.strip() + "\n" for path, text in _PAGES.items()})
    if arm == "C":
        documents.update({path: text.strip() + "\n" for path, text in _CHECKS.items()})
    return documents, manual_digest(documents)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("arm", choices=("A", "B", "C"))
    args = parser.parse_args()
    documents, sha256 = build_manual(args.arm)
    print(
        json.dumps(
            {"arm": args.arm, "manifest": manual_manifest(documents), "manifest_sha256": sha256},
            ensure_ascii=False,
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
