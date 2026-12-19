import {$, download, el, fmt, load, post, row, svg, write} from "/lab.js";

const growth = "knowledge_growth", ramsey = "ramsey", olg = "generations";
const timing = {
  announced_temporary:"预告后限期补贴", temporary:"立即限期补贴",
  announced:"预告后永久补贴", permanent:"立即永久补贴"
};
const cases = {candidate:"主设定", baseline:"无补贴", temporary:"立即限期", announced:"预告后永久",
  permanent:"立即永久", corrective:"校正补贴"};
const fields = {
  alpha:"资本产出弹性 α", beta:"贴现因子 β", delta:"折旧率 δ", depreciation:"折旧率 δ",
  sigma:"效用曲率 σ", initial_capital:"初始资本", bequest_weight:"终端资本效用权重",
  initial_knowledge:"初始知识", innovation_efficiency:"研发效率", productivity:"生产率",
  baseline_tax:"基准缴费率", payroll_tax:"改革后缴费率", population_growth:"人口增长率",
  timing:"补贴安排", rate:"补贴率", delay:"延迟期数", duration:"持续期数",
  periods:"展示期数", horizon:"总期数", start:"变化起始期", base:"基准生产率", shock:"变化后生产率"
};
const titles = {
  consumption:"消费", knowledge:"期初知识", innovation_compute:"研发算力投入", new_knowledge:"新增知识",
  capital:"期初资本", output:"产出", investment:"投资", saving_rate:"储蓄率", wage:"工资",
  rental:"租金", gross_return:"回报倍数", asset_price:"专利价格", rate:"补贴率",
  tax:"定额税", subsidy:"补贴支出", utility:"当期效用", continuation:"从本期起的效用",
  productivity:"生产率", next_capital:"下期资本", W:"本代终身效用", saving:"年轻时储蓄",
  contribution:"个人缴费", benefit:"当期养老金", young_consumption:"年轻时消费", old_consumption:"当期老人消费",
  retirement_consumption:"本代退休时消费", gross_investment:"总投资", net_investment:"净投资",
  consumption_equivalent:"本代消费等价变化", workers:"劳动人口", retirees:"退休人口"
};
const catalog = {
  [growth]: {
    title:"预告补贴与知识积累", verifier:"verify_knowledge_growth", docs:"knowledge-growth.md",
    setup:"政府在第 0 期公布创新算力补贴，家庭可以提前调整消费和投资。补贴由同期定额税支付，研发形成下一期可用的知识。",
    guide:"1/4 表示 25%。展示窗口为 2 至 80 期，需包含最后一次政策切换。延迟与持续期数也用于其他对照情景。",
    limits:"专利份额和贴现因子大于 0 且小于 1。折旧率在 0 与 1 之间，含端点。其余参数为正。可填小数或分数。",
    variation:"试试暂时停止研发", labels:{alpha:"专利份额 α"},
    primary:["timing","rate","delay","duration","periods"],
    secondary:["productivity","innovation_efficiency","alpha","beta","depreciation","sigma","initial_knowledge"],
    range:{delay:[0,79],duration:[1,79],periods:[2,80]},
    metrics:["innovation_compute","consumption","knowledge","output","new_knowledge","asset_price","gross_return","rate","subsidy","tax","wage","rental","utility","continuation"],
    extra:["knowledge","consumption","innovation_compute","asset_price","subsidy"]
  },
  [ramsey]: {
    title:"预见生产率变化与家庭储蓄", verifier:"verify_ramsey", docs:"ramsey.md",
    setup:"家庭从第 0 期起就知道未来各期的生产率。两种情景从相同资本出发，分别选择整个消费与储蓄路径，期末资本也可带来效用。",
    guide:"从第 0 期计数。变化后生产率填水平值，例如从 1 升到 1.1 就填 1.1。持续期结束后恢复基准生产率。",
    limits:"资本弹性取 0.01 至 0.99，效用曲率取 0.1 至 10，贴现因子严格介于 0 和 1。折旧率在 0 与 1 之间。终端权重可取零。可填小数或分数。",
    variation:"试试不留期末资本", primary:["horizon","start","duration","base","shock"],
    secondary:["initial_capital","alpha","beta","delta","sigma","bequest_weight"],
    range:{horizon:[1,512],start:[0,511],duration:[1,512]},
    metrics:["saving_rate","consumption","capital","next_capital","productivity","output","investment","gross_return","wage","rental"],
    extra:["productivity","capital","consumption","saving_rate","investment"]
  },
  [olg]: {
    title:"现收现付养老金与代际得失", verifier:"verify_olg", docs:"olg.md",
    setup:"每代人年轻时工作，下一期退休。两种制度从相同资本出发，自第 0 期起永久按工资比例缴费，当期收入全部发给当期老人。",
    guide:"1/4 表示工资的 25%。缴费率大于等于 0 且小于 1，人口增长率大于 −1。每期对应一个生命阶段，可展示 1 至 80 代。",
    limits:"生产率、初始资本和退休效用权重为正。折旧率在 0 与 1 之间，含端点。可填小数或分数。",
    variation:"试试代际得失反转", labels:{beta:"退休消费效用权重 β", periods:"展示代数"},
    primary:["payroll_tax","baseline_tax","population_growth","alpha","periods"],
    secondary:["productivity","beta","depreciation","initial_capital"],
    range:{periods:[1,80]},
    metrics:["consumption_equivalent","young_consumption","retirement_consumption","old_consumption","saving","capital","wage","benefit","contribution","W","gross_return","output","gross_investment","net_investment","workers","retirees"],
    extra:["young_consumption","retirement_consumption","saving","capital","benefit"]
  }
};
const errors = {
  invalid_parameter:"参数超出允许范围，请核对相应字段。", invalid_number:"请输入有限小数或分数，如 1/3。",
  invalid_rate:"补贴率大于等于 0 且小于 1。", invalid_period:"请检查期数是否为允许范围内的整数。",
  short_path:"请增加展示期数，使路径包含最后一次政策切换以及对照情景的切换日期。",
  nonpositive_consumption:"长期平衡增长所需的投资耗尽了可用产出，无法保留正消费。",
  divergent_welfare:"长期消费与贴现条件不能保证终身效用收敛。",
  invalid_horizon:"两条生产率路径需同长，各为 1 至 512 期。",
  no_convergence:"本次数值求解未收敛，不能据此判断没有解。",
  numeric_range:"所给数值超出可靠计算范围，请缩小冲击或检查边界附近的参数。",
  precision_loss:"当前计算精度会抹去参数差异。请调整数值。",
  verification_failed:"独立回代未通过，请检查模型输入。"
};
const pretty = value => JSON.stringify(value,null,2);
// A finite number can overflow when expressed as a percentage or multiplied
// by the chart padding. In that case shift the decimal exponent as text.
function scaled(value, digits, power=0, factor=1) {
  if (!value || !factor) return "0";
  const amount = value * factor * 10**power;
  if (Math.abs(amount) >= 1e-300 && Math.abs(amount) < 1e307) return fmt(amount,digits);
  const [base, exponent] = value.toExponential().split("e");
  const [coefficient, shift] = (Number(base)*factor).toExponential(digits-1).split("e");
  const order = Number(exponent) + Number(shift) + power;
  return Number(coefficient) + "e" + (order >= 0 ? "+" : "") + order;
}
const num = value => Number.isFinite(value) ? scaled(value,7) : "—";
const delta = value => !Number.isFinite(value) ? "—" : (value > 0 ? "+" : "") + num(value);
const pct = (value, signed = false) => !Number.isFinite(value) ? "—" :
  (signed && value > 0 ? "+" : "") + scaled(value,5,2) + "%";
