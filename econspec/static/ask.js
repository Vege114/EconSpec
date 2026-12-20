import {$, download, el, fmt, post, row, svg, write} from "./lab.js";

const example = $("question").defaultValue;
const controls = {
  baseline_tax: ["基准缴费率", "base-note"],
  payroll_tax: ["改革后缴费率", "policy-note"],
  alpha: ["资本产出弹性", "alpha-note"],
  periods: ["展示代数", "period-note"]
};
const confirmations = [...$("assumptions").querySelectorAll("input")];
const pretty = x => JSON.stringify(x, null, 2);
const statuses = {
  needs_input: "待补充参数", needs_confirmation: "待核对", handoff: "需另行建模",
  unsupported: "当前不能求解"
};
const routes = {
  plan_research: ["/research", "前往政策研究"],
  plan_growth: ["/paths#knowledge_growth", "前往知识积累实验"],
  plan_policies: ["/policies", "前往组合政策实验"],
  unmatched: ["/library", "浏览模型库"]
};
const errors = {
  invalid_question: "请填写一行完整的研究问题。",
  invalid_number: "请填写有限小数或分数。",
  invalid_rate: "缴费率应大于等于 0 且小于 1。请写明百分号，或使用小数或分数。",
  invalid_parameter: "参数超出模型范围，请核对相应字段。",
  invalid_horizon: "请填写 1 至 80 之间的整数。",
  numeric_range: "这组参数超出可靠计算范围，请检查边界附近的数值。",
  verification_failed: "独立核验未通过。请核对模型设定。"
};
let intake, calculation, playback, draft, record;

function message(id, text = "") {
  write($(id), text).hidden = !text;
}
function errorText(e) {
  if (!e.detail) return "无法读取计算结果，请确认本机服务仍在运行并重试。";
  const {code, path} = e.detail;
  return errors[code] ? [path, errors[code]].filter(Boolean).join(" · ") : e.message;
}
function busy(id, pending) {
  $(id).disabled = pending;
  $(id).setAttribute("aria-busy", String(pending));
}
function retire() {
  calculation?.abort();
  playback?.abort();
  calculation = playback = record = null;
  $("outcome").hidden = true;
  write($("state"), "待核对");
  busy("run", false);
  busy("replay", false);
  for (const id of ["computing", "run-error", "replay-status"]) message(id);
  for (const input of confirmations) input.checked = false;
  $("run").disabled = true;
}
function resetQuestion() {
  intake?.abort();
  draft = null;
  retire();
  $("draft").hidden = true;
  $("question").setAttribute("aria-invalid", "false");
  busy("prepare", false);
  message("error");
  message("progress", "问题已修改，请重新起草模型。");
}
function showList(id, lines) {
  $(id).replaceChildren(...lines.map(text => el("li", text)));
  $(id).hidden = lines.length === 0;
}

async function prepare(auto = false) {
  resetQuestion();
  const question = $("question").value.trim();
  if (!question || /[\r\n]/.test(question)) {
    message("progress");
    message("error", errors.invalid_question);
    $("question").setAttribute("aria-invalid", "true");
    return;
  }
  const job = intake = new AbortController();
  busy("prepare", true);
  message("progress", "正在识别问题和待确认假设…");
  try {
    const response = await post("ask", {question}, job.signal);
    if (job.signal.aborted) return;
    const data = response.data;
    const {id, title, reason} = data.recommendation;
    draft = response;
    write($("title"), title);
    write($("reason"), reason);
    write($("state"), statuses[data.status]);
    showList("limitations", data.limitations);
    const [url, caption] = Object.hasOwn(routes, id)
      ? routes[id] : ["/library#" + encodeURIComponent(id), "在模型库中查看"];
    write($("library"), caption + " ↗").href = url;
    const editable = id === "generations" && data.model?.kind === "olg.diamond"
      && ["needs_input", "needs_confirmation"].includes(data.status);
    $("review").hidden = !editable;
    $("handoff").hidden = editable || !data.model;
    $("handoff").open = false;
    write($("candidate"), data.model ? pretty(data.model) : "");
    if (editable) restore();
    else {
      const questions = data.questions.filter(q => !data.limitations.includes(q.text)
        && (data.status !== "unsupported" || q.field.startsWith("parameters."))).map(q => q.text);
      showList("pending", questions);
      $("followup").hidden = !questions.length;
    }
    $("draft").hidden = false;
    message("progress");
    if (!auto) $("title").focus();
  } catch (e) {
    if (job.signal.aborted) return;
    message("progress");
    message("error", errorText(e));
    $("question").setAttribute("aria-invalid", String(!!e.detail));
  } finally {
    if (!job.signal.aborted) busy("prepare", false);
  }
}

function restore() {
  $("editor").open = false;
  $("model").value = pretty(draft.data.model);
  readEditor();
}

