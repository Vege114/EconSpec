import {$, download, el, fmt, percent, post, signed, write} from "./lab.js";

const filters = [...$("filters").querySelectorAll("select")];
const narrow = matchMedia("(max-width:800px)");
const pretty = data => JSON.stringify(data, null, 2);
let searchJob, detailJob, runJob, replayJob, debounce;
let labels, selection, record, currentId = "";

function message(id, text = "") {
  write($(id), text).hidden = !text;
}
function errorText(error) {
  return error.detail ? error.message : "请确认本机服务仍在运行，再试一次。";
}

// Search, selection and execution are separate operations. Editing an upstream
// choice immediately retires the whole downstream chain, including downloads.
function clearRun() {
  runJob?.abort();
  replayJob?.abort();
  record = null;
  $("execute").disabled = $("replay").disabled = false;
  $("outcome").hidden = true;
  $("output").open = false;
  for (const id of ["result-json", "running", "replay-status"]) write($(id), "");
  message("run-error");
}
function clearDetail() {
  clearRun();
  detailJob?.abort();
  selection = null;
  $("detail").hidden = true;
  $("input").open = false;
  for (const id of ["reading", "identifier", "copied"]) write($(id), "");
  message("read-error");
}
function setHash(id) {
  history.replaceState(null, "", location.pathname + location.search + (id ? "#" + id : ""));
}
function describeFilters() {
  const active = filters.filter(field => field.value).length;
  const verb = $("toggle").getAttribute("aria-expanded") === "true" ? "收起" : "展开";
  write($("toggle"), verb + "筛选条件" + (active ? " · 已选 " + active + " 项" : ""));
}
function populateFilters(data, unfiltered) {
  labels = {};
  for (const field of filters) {
    const value = field.value;
    const entries = data.facets[field.id];
    labels[field.id] = Object.fromEntries(entries.map(entry => [entry.value, entry.label]));
    // Counts are intersections, so alternatives within an active filter all
    // have zero hits. Show counts only on dimensions still open to refinement.
    const choices = entries.map(item => new Option(item.label + (value ? "" : " · " + item.count), item.value));
    field.replaceChildren(new Option("全部", ""), ...choices);
    field.value = value;
    field.title = labels[field.id][value] || "全部";
    field.classList.toggle("active", Boolean(value));
  }
  $("filters").disabled = false;
  describeFilters();
  if (unfiltered) {
    write($("overview"), data.facets.category.map(item => item.label + " " + item.count).join("　·　"));
  } else if (!$("overview").textContent) {
    write($("overview"), "全库 " + data.total + " 个案例");
  }
}
// Read assumptions from the very same bundled input that the user downloads.
function settings(example) {
  const model = example.model || example;
  const facts = [];
  const describe = (key, value) => {
    if (value != null && typeof value !== "object") facts.push(key + " " + value);
  };
  if (Array.isArray(model.countries)) describe("经济体", model.countries.map(c => c.id).join("、"));
  if (Array.isArray(model.goods)) describe("商品", model.goods.map(g => g.id || g).join("、"));
  describe("计价基准", model.numeraire);
  if (model.households?.length) describe("家庭组数", model.households.length);
  if (model.firms?.length) describe("企业数", model.firms.length);
  if (model.agents?.length) describe("主体数", model.agents.length);
  if (model.variables?.length) describe("变量", model.variables.map(v => v.id).join("、"));
  if (model.constraints?.length) describe("约束", model.constraints.map(c => c.id).join("、"));
  if (example.transfer) {
    const t = example.transfer;
    describe("转移", t.from + " → " + t.to + " " + (t.amount ?? "") + " " + t.good);
  }
  const scan = example.parameter || example.domain?.parameter;
  const axes = example.axes?.map(axis => axis.parameter) || [];
  if (axes.length) describe("扫描维度", axes.join("、"));
  if (example.policies) describe("备选政策数", example.policies.length);
  if (example.periods) describe("展示期数", example.periods);
  if (example.productivity?.length) describe("决策期数", example.productivity.length);
  if (example.policy?.timing) {
    describe("政策时序",example.policy.timing);
    describe("创新补贴率",example.policy.rate);
    describe("延迟期数",example.policy.delay);
    describe("有限补贴期数",example.policy.duration);
  }
  if (example.capacities) describe("容量情景数", example.capacities.length);
  const budget = {gross:"总额预算", net:"净额预算"}[example.budget_basis] || "预算";
  describe(budget, example.budget);
  if (example.focus_rate != null) describe("关注补贴率", percent(example.focus_rate));
  else if (example.rate != null) describe("补贴率", percent(example.rate));
  if (example.domain?.upper != null && example.perturbations) {
    describe("补贴率范围", percent(example.domain.lower) + " 至 " + percent(example.domain.upper));
    describe("扰动情景数", example.perturbations.length);
  }
  if (example.upper != null) describe("税率上界", percent(example.upper));
  describe("扫描参数", scan);
  const parameters = example.scenario?.settings || model.parameters || model.subsidies || model.base?.parameters;
  for (const [key, val] of Object.entries(parameters || {})) {
    if (key !== scan && !axes.includes(key)) describe(key, val?.value ?? val);
  }
  if (example.scenario && !facts.length) facts.push("使用该拓展的默认参数");
  return facts.join("，");
}
function list(data) {
  write($("count"), data.count + " 个案例");
  $("entries").replaceChildren(...data.items.map(item => {
    const button = el("button", null, "entry");
    button.setAttribute("role", "option");
    button.setAttribute("aria-selected", "false");
    button.dataset.id = item.id;
    button.tabIndex = -1;
    const caption = [labels.category[item.category], labels.solver[item.solver]];
    if (item.proof === "lean") caption.push("Lean 源码");
    button.append(el("b", item.title), el("span", caption.join(" · "), "fine"));
    button.addEventListener("click", () => select(item.id, {show: true}));
    return button;
  }));
}
function moveToDetail() {
  if (narrow.matches) {
    $("detail").focus({preventScroll: true});
    $("detail").scrollIntoView({block: "start"});
  }
}
async function select(id, {show = false, focus = false} = {}) {
  const entries = $("entries");
  const buttons = [...entries.children];
  const index = buttons.findIndex(button => button.dataset.id === id);
  message("error");
  if (index < 0) {
    message("error", "链接中的案例不在本机模型库中，请从列表重新选择。");
    buttons[0].tabIndex = 0;
    write($("position"), "请选择");
    currentId = "";
    return;
  }
  buttons.forEach((button, i) => {
    button.setAttribute("aria-selected", String(i === index));
    button.tabIndex = i === index ? 0 : -1;
  });
  const button = buttons[index];
  write($("position"), "第 " + (index + 1) + " 项");
  const box = entries.getBoundingClientRect();
  const target = button.getBoundingClientRect();
  if (target.top < box.top || target.bottom > box.bottom) {
    entries.scrollTop += target.top - box.top - 4;
  }
  if (focus) button.focus({preventScroll: true});
  if (selection && currentId === id) {
    if (show) moveToDetail();
    return;
  }
  clearDetail();
  currentId = id;
  setHash(id);
  const job = detailJob = new AbortController();
  write($("reading"), "正在读取示例…");
  try {
    const {data} = await post("search_library", {id}, job.signal);
    if (job.signal.aborted) return;
    const item = data.items[0];
    if (item?.id !== id || data.example == null || data.arguments == null) {
      throw new Error("missing example");
    }
    write($("type"), labels.category[item.category]);
    write($("identifier"), id);
    write($("title"), item.title);
    write($("summary"), item.summary);
    $("tags").replaceChildren(...item.mechanisms.map(key => {
      const tag = el("button", labels.mechanism[key]);
      tag.title = "查看所有涉及「" + tag.textContent + "」的案例";
      tag.addEventListener("click", () => preset("", key));
      return tag;
    }));
    const url = item.web ? new URL(item.web, location.origin) : null;
    $("web").hidden = url?.origin !== location.origin;
    if (!$("web").hidden) $("web").href = item.web;
    const facts = settings(data.example);
    $("settings-row").hidden = !facts;
    write($("settings"), facts);
    write($("paper-label"), labels.paper[item.paper]);
    write($("source"), item.source);
    write($("method"), labels.solver[item.solver]);
    message("kind", item.kind);
    write($("numeric"), item.numeric_scope);
    write($("proof-label"), labels.proof[item.proof]).classList.toggle("none", item.proof !== "lean");
    message("lean", item.proof === "lean" ? item.lean_scope : "");
    $("proof-note").hidden = item.proof !== "lean";
    write($("file"), item.example_file);
    write($("example-json"), pretty(data.example));
    write($("command"), item.command);
    write($("tool"), item.mcp);
    write($("arguments-json"), pretty(data.arguments));
    write($("docs"), item.docs);
    selection = {item, example: data.example, args: data.arguments};
    $("detail").hidden = false;
    if (show) moveToDetail();
  } catch (error) {
    if (!job.signal.aborted) message("read-error", "读取示例失败。" + errorText(error) + " 可重新点选案例。");
  } finally {
    if (!job.signal.aborted) write($("reading"), "");
  }
}