const pp = value => !Number.isFinite(value) ? "—" : (value > 0 ? "+" : "") + scaled(value,5,2) + " 个百分点";
const level = (key,x) => key === "rate" || key === "saving_rate" ? pct(x) : key === "consumption_equivalent" ? pct(x,true) : num(x);
const change = (key,x) => key === "rate" || key === "saving_rate" ? pp(x) :
  key === "consumption_equivalent" ? pct(x,true) : delta(x);
const movement = x => x === 0 ? "未见变化" : (x > 0 ? "增加 " : "减少 ") + num(Math.abs(x));
function number(value) {
  const [n,d = 1] = String(value).split("/");
  return Number(n)/Number(d);
}
function policyLabel(rate, input, collision=false) {
  const label = pct(number(rate));
  // A rounded 100% would be outside the admissible domain. Keep the
  // original input when two different rates would also look identical.
  if (label === "100%" || collision) return String(input ?? rate);
  return typeof rate === "string" ? rate + "（约 " + label + "）" : label;
}
const cache = new Map(), drafts = new Map(), pageSize = 12;
let active, example, record, solution, model, path, baseline, labels, scenario, measure;
let date=0, currentPage=0, geometry, events, request, verification, playback, dirty=false;

function showError(error, id = "error") {
  let message = "请确认本机服务仍在运行，再试一次。";
  if (error.detail) {
    const {code, path} = error.detail;
    message = errors[code] ? path + " · " + errors[code] : error.message;
  }
  if (error.field) message = error.message;
  write($(id),message).hidden = false;
  if (id !== "error") return;
  const key = (error.field || error.detail?.path || "").split(".").at(-1).split("[")[0];
  const input = active === ramsey && $("manual").checked && key.endsWith("productivity") ? $(key) : $("p-"+key);
  if (input) {
    if ($("secondary").contains(input)) $("parameters").open = true;
    input.focus();
  }
}
function invalidate() {
  request?.abort();
  verification?.abort();
  playback?.abort();
  record = solution = model = path = baseline = geometry = null;
  $("outcome").hidden = $("exports").hidden = $("error").hidden = true;
  $("run").disabled = $("replay").disabled = false;
  $("raw-details").open = false;
  for (const id of ["raw","model-json","replay-status","audit-status"]) write($(id),"");
  dirty = true;
  write($("progress"),"设定已修改，请重新计算路径。");
}
function parameters(spec) {
  const values = {...spec.parameters};
  if (active === growth) Object.assign(values,spec.policy);
  if (active !== ramsey) values.periods = spec.periods;
  else {
    const baseline = spec.baseline_productivity;
    const start = spec.productivity.findIndex((v,i) => v !== baseline[i]);
    const end = spec.productivity.findIndex((v,i) => i > start && v === baseline[i]);
    Object.assign(values,{base:baseline[0], horizon:baseline.length, start:Math.max(0,start),
      duration:start < 0 ? 1 : (end < 0 ? baseline.length : end)-start,
      shock:spec.productivity[Math.max(0,start)]});
  }
  return values;
}
function makeInput(key,value) {
  const entry = catalog[active];
  const label = el("label", entry.labels?.[key] ?? fields[key]);
  const input = el(key === "timing" ? "select" : "input");
  if (key === "timing") input.append(...Object.entries(timing).map(([id,v]) => new Option(v,id)));
  else if (entry.range[key]) {
    input.type = "number";
    [input.min,input.max] = entry.range[key];
  } else {
    input.type = "text";
    input.autocomplete = "off";
  }
  input.id = "p-"+key;
  input.value = value;
  input.required = true;
  label.append(input);
  return label;
}
function get(key) {
  const field = $("p-"+key);
  return field.type === "number" ? field.valueAsNumber : field.value.trim();
}
function shockPaths() {
  const horizon = get("horizon"), first = get("start"), length = get("duration");
  if (first + length > horizon) {
    throw Object.assign(new Error("生产率变化超出总期数。请增加总期数，或调整开始日期与持续期数。"),{field:"duration"});
  }
  const initial = get("base"), shock = get("shock");
  return {baseline_productivity:Array(horizon).fill(initial),
    productivity:Array.from({length:horizon}, (_,i) => i >= first && i < first + length ? shock : initial)};
}
const tokens = id => $(id).value.trim().split(/[，,\s]+/).filter(Boolean);
function setManual(on) {
  $("manual").checked = on;
  $("sequences").hidden = !on;
  $("primary").hidden = on;
  $("controls").classList.toggle("manual",on);
  for (const field of $("primary").querySelectorAll("input,select")) field.disabled = on;
  for (const id of ["productivity","baseline_productivity"]) $(id).required = on;
}
$("manual").oninput = () => {
  const enabled = $("manual").checked;
  if (enabled && !$("productivity").value && !$("baseline_productivity").value) {
    let rows = example;
    try { rows = shockPaths(); } catch { /* Keep the bundled paths as an editable starting point. */ }
    for (const k of ["productivity","baseline_productivity"]) $(k).value = rows[k].join(", ");
  }
  setManual(enabled);
};
function readModel() {
  const spec = structuredClone(example);
  for (const key of Object.keys(spec.parameters)) spec.parameters[key] = get(key);
  if (active === growth) spec.policy = Object.fromEntries(["rate","duration","delay","timing"].map(k=>[k,get(k)]));
  if (active !== ramsey) spec.periods = get("periods");
  else Object.assign(spec, $("manual").checked ?
    {productivity:tokens("productivity"),baseline_productivity:tokens("baseline_productivity")} : shockPaths());
  return spec;
}
function remember() {
  if (!example || $("settings").hidden) return;
  const inputs = $("settings").querySelectorAll("input,select,textarea");
  drafts.set(active, {dirty, manual:$("manual").checked, open:$("parameters").open,
    values:Object.fromEntries([...inputs].map(field => [field.id,field.value]))});
}
function fill(variation=false, draft=null) {
  const entry = catalog[active];
  const values = parameters(example);
  if (variation) Object.assign(values,active === growth ?
    {productivity:"0.15",alpha:"0.2",beta:"0.95",depreciation:"0.05",sigma:"1.5"}
    : active === ramsey ? {bequest_weight:"0"} : {alpha:"1/5"});
  write($("model-title"),entry.title);
  write($("variation"),entry.variation);
  write($("setup"),entry.setup);
  write($("input-guide"),entry.guide);
  write($("limits"),entry.limits);
  for (const section of ["primary","secondary"]) {
    $(section).replaceChildren(...entry[section].map(key => makeInput(key,values[key])));
  }
  $("primary").className = active === growth ? "growth" : "";
  $("custom").hidden = active !== ramsey;
  $("settings").hidden = false;
  $("parameters").open = draft?.open ?? false;
  $("productivity").value = $("baseline_productivity").value = "";
  if (draft) for (const [id,value] of Object.entries(draft.values)) $(id).value = value;
  setManual(active === ramsey && !!draft?.manual);
  if (draft?.dirty) invalidate();
  else calculate();
}
async function openQuestion() {
  remember();
  invalidate();
  active = Object.hasOwn(catalog,location.hash.slice(1)) ? location.hash.slice(1) : growth;
  for (const a of $("questions").children) {
    if (a.hash === "#"+active) a.setAttribute("aria-current","page");
    else a.removeAttribute("aria-current");
  }
  $("settings").hidden = $("retry").hidden = true;
  example = null;
  write($("progress"),"正在读取示例…");
  const job = request = new AbortController();
  try {
    const input = cache.get(active) || await load("/"+active+".json",job.signal);
    if (job.signal.aborted) return;
    example = input;
    cache.set(active,input);
    fill(false,drafts.get(active));
  } catch (error) {
    if (job.signal.aborted) return;
    write($("progress"),"");
    showError(error);
    $("retry").hidden = false;
  }
}
async function calculate() {
  invalidate();
  const job = request = new AbortController();
  $("run").disabled = true;
  write($("progress"),"正在计算各情景，核对消费、资源与跨期条件…");
  try {
    const input = readModel();
    const response = await post("export_experiment",{model:input},job.signal);
    if (job.signal.aborted) return;
    const result = response.data.result.solution;
    if (!result.converged || !result.candidate || !result.checks?.valid || result.baseline_checks?.valid === false) {
      throw Object.assign(new Error("路径尚未通过核验，请调整设定后重试。"),{field:"model"});
    }
    record = response;
    model = record.data.arguments.model;
    solution = result;
    render();
    dirty = false;
    write($("progress"),"");
  } catch (error) {
    if (job.signal.aborted) return;
    invalidate();
    write($("progress"),"");
    showError(error);
  } finally {
    if (!job.signal.aborted) $("run").disabled = false;
  }
}
$("settings").oninput = invalidate;
$("settings").addEventListener("invalid", event => {
  if ($("secondary").contains(event.target)) $("parameters").open=true;
},true);
$("settings").onsubmit = event => { event.preventDefault(); calculate(); };
$("variation").onclick = () => fill(true);
$("reset").onclick = () => fill();
$("retry").onclick = openQuestion;
window.addEventListener("hashchange",openQuestion);

