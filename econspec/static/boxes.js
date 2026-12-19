import {$, el, write, fmt, percent, svg, load, post, download} from "/lab.js";

const axes = {eta1:"生产弹性 η₁", eta2:"创新弹性 η₂", rate:"补贴率 τ", phi:"隐私成本 φ"};
const symbols = {eta1:"η₁", eta2:"η₂", rate:"τ", phi:"φ"};
const fixed = {phi:"隐私成本 φ", chi_s:"存储成本 χₛ", chi_c:"算力成本 χc", gamma:"替代弹性 γ", N:"初始品种数 N", theta:"知识溢出 θ"};
const metrics = {delta_W:"福利变化", delta_d:"共享量变化", gap_gain:"差距缩小量", market_gap:"原绝对差距", policy_gap:"新绝对差距"};
const verdict = {
  joint_improvement:["同时改善","yes"], joint_failure:["未同时改善","no"],
  mixed:["区域内两种结论并存","mixed"], undetermined:["未决","unsure"]
};
const reasons = {
  sign_overlap:"当前区间估计无法把两个目标与判定阈值分开。",
  zero_policy:"补贴率恒为零，两个市场相同。两项变化都精确为零，达不到严格判定阈值。",
  below_sign_tolerance:"变化太小，继续拆分也无法越过严格判定阈值。",
  entry_proposal:"没有找到可核查的进入根区间。",
  entry_lower:"进入方程在下端点未能统一判负。",
  entry_upper:"进入方程在上端点未能统一判正。",
  entry_bracket:"进入根的上下界未能通过检查。",
  storage_sign:"存储方程两端未能统一判定符号。",
  storage_bracket:"存储根区间未能通过检查。",
  zero_divisor:"分母区间包含零，无法安全地做区间除法。",
  numeric_range:"当前数值范围不足以包围解。",
  log_domain:"当前估计未能确认对数的自变量为正。"
};
const names = {max_depth:"已达到最大切分深度。", max_leaves:"子区间总上限已用尽。"};
const pretty = value => JSON.stringify(value, null, 2);
let example, request, record, result, region, pieces, selected, preview, zoom = 1;
let slices = {}, geometry = new Map(), visible = [], filtered = [];
const jobs = new Map();

function badge(node, status) {
  const [label, cls] = verdict[status];
  write(node, label).className = "badge " + cls;
  return node;
}
function status(id, message, cls = "") {
  write($(id), message).className = cls;
}
function errorMessage(error) {
  if (!error.detail) return "请确认本机服务仍在运行，然后重试。";
  const {code, path} = error.detail;
  const messages = {
    duplicate_box:"区域名称重复，请换一个名称。", invalid_id:"请使用不含空格、斜杠、句点和方括号的区域名称。",
    invalid_number:"请输入有限小数或分数，如 1/4。", invalid_box:"下界必须严格小于上界。",
    invalid_parameter:"参数超出允许范围，请检查端点与固定值。", invalid_budget:"请检查切分深度和子区间总上限。",
    record_too_large:"记录超出 4 MiB，请减少子区间上限或分开计算各区域。",
    missing_lean:"找不到指定的 Lean 工具链。仍可单独生成源码。",
    lean_busy:"另一个 Lean 检查正在运行，请稍后再试。",
    lean_version:"Lean 版本与项目要求不符。请查看生成记录中的 toolchain。",
    lean_failed:"Lean 未能完成检查。请核对本机安装和计算时限。"
  };
  return messages[code] ? path + " · " + messages[code] : error.message;
}
function invalidate() {
  request?.abort();
  for (const job of jobs.values()) job.abort();
  jobs.clear();
  record = result = region = preview = null;
  pieces = [];
  for (const id of ["library-source", "instance-source", "lean-record"]) $(id).onclick = null;
  for (const id of ["leaf-json", "audit-json", "regions", "map"]) $(id).replaceChildren();
  $("outcome").hidden = $("exports").hidden = $("error").hidden = true;
  $("lean-files").hidden = $("audit-detail").hidden = true;
  $("run").disabled = false;
  for (const id of ["verify", "audit", "replay", "lean"]) status(id+"-status", "");
  for (const id of ["verify", "audit", "replay", "export-lean", "check-lean"]) {
    $(id).removeAttribute("aria-busy");
    $(id).disabled = false;
  }
  write($("progress"), "设定已修改。请重新计算，以查看对应的区间。");
}

