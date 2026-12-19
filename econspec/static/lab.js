// Keep the original wire representation for replay, including all decimal strings.
export const $ = id => document.getElementById(id);
export const write = (node, value) => { node.textContent = value; return node; };
export const el = (tag, value, cls) => {
  const node = document.createElement(tag);
  if (cls) node.className = cls;
  if (value != null) write(node,value);
  return node;
};
export const fmt = (x,n=6) => x == null ? "—" : Number(Number(x).toPrecision(n)).toString();
export const signed = x => (x > 0 ? "+" : "") + fmt(x);
export const percent = x => x == null ? "—" : fmt(x*100,7) + "%";
export function row(cells) {
  const tr=el("tr");
  for (const value of cells) {
    const td=el("td");
    if (value instanceof Node) td.append(value);
    else write(td, value ?? "—");
    tr.append(td);
  }
  return tr;
}
export function download(text, name, mime="application/json") {
  const anchor = document.createElement("a");
  const url = URL.createObjectURL(new Blob([text], {type:mime + ";charset=utf-8"}));
  anchor.href = url;
  anchor.download = name;
  anchor.click();
  setTimeout(() => URL.revokeObjectURL(url),5000);
}
export async function load(url, signal) {
  const response = await fetch(url, {signal});
  if (!response.ok) throw new Error("读取失败，请确认本机服务仍在运行。");
  return response.json();
}
export async function post(tool, spec, signal) {
  const response = await fetch("/api/"+tool, {
    method:"POST", signal, headers:{"Content-Type":"application/json"},
    body:typeof spec === "string" ? spec : JSON.stringify(spec)
  });
  const raw = await response.text();
  const data = JSON.parse(raw);
  if (!response.ok) {
    const e = data.error || {};
    const message = (e.path ? e.path + " · " : "") + (e.message || e.code || "计算未完成");
    throw Object.assign(new Error(message), {detail:e});
  }
  return {raw, data};
}
export function svg(tag, attrs, textContent) {
  const node = document.createElementNS("http://www.w3.org/2000/svg",tag);
  for (const [key, value] of Object.entries(attrs)) node.setAttribute(key, value);
  if (textContent != null) write(node,textContent);
  return node;
}