// These models compare different objects. The OLG candidate includes both
// tax regimes. The two growth models expose their comparison paths separately.
function factList(pairs) {
  $("facts").replaceChildren(...pairs.map(([label,value]) => {
    const block = el("div");
    block.append(el("span",label),el("b",value));
    return block;
  }));
}
function tableHead(id, cells) {
  const tr = el("tr");
  tr.append(...cells.map(name => el("th",name)));
  $(id).tHead.replaceChildren(tr);
}
function tableLink(label, fn) {
  const button = el("button",label,"text");
  button.type = "button";
  button.onclick = fn;
  return button;
}
function caseName(key) {
  return key === "corrective" ? cases[key] + " " + policyLabel(solution.corrective_rate) : cases[key];
}
function profile(p) {
  const first = p.path.findIndex(v => v.rate > 0);
  if (first < 0) return "无补贴";
  return p.tail.rate > 0 ? "第 " + first + " 期起永久" : "第 " + first + " 至 " + (p.tail.start-1) + " 期";
}
function growthSummary() {
  const c = solution.candidate, comp = solution.comparison.vs_baseline;
  const start = c.tail.start;
  write($("answer-title"),"主设定 · " + profile(c) + (c.path.some(x=>x.rate>0) ? "补贴" : ""));
  const idle = c.path.filter(x => x.branch === "idle");
  let text = comp ? "与无补贴相比，第 0 期消费" + movement(comp.delta_initial_consumption) +
    "，研发算力投入" + movement(comp.delta_initial_compute) + "。" : "无补贴对照不可用，以下只报告主设定。";
  if (comp && !c.tail.rate && start > 0) {
    text += "第 " + start + " 期补贴结束时，知识存量为 " + num(c.path[start].knowledge) +
      "，无补贴时为 " + num(solution.baseline.path[start].knowledge) + "。";
  }
  if (comp) {
    const equal = !c.tail.rate || (c.tail.branch === "idle" && solution.baseline.tail.branch === "idle");
    if (equal) text += "两条路径的长期增长率相同。";
    else if (!comp.delta_growth) text += "当前数值精度下无法分辨两条路径的长期增长率差异。";
    else text += "长期增长率差为 " + pp(comp.delta_growth) + "。";
  }
  if (idle.length) text += "展示窗口内有 " + idle.length + " 期暂停研发。";
  write($("answer"),text);
  factList([["首期消费",num(c.path[0].consumption)],["首期研发投入",num(c.path[0].innovation_compute)],
    ["长期净增长率",pct(c.long_run_growth)],["等价消费变化",pct(comp?.equivalent_gain,true)]]);
  const unavailable = Object.entries(solution.reference_errors).map(([key,error]) =>
    caseName(key) + "不可用。" + (errors[error.code] || error.message));
  for (const [key,error] of Object.entries(solution.comparison_errors)) {
    unavailable.push(key + " 的差值无法可靠计算。" + (errors[error.code] || error.message));
  }
  $("warning").hidden = !unavailable.length;
  write($("warning"),unavailable.join(" "));
  write($("horizon-title"),"同一初始知识，不同补贴安排");
  write($("horizon-guide"),"所有政策均在第 0 期公布。点情景名称切换图与逐期表。上方主设定摘要始终对应输入的政策。");
  tableHead("horizons",["情景","补贴时间","首期消费","长期净增长率","终身效用","等价消费变化"]);
  const body = $("horizons").tBodies[0];
  for (const key of Object.keys(cases)) {
    const series = solution[key];
    const vs = key === "candidate" ? comp : solution.comparison[key+"_vs_baseline"];
    const link = key !== "baseline" && series ? tableLink(caseName(key),() => {
      $("scenario").value = key;
      choosePaths();
      $("scenario").focus();
      $("scenario").scrollIntoView({block:"start"});
    }) : caseName(key);
    const tr = row(series ? [link,profile(series),num(series.path[0].consumption),pct(series.long_run_growth),
      num(series.W),key === "baseline" ? "参照" : pct(vs?.equivalent_gain,true)] :
      [link,"不可用","—","—","—","—"]);
    tr.dataset.case = key;
    body.append(tr);
  }
  write($("boundary"),"效用含未来所有时期，消费为 1 时当期效用为零。等价消费变化是将无补贴消费逐期按同一比例调整以达到相同效用。长期结果以最后一次政策切换后的平衡增长为前提。校正补贴率为 1 减专利份额。");
  write($("coverage"),"EconSpec 自拟知识积累模型。核对专利定价、研发进入、资源、定额税、欧拉方程、平衡增长和效用收敛。展示期数只改变可见窗口。该模型未引入静态模型中的数据交易与隐私损失。");
}
function ramseySummary() {
  const c = solution.candidate, d = solution.comparison, n = solution.periods;
  write($("answer-title"), d.first_change == null ? "两条生产率路径相同" :
    "第 " + d.first_change + " 期，生产率首次不同");
  const direction = {higher:"冲击情景的折现效用更高。", lower:"冲击情景的折现效用更低。",
    within_tolerance:"折现效用差在数值容差内。"}[d.welfare_direction];
  write($("answer"),"第 0 期消费由基准的 " + num(solution.baseline.consumption[0]) + " 变为 " +
    num(c.consumption[0]) + "，储蓄率由 " + pct(solution.baseline.saving_rate[0]) + " 变为 " +
    pct(c.saving_rate[0]) + "。" + direction);
  factList([["首期消费变化",delta(d.delta_consumption[0])],["首期储蓄率",pct(c.saving_rate[0])],
    ["折现效用变化",delta(d.delta_W)],["终端资本 k["+n+"]",num(c.capital[n])]]);
  write($("horizon-title"),"终端资本与长期参照");
  write($("horizon-guide"),"共 " + n + " 期。最后一次消费发生在第 " + (n-1) + " 期。第 " + n +
    " 期的资本由终端偏好决定。表中稳态假设最后一期生产率以后保持不变。");
  tableHead("horizons",["情景","末期生产率","末期消费","终端资本","折现效用","稳态资本","稳态储蓄率"]);
  for (const key of ["baseline","candidate"]) {
    const line = solution[key], steady = solution.steady_state[key];
    $("horizons").tBodies[0].append(row([key === "baseline" ? "基准" : "冲击",num(steady.productivity),
      num(line.consumption.at(-1)),num(line.capital.at(-1)),num(line.W),steady.available ? num(steady.capital) : "不可用",
      steady.available ? pct(steady.saving_rate) : "不可用"]));
  }
  const note = record.data.result.compiled.model.parameters.bequest_weight === 0 ? "终端资本效用权重为零，终端资本也为零。" : "终端资本会带来额外效用。";
  write($("boundary"), note + "模型允许资本转为消费，投资与储蓄率可以为负。给定生产率路径的长度决定实际决策期数，改变长度可能改变首期决策。");
  write($("coverage"),"有限期 Ramsey 模型，劳动供给固定为 1。按两条路径分别检查生产、要素收入、预算、资本积累、欧拉方程、终端条件及折现效用。家庭从第 0 期起就知道完整生产率路径，意外冲击需要另行建模。");
}
function generationSummary() {
  const {baseline:b,policy:p,comparison:d} = solution.candidate;
  const old = d.initial_old, first = d.cohorts[0], last = d.steady;
  const sameLabel = b.tax_rate !== p.tax_rate && pct(number(b.tax_rate)) === pct(number(p.tax_rate));
  const before = policyLabel(b.tax_rate,model.parameters.baseline_tax,sameLabel);
  const after = policyLabel(p.tax_rate,model.parameters.payroll_tax,sameLabel);
  write($("answer-title"),"从第 0 期开始，工资缴费率从 " + before + " 变为 " + after);
  write($("answer"),"初代老人当期消费由 " + num(b.path[0].old_consumption) + " 变为 " +
    num(p.path[0].old_consumption) + "。第 0 期出生的一代，年轻时消费" + movement(first.delta_young_consumption) +
    "，退休时消费" + movement(first.delta_retirement_consumption) + "。各代效用单独比较。");
  factList([["初代老人消费变化",pct(old.consumption_equivalent,true)],["第 0 代消费等价变化",pct(first.consumption_equivalent,true)],
    ["稳态一代消费等价变化",pct(last.consumption_equivalent,true)],["改革后稳态人均资本",num(p.steady.capital)]]);
  write($("horizon-title"),"初代老人、过渡期与稳态各有哪些得失？");
  write($("horizon-guide"),"同一代人在年轻期与下一期各消费一次。消费等价变化反映基准下两期消费要同时变动多少，才能达到改革下的效用。初代老人只比较剩余的退休消费。");
  tableHead("horizons",["人群","年轻消费差","退休消费差","效用差","消费等价变化"]);
  const entries = [["第 0 期初已退休",old],["第 0 期出生",first]];
  if (d.cohorts.length > 1) entries.push(["第 "+ (d.cohorts.length-1)+" 期出生",d.cohorts.at(-1)]);
  entries.push(["稳态一代",last]);
  for (const [name,v] of entries) {
    $("horizons").tBodies[0].append(row([name,delta(v.delta_young_consumption),
      delta(v.delta_retirement_consumption ?? v.delta_old_consumption),delta(v.delta_W),pct(v.consumption_equivalent,true)]));
  }
  write($("boundary"),"初期人均资本相同。基准与改革的稳态人均资本分别为 " + num(b.steady.capital) + " 和 " +
    num(p.steady.capital) + "。显示更多代不会改变原有各代的计算。不同人群的效用变化未加总为社会福利。");
  write($("coverage"),"两期代际交叠模型，人口按代增长。核对两套永久制度下的人口、竞争定价、缴费与发放、储蓄选择、资本和资源出清、稳态及代际效用。参数用于教学，不对应某国实测的养老金制度。");
}
function render() {
  date = currentPage = 0;
  $("outcome").hidden = $("exports").hidden = false;
  $("scenario-label").hidden = active !== growth;
  $("warning").hidden = true;
  $("horizons").tBodies[0].replaceChildren();
  write($("verified"),"主路径已核验 · 最大残差 " + fmt(solution.checks.residual,3));
  if (active === growth) growthSummary();
  if (active === ramsey) ramseySummary();
  if (active === olg) generationSummary();
  const options = active === growth ? Object.keys(cases).filter(k => k !== "baseline" && solution[k]) : [];
  $("scenario").replaceChildren(...options.map(k => new Option(caseName(k),k)));
  $("measure").replaceChildren(...catalog[active].metrics.map(k => new Option(titles[k],k)));
  $("display").value = "levels";
  write($("model-json"),pretty(model));
  write($("docs"),"仓库内的推导与算例　docs/" + catalog[active].docs);
  $("equations").replaceChildren(...record.data.result.compiled.equations.map(eq => {
    const id = el("b",eq.id);
    if (eq.first != null) id.append(el("span","第 "+eq.first+" 至 "+eq.last+" 期","fine"));
    return row([id,el("code",eq.expression),eq.source]);
  }));
  choosePaths();
}
function ramseyPath(candidate, series) {
  return series.map((v,t) => {
    const values = {t,productivity:v,next_capital:candidate.capital[t+1]};
    for (const key of catalog[ramsey].metrics) if (candidate[key]) values[key] = candidate[key][t];
    return values;
  });
}
function choosePaths() {
  scenario = active === growth ? $("scenario").value : "candidate";
  if (active === growth) {
    path = solution[scenario].path;
    baseline = solution.baseline?.path;
    labels = [caseName(scenario),"无补贴"];
    for (const tr of $("horizons").tBodies[0].rows) tr.classList.toggle("selected",tr.dataset.case === scenario);
  } else if (active === ramsey) {
    // The server reduces fractions before rounding. Parsing numerator and
    // denominator separately can create a spurious shock or Infinity/Infinity.
    const compiled = record.data.result.compiled.model;
    path = ramseyPath(solution.candidate,compiled.productivity);
    baseline = ramseyPath(solution.baseline,compiled.baseline_productivity);
    labels = ["冲击","基准"];
  } else {
    const pair = solution.candidate;
    path = pair.policy.path.map((p,t) => ({...p,consumption_equivalent:pair.comparison.cohorts[t].consumption_equivalent}));
    baseline = pair.baseline.path.map(p => ({...p,consumption_equivalent:0}));
    labels = ["改革","基准"];
  }
  $("period").max = path.length-1;
  $("period").disabled = path.length === 1;
  $("path-chart").setAttribute("aria-valuemax",path.length-1);
  buildEvents();
  refresh();
}
function difference(key,t) {
  if (!baseline) return null;
  if (active === olg) {
    const comparison = solution.candidate.comparison.cohorts[t];
    if (key === "consumption_equivalent") return comparison[key];
    if (comparison["delta_"+key] != null) return comparison["delta_"+key];
  }
  return path[t][key] - baseline[t][key];
}
function inWindow(t) {
  if (active === growth) return path[t].rate > 0;
  return active === ramsey && path[t].productivity !== baseline[t].productivity;
}
function buildEvents() {
  const last = path.length-1;
  events = new Map([[0, active === olg ? "首代" : "首期"]]);
  for (let t=1;t<=last && events.size < 4;t++) {
    if (inWindow(t) === inWindow(t-1)) continue;
    const name = active === growth ? inWindow(t) ? "补贴生效" : "补贴退出" :
      inWindow(t) ? "生产率变化" : "恢复基准";
    events.set(t,name);
  }
  if (last && !events.has(last)) events.set(last, active === olg ? "末代" : "末期");
  $("milestones").replaceChildren(...[...events].map(([t,label]) => {
    const button = el("button",label+" · "+t);
    button.type = "button";
    button.dataset.date = t;
    button.onclick = () => moveTo(t);
    return button;
  }));
}
function refresh() {
  measure = $("measure").value;
  const equivalent = measure === "consumption_equivalent";
  $("display").parentElement.hidden = !baseline || equivalent;
  if (!baseline) $("display").value = "levels";
  const notes = {
    saving_rate:"储蓄率为投资除以产出，差值以百分点计。",
    gross_return:"回报倍数包含资本或专利未折旧部分的价值。",
    consumption_equivalent:"按出生期比较两期消费等价变化。正值表示该代在改革中受益，初代老人另列。",
    old_consumption:"当期老人是上一期的年轻人。第 0 期老人持有两种制度下相同的初始资产。",
    retirement_consumption:"横轴是出生期 t，退休消费发生在 t + 1 期。",
    W:"横轴是出生期 t，终身效用同时计入 t 期和 t + 1 期的消费。",
    next_capital:"横轴为决策期 t，所示为 t + 1 期的资本。",
    knowledge:"每期期初可用的知识存量，包含上期新增专利。",
    innovation_compute:"研发企业购买的算力。正投入对应自由进入，投入为零时研发暂停。"
  };
  let note = notes[measure] || "";
  if (!equivalent) note += baseline ? "差值为" + labels[0] + "减" + labels[1] + "。" : "当前只有一条可用路径。";
  write($("definition"),note);
  write($("table-title"),"逐期比较 · " + titles[measure]);
  write($("table-guide"),"点击日期可更新图与本期读数。宽表可左右滚动。下载逐期表会包含全部期数和所有可选指标。");
  draw();
  moveTo(date,true);
}
$("scenario").onchange = choosePaths;
$("measure").onchange = $("display").onchange = refresh;