function textInput(id, value, label, required = true) {
  const input = el("input");
  input.type = "text";
  input.id = id;
  input.setAttribute("aria-label", label);
  input.value = value ?? "";
  input.required = required;
  input.autocomplete = "off";
  input.spellcheck = false;
  return input;
}
function renderInputs(boxes) {
  const root = $("inputs");
  root.replaceChildren();
  boxes.forEach((box, i) => {
    const group = el("div", null, "editor-row");
    const label = el("label", "区域 " + (i+1) + " 名称");
    label.append(textInput("id-"+i, box.id, label.textContent));
    group.append(label);
    for (const [key, name] of Object.entries(axes)) {
      const pair = el("div", name, "pair");
      pair.setAttribute("role", "group");
      pair.setAttribute("aria-label", name);
      const inputs = el("span");
      ["下界", "上界"].forEach((side, k) => {
        const input = textInput([key,i,k].join("-"), box[key]?.[k],
          "区域 " + (i+1) + " " + name + side, key === "eta1" || key === "eta2");
        input.placeholder = side;
        inputs.append(input);
      });
      pair.append(inputs);
      group.append(pair);
    }
    const remove = el("button", "移除");
    remove.type = "button";
    remove.setAttribute("aria-label", "移除区域 " + (i+1));
    remove.disabled = boxes.length === 1;
    remove.onclick = () => {
      invalidate();
      renderInputs(readInputs().filter((_, n) => i !== n));
    };
    group.append(remove);
    root.append(group);
  });
  $("limit").min = boxes.length;
  $("add").disabled = boxes.length >= 8;
  write($("edit-title"), "编辑 " + boxes.length + " 个区域与固定参数");
}
function readInputs() {
  return [...$("inputs").children].map((_, i) => {
    const box = {id:$("id-"+i).value.trim()};
    for (const key of Object.keys(axes)) {
      const vals = [0,1].map(k => $([key,i,k].join("-")).value.trim());
      if (vals.some(Boolean) || key.startsWith("eta")) box[key] = vals;
    }
    return box;
  });
}
function spec() {
  const base = structuredClone(example.base);
  for (const key of Object.keys(fixed)) base.parameters[key] = $("fixed-"+key).value.trim();
  return {base, boxes:readInputs(), rate:$("rate").value.trim(), sharing:$("sharing").value,
    max_depth:Number($("depth").value), max_leaves:Number($("limit").value)};
}
function fill(spec) {
  $("rate").value = spec.rate;
  $("sharing").value = spec.sharing || "closer_to_planner";
  $("depth").value = spec.max_depth ?? 16;
  $("limit").value = spec.max_leaves ?? 512;
  $("constants").replaceChildren(...Object.entries(fixed).map(([key, name]) => {
    const label = el("label", name);
    label.append(textInput("fixed-"+key, spec.base.parameters[key], name));
    return label;
  }));
  renderInputs(spec.boxes);
}
function findInvalid(path) {
  if (!path) return;
  const box = /^boxes\[(\d+)\]\.(\w+)(?:\[(\d+)\])?$/.exec(path);
  const fixed = /^base\.parameters\.(\w+)$/.exec(path);
  const id = box ? [box[2],box[1],...(box[2] === "id" ? [] : [box[3] || 0])].join("-")
    : fixed ? "fixed-" + fixed[1] : ({max_depth:"depth",max_leaves:"limit",rate:"rate"})[path];
  const input = $(id);
  if (!input) return;
  if ($("editor").contains(input)) $("editor").open = true;
  input.focus();
}
async function run() {
  const input = spec();
  invalidate();
  const job = request = new AbortController();
  $("run").disabled = true;
  write($("progress"), "正在按有理中点细分区域，并用区间运算检查每个子区间…");
  try {
    const response = await post("export_box", input, job.signal);
    if (job.signal.aborted) return;
    record = response;
    result = record.data.result;
    render();
    write($("progress"), "");
  } catch (error) {
    if (job.signal.aborted) return;
    invalidate();
    write($("progress"), "");
    write($("error"), errorMessage(error)).hidden = false;
    findInvalid(error.detail?.path);
  } finally {
    if (!job.signal.aborted) $("run").disabled = false;
  }
}
function preset(mode) {
  let input = example;
  if (mode === "mixed") input = {...example, max_depth:8, boxes:[
    {id:"transition", eta1:["0.15","0.35"], eta2:["0.65","0.85"]}
  ]};
  if (mode === "four") input = {...example, max_depth:7, boxes:[
    {id:"variable_rate", eta1:["0.16","0.36"], eta2:["0.65","0.85"], rate:["0.2","0.26"], phi:["0.08","0.14"]}
  ]};
  fill(input);
  $("editor").open = false;
  run();
}
$("add").onclick = () => {
  const rows = readInputs();
  let n = rows.length+1;
  while (rows.some(r => r.id === "area_" + n)) n++;
  invalidate();
  renderInputs([...rows, {id:"area_"+n, eta1:["0.1","0.2"], eta2:["0.6","0.95"]}]);
  $("id-"+rows.length).focus();
};
$("settings").addEventListener("submit", event => { event.preventDefault(); run(); });
$("settings").addEventListener("input", invalidate);
$("settings").addEventListener("invalid", e => {
  if ($("editor").contains(e.target)) $("editor").open = true;
}, true);
$("reset").onclick = () => preset();
$("mixed-example").onclick = () => preset("mixed");
$("four-example").onclick = () => preset("four");
$("print").onclick = () => window.print();
$("record-download").onclick = () => { if (record) download(record.raw, "box-record.json"); };
$("spec-download").onclick = () => { if (record) download(pretty(record.data.arguments), "policy-box.json"); };