// Avoid rounding quoted decimals or fractions through a binary percentage.
function normalized(text) {
  const token = text.trim();
  if (!token) return null;
  const match = /^(\d*)(?:\.(\d+))?\s*[%％]$/.exec(token);
  if (!match || !(match[1] || match[2])) return token;
  const whole = match[1].padStart(3, "0");
  const integer = whole.slice(0, -2).replace(/^0+(?=\d)/, "");
  return integer + "." + whole.slice(-2) + (match[2] || "");
}
function numeric(value) {
  const parts = String(value).split("/");
  return Number(parts[0]) / Number(parts[1] ?? 1);
}
// Use integer comparisons here. A tax of 0.99999999999999999 rounds to 1
// in a Number, while an actual 100% tax is inadmissible.
function allowed(value, allowZero) {
  const token = String(value);
  if (token.length > 1000) return false;
  const ratio = /^[+]?(\d+)\/([1-9]\d*)$/.exec(token);
  if (ratio) {
    const n = BigInt(ratio[1]);
    return (allowZero || n > 0n) && n < BigInt(ratio[2]);
  }
  const decimal = /^[+]?(\d+\.?\d*|\.\d+)(?:e([+-]?\d{1,3}))?$/i.exec(token);
  if (!decimal) return false;
  const [integer, part = ""] = decimal[1].split(".");
  const n = BigInt(integer + part);
  const scale = part.length - Number(decimal[2] || 0);
  if (!n) return allowZero;
  return scale > 0 && n < 10n ** BigInt(scale);
}
function percent(x, signed = false) {
  if (!Number.isFinite(x)) return "—";
  const sign = signed && x > 0 ? "+" : "";
  if (Math.abs(x) > 1e300) {
    const [mantissa, exponent] = x.toExponential(5).split("e");
    return sign + mantissa + "e+" + (Number(exponent) + 2) + "%";
  }
  return sign + fmt(x * 100, 6) + "%";
}
function rate(value) {
  const pct = percent(numeric(value));
  return pct === "100%" || pct === "—" || pct === "0%" && /[1-9]/.test(String(value).split("/")[0])
    ? String(value) : pct;
}
function note(id, value) {
  const [, output] = controls[id];
  const source = draft.data.provenance?.find(p => p.field === "parameters." + id);
  const origin = id === "periods" ? draft.data.model.periods : draft.data.model.parameters[id];
  const modified = String(value) !== String(origin);
  const label = modified ? "已修改" : source ? "来自问题" : "示例值";
  const shown = id === "periods" ? "1 至 80 代" : rate(value);
  $(output).classList.toggle("specified", modified || !!source);
  write($(output), value == null ? "请补充" : label + " · " + shown);
}

function ready() {
  const checked = confirmations.filter(input => input.checked).length;
  const bad = !$("model-error").hidden || Object.keys(controls).some(id => !$(id).value);
  $("run").disabled = !!calculation || checked !== confirmations.length || bad;
  write($("count"), bad ? "请先核对参数" : "已确认 " + checked + " / " + confirmations.length + " 项");
}
function validate(model) {
  let issue = "";
  const required = [];
  for (const id of Object.keys(controls)) {
    const value = id === "periods" ? model.periods : model.parameters[id];
    const missing = value == null || String(value).trim() === "";
    let reason = "";
    if (id === "periods") {
      if (!Number.isInteger(value) || value < 1 || value > 80) reason = errors.invalid_horizon;
    } else if (missing && id !== "alpha") {
      required.push(controls[id][0] + "是多少？");
    } else if (!allowed(value, id !== "alpha")) {
      reason = controls[id][0] + "格式或范围有误，请检查百分号。";
    }
    $(id).setAttribute("aria-invalid", String(!!reason));
    if (reason && !issue) issue = reason;
    note(id, value);
  }
  showList("pending", required);
  $("followup").hidden = !required.length;
  message("model-error", issue);
  $("download-model").disabled = !!issue || !!required.length;
  write($("state"), required.length ? "待补充参数" : "待核对");
  ready();
}
function readEditor() {
  retire();
  let model;
  try {
    model = modelInput();
    if (model?.kind !== "olg.diamond" || !model.parameters || Array.isArray(model.parameters)
        || typeof model.parameters !== "object") throw new Error();
  } catch {
    for (const id of Object.keys(controls)) $(id).disabled = true;
    $("download-model").disabled = true;
    $("model").setAttribute("aria-invalid", "true");
    message("model-error", "请检查 JSON 格式，保留 olg.diamond 模型与 parameters 参数对象。");
    ready();
    return;
  }
  $("model").setAttribute("aria-invalid", "false");
  for (const id of Object.keys(controls)) {
    $(id).disabled = false;
    $(id).value = (id === "periods" ? model.periods : model.parameters[id]) ?? "";
  }
  validate(model);
}
function modelInput() {
  return JSON.parse($("model").value, (key, value, context) => {
    if (key !== "periods" && typeof value === "number" && context?.source !== undefined
        && String(value) !== context.source) return context.source;
    return value;
  });
}
function editField(id) {
  retire();
  const model = modelInput();
  if (id === "periods") model.periods = $(id).value ? Number($(id).value) : null;
  else model.parameters[id] = normalized($(id).value);
  $("model").value = pretty(model);
  validate(model);
}