function asDifference() {
  return measure === "consumption_equivalent" || $("display").value === "difference";
}
function plotFloor(diff) {
  // A subtraction of nearly equal levels should not turn roundoff in a
  // stationary solution into full-height swings. Only the axis is enlarged.
  const observations = baseline ? [...path,...baseline] : path;
  let scale = 0;
  if (active === ramsey && measure === "saving_rate") scale = 1;
  else if (active === ramsey && measure === "investment") {
    scale = Math.max(...observations.map(v => Math.max(v.capital,v.output)));
  } else if (diff && measure !== "consumption_equivalent") {
    scale = Math.max(...observations.map(v => Math.abs(v[measure])));
  }
  return scale * solution.checks.tolerance;
}
function draw() {
  if (!path || $("outcome").hidden) return;
  const chart = $("path-chart");
  const width = Math.max(240, Math.round(chart.getBoundingClientRect().width));
  const compact = width < 435, height = compact ? 245 : 290;
  const diff = asDifference(), rate = ["rate","saving_rate","consumption_equivalent"].includes(measure);
  const series = path.map((p,t) => diff ? difference(measure,t) : p[measure]);
  const ref = !diff && baseline ? baseline.map(p => p[measure]) : [];
  const all = [...series,...ref];
  const low = Math.min(...all), high = Math.max(...all);
  const min = diff ? Math.min(0,low) : low;
  const max = diff ? Math.max(0,high) : high;
  const floor = plotFloor(diff);
  const magnitude = Math.max(Math.abs(min),Math.abs(max),floor) || 1;
  const a = min/magnitude, b = max/magnitude;
  const padding = Math.max(b === a ? 0.08 : (b-a)*0.085,0.001,floor/magnitude);
  const domain = [a-padding,b+padding];
  const tickCount = 4;
  const ticks = Array.from({length:tickCount+1}, (_,i) => domain[0]+(domain[1]-domain[0])*i/tickCount);
  const tick = v => {
    const z = scaled(magnitude,4,rate ? 2 : 0,Math.abs(v) < 1e-12 ? 0 : v);
    return rate && (!diff || measure === "consumption_equivalent") ? z + "%" : z;
  };
  const left = Math.max(43,Math.max(...ticks.map(v=>tick(v).length))*7.2+11);
  const right = width-16, bottom = height-38, top = 27;
  const count = path.length;
  const x = t => count === 1 ? (left+right)/2 : left + (right-left)*t/(count-1);
  const axisY = v => top + (bottom-top)*(domain[1]-v)/(domain[1]-domain[0]);
  const y = value => axisY(value/magnitude);
  geometry = {left,right,bottom,top,x,y,series,ref,width};
  chart.setAttribute("viewBox",[0,0,width,height].join(" "));
  chart.replaceChildren();
  const name = diff ? measure === "consumption_equivalent" ? titles[measure] :
    labels.join(" 减 ") + (rate ? "（百分点）" : "") : labels[0];
  $("legend").replaceChildren(el("span",name,"curve"));
  if (ref.length) $("legend").append(el("span",labels[1],"curve reference"));
  if (path.some((_,i) => inWindow(i))) {
    $("legend").append(el("span", active === growth ? "补贴期" : "生产率不同的时期","window"));
    for (let t=0;t<count;t++) {
      if (!inWindow(t)) continue;
      const start = t;
      while (t+1<count && inWindow(t+1)) t++;
      const from = start ? x(start-0.5) : left, to = t+1<count ? x(t+0.5) : right;
      chart.append(svg("rect",{x:from,y:top,width:to-from,height:bottom-top,class:"shade"}));
    }
  }
  for (const value of ticks) {
    const cy = axisY(value);
    chart.append(svg("line",{x1:left,x2:right,y1:cy,y2:cy,class:"axis"}),
      svg("text",{x:left-8,y:cy+4,"text-anchor":"end"},tick(value)));
  }
  if (domain[0] < 0 && domain[1] > 0) {
    chart.append(svg("line",{x1:left,x2:right,y1:y(0),y2:y(0),class:"zero"}));
  }
  const tickStep = Math.max(1,Math.ceil((count-1)/(compact?5:11)));
  for (let t=0;t<count;t++) {
    if ((t % tickStep || count-1-t<tickStep*0.6) && t!==count-1) continue;
    chart.append(svg("text",{x:x(t),y:bottom+17,"text-anchor":"middle"},t));
  }
  const birth = active===olg && ["consumption_equivalent","retirement_consumption","young_consumption","W","saving"].includes(measure);
  chart.append(svg("text",{x:(left+right)/2,y:height-2,"text-anchor":"middle"},birth ? "出生期 t" : "时期 t"));
  for (const [values, reference] of [[series,false],[ref,true]]) {
    if (!values.length) continue;
    const points = values.map((v,t) => x(t)+","+y(v)).join(" ");
    chart.append(svg("polyline",{points,class:reference ? "line reference" : "line"}));
    if (values.length <= 32) values.forEach((v,t) => {
      chart.append(svg("circle",{cx:x(t),cy:y(v),r:2.8,class:reference ? "ref-dot" : "dot"}));
    });
  }
  cursor();
}
function cursor() {
  if (!geometry) return;
  const {x,y,series,ref,top,bottom,width} = geometry;
  const cx = x(date);
  $("path-chart").querySelector("#pointer")?.remove();
  const group = svg("g",{id:"pointer"});
  const at = Math.min(width-29,Math.max(29,cx));
  group.append(svg("line",{x1:cx,x2:cx,y1:top,y2:bottom,class:"marker"}),
    svg("rect",{x:at-27,y:1,width:54,height:20,rx:5,class:"tag"}),
    svg("text",{x:at,y:15,"text-anchor":"middle",class:"date"},"t = "+date));
  if (ref.length) group.append(svg("circle",{cx,cy:y(ref[date]),r:5,class:"ref-dot"}));
  group.append(svg("circle",{cx,cy:y(series[date]),r:4.5,class:"dot"}));
  $("path-chart").append(group);
  $("path-chart").setAttribute("aria-valuenow",date);
  $("path-chart").setAttribute("aria-valuetext","第 "+date+" 期，"+titles[measure]+" "+
    (asDifference() ? change(measure,series[date]) : level(measure,series[date])));
}
function pairs(id, values) {
  $(id).replaceChildren(...values.map(([label,value,cls]) => {
    const line = el("div",null,cls);
    line.append(el("dt",label),el("dd",value));
    return line;
  }));
}
function inspect() {
  const v = path[date];
  write($("date"),"第 "+date+" 期");
  let stage, note;
  if (active === growth) {
    stage = v.branch === "idle" ? "暂停研发" : "研发投入为正";
    note = "补贴率 " + pct(v.rate) + "。本期形成的新专利从第 " + (date+1) + " 期起赚取租金。";
  } else if (active === ramsey) {
    const first = solution.comparison.first_change;
    stage = first == null ? "生产率相同" : date < first ? "变化前" : inWindow(date) ? "生产率不同" : "已恢复基准";
    note = "第 " + date + " 期投资计入第 " + (date+1) + " 期资本。";
    const small = Math.max(v.capital,v.output) * solution.checks.tolerance;
    if (v.investment && Math.abs(v.investment) <= small) note += "投资接近零，正负号可能受舍入影响。";
    else if (v.investment < 0) note += "本期部分存量资本转为消费。";
  } else {
    stage = "第 "+date+" 代";
    note = "本期年轻人于第 " + (date+1) + " 期退休。补充读数采用改革制度。";
  }
  write($("stage"),stage);
  write($("period-note"),note);
  const values = [[labels[0]+" · "+titles[measure],level(measure,v[measure])]];
  if (baseline && measure !== "consumption_equivalent") {
    values.push([labels[1],level(measure,baseline[date][measure]),"reference"],
      ["差值",change(measure,difference(measure,date))]);
  }
  pairs("values",values);
  pairs("context-values",catalog[active].extra.filter(k => k !== measure).slice(0,4).map(k =>
    [titles[k]+" · "+labels[0],level(k,v[k])]));
  for (const btn of $("milestones").children) btn.setAttribute("aria-pressed",String(Number(btn.dataset.date)===date));
}
function tableRows() {
  const total = Math.ceil(path.length/pageSize);
  $("paging").hidden = total === 1;
  $("prev-page").disabled = !currentPage;
  $("next-page").disabled = currentPage >= total-1;
  write($("page"),(currentPage+1)+" / "+total);
  const extra = catalog[active].extra.filter(k => k !== measure).slice(0,2);
  const heading = ["时期",labels[0]+" · "+titles[measure]];
  const compare = baseline && measure !== "consumption_equivalent";
  if (compare) heading.push(labels[1]+" · "+titles[measure],"差值");
  if (measure === "consumption_equivalent") heading.push("效用差");
  heading.push(...extra.map(k=>labels[0]+" · "+titles[k]));
  tableHead("observations",heading);
  const body = $("observations").tBodies[0];
  body.replaceChildren();
  const start = currentPage*pageSize;
  path.slice(start,start+pageSize).forEach((v,i) => {
    const t = start+i;
    const label = tableLink("第 "+t+" 期", () => moveTo(t));
    const cells = [label,level(measure,v[measure])];
    if (compare) cells.push(level(measure,baseline[t][measure]),change(measure,difference(measure,t)));
    if (measure === "consumption_equivalent") cells.push(delta(difference("W",t)));
    const tr = row([...cells,...extra.map(k=>level(k,v[k]))]);
    tr.dataset.date = t;
    body.append(tr);
  });
}
function moveTo(t, refresh = false) {
  const old = date;
  date = Math.max(0,Math.min(path.length-1,t));
  $("period").value = date;
  $("earlier").disabled = date === 0;
  $("later").disabled = date === path.length-1;
  cursor();
  inspect();
  const page = Math.floor(date/pageSize);
  if (currentPage !== page || refresh) {
    currentPage = page;
    tableRows();
  }
  for (const tr of $("observations").tBodies[0].rows) tr.classList.toggle("selected",Number(tr.dataset.date) === date);
  if (old !== date || refresh) resetTrial();
}
function pointer(event) {
  if (!geometry) return;
  const rect = $("path-chart").getBoundingClientRect();
  const {left,right,width} = geometry;
  const t = Math.round(((event.clientX-rect.left)*width/rect.width-left)*(path.length-1)/(right-left));
  if (t !== date) moveTo(t);
}
$("path-chart").onpointermove = event => {if (event.pointerType === "mouse") pointer(event);};
$("path-chart").onclick = pointer;
$("path-chart").onkeydown = event => {
  const t = {ArrowLeft:date-1, ArrowRight:date+1, Home:0, End:path.length-1}[event.key];
  if (typeof t === "number") { event.preventDefault(); moveTo(t); }
};
$("period").oninput = () => moveTo(Number($("period").value));
$("earlier").onclick = () => moveTo(date-1);
$("later").onclick = () => moveTo(date+1);
$("prev-page").onclick = () => moveTo((currentPage-1)*pageSize);
$("next-page").onclick = () => moveTo((currentPage+1)*pageSize);
new ResizeObserver(() => draw()).observe($("path-chart").parentElement);