// Endpoints from the service are exact integer or fraction strings. Normalize
// with BigInt before converting to pixels, even if both ends round to 0.5.
function fraction(token) {
  const [n, d="1"] = String(token).split("/");
  return [BigInt(n), BigInt(d)];
}
function approximate(token) {
  const [n,d] = fraction(token);
  return Number(n)/Number(d);
}
function compare(a, b) {
  const [n,d] = fraction(a), [p,q] = fraction(b);
  return n*q > p*d ? 1 : n*q < p*d ? -1 : 0;
}
function normalized(token, [lo,hi]) {
  const [n,d] = fraction(token), [a,b] = fraction(lo), [c,e] = fraction(hi);
  return Number((n*b - a*d) * e * 1000000000000n / (d * (c*b - a*e))) / 1e12;
}
const span = pair => "[" + pair.join(", ") + "]";
function ranges(box) {
  return Object.keys(axes).map(key => {
    const value = box[key] ? span(box[key]) : (key === "rate" ? result.rate : result.base.parameters[key]);
    return symbols[key] + " " + value;
  }).join("　");
}
function renderBounds(node, data) {
  if (!data.bounds) {
    node.replaceChildren(el("p", "缺少可核查的根区间，无法给出完整上下界。", "fine"));
    return;
  }
  const active = result.sharing === "closer_to_planner" ? "gap_gain" : "delta_d";
  const list = el("dl", null, "bounds");
  for (const key of ["delta_W",active,...Object.keys(metrics).filter(k => k !== "delta_W" && k !== active)]) {
    const line = el("div");
    const label = el("dt", metrics[key], key === "delta_W" || key === active ? "chosen" : "");
    const values = el("dd");
    data.bounds[key].forEach((value, i) => {
      const v = el("span");
      v.append(el("i", i ? "上界 " : "下界 "), String(value));
      values.append(v);
    });
    line.append(label, values);
    list.append(line);
  }
  node.replaceChildren(list);
}
function render() {
  const complete = result.status === "complete";
  const uniform = complete && result.regions.every(r => r.joint != null);
  const counts = result.counts;
  write($("headline"), counts.regions + " 个区域共划分为 " + counts.leaves + " 个闭子区间");
  write($("overall"), complete ? "全部子区间已判定" : counts.undetermined + " 个子区间未决")
    .classList.toggle("caution", !complete);
  const goal = result.sharing === "higher_quantity" ? "共享量增加" : "共享量更接近社会最优";
  write($("context"), "同时改善要求福利提高且" + goal + "。满足条件的子区间有 " +
    counts.joint_improvement + " 个，未同时改善的有 " + counts.joint_failure + " 个。");
  $("regions").replaceChildren(...result.regions.map(r => {
    const button = el("button");
    button.type = "button";
    const title = el("b", r.id);
    const row = el("div", null, "row");
    row.append(badge(el("span"), r.status), el("span", r.counts.leaves + " 块", "fine"));
    button.append(title,row);
    button.onclick = () => chooseRegion(r);
    return button;
  }));
  $("verify").disabled = $("audit").disabled = !complete;
  if (!complete) {
    status("verify-status", "仍有未决子区间，可重放计算。完整证书才可复验。");
    status("audit-status", "请先取得完整证书。");
  }
  $("export-lean").disabled = $("check-lean").disabled = !uniform;
  if (!uniform) status("lean-status", "需要每个区域都有统一判定，请缩小区域或调整切分上限。");
  $("outcome").hidden = $("exports").hidden = false;
  const first = result.regions.reduce((a,b) => b.counts.leaves > a.counts.leaves ? b : a);
  chooseRegion(first);
}
function chooseRegion(r) {
  region = r;
  pieces = r.leaves;
  zoom = 1;
  [...$("regions").children].forEach((b,i) => b.setAttribute("aria-pressed",String(result.regions[i] === r)));
  write($("region-name"), r.id + " · " + verdict[r.status][0]);
  write($("volume"), "已判定体积分数 " + r.certified_fraction + "（" + percent(approximate(r.certified_fraction)) + "）");
  write($("ranges"), ranges(r.box));
  const sharing = result.sharing === "higher_quantity" ? "共享量变化" : "差距缩小量";
  let text;
  if (r.joint === true) {
    text = "整个区域内，福利增量至少为 " + r.bounds.delta_W[0] + "，" + sharing + "至少为 " + r.bounds.sharing_gain[0] + "。";
    if (r.signs.delta_d === "negative") text += "共享量虽下降，但更接近社会最优。";
  } else if (r.joint === false) {
    text = "整个区域内都未同时改善。";
    if (r.signs.delta_W === "negative") text += "福利下降。";
    if (r.signs.delta_d === "negative") text += "共享量下降。";
    if (r.signs.gap_gain === "negative") text += "共享量与社会最优的差距扩大。";
    if (r.signs.gap_gain === "positive") text += "共享量与社会最优的差距缩小。";
  } else {
    text = (r.status === "mixed" ? "该区域内已找到两种相反判定。" : "暂时无法判定整个区域。") +
      "同时改善 " + r.counts.joint_improvement + " 块，未同时改善 " + r.counts.joint_failure +
      " 块，未决 " + r.counts.undetermined + " 块。";
  }
  status("conclusion", text, "tint " + (r.status === "undetermined" ? "caution" : verdict[r.status][1]));
  renderBounds($("regional"), r);
  $("filter").value = "all";
  for (const option of $("filter").options) option.disabled = option.value !== "all" && !r.counts[option.value];
  prepareSlices();
  const start = pieces.findIndex(p => p.status === "undetermined");
  applyFilter(Math.max(0, start));
}