function prepareSearch() {
  clearTimeout(debounce);
  searchJob?.abort();
  clearDetail();
  message("error");
  $("browser").hidden = $("empty").hidden = true;
  $("entries").replaceChildren();
  write($("searching"), "正在检索模型库…");
}
async function search(linkId = "") {
  prepareSearch();
  const job = searchJob = new AbortController();
  const spec = {};
  if ($("query").value.trim()) spec.query = $("query").value.trim();
  for (const field of filters) {
    if (field.value) spec[field.id] = field.value;
  }
  try {
    const {data} = await post("search_library", spec, job.signal);
    if (job.signal.aborted) return;
    populateFilters(data, !Object.keys(spec).length);
    if (!data.count) {
      $("empty").hidden = false;
      currentId = "";
      setHash("");
      return;
    }
    list(data);
    $("browser").hidden = false;
    const preferred = data.items.find(item => item.id === currentId);
    select(linkId || preferred?.id || data.items[0].id);
  } catch (error) {
    if (!job.signal.aborted) message("error", "检索失败。" + errorText(error));
  } finally {
    if (!job.signal.aborted) write($("searching"), "");
  }
}
function preset(query = "", mechanism = "", linkId = "") {
  $("query").value = query;
  for (const field of filters) field.value = field.id === "mechanism" ? mechanism : "";
  search(linkId);
}
$("finder").addEventListener("submit", event => {
  event.preventDefault();
  search();
});
$("query").addEventListener("input", event => {
  currentId = "";
  prepareSearch();
  if (!event.isComposing) debounce = setTimeout(search, 180);
});
$("query").addEventListener("compositionend", () => {
  clearTimeout(debounce);
  debounce = setTimeout(search, 180);
});
for (const field of filters) field.addEventListener("change", () => search());
$("toggle").addEventListener("click", () => {
  const open = $("toggle").getAttribute("aria-expanded") === "true";
  $("toggle").setAttribute("aria-expanded", String(!open));
  describeFilters();
});
for (const button of document.querySelectorAll("#finder .topics button")) {
  button.addEventListener("click", () => {
    currentId = "";
    preset(button.textContent);
  });
}
for (const id of ["reset", "show-all"]) {
  $(id).addEventListener("click", () => {
    currentId = "";
    preset();
    $("query").focus();
  });
}
$("entries").addEventListener("keydown", event => {
  const buttons = [...$("entries").children];
  const index = buttons.indexOf(event.target);
  const target = {ArrowUp:index-1, ArrowDown:index+1, Home:0, End:buttons.length-1}[event.key];
  if (typeof target !== "number") return;
  event.preventDefault();
  select(buttons[Math.max(0, Math.min(buttons.length - 1, target))].dataset.id, {focus:true});
});
$("back").addEventListener("click", () => {
  $("entries").querySelector('[aria-selected="true"]').focus({preventScroll:true});
  $("results").scrollIntoView({block:"start"});
});
$("copy-link").addEventListener("click", async () => {
  const selected = selection;
  const url = location.href;
  let response = "已复制案例链接";
  try { await navigator.clipboard.writeText(url); }
  catch { response = "请手动复制 " + url; }
  if (selection === selected) write($("copied"), response);
});
$("example-download").addEventListener("click", () => {
  if (selection) download(pretty(selection.example), currentId + ".json");
});
$("arguments-download").addEventListener("click", () => {
  if (selection) download(pretty(selection.args), currentId + "-arguments.json");
});