function target(candidate) {
  if (active === growth) return [candidate.path[date],"consumption"];
  if (active === olg) return [candidate.policy.path[date],"young_consumption"];
  return [candidate.consumption,date];
}
function original() {
  const [part, key] = target(solution.candidate);
  return part[key];
}
function clearTrial() {
  verification?.abort();
  $("test-error").hidden = $("audit-table").hidden = true;
  $("verify").disabled = false;
  write($("audit-status"),"").className="";
}
function resetTrial() {
  clearTrial();
  const subject = active === growth ? "主设定" : active === olg ? "改革下年轻人" : "冲击情景";
  write($("trial-label"),"第 "+date+" 期 · "+subject+"消费");
  write($("audit-note"),"只修改此处的一笔消费，再将整条路径代回方程。其他决策、图表和下载记录保持原值。");
  $("trial-value").value = original();
}
async function verify() {
  clearTrial();
  const job = verification = new AbortController();
  const candidate = structuredClone(solution.candidate);
  const [part,key] = target(candidate);
  const value = $("trial-value").value.trim();
  if (value !== String(part[key])) part[key] = value;
  write($("audit-status"),"正在逐期核验…");
  $("verify").disabled = true;
  try {
    const {data} = await post(catalog[active].verifier,{model,candidate},job.signal);
    if (job.signal.aborted) return;
    const text = data.valid ? "核验通过" : "未通过核验";
    write($("audit-status"),text + "。最大归一化残差 " + fmt(data.residual,5) +
      "，容差 " + data.tolerance + "。").className=data.valid?"up":"down";
    const rows = Object.entries(data.residuals).sort(([,a],[,b]) => Math.abs(b)-Math.abs(a));
    $("residuals").replaceChildren(...rows.slice(0,6).map(([key,amount]) => {
      const period = data.first_failure?.[key];
      const label = key + (period == null ? "" : " · 首次超差在第 "+period+" 期");
      const tr = row([label,fmt(amount,5)]);
      tr.classList.toggle("down",Math.abs(amount)>data.tolerance);
      return tr;
    }));
    $("audit-table").hidden=false;
  } catch (error) {
    if (!job.signal.aborted) {
      showError(error,"test-error");
      write($("audit-status"),"");
    }
  } finally {
    if (!job.signal.aborted) $("verify").disabled=false;
  }
}
$("trial-value").oninput=clearTrial;
$("verify").onclick=verify;
$("perturb").onclick=() => { $("trial-value").value=original()*1.01; verify(); };
$("restore").onclick=() => { resetTrial(); verify(); };