function prepareSlices() {
  slices = {};
  $("slices").replaceChildren();
  for (const key of ["rate","phi"]) {
    if (!region.box[key]) continue;
    const edges = [...new Set(pieces.flatMap(p => p.box[key]))].sort(compare);
    const intervals = edges.slice(1).map((upper,i) => [edges[i],upper]);
    const label = el("label", symbols[key] + " 切片");
    const select = el("select");
    select.id = "slice-" + key;
    select.append(...intervals.map((pair,i) => new Option(span(pair),i)));
    select.onchange = () => {
      $("filter").value = "all";
      zoom = 1;
      applyFilter(pieces.findIndex(inSlice));
    };
    label.append(select);
    $("slices").append(label);
    slices[key] = {intervals,select};
  }
  $("slice-note").hidden = !Object.keys(slices).length;
}
function contains(outer, inner) {
  return compare(outer[0],inner[0]) <= 0 && compare(outer[1],inner[1]) >= 0;
}
function inSlice(piece) {
  return Object.entries(slices).every(([key,{intervals,select}]) => contains(piece.box[key],intervals[select.selectedIndex]));
}
function applyFilter(start) {
  filtered = pieces.map((_,i) => i).filter(i => $("filter").value === "all" || pieces[i].status === $("filter").value);
  $("piece").replaceChildren(...filtered.map(i => new Option("第 " + (i+1) + " 块 · " + verdict[pieces[i].status][0], i)));
  choosePiece(filtered.includes(start) ? start : filtered[0]);
}
function choosePiece(i) {
  selected = i;
  preview = null;
  $("piece").value = String(i);
  const at = filtered.indexOf(i);
  $("previous").disabled = at <= 0;
  $("next").disabled = at >= filtered.length - 1;
  for (const [key,{intervals,select}] of Object.entries(slices)) {
    const pair = pieces[i].box[key];
    if (!contains(pair, intervals[select.selectedIndex])) select.selectedIndex = intervals.findIndex(span => contains(pair,span));
  }
  visible = pieces.map((_, j) => j).filter(j => inSlice(pieces[j]));
  draw();
  inspect(i);
}
function inspect(i) {
  const piece = pieces[i];
  const hover = preview != null && i !== selected;
  write($("which"), (hover ? "预览 " : "") + "第 " + (i+1) + " 块 · 深度 " + piece.depth);
  badge($("leaf-status"), piece.status);
  write($("leaf-ranges"), ranges(piece.box));
  $("reason").hidden = !piece.reason;
  if (piece.reason) {
    const why = reasons[piece.reason] || "无法为这组参数得到可靠的区间估计。";
    write($("reason"), why + (names[piece.limit] || "") + "（" + piece.reason + "）");
  }
  renderBounds($("local"), piece);
  if ($("witness").open) write($("leaf-json"), pretty(piece));
}
$("witness").ontoggle = () => {
  if (region && $("witness").open) write($("leaf-json"), pretty(pieces[preview ?? selected]));
};
$("filter").onchange = () => applyFilter(selected);
$("piece").onchange = () => choosePiece(Number($("piece").value));
$("previous").onclick = () => choosePiece(filtered[filtered.indexOf(selected)-1]);
$("next").onclick = () => choosePiece(filtered[filtered.indexOf(selected)+1]);