// Keep evidence levels separate. Successful transport alone says nothing
// about optimality, uniqueness, a finite grid or a generated Lean source.
function view(status, text, metrics, caution = false) {
  return {status, text, metrics, caution};
}
const mapValues = (obj, fn) => Object.fromEntries(Object.entries(obj).map(([k,v]) => [k, fn(v)]));
const amounts = obj => mapValues(obj, value => typeof value === "string" ? value : fmt(value));

function ratio(value) {
  const [numerator, denominator = 1] = String(value).split("/");
  return Number(numerator) / Number(denominator);
}

function solution(id, r) {
  const c = r.candidate, d = r.comparison;
  if (r.converged === false || r.candidate === null) {
    return view("未确定单个解", "请查看求解器报告和约束。", {"状态":r.status}, true);
  }
  if (r.checks?.valid === false) {
    return view("核验未通过", "请查看完整结果中的约束与残差。", {"状态":r.status}, true);
  }
  if (r.prices && r.checks?.valid) {
    const exact = !r.arithmetic || r.arithmetic === "exact";
    return view(exact ? "精确均衡已核验" : "均衡已核验", "按示例计价物归一化后的均衡价格。", amounts(r.prices));
  }
  if (r.market && r.planner) {
    const valid = r.checks.market.valid && r.checks.planner.valid;
    return view(valid ? "两种配置已核验" : "有配置未通过核验", "福利差为规划者配置减市场配置。", {
      "市场共享量":fmt(r.market.d), "规划者共享量":fmt(r.planner.d), "福利差":signed(r.planner_minus_market.W)
    }, !valid);
  }
  if (!r.checks?.valid) return view("待核验", "请查看本次结果。", {"状态":r.status}, true);
  if (c.values) {
    const optimal = r.status === "optimal" && r.checks.concavity_sufficient;
    const evidence = r.checks.optimality?.agents?.map(a =>
      a.agent + " " + ({sufficient_if_exact:"满足条件性充分性检验",profitable_deviation:"存在改善选择",unresolved:"最优性未判定"}[a.status] || a.status)
    ).join("，");
    return optimal
      ? view("数值最优解", "可行性、最优条件与凹性充分条件通过核验。", amounts(c.values))
      : view("候选点已核验", "一阶条件与约束在容差内成立。全局最优性尚未证明。" + (evidence || ""), amounts(c.values), true);
  }
  const status = "均衡已核验";
  switch (id) {
    case "dynamic_ramsey":
    case "fiscal_growth":
    case "rbc": {
      const first = c.nodes[0].values;
      const metrics = {"可达历史":c.nodes.length, "初期消费":fmt(first.c), "初期投资":fmt(first.investment)};
      if (id==="rbc") metrics["初期工时"]=fmt(first.hours);
      if (id==="fiscal_growth") metrics["初期工资"]=fmt(first.w);
      return view("跨期候选已核验","各期欧拉方程、状态继承和市场通过数值核验。尚未证明全局最优。",metrics,true);
    }
    case "aiyagari":
      return view("两组稳态分布已核验","在给定资产网格上求解。分位数和借款比例受网格精度影响。",
        {"原负债家庭":percent(c.baseline.debt_share),"新负债家庭":percent(c.policy.debt_share),
         "原利率":percent(c.baseline.interest),"新利率":percent(c.policy.interest),
         "原资产中位数":fmt(c.baseline.p50),"新资产中位数":fmt(c.policy.p50)});
    case "climate": {
      const a = c.baseline.static, b = c.policy.static;
      return view("碳税和分红已核验", "先比较单期排放和返还，再检查资本及大气碳存量改变后的路径。",
        {"零税排放":fmt(a.total_emissions),"征税后排放":fmt(b.total_emissions),
         "税收":fmt(b.tax_revenue),"返还":fmt(b.total_rebates),
         "累计排放变化":signed(c.comparison.transition.delta_cumulative_emissions)});
    }
    case "solow": {
      const a = c.steady.baseline, b = c.steady.policy;
      return view("两组稳态已核验", "给定储蓄率比较正稳态。更高的资本存量未必提高消费。",
        {"基准资本":fmt(a.k_star),"反事实资本":fmt(b.k_star),
         "基准消费":fmt(a.c_star),"反事实消费":fmt(b.c_star),"黄金律资本":fmt(a.k_golden)});
    }
    case "romer":
      return view("三组平衡增长率已核验","无补贴市场和规划者按原文条件核对。研发工资补贴是项目新增实验。",
        {"市场增长率":percent(c.baseline.growth),"规划者增长率":percent(c.planner.growth),
         "补贴后增长率":percent(c.policy.growth)});
    case "melitz": {
      const a = c.baseline, b = c.policy;
      return view("两个稳态已核验", "每家企业的生产率不变。贸易成本改变了存活与出口的门槛。",
        {"原生存门槛":fmt(a.domestic_cutoff),"新生存门槛":fmt(b.domestic_cutoff),
         "原出口门槛":fmt(a.export_cutoff),"新出口门槛":fmt(b.export_cutoff),
         "福利变化":percent(c.comparison.welfare_gain)});
    }
    case "new_keynesian": {
      const a = c.baseline.path[0], b = c.policy.path[0];
      const bp = value => fmt(10000 * ratio(value)) + " bp";
      return view("两条脉冲响应已核验", "加息指利率规则的外生冲击。利率与通胀按当季基点计，产出缺口按百分比计。",
        {"基准利率":bp(a.nominal_rate),"调整后利率":bp(b.nominal_rate),
         "基准通胀":bp(a.inflation),"调整后通胀":bp(b.inflation),
         "基准产出缺口":percent(ratio(a.output_gap)),"调整后产出缺口":percent(ratio(b.output_gap))});
    }
    case "automation":
      return view("四种配置已核验", "劳动收入份额随产能与许可费归属变化。表中最后一项同时改变这两个条件。",
        {"基准份额":percent(ratio(r.baseline.labor_share)),"只扩容":percent(ratio(r.capacity_only.labor_share)),
         "只改收益权":percent(ratio(r.rights_only.labor_share)),"两项同时改变":percent(ratio(c.labor_share))});
    case "knowledge_growth":
      return view(status, "长期增长率由恒定政策下的尾部决定，知识水平还取决于此前的投资。",
        {"首期消费":fmt(c.path[0].consumption),"尾期起点":c.tail.start,"长期增长率":percent(c.long_run_growth),"终身效用":fmt(c.W)});
    case "generations":
      return view(status, "分别列出初期退休者、改革当期出生者以及两种稳态代表代的消费等价变化。",
        {"初期退休者":percent(c.comparison.initial_old.consumption_equivalent),
         "第 0 期出生":percent(c.comparison.cohorts[0].consumption_equivalent),"稳态":percent(c.comparison.steady.consumption_equivalent)});
    case "ramsey":
      return view(status, "完整生产率路径在第 0 期公布，期末资本由遗赠偏好决定。",
        {"期数":r.periods,"首期消费":fmt(c.consumption[0]),"期末资本":fmt(c.capital.at(-1)),"效用变化":signed(d.delta_W)});
    case "capacity":
      return view(status, r.capacity_binding ? "企业达到产能上限。" : "企业尚有剩余产能。",
        {"劳动":fmt(c.labor), "工资":fmt(c.wage), "影子价格":fmt(c.shadow)});
    case "innovation_policy":
      return view(status, "政府以定额税支付创新算力补贴。",
        {"补贴率":percent(c.rate), "补贴支出":fmt(c.subsidy), "共享量":fmt(c.d), "福利":fmt(c.W)});
    case "instrument_mix":
      return view(status, "同制度参照仅撤销补贴，共同参照撤销整套政策。",
        {"同制度福利差":signed(d.vs_baseline.delta_W), "共同参照福利差":signed(d.vs_neutral.delta_W), "共享量":fmt(c.d)});
    case "households":
      return view(status, "与无补贴相比，两组家庭各自的福利变化如下。",
        {"总福利差":signed(d.delta_W), ...mapValues(d.households, h => signed(h.delta_W))});
    case "factor_trade":
      return view(status, "与封闭经济相比，两国实际收入的变化率如下。",
        mapValues(d.countries, country => fmt(country.real_gain_percent) + "%"));
    case "production_network":
      return view(status, "投入产出网络中的要素与产品价格。", amounts(c.prices));
    case "compute_trade":
      return view(status, "当前配置减开放参照，两国各自的福利变化如下。",
        mapValues(d.vs_open, country => signed(country.delta_W)));
    case "varieties":
      return view(status, "不同进入规则下的连续品种规模。",
        {"当前政策":fmt(c.varieties), "合规劳动":fmt(r.labor_barrier.varieties), "规划者":fmt(r.planner.varieties)});
    default:
      return view("通过核验", "查看完整结果中的候选与残差。", {"残差":fmt(r.checks.residual)});
  }
}