function direction(x) {
  return x > 0 ? "up" : x < 0 ? "down" : "";
}
function describe(r) {
  const {rows, model} = r;
  const {baseline_tax: base, payroll_tax: reform, alpha} = model.parameters;
  const sameDisplay = rate(base) === rate(reform) && String(base) !== String(reform);
  const display = value => sameDisplay ? String(value) : rate(value);
  write($("basis"), "缴费率 " + display(base) + " → " + display(reform)
    + "　·　资本产出弹性 " + alpha + "　·　" + model.periods + " 个出生队列");
  const chosen = [rows[0], rows[1], rows.at(-1)];
  $("highlights").replaceChildren(...chosen.map(({label, consumption_equivalent:x}) => {
    const panel = el("div");
    panel.append(el("span", label, "fine"), el("b", percent(x, true), direction(x)));
    return panel;
  }));
  const summary = chosen.map(({label, consumption_equivalent:x}) =>
    label + (x === 0 ? "未见变化" : x > 0 ? "受益" : "受损")).join("，") + "。";
  write($("interpretation"), summary + "消费等价变化指使基准消费与改革后效用相同的统一调整幅度。");
  const limit = Math.max(...rows.map(v => Math.abs(v.consumption_equivalent)));
  $("rows").replaceChildren(...rows.map(({label, delta_W:w, consumption_equivalent:x}) => {
    const size = limit ? 99 * (Math.abs(x) / limit) : 0;
    const bar = svg("svg", {viewBox:"0 0 200 16", preserveAspectRatio:"none", "aria-hidden":"true"});
    bar.append(svg("line", {x1:100, x2:100, y1:0, y2:16}),
      svg("rect", {x:x >= 0 ? 100 : 100 - size, y:3, width:size, height:10, rx:2}));
    const tr = el("tr");
    const head = el("th", label);
    head.scope = "row";
    const cell = el("td", null, "bar " + direction(x));
    cell.append(bar);
    tr.append(head, cell, el("td", percent(x,true), direction(x)), el("td", (w>0?"+":"") + fmt(w,6)));
    return tr;
  }));
  write($("edits"), pretty({provenance:r.provenance, defaults:r.defaults, edits:r.edits}));
  $("equations").replaceChildren(...r.compiled.equations.map(e =>
    row([e.id, el("code", e.expression), e.source])));
}
async function run(event) {
  event.preventDefault();
  if (!draft || $("review").hidden || $("run").disabled) return;
  playback?.abort();
  record = null;
  $("outcome").hidden = true;
  write($("state"), "求解中");
  const job = calculation = new AbortController();
  busy("run", true);
  message("run-error");
  message("replay-status");
  message("computing", "正在求解两条路径并核对每一代的预算…");
  // Forward the validated JSON as written, even for high precision literals.
  const request = '{"question":' + JSON.stringify(draft.data.question) + ',"review":{"confirmed":true,"assumptions":'
    + JSON.stringify(draft.data.assumptions) + ',"model":' + $("model").value + '}}';
  try {
    const result = await post("export_ask", request, job.signal);
    if (job.signal.aborted) return;
    if (result.data.result?.status !== "verified") {
      message("run-error", "两条路径未通过核验，请检查经济设定。");
      return;
    }
    describe(result.data.result);
    record = result.raw;
    write($("state"), "已核验");
    $("outcome").hidden = false;
    $("headline").focus();
  } catch (e) {
    if (!job.signal.aborted) message("run-error", errorText(e));
  } finally {
    if (!job.signal.aborted) {
      calculation = null;
      if (!record) write($("state"), "待核对");
      message("computing");
      busy("run", false);
      ready();
    }
  }
}
async function replay() {
  if (!record) return;
  const job = playback = new AbortController();
  busy("replay", true);
  message("replay-status", "正在重新计算…");
  try {
    const result = await post("replay_experiment", '{"record":' + record + '}', job.signal);
    if (!job.signal.aborted) message("replay-status",
      result.data.status === "reproduced" ? "复算结果一致" : "未能复现这份记录。");
  } catch (e) {
    if (!job.signal.aborted) message("replay-status", "复算失败。" + errorText(e));
  } finally {
    if (!job.signal.aborted) busy("replay", false);
  }
}

$("intake").addEventListener("submit", e => { e.preventDefault(); prepare(); });
$("question").addEventListener("input", resetQuestion);
$("example").addEventListener("click", () => { $("question").value = example; prepare(); });
$("reset").addEventListener("click", restore);
$("model").addEventListener("input", readEditor);
for (const id of Object.keys(controls)) $(id).addEventListener("input", () => editField(id));
for (const checkbox of confirmations) checkbox.addEventListener("change", () => {
  if (!checkbox.checked) {
    const remaining = confirmations.filter(input => input.checked);
    retire();
    for (const input of remaining) input.checked = true;
    write($("state"), "待核对");
  }
  ready();
});
$("review").addEventListener("submit", run);
$("draft-download").addEventListener("click", () => {
  if (draft) download(draft.raw, "ask-draft.json");
});
$("download-model").addEventListener("click", () => download($("model").value, "ask-model.json"));
$("download").addEventListener("click", () => { if (record) download(record, "ask-record.json"); });
$("replay").addEventListener("click", replay);
prepare(true);