const jointKey = {
  yes:["+", "同时改善"], no:["×", "未同时改善"], unsure:["?", "未决"]
};
const signKey = {
  yes:["+", "正"], no:["−", "负"], zero:["0", "零"], unsure:["?", "符号未定或没有界"]
};
function style(piece) {
  const metric = $("coloring").value;
  if (metric === "joint") return verdict[piece.status][1];
  return ({positive:"yes",negative:"no",zero:"zero"})[piece.signs?.[metric]] || "unsure";
}
function area(i) {
  const pair = key => pieces[i].box[key].map(token => normalized(token, region.box[key]));
  const [x1,x2] = pair("eta1"), [y1,y2] = pair("eta2");
  return {x1,x2,y1,y2,x:(x1+x2)/2,y:(y1+y2)/2};
}
function marker(i, hovering = false) {
  const name = hovering ? "hover" : "selected";
  $("map").querySelector("#"+name)?.remove();
  if (!geometry.has(i)) return;
  const frame = svg("g", {id:name, class:hovering ? "preview" : ""});
  for (const cls of ["frame halo", "frame"]) frame.append(svg("rect",{...geometry.get(i),class:cls}));
  $("map").append(frame);
}
function draw() {
  if (!region || $("outcome").hidden) return;
  const map = $("map");
  const width = Math.max(242, Math.round(map.getBoundingClientRect().width));
  const height = Math.max(255, Math.min(405, width*0.67));
  const compact = width < 430;
  const left = compact ? 46 : 62, top = 32, w = width - left - 22, h = height-top-55;
  map.setAttribute("viewBox", [0,0,width,height].join(" "));
  map.replaceChildren();
  geometry.clear();
  const key = $("coloring").value === "joint" ? jointKey : signKey;
  $("key").replaceChildren(...Object.entries(key).map(([color,[icon,label]]) => {
    const li = el("li");
    li.append(el("b",icon,color), label);
    return li;
  }));
  const center = area(selected);
  const scale = 1/zoom;
  const offset = mid => Math.min(1-scale, Math.max(0,mid-scale/2));
  const x0 = offset(center.x), y0 = offset(center.y);
  const px = f => left + w*(f-x0)/scale;
  const py = f => top + h - h*(f-y0)/scale;
  const ticks = compact ? 2 : 4;
  function axisLabels(range, start) {
    const [a,b] = range.map(approximate);
    const portions = Array.from({length:ticks+1},(_,i) => start+scale*i/ticks);
    const labels = portions.map(f => fmt(a+(b-a)*f, compact ? 4 : 6));
    if (labels.some(s => s.length > (compact ? 6 : 9)) || new Set(labels).size !== labels.length) {
      return {labels:portions.map(f => fmt(f*100,5)+"%"), relative:true};
    }
    return {labels,relative:false};
  }
  const xLabels = axisLabels(region.box.eta1,x0), yLabels = axisLabels(region.box.eta2,y0);
  for (let i=0;i<=ticks;i++) {
    map.append(svg("text",{x:left+w*i/ticks,y:top+h+18,"text-anchor":"middle"},xLabels.labels[i]),
      svg("text",{x:left-7,y:top+h-h*i/ticks+4,"text-anchor":"end"},yLabels.labels[i]));
  }
  map.append(svg("text",{x:left,y:16,class:"axis"},"创新数据弹性 η₂" + (yLabels.relative ? " · 区间位置" : "")),
    svg("text",{x:left+w/2,y:height-7,"text-anchor":"middle",class:"axis"},"生产数据弹性 η₁" + (xLabels.relative ? " · 区间位置" : "")));
  for (const i of visible) {
    const a = area(i), piece = pieces[i];
    const x = Math.max(left,px(a.x1)), y = Math.max(top,py(a.y2));
    const width = Math.min(left+w,px(a.x2))-x, height = Math.min(top+h,py(a.y1))-y;
    if (width <= 0 || height <= 0) continue;
    const rect = {x,y,width,height};
    geometry.set(i,rect);
    const cls = style(piece);
    const g = svg("g", {"data-piece":i, opacity:filtered.includes(i) ? 1 : 0.28});
    const block = svg("rect",{...rect,class:"block " + cls});
    block.append(svg("title",{},"第 "+(i+1)+" 块 · "+verdict[piece.status][0]+" · "+ranges(piece.box)));
    g.append(block);
    if (width >= 20 && height >= 18) {
      const dark = cls === "unsure" || cls === "zero";
      g.append(svg("text",{x:x+width/2,y:y+height/2+5,"text-anchor":"middle",class:dark?"icon dark":"icon"},key[cls][0]));
    }
    map.append(g);
  }
  marker(selected);
  if (preview != null) marker(preview,true);
  write($("magnification"), zoom+"×");
  $("smaller").disabled = $("whole").disabled = zoom === 1;
  $("larger").disabled = zoom === 64;
}
function magnify(factor) {
  zoom = Math.max(1,Math.min(64,zoom*factor));
  preview = null;
  inspect(selected);
  draw();
}
function selectFromMap(i) {
  if (!filtered.includes(i)) {
    $("filter").value = "all";
    applyFilter(i);
  } else choosePiece(i);
}
$("larger").onclick = () => magnify(2);
$("smaller").onclick = () => magnify(0.5);
$("whole").onclick = () => magnify(0);
$("coloring").onchange = draw;
$("map").addEventListener("pointerover", event => {
  const group = event.target.closest("[data-piece]");
  if (!group || event.pointerType !== "mouse") return;
  const i = Number(group.dataset.piece);
  if (i === preview) return;
  preview = i;
  inspect(i);
  marker(i === selected ? null : i,true);
});
$("map").addEventListener("pointerleave", () => {
  if (preview == null || !region) return;
  preview = null;
  inspect(selected);
  marker(null,true);
});
$("map").addEventListener("click", event => {
  const group = event.target.closest("[data-piece]");
  if (group) selectFromMap(Number(group.dataset.piece));
});
function neighbor(dx,dy) {
  const from = area(selected);
  let target = selected, score = Infinity;
  for (const i of visible) {
    if (i === selected) continue;
    const a = area(i);
    const forward = dx*(a.x-from.x) + dy*(a.y-from.y);
    if (forward <= 0) continue;
    const across = dx ? Math.max(a.y1-from.y,from.y-a.y2,0) : Math.max(a.x1-from.x,from.x-a.x2,0);
    const distance = forward + 3*across;
    if (distance < score) { score = distance; target = i; }
  }
  return target;
}
$("map").addEventListener("keydown", event => {
  if (event.ctrlKey || event.metaKey || event.altKey) return;
  const key = event.key;
  const moves = {ArrowUp:[0,1],ArrowDown:[0,-1],ArrowLeft:[-1,0],ArrowRight:[1,0]};
  if (moves[key]) selectFromMap(neighbor(...moves[key]));
  else if (key === "Home" || key === "End") selectFromMap(visible.at(key === "Home" ? 0 : -1));
  else if (["+", "=", "-", "Escape"].includes(key)) magnify(key === "Escape" ? 0 : key === "-" ? .5 : 2);
  else return;
  event.preventDefault();
});
new ResizeObserver(() => draw()).observe($("map").parentElement);

