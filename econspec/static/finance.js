import {$,write,el,fmt,signed,percent,row,download,load,post,svg} from "./lab.js";

const names = ["production_compute","innovation_compute","data_purchase"];
const cap = c => c == null ? "不限" : fmt(c);
const states = {undetermined:"有未决区间",located:"已定位",no_crossing:"未发现平衡点",already_balanced:"零税已平衡"};
let example, request, result, raw;
function reset() {
  for (const key of names) $(key).value = fmt((example.model.subsidies[key] || 0)*100);
  $("upper").value = fmt(example.upper * 100);
  $("ownership").value = "100";
  $("rent").value = "0";
  $("steps").value = example.steps;
  $("caps").value = example.capacities.map(cap).join(", ");
  $("more").open = false;
  calculate();
}
function value(id) {
  const [mantissa,expo=0] = $(id).value.toLowerCase().split("e");
  const fraction = Number(mantissa+"e"+(Number(expo)-2));
  if (!Number.isFinite(fraction) || (!fraction && $(id).valueAsNumber !== 0)) throw new Error("比例超出可表示范围。");
  return fraction;
}
function spec() {
  const model = structuredClone(example.model);
  model.subsidies = Object.fromEntries(names.map(k=>[k,value(k)]));
  model.household_data_share = value("ownership");
  model.public_rent_share = value("rent");
  if (Object.values(model.subsidies).some(s=>s>=1)) throw new Error("各项补贴率应小于 100%。");
  if (!model.household_data_share) throw new Error("家庭至少要保留一部分数据收益权。");
  const upper = value("upper");
  if (upper <= 0 || upper >= 1) throw new Error("最高税率需大于 0 且小于 100%。");
  let last = Infinity;
  const capacities = $("caps").value.split(/[,，]/).map((part,index)=>{
    const s=part.trim();
    if (!index && s === "不限") return null;
    const n=Number(s);
    if (!/^(?:\d+\.?\d*|\.\d+)(?:e[+-]?\d+)?$/i.test(s) || !(n > 0 && n < last))
      throw new Error("算力上限需为逐档降低的正数，用逗号分隔。第一档可以写「不限」。");
    last = n;
    return n;
  });
  if (capacities.length>12) throw new Error("请保留至多 12 档算力上限。");
  return {model,capacities,upper,steps:$("steps").valueAsNumber};
}
function clear() {
  request?.abort();
  request=result=raw=null;
  $("error").hidden=$("results").hidden=$("save").hidden=true;
  $("run").disabled=false;
  write($("progress"),"设定已变化，请重新计算。");
}
function error(message) {
  write($("progress"),"");
  write($("error"),message).hidden=false;
}
async function calculate() {
  clear();
  const current=new AbortController();
  request=current;
  $("run").disabled=true;
  write($("progress"),"正在求解各税率的均衡并检查财政缺口…");
  try {
    const response=await post("export_financing",spec(),current.signal);
    if (request!==current) return;
    result=response.data.result;
    raw=response.raw;
    render();
    write($("progress"),"");
  } catch(e) {
    if (request!==current) return;
    clear();
    error(e.message);
  } finally {
    if (request===current) $("run").disabled=false;
  }
}
function render() {
  $("results").hidden=$("save").hidden=false;
  const s=result.summary;
  write($("headline"),s.schedules+" 档上限中定位到 "+s.located+" 个税率候选，"+s.reversals.length+" 档出现福利由升转降");
  $("case").replaceChildren(...result.cases.map((c,i)=>new Option(cap(c.capacity),i)));
  const rows=[];
  result.cases.forEach((c,i)=>{
    const zero=c.status==="already_balanced";
    for (const candidate of c.candidates.length? c.candidates : [null]) {
      const p=zero ? c.grid[0] : candidate?.point;
      const gain=zero?c.reference.delta_W:candidate?.delta_W;
      const button=el("button",cap(c.capacity),"text");
      button.type="button";
      button.onclick=()=>{ $("case").value=i; inspect(); $("case").focus(); };
      const tr=row([button,signed(c.reference?.delta_W),percent(p?.rate),signed(gain),
        fmt(p?.tax_base),fmt(p?.data_tax),fmt(p?.subsidy),states[c.status]]);
      tr.dataset.case=i;
      tr.children[3].className=gain < 0?"down":gain > 0?"up":"";
      rows.push(tr);
    }
  });
  $("choices").replaceChildren(...rows);
  inspect();
}
function inspect() {
  const current=result.cases[+$("case").value];
  for (const tr of $("choices").children) tr.classList.toggle("selected",tr.dataset.case===$("case").value);
  const list=current.candidates.map(b=>"税率约 "+percent(b.point.rate)+"，补贴支出 "+fmt(b.point.subsidy)+
    "，公共收入 "+fmt(b.point.revenue)+"，剩余定额税 "+fmt(b.point.gap,4)+"。").join(" ");
  const initial=current.grid[0];
  const fallback=current.status==="already_balanced"?"数据所得税率为 0 时，已有收入正好覆盖支出。":
    current.status==="undetermined"?"部分税率未能完成核验。请检查记录中的未决区间。":
    "本次网格未发现收支平衡点。可提高税率上限或缩小初始网格间距。";
  write($("reading"), (initial.status==="verified"?"零税率时的定额税为 "+signed(initial.gap)+"。":"")+
    (list || fallback)+(current.unresolved_intervals.length?"尚有 "+current.unresolved_intervals.length+" 个区间未解决。":""));
  $("points").replaceChildren(...current.grid.map(p=>row([percent(p.rate),fmt(p.tax_base),fmt(p.d),fmt(p.K_c2),
    fmt(p.revenue),fmt(p.subsidy),p.status==="verified"?signed(p.gap):"未求解",fmt(p.W)])));
  plot();
}
function plot() {
  const graph=$("graph");
  if (!result || !graph.clientWidth) return;
  const current=result.cases[+$("case").value];
  const points=[...current.grid,...current.candidates.map(c=>c.point)].sort((a,b)=>a.rate-b.rate);
  const width=graph.clientWidth, height=graph.clientHeight, l=54, r=width-15,t=15,b=height-37;
  const ceiling=Math.max(...points.flatMap(s=>[s.revenue || 0,s.subsidy || 0])) || 1;
  const X=rate=>l+(r-l)*rate/result.upper, Y=value=>b-(b-t)*(value/ceiling);
  graph.replaceChildren();
  for (let i=0;i<=4;i++) {
    const y=Y(ceiling*(i/4));
    graph.append(svg("line",{x1:l,x2:r,y1:y,y2:y,class:"grid"}),
      svg("text",{x:l-8,y:y+4,"text-anchor":"end"},fmt(ceiling*(i/4),3)));
  }
  const n=width<420?2:width<700?4:8;
  for (let i=0;i<=n;i++) {
    const rate=result.upper*i/n;
    graph.append(svg("text",{x:X(rate),y:height-11,"text-anchor":i===n?"end":i?"middle":"start"},fmt(rate*100,4)+"%"));
  }
  for (const [key,cls] of [["revenue","income"],["subsidy","cost"]]) {
    let start=true,path="";
    for (const p of points) {
      if (p.status!=="verified") { start=true; continue; }
      path+=(start?"M":"L")+X(p.rate)+" "+Y(p[key]);
      start=false;
    }
    if (path) graph.append(svg("path",{class:cls,d:path}));
  }
  for (const {point:p} of current.candidates) {
    const x=X(p.rate),y=Y(p.subsidy);
    graph.append(svg("line",{class:"guide",x1:x,x2:x,y1:t,y2:b}),svg("circle",{cx:x,cy:y,r:5}));
  }
}
$("reset").onclick=reset;
$("design").onsubmit=e=>{ e.preventDefault(); calculate(); };
$("design").oninput=clear;
$("design").addEventListener("invalid",e=>{if ($("more").contains(e.target)) $("more").open=true;},true);
$("case").onchange=inspect;
$("save").onclick=()=>{ if (raw) download(raw,"econspec-financing.json"); };
new ResizeObserver(plot).observe($("graph"));
try {
  example=await load("/income_financing.json");
  $("settings").disabled=$("reset").disabled=false;
  reset();
} catch(e) {error(e.message);}