$("replay").onclick=async () => {
  if (!record) return;
  const job = playback = new AbortController();
  $("replay").disabled=true;
  write($("replay-status"),"正在复算…");
  try {
    const {data}=await post("replay_experiment",'{"record":'+record.raw+'}',job.signal);
    if (!job.signal.aborted) write($("replay-status"),data.status === "reproduced" ? "复算与记录一致" : "未能复现");
  } catch (error) {
    if (!job.signal.aborted) write($("replay-status"),"复算失败。" + error.message);
  } finally {
    if (!job.signal.aborted) $("replay").disabled=false;
  }
};
function saveTable() {
  if (!record) return;
  const header = ["时期 t"], rows = path.map((_,t)=>[t]);
  for (const key of catalog[active].metrics) {
    const title = titles[key]+(["rate","saving_rate","consumption_equivalent"].includes(key) ? "（比例）" : "");
    header.push(labels[0]+title);
    const comparison = baseline && key !== "consumption_equivalent";
    if (comparison) header.push(labels[1]+title,title+"差值");
    path.forEach((point,t) => {
      rows[t].push(point[key]);
      if (comparison) rows[t].push(baseline[t][key],difference(key,t));
    });
  }
  const csv=[header,...rows].map(cells => cells.join(",")).join("\r\n");
  download("\ufeff"+csv+"\r\n",active+"-"+scenario+".csv","text/csv");
}
$("download-data").onclick=saveTable;
$("download-model").onclick=() => {if (model) download(pretty(model),active+".json");};
$("download").onclick=() => {if (record) download(record.raw,active+"-run.json");};
$("print").onclick=()=>window.print();
$("raw-details").ontoggle=()=>{
  if (record && $("raw-details").open) write($("raw"),pretty(record.data));
};
openQuestion();