function experiment(item, r) {
  const s = r.summary;
  switch (item.mcp) {
    case "solve_equilibrium":
      return solution(item.id, r);
    case "run_research":
    case "scan_regions":
      return view("有限网格", r.focus_answer?.text || "统计只覆盖给定网格，不能外推到相邻区域。",
        {"全网格样本":s.attempted, "已核验":s.verified, "同时改善":s.joint_improvements, "未求解":s.unsolved});
    case "estimate_moments":
      return view("估计与留出检验已复算", "收入和资本账户不足以同时识别价格加成和生产弹性。政策结论取决于额外假设。",
        {"资本弹性":fmt(r.estimate.parameters.alpha),
         "年折旧率":percent(r.estimate.parameters.annual_depreciation),
         "留出劳动份额均方根误差":percent(r.validation.holdout_errors.labor_share.rmse),
         "稳态排序反转情景数":r.policy.reversals_vs_estimated.steady.length});
    case "choose_policy":
      return view("补贴率候选", "以相同预算比较主设定与最差情景。连续区间的全局最优性尚未证明。",
        {"主设定":percent(r.nominal.candidate?.rate), "稳健选择":percent(r.robust.candidate?.rate), "预算":fmt(r.budget)});
    case "compare_portfolio":
      return view("有限方案排序", "在满足预算的方案中，按各情景相对共同参照的最小福利增量排序。",
        {"符合条件":s.eligible, "排名第一":r.recommendation?.policy, "最差福利差":signed(r.recommendation?.score)});
    case "finance_policy":
      return view("平衡预算候选", "按税率范围搜索平衡预算的税率，未证明全局唯一。",
        {"税率曲线":s.schedules, "已定位":s.located, "未决":s.unresolved, "排序逆转":s.reversals.length});
    case "test_proposition":
      return view(({counterexample:"找到反例", witness:"找到例证"})[r.status] || "网格检验",
        "只按给定的参数范围与精度检验命题。",
        {"参数":r.parameter, "对应取值":r.witness?.value, "尝试次数":r.attempts});
    case "scan_data_compute":
      return view("比较静态", "比较首尾两个取值下的市场共享量。",
        {"参数":r.parameter, "样本数":r.points.length, "首点":fmt(r.points[0].market.d), "末点":fmt(r.points.at(-1).market.d)});
    case "certify_box":
      return view(r.status === "complete" ? "全部区间有结论" : "仍有未决区间",
        "各区域独立分析，子区间大小不等。查看完整结果里的福利界和共享变化界。",
        {"区域":r.counts.regions,"子区间":r.counts.leaves,"同时改善":r.counts.joint_improvement,
          "未同时改善":r.counts.joint_failure,"未决":r.counts.undetermined},r.status !== "complete");
    case "export_cover":
      return view("证书未核验", "已生成 Lean 源码。请单独运行 Lean 检查覆盖和条件推理，局部经济估计需要另行核对。",
        {"子区间":r.verification.leaves, "定理":r.theorem, "工具链":r.toolchain}, true);
    case "export_certificate":
      return view("证书未核验", "已生成绑定该实例的 Lean 源码。要确认通过，请单独运行 Lean。",
        {"定理":r.theorem, "工具链":r.toolchain}, true);
    case "solve_extension":
      if (r.production || r.compute) {
        return view("候选分支", "列出各分支的福利值。请结合价格与分支条件核验后使用。",
          mapValues(r, branch => fmt(branch.W)), true);
      }
      return view("拓展算例", "结果限于示例的参数和计算口径。",
        {"共享量":fmt(r.d), "算力":fmt(r.K_c), "消费":fmt(r.c),
          ...(r.growth_rate != null ? {"增长率":percent(r.growth_rate)} : {"福利":fmt(r.W)})});
    case "reproduce_paper":
      return view("论文对照", "各表的匹配项数与总项数。A1_inferred 使用推断口径。",
        mapValues(r.tables, table => table.matched + " / " + table.total), true);
    case "run_trials":
      return view("试验复算", "六道题各做两轮。A 直接编程，B 声明建模，C 加入独立检查及适用的 Lean 证明。以下是首次提交通过数。小样本无法证明方法孰优。",
        mapValues(r.arms, a => a.first_pass + " / " + a.tasks));
    case "run_benchmarks":
      return view("程序对照", "此处只统计程序间比较。与论文的差异见完整结果中的 published。",
        {"比较数":r.comparison_count, "通过":r.passed_comparisons});
    case "counterfactual":
      return view("转移前后", "转移后的价格减转移前的价格。", amounts(r.price_changes));
    case "audit_branches":
      return view("分支核验", "逐项检查各候选的价格、等式与适用条件。",
        mapValues(r.branches, b => ({passed_checks:"通过", rejected:"未通过"})[b.status] || b.status));
    case "comparative_statics":
      return view("比较静态", "最后一个转移量对应的价格变化。",
        {"转移量":r.points.at(-1).amount, ...amounts(r.points.at(-1).price_changes)});
    case "search_counterexample":
      return view(r.status === "counterexample" ? "找到反例" : "有限网格",
        "价格不变或下降都违背严格上涨的命题。", {"已检查":r.checked, "违背命题":r.violations, "价格下降":r.directions.decreases});
    default:
      return view("计算结束", "完整结果与复算记录可供核对。", {"工具":item.mcp});
  }
}