function verifyChecks(data) {
  if (data.valid) status("verify-status","复验通过，覆盖与 " + data.leaves + " 块区间估计均一致。","ok");
  else {
    const why = {coverage:"覆盖不完整或有重复",incomplete:"存在未决子区间",unproved_leaf:"子区间未能复验",
      mismatch:"公开上下界或汇总与复验不一致",invalid_path:"切分路径有误",malformed:"证书格式不正确"};
    status("verify-status","复验未通过。" + (why[data.reason] || data.reason || "") +
      (data.region ? " · " + data.region + " " + (data.path || "") : ""),"warning");
  }
}
function auditChecks(data) {
  const ok = data.status === "verified" && data.valid && !data.skipped;
  const label = ok ? "独立复核通过" : data.status === "partial" ? "独立复核未完成" : "独立复核未通过";
  status("audit-status", label + "。已检查 " + data.checked + " 块，跳过 " + data.skipped +
    " 块，报告 " + data.failures.length + " 项问题。", ok ? "ok" : "warning");
  write($("audit-json"), pretty(data));
  $("audit-detail").hidden = false;
}
function coverChecks(tool, response) {
  const data = response.data;
  const checked = data.status === "checked" && data.evidence?.coverage === "proved" &&
    data.evidence.theorem === "proved_conditional";
  const text = checked ? "Lean 已核对覆盖和汇总，并证明了以逐点估计为前提的条件定理。"
    : "已生成源码，尚未通过 Lean 检查。";
  status("lean-status", text + "工具链 " + data.toolchain, checked ? "ok" : "");
  const args = JSON.stringify({spec:record.data.arguments});
  const raw = '{"format_version":"2","tool":"' + tool + '","arguments":' + args + ',"result":' + response.raw + '}';
  $("library-source").onclick = () => download(data.library_source,"PolicyCover.lean","text/plain");
  $("instance-source").onclick = () => download(data.source,"Instance.lean","text/plain");
  $("lean-record").onclick = () => download(raw,"cover-record.json");
  $("lean-files").hidden = false;
}
async function check(tool, key) {
  if (!record || jobs.has(key)) return;
  const job = new AbortController();
  jobs.set(key,job);
  const buttons = key === "lean" ? [$("export-lean"),$("check-lean")] : [$(key)];
  for (const button of buttons) {
    button.disabled = true;
    button.setAttribute("aria-busy","true");
  }
  if (key === "lean") $("lean-files").hidden = true;
  if (key === "audit") $("audit-detail").hidden = true;
  status(key+"-status",tool === "check_cover" ? "正在本机运行 Lean，请稍候…" : "正在本机处理…");
  const input = key === "replay" ? '{"record":' + record.raw + '}' : key === "lean"
    ? {spec:record.data.arguments} : {spec:record.data.arguments,certificate:result};
  try {
    const response = await post(tool,input,job.signal);
    if (job.signal.aborted) return;
    if (key === "verify") verifyChecks(response.data);
    if (key === "audit") auditChecks(response.data);
    if (key === "lean") coverChecks(tool,response);
    if (key === "replay") {
      const ok = response.data.status === "reproduced";
      status("replay-status",ok ? "重新计算与原始记录一致。" : "复算结果不一致。",ok ? "ok" : "warning");
    }
  } catch (error) {
    if (!job.signal.aborted) status(key+"-status", "未完成。" + errorMessage(error),"warning");
  } finally {
    if (!job.signal.aborted) {
      for (const button of buttons) {
        button.disabled = false;
        button.removeAttribute("aria-busy");
      }
      jobs.delete(key);
    }
  }
}
$("verify").onclick = () => check("verify_box","verify");
$("audit").onclick = () => check("audit_box","audit");
$("replay").onclick = () => check("replay_experiment","replay");
$("export-lean").onclick = () => check("export_cover","lean");
$("check-lean").onclick = () => check("check_cover","lean");

async function start() {
  $("error").hidden = $("retry").hidden = true;
  write($("progress"),"正在读取示例…");
  try {
    example = await load("/policy_box.json");
    $("controls").disabled = false;
    preset();
  } catch (error) {
    write($("progress"), "");
    write($("error"), errorMessage(error)).hidden = false;
    $("retry").hidden = false;
  }
}
$("retry").onclick = start;
start();
