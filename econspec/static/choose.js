const $ = id => document.getElementById(id);
const text = (element, content) => { element.textContent = content; return element; };
const element = (name, value) => text(document.createElement(name), value);
const fmt = (x, n = 6) => x == null ? "—" : Number(x.toPrecision(n)).toString();
const pct = x => x == null ? "—" : fmt(x * 100, 7) + "%";
const signed = x => (x > 0 ? "+" : "") + fmt(x);
const scenario = i => i === 0 ? "主设定" : "扰动 " + i;
const verdict = { feasible:"可行", infeasible:"不可行", undetermined:"待定" };
const fields = { eta1:"生产弹性 η₁", eta2:"创新弹性 η₂", phi:"隐私成本 φ", chi_c:"算力成本 χc" };
const rateFrom = id => {
  const [value, exp = 0] = $(id).value.toLowerCase().split("e");
  const rate = Number(value + "e" + (Number(exp) - 2));
  if (rate >= 1 || (rate === 0 && $(id).valueAsNumber !== 0)) {
    throw new Error("补贴率必须小于 100%，且能用有限精度表示。");
  }
  return rate;
};
let example, result, rawRecord, request, points = [];
const clear = () => {
  request?.abort();
  request = result = rawRecord = null;
  $("results").hidden = $("download").hidden = $("error").hidden = true;
  $("run").disabled = false;
  text($("progress"), "设定已更改，请重新比较。");
};
function displayError(message) {
  text($("progress"), "");
  text($("error"), message).hidden = false;
}
function refreshScenarios() {
  const rows = Array.from($("scenarios").children);
  rows.forEach((row,i) => {
    text(row.querySelector("b"), scenario(i));
    row.querySelector("button")?.setAttribute("aria-label", "移除" + scenario(i));
    for (const input of row.querySelectorAll("input")) {
      input.setAttribute("aria-label", scenario(i) + " " + fields[input.name]);
      if (i) input.placeholder = rows[0].querySelector('[name="' + input.name + '"]').value;
    }
  });
  $("add").disabled = rows.length === 6;
  text($("count"), rows.length + " 组");
}
function addScenario(params) {
  const row = document.createElement("div");
  row.className = "situation";
  row.append(element("b",""));
  const base = !$("scenarios").children.length;
  for (const [name, label] of Object.entries(fields)) {
    const title = element("label", label);
    const input = document.createElement("input");
    Object.assign(input, {type:"number", min:"0", step:"any", required:base, name, value:params[name] ?? ""});
    title.append(input);
    row.append(title);
  }
  if (!base) {
    const remove = element("button", "移除");
    remove.type = "button";
    remove.className = "text";
    remove.onclick = () => { clear(); row.remove(); refreshScenarios(); $("add").focus(); };
    row.append(remove);
  }
  $("scenarios").append(row);
  refreshScenarios();
  return row;
}
function readSpec() {
  const spec = structuredClone(example);
  spec.budget = $("budget").valueAsNumber;
  spec.require_sharing = $("constraint").value !== "none";
  if (spec.require_sharing) spec.model.assumptions.sharing = $("constraint").value;
  spec.model.rate = rateFrom("reference");
  spec.domain = {lower:rateFrom("lower"), upper:rateFrom("upper"),
                 steps:$("steps").valueAsNumber, precision:$("precision").valueAsNumber};
  const [primary,...changes] = Array.from($("scenarios").children, row =>
    Object.fromEntries(Array.from(row.querySelectorAll("input")).filter(i => i.value !== "")
      .map(i => [i.name, i.valueAsNumber])));
  Object.assign(spec.model.base.parameters, primary);
  spec.perturbations = changes;
  if (changes.some(c => !Object.keys(c).length)) throw new Error("请给每种扰动填入至少一个不同的参数。");
  return spec;
}
async function reset() {
  clear();
  $("budget").value = example.budget;
  $("reference").value = fmt(example.model.rate * 100);
  $("constraint").value = example.require_sharing ? example.model.assumptions.sharing : "none";
  for (const key of ["lower","upper"]) $(key).value = fmt(example.domain[key] * 100);
  for (const key of ["steps","precision"]) $(key).value = example.domain[key];
  $("scenarios").replaceChildren();
  [example.model.base.parameters,...example.perturbations].forEach(addScenario);
  $("advanced").open = false;
  $("metric").value = "max_subsidy";
  await run();
}
async function run() {
  clear();
  const current = new AbortController();
  request = current;
  $("run").disabled = true;
  text($("progress"), "正在核对各情景的预算、均衡和福利…");
  try {
    const response = await fetch("/api/export_choice", {
      method:"POST", headers:{"Content-Type":"application/json"}, body:JSON.stringify(readSpec()),
      signal:current.signal
    });
    const raw = await response.text();
    if (current !== request) return;
    const record = JSON.parse(raw);
    if (!response.ok) {
      const e = record.error || {};
      const message = {
        duplicate_scenario:"每组参数都应不同，请检查主设定与扰动。",
        invalid_domain:"补贴率下限应小于上限，上限应小于 100%。",
        invalid_rate:"参考补贴率应处于 0% 到 100% 之间，不能取 100%。"
      }[e.code] || e.message || "计算未完成。";
      throw new Error(message + (e.path ? "（" + e.path + "）" : ""));
    }
    result = record.result;
    rawRecord = raw;
    render();
    text($("progress"), "");
  } catch (err) {
    if (current !== request) return;
    clear();
    displayError(err.message);
  } finally {
    if (current === request) $("run").disabled = false;
  }
}
function renderChoice(key) {
  const card = $(key), outcome = result[key], selected = result.comparison[key];
  const badge = card.querySelector(".badge");
  text(badge, {candidate:"数值候选",undetermined:"有未决区间",no_feasible_sample:"未找到可行样本"}[outcome.status]);
  badge.classList.toggle("caution", outcome.status !== "candidate");
  text(card.querySelector(".choice"), pct(selected?.rate));
  let note = "检查区间内没有找到核验可行的样本。可尝试放宽预算或调整搜索范围。";
  if (selected) {
    const all = selected.robust;
    note = key === "nominal"
      ? "主设定下福利增益 " + signed(selected.nominal.objective) + "，支出 " + fmt(selected.nominal.max_subsidy) + "。"
      : "最小福利增益 " + signed(all.objective) + "，出现在" + scenario(all.worst_scenario) + "。";
    if (all.status === "undetermined") note += "部分情景未求解，无法判定整体可行性。";
    else {
      note += "全部情景中最高支出 " + fmt(all.max_subsidy);
      note += all.budget_slack < 0 ? "，超支 " + fmt(-all.budget_slack) + "。"
        : all.status === "infeasible" ? "，有情景不满足共享约束。" : "，均满足所选约束。";
    }
  }
  text(card.querySelector(".takeaway"), note);
}
function tableRow(values) {
  const tr = document.createElement("tr");
  values.forEach(v => tr.append(element("td",v)));
  return tr;
}
function render() {
  $("results").hidden = $("download").hidden = false;
  for (const key of ["nominal","robust"]) {
    renderChoice(key);
    $("inspect").querySelector('[value="' + key + '"]').disabled = !result.comparison[key];
  }
  $("inspect").value = result.comparison.nominal ? "nominal" : result.comparison.robust ? "robust" : "reference";
  $("points").replaceChildren(...result.grid.map(p => tableRow([
    pct(p.rate), fmt(p.nominal.max_subsidy), fmt(p.robust.max_subsidy),
    signed(p.nominal.objective),signed(p.robust.objective),verdict[p.robust.status]
  ])));
  const meaning = result.assumptions.sharing === "closer_to_planner" ? "与社会最优的绝对差距缩小量" : "共享量的增量";
  text($("definition"), "共享改善按" + meaning + "计算。" + (result.require_sharing ? "每个参与选择的情景都要求此项非负。" : "此项只供参考。"));
  const {nominal:n,robust:r,reference:ref} = result;
  text($("scope"), "主设定搜索了 " + n.evaluations + " 个补贴率，稳健方案搜索了 " + r.evaluations +
    " 个。两次搜索分别有 " + n.unresolved_intervals.length + " 和 " + r.unresolved_intervals.length +
    " 个未决区间。参考率 " + pct(ref.rate) + (ref.in_domain ? " 也参与候选比较。" : " 在搜索范围外，仅用于对照。"));
  const samples = [...result.grid, ...Object.values(result.comparison).filter(Boolean)];
  if (ref.in_domain) samples.push(ref);
  points = Array.from(new Map(samples.map(p => [p.rate,p])).values()).sort((a,b) => a.rate-b.rate);
  $("rate").max = result.grid.length-1;
  $("rate").value = Math.floor(result.grid.length/2);
  inspect();
}
function currentPoint() {
  const id = $("inspect").value;
  return id === "grid" ? result.grid[+$("rate").value] : id === "reference" ? result.reference : result.comparison[id];
}
function inspect() {
  const p = currentPoint();
  $("cases").replaceChildren(...p.cases.map(c => {
    const row = tableRow([scenario(c.index),pct(p.rate),signed(c.delta_W),fmt(c.subsidy),
                          signed(c.budget_slack),signed(c.sharing_gain),verdict[c.status]]);
    row.lastChild.className = c.status === "feasible" ? "up" : "down";
    if (c.budget_slack < 0) row.children[4].className = "down";
    return row;
  }));
  if ($("inspect").value !== "grid") {
    const {lower, upper, steps} = result.domain;
    $("rate").step = "any";
    $("rate").value = steps * ((p.rate-lower)/(upper-lower));
  } else {
    $("rate").step = "1";
  }
  text($("position"), pct(p.rate));
  $("rate").setAttribute("aria-valuetext",pct(p.rate));
  plot();
}