function renderOutcome(summary) {
  write($("run-status"), summary.status).classList.toggle("caution", summary.caution);
  write($("takeaway"), summary.text);
  $("metrics").replaceChildren(...Object.entries(summary.metrics).map(([k,v]) => {
    const pair = el("div");
    pair.append(el("dt", k), el("dd", v ?? "—"));
    return pair;
  }));
  $("outcome").classList.toggle("caution", summary.caution);
  $("outcome").hidden = false;
}

$("execute").addEventListener("click", async () => {
  if (!selection) return;
  clearRun();
  const job = runJob = new AbortController();
  $("execute").disabled = true;
  write($("running"), "正在本机计算示例…");
  try {
    const response = await post("export_library", {id:currentId}, job.signal);
    if (job.signal.aborted) return;
    const {tool, result} = response.data;
    if (tool !== selection.item.mcp || result == null) throw new Error("unexpected record");
    renderOutcome(experiment(selection.item, result));
    record = response;
  } catch (error) {
    if (!job.signal.aborted) message("run-error", "运行失败。" + errorText(error));
  } finally {
    if (!job.signal.aborted) {
      $("execute").disabled = false;
      write($("running"), "");
    }
  }
});
$("output").addEventListener("toggle", () => {
  if (record && $("output").open) write($("result-json"), pretty(record.data.result));
});
$("record-download").addEventListener("click", () => {
  if (record) download(record.raw, currentId + "-run.json");
});
$("replay").addEventListener("click", async () => {
  if (!record) return;
  const job = replayJob = new AbortController();
  $("replay").disabled = true;
  write($("replay-status"), "正在重新计算…");
  try {
    const {data} = await post("replay_experiment", '{"record":' + record.raw + '}', job.signal);
    if (!job.signal.aborted) write($("replay-status"), data.status === "reproduced" ? "复算结果一致" : "未能复现");
  } catch (error) {
    if (!job.signal.aborted) write($("replay-status"), "复算失败。" + errorText(error));
  } finally {
    if (!job.signal.aborted) $("replay").disabled = false;
  }
});
function openLink() {
  currentId = "";
  preset("", "", location.hash.slice(1));
}
window.addEventListener("hashchange", openLink);
openLink();