function plot() {
  if (!result) return;
  const svg = $("plot"), width = svg.clientWidth, height = svg.clientHeight;
  if (!width || !height) return;
  svg.replaceChildren();
  const draw = (tag, attrs, content = "") => {
    const node = document.createElementNS("http://www.w3.org/2000/svg",tag);
    for (const [attr,value] of Object.entries(attrs)) node.setAttribute(attr, value);
    svg.append(text(node,content));
  };
  const key = $("metric").value, spending = key === "max_subsidy";
  const guide = spending ? result.budget : 0;
  text($("worst"), {max_subsidy:"各情景最高支出",objective:"各情景最小增益",min_sharing_gain:"各情景最小改善"}[key]);
  text($("guide"), spending ? "支出上限 " + fmt(guide) : "零变化");
  const values = points.flatMap(p => [p.nominal[key],p.robust[key]]).filter(Number.isFinite);
  const lo = Math.min(0, ...values);
  const hi = Math.max(0, guide, ...values);
  const range = hi-lo || 1, left = width < 460 ? 52 : 72, right = width-25;
  const top = 15, bottom = height-33;
  const {lower,upper} = result.domain;
  const x = rate => left+(right-left)*((rate-lower)/(upper-lower));
  const y = value => bottom-(bottom-top)*((value-lo)/range);
  const line = (x1,y1,x2,y2,name) => draw("line",{x1,y1,x2,y2,class:name});
  for (let i=0;i<=4;i++) {
    const v = lo+range*(i/4);
    line(left,y(v),right,y(v),"tick");
    draw("text",{x:left-9,y:y(v)+4,"text-anchor":"end"},fmt(v,3));
  }
  const ticks = width < 400 ? 2 : width < 700 ? 4 : 8;
  for (let i=0;i<=ticks;i++) {
    const v = lower+(upper-lower)*(i/ticks);
    draw("text",{x:x(v),y:height-7,"text-anchor":!i?"start":i===ticks?"end":"middle"},fmt(v*100,4)+"%");
  }
  const active = currentPoint();
  const inside = active.rate >= lower && active.rate <= upper;
  if (inside) line(x(active.rate),top,x(active.rate),bottom,"cursor-line");
  line(left,y(guide),right,y(guide),"guide");
  for (const id of ["nominal","robust"]) {
    let path = "", start = true;
    for (const p of points) {
      const v = p[id][key];
      if (v == null) { start = true; continue; }
      path += (start ? "M" : "L") + x(p.rate) + " " + y(v);
      start = false;
    }
    if (path) draw("path",{d:path,class:id});
    for (const p of points) {
      const v = p[id][key];
      if (v == null) continue;
      draw("circle",{cx:x(p.rate),cy:y(v),class:id,r:inside && p.rate === active.rate ? (id==="nominal"?6:4) : 1.7});
    }
  }
  svg.onclick = event => {
    const at = Math.max(0,Math.min(1,(event.clientX-svg.getBoundingClientRect().left-left)/(right-left)));
    $("rate").step = "1";
    $("rate").value = Math.round(at * (result.grid.length-1));
    $("inspect").value = "grid";
    inspect();
  };
}
function download() {
  if (!rawRecord) return;
  const url = URL.createObjectURL(new Blob([rawRecord],{type:"application/json"}));
  const link = document.createElement("a");
  link.href = url;
  link.download = "econspec-choice.json";
  link.click();
  setTimeout(() => URL.revokeObjectURL(url),5000);
}
$("download").onclick = download;
$("design").oninput = () => { clear(); refreshScenarios(); };
$("design").addEventListener("invalid",event => {
  if ($("advanced").contains(event.target)) $("advanced").open = true;
},true);
$("design").onsubmit = event => { event.preventDefault(); run(); };
$("reset").onclick = reset;
$("add").onclick = () => { clear(); addScenario({}).querySelector("input").focus(); };
$("inspect").onchange = inspect;
$("metric").onchange = plot;
$("rate").oninput = () => {
  $("rate").value = Math.round($("rate").valueAsNumber);
  $("inspect").value = "grid";
  inspect();
};
new ResizeObserver(plot).observe($("plot"));
try {
  const response = await fetch("/budget_choice.json");
  if (!response.ok) throw new Error("无法读取示例，请刷新页面。");
  example = await response.json();
  $("reset").disabled = $("inputs").disabled = false;
  await reset();
} catch (err) {
  displayError(err.message);
}
