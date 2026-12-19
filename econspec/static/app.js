import {num, priceDigits, drawPrice, drawBox} from './charts.js'
const $ = id => document.getElementById(id)
const set = (id, value) => { $(id).textContent = value }
const pretty = x => JSON.stringify(x, null, 2)
const describe = (error) => error instanceof TypeError ? '暂时无法连接本地求解器。请确认 EconSpec 服务正在运行。' : error.message
const errorNames = {
  share_sum: '各商品的支出份额之和必须恰好为 1。可使用分数。',
  invalid_share: '每个份额必须严格介于 0 和 1 之间。',
  negative_endowment: '禀赋不能为负。',
  zero_wealth: '每人至少持有一种商品。',
  zero_supply: '每种商品的总供给必须为正。',
  unknown_numeraire: '请选择商品列表中的计价物。',
  invalid_grid: '网格取值应大于 0、小于 1，且互不重复。',
  empty_search: '没有符合偏好条件的组合。请补充网格取值。',
  grid_size: '请为每位消费者指定 1 至 17 个取值。',
  nonpositive_transfer: '请回到转移实验，将转移量设为正数再搜索。',
  missing_lean: '当前环境未找到 Lean。可用项目虚拟环境运行服务，或下载源码后按下方说明检查。',
  lean_busy: '另一次检查仍在运行，请稍后重试。',
  invalid_number: '请输入有限小数或分数，例如 0.25 或 1/4。',
  duplicate_agent: '消费者编号不能重复。',
}
async function call(name, args, signal, keepText = false) {
  const response = await fetch('/api/' + name, {
    method: 'POST', headers: {'Content-Type': 'application/json'},
    body: typeof args === 'string' ? args : JSON.stringify(args), signal,
  })
  if (response.ok && keepText) return response.text()
  const data = await response.json()
  if (!response.ok) {
    const {path, message, code} = data.error
    throw new Error(`${path || '请求'} · ${errorNames[code] || message || code}`)
  }
  return data
}
function download(name, data) {
  const json = name.endsWith('.json')
  const blob = new Blob([json && typeof data !== 'string' ? pretty(data) + '\n' : data], {type: json ? 'application/json' : 'text/plain'})
  const link = document.createElement('a')
  link.href = URL.createObjectURL(blob)
  link.download = name
  link.click()
  setTimeout(() => URL.revokeObjectURL(link.href), 1000)
}
function togglePair(first, second, selected) {
  $(first).setAttribute('aria-pressed', String(!selected))
  $(second).setAttribute('aria-pressed', String(selected))
}
function alertUser(message = '') {
  $('notice').hidden = !message
  set('notice', message)
}
function dialog(title, html) {
  set('dialog-title', title)
  $('details').innerHTML = html
  $('dialog').showModal()
}
$('close').onclick = () => $('dialog').close()
$('dialog').addEventListener('click', event => {
  if (event.target !== $('dialog')) return
  const box = $('dialog').getBoundingClientRect()
  if (event.clientX < box.left || event.clientX > box.right || event.clientY < box.top || event.clientY > box.bottom) $('dialog').close()
})

let experiment, latestScan, inflight, timer, locate, exact = false, boxMode = false
const stockIds = ['ax','ay','bx','by']
function inputs() {
  const agents = ['A', 'B'].map(id => {
    const alpha = +$('alpha' + id).value
    const x = +$(id.toLowerCase() + 'x').value, y = +$(id.toLowerCase() + 'y').value
    return {id, shares: {x: (alpha/100).toFixed(2), y: ((100-alpha)/100).toFixed(2)}, endowment: {x, y}}
  })
  return {
    model: {kind: 'exchange.cobb_douglas', goods: ['x','y'], numeraire: 'y', agents},
    transfer: {good: 'y', from: 'B', to: 'A', amount: (+$('amount').value / 10).toFixed(1)},
  }
}
function controls() {
  $('amount').max = +$('by').value * 10
  set('max', $('by').value)
  for (const [key, output, scale, digits] of [['alphaA','valA',100,2],['alphaB','valB',100,2],['amount','valT',10,1]]) {
    const slider = $(key)
    const label = (+slider.value / scale).toFixed(digits)
    set(output, label)
    slider.setAttribute('aria-valuetext', label)
    slider.style.setProperty('--position', (slider.value - slider.min) / (slider.max - slider.min) * 100 + '%')
  }
}
function schedule(delay = 30) {
  controls()
  inflight?.abort()
  clearTimeout(timer)
  for (const key of ['save','show-proof','derivation']) $(key).disabled = true
  $('lab').setAttribute('aria-busy', 'true')
  timer = setTimeout(recompute, delay)
}
async function recompute() {
  const args = inputs()
  const key = JSON.stringify(args.model)
  inflight = new AbortController()
  const signal = inflight.signal
  try {
    const {good, from, to} = args.transfer
    const max = args.model.agents[1].endowment.y
    const amounts = Array.from({length:11}, (_, i) => (i * max / 10).toFixed(1))
    const scan = latestScan?.key === key ? latestScan.data :
      call('comparative_statics', {model: args.model, transfer: {good,from,to}, amounts}, signal)
    const [trial, data] = await Promise.all([call('counterfactual', args, signal), scan])
    if (signal.aborted) return
    latestScan = {key, data}
    experiment = {args, trial, curve: data}
    alertUser()
    renderTrial()
    for (const id of ['save','show-proof','derivation']) $(id).disabled = false
  } catch (err) {
    if (!signal.aborted) {
      alertUser(describe(err))
      experiment = locate = null
      for (const id of ['price0','price1','change']) set(id, '—')
      for (const id of ['chart','allocations','check-list']) $(id).replaceChildren()
      set('verified', '未核验')
      set('interpret', '当前参数尚无求解结果。调整参数可重试。')
    }
  } finally {
    if (!signal.aborted) $('lab').setAttribute('aria-busy','false')
  }
}
function decimal(x, places = 4) {
  const v = num(x)
  if (v !== 0 && Math.abs(v) < 10 ** -places) return v.toPrecision(3)
  return v.toFixed(places)
}
function renderTrial() {
  const {trial} = experiment
  const pct = num(trial.relative_price_changes.x) * 100
  const places = priceDigits(trial)
  set('price0', decimal(trial.baseline.prices.x, places))
  set('price1', decimal(trial.after.prices.x, places))
  set('change', (pct > 0 ? '+' : '') + decimal(pct, 2) + '%')
  $('change').className = pct > 0 ? 'positive' : pct < 0 ? 'negative' : ''
  for (const id of ['price0','price1','change']) {
    $(id).classList.toggle('long', $(id).textContent.length > 7)
  }
  const k = num(trial.two_good_identity.slope)
  set('interpret', k === 0 ? '两人对 x 的支出份额相等，转移不会改变相对价格。' :
    `A 对 x 的支出份额${k > 0 ? '高' : '低'}于 B。每转移 1 单位 y，相对价格${k > 0 ? '上升' : '下降'} ${decimal(Math.abs(k))}。`)
  renderChart()
  renderAllocation()
  const checks = [trial.baseline.checks,trial.after.checks]
  const valid = checks.every(c => c.valid)
  set('verified', valid ? '两组均通过' : '核验失败')
  $('check-list').innerHTML = ''
  for (const [label, field] of [['预算约束','budget_residuals'],['最优支出份额','share_residuals'],
    ['市场出清','market_residuals'],['Walras 定律','walras_residual'],['计价物归一化','numeraire_residual']]) {
    const allZero = x => typeof x === 'string' ? x === '0' : Object.values(x).every(allZero)
    const pass = checks.every(c => allZero(c[field]))
    const icon = pass ? 'i-check' : 'i-close'
    $('check-list').insertAdjacentHTML('beforeend', `<div class="row"><span><svg><use href="#${icon}"/></svg>${label}</span><span>${pass ? '残差 0' : '非零残差'}</span></div>`)
  }
}
function renderChart() {
  if (!experiment || $('lab').hidden) return
  const {trial, curve} = experiment
  set('chart-title', boxMode ? '转移后交换盒' : '均衡相对价格')
  locate = boxMode ? drawBox($('chart'), trial) : drawPrice($('chart'), trial, curve.points)
}
function renderAllocation() {
  if (!experiment) return
  const format = q => exact ? q : decimal(q)
  const {baseline, after} = experiment.trial
  let html = ''
  for (const id of ['A','B']) {
    for (const state of [baseline,after]) {
      const c = state.allocations[id]
      html += `<tr><td class="${id.toLowerCase()}"><b class="tag">${id}</b></td>
        <td>${state === baseline ? '转移前' : '转移后'}</td>
        <td>${format(state.incomes[id])}</td><td>${format(c.x)}</td><td>${format(c.y)}</td></tr>`
    }
  }
  $('allocations').innerHTML = html
}
for (const id of ['alphaA','alphaB','amount']) $(id).oninput = () => schedule()
for (const id of stockIds) {
  const input = $(id)
  input.onchange = () => {
    if (input.value === '' || !input.validity.valid) {
      input.value = input.defaultValue
      alertUser('实验页的初始禀赋支持 1 至 50 的整数。其他数值可在模型编辑器中输入。')
      return
    }
    input.defaultValue = input.value
    schedule()
  }
  input.onkeydown = e => { if (e.key === 'Enter') input.blur() }
}
$('reset').onclick = () => {
  $('alphaA').value = 70
  $('alphaB').value = 30
  for (const id of stockIds) $(id).value = $(id).defaultValue = '5'
  controls()
  $('amount').value = 20
  schedule(0)
}
$('chart').onclick = event => {
  if (!locate || boxMode || $('lab').getAttribute('aria-busy') === 'true') return
  const fraction = locate(event.clientX - $('chart').getBoundingClientRect().left)
  $('amount').value = Math.round(fraction * $('amount').max)
  schedule(0)
}
new ResizeObserver(renderChart).observe($('chart'))
for (const [i, key] of ['price-mode','box-mode'].entries()) {
  $(key).onclick = () => {
    boxMode = Boolean(i)
    togglePair('price-mode','box-mode',boxMode)
    renderChart()
  }
}
for (const [i, key] of ['decimal','exact'].entries()) {
  $(key).onclick = () => {
    exact = Boolean(i)
    togglePair('decimal','exact',exact)
    renderAllocation()
  }
}
$('save').onclick = () => download('EconSpec-transfer.json', {
  format_version: '2', tool: 'counterfactual', arguments: experiment.args, result: experiment.trial, comparative_statics: experiment.curve,
})

schedule(0)
$('derivation').onclick = () => {
  const {trial} = experiment
  const {numerator_before: n, denominator: d, share_gap: gap, slope} = trial.two_good_identity
  dialog('从需求到均衡价格', `
    <h3>1　预算与最优需求</h3>
    <p>记初始禀赋为 (xᵢ, yᵢ)，商品 y 的价格固定为 1。消费者将收入 mᵢ 的比例 αᵢ 用于购买 x。</p>
    <div class="formula">mᵢ = p xᵢ + yᵢ<br>cₓᵢ = αᵢ mᵢ / p　　cᵧᵢ = (1 − αᵢ) mᵢ</div>
    <h3>2　令总需求等于总供给</h3>
    <p>将 x 的需求代入出清条件。由于每人花完预算，y 市场也随之出清。求解器会再核验一次两个市场。</p>
    <div class="formula">N = Σᵢ αᵢ yᵢ = ${n}<br>D = Σᵢ (1 − αᵢ) xᵢ = ${d}<br>p₀ = N / D = ${trial.baseline.prices.x}</div>
    <h3>3　从 B 向 A 转移商品 y</h3>
    <p>转移不改变 D。A 每增加 1 单位 y，B 就减少 1 单位，分子 N 净增加 α<sub>A</sub> − α<sub>B</sub>。由于 D 严格为正，正转移的价格变动方向取决于两人的份额差。</p>
    <div class="formula">α<sub>A</sub> − α<sub>B</sub> = ${gap}<br>
    Δp = τ (α<sub>A</sub> − α<sub>B</sub>) / D = (${trial.transfer.amount}) × (${slope}) = ${trial.price_changes.x}<br>
    p₁ = p₀ + Δp = ${trial.after.prices.x}</div>`)
}
$('show-proof').onclick = async () => {
  const args = experiment.args
  try {
    const proof = await call('export_lean', args)
    dialog('Lean 实例证书', `
      <p>通用定理针对两人两商品有理数经济，证明最优需求、均衡价格唯一性和转移方向。当前实例还核对 Python 生成的方程系数、两人的收入与消费量。</p>
      <div class="proof-panel">
        <button class="primary" id="check-proof"><svg><use href="#i-shield"/></svg>运行 Lean 检查</button>
        <p id="proof-state" aria-live="polite">已生成源码，尚未验证。</p>
      </div>
      <div class="actions">
        <a class="button" href="/EconSpec.lean" download="EconSpec.lean">下载通用定理</a>
        <button id="save-proof">下载实例</button>
      </div>
      <h3>独立复验</h3>
      <p>将两个文件放在同一目录，用 Lean 4.24.0 运行以下命令。成功时 <code>checked</code>、<code>coefficients</code> 和 <code>quantities</code> 只应依赖标准公理。</p>
      <pre>lean -o EconSpec.olean EconSpec.lean\nLEAN_PATH=. lean Instance.lean</pre>
      <details><summary>查看当前实例源码</summary><pre id="lean-source"></pre></details>`)
    set('lean-source', proof.source)
    $('save-proof').onclick = () => download('Instance.lean', proof.source)
    const button = $('check-proof'), state = $('proof-state')
    button.onclick = async () => {
      button.disabled = true
      state.textContent = '正在编译通用定理并核验当前实例…'
      try {
        const report = await call('check_lean', args)
        if (report.status !== 'checked' || report.source !== proof.source) {
          throw new Error('返回的证书与当前源码不一致，请重新检查。')
        }
        const dependencies = [...new Set(Object.values(report.axioms).flat())]
        state.textContent = '核验通过。公理依赖为 ' + dependencies.join('、') + '。'
        state.className = 'positive'
        button.textContent = '下载检查记录'
        button.onclick = () => download('EconSpec-lean.json', {format_version: '2', tool: 'check_lean', arguments: args, result: report})
      } catch (error) {
        state.textContent = describe(error)
        state.className = 'error'
      } finally {
        button.disabled = false
      }
    }
  } catch (error) { alertUser(describe(error)) }
}
$('help').onclick = () => dialog('使用 EconSpec', `
  <h3>试一次转移实验</h3>
  <p>调整支出份额、转移量和初始禀赋，或点击价格曲线选择转移量。尝试让 A 和 B 的份额相等，再交换两人的份额，观察变化方向。实验页的禀赋采用 1 到 50 的整数。</p>
  <h3>读懂交换盒</h3>
  <p>盒子的宽和高分别等于 x、y 的总禀赋。A 从左下角读数，B 从右上角反向读数。青绿与橙色曲线分别是两人的无差异曲线。虚线为预算线，穿过转移后的禀赋点 ω 和均衡消费点 E。若初始配置已是当前价格下的最优选择，两点重合。</p>
  <h3>检验命题、修改模型</h3>
  <p>在命题检验页改变偏好条件，搜索相反结论。网格未命中只能说明这些取值下没有反例。模型编辑器可加载不同类型的模型。纯交换模型支持 1 至 32 位消费者、2 至 12 种商品。</p>
  <h3>复现与自动化</h3>
  <p>“导出实验”保存模型、转移、两组精确解与曲线数据。点击“Lean 证书”可检查当前实例并下载源码和核验记录。用 <code>python3 -m econspec replay 文件名.json</code> 可复算下载记录。运行 <code>python3 -m econspec tools</code> 可查看 AI 工具的输入格式。</p>
  <p class="tip">实验只在本机运行。刷新会恢复默认参数，请先导出需要保留的结果。</p>`)
$('model-schema').onclick = () => dialog('模型格式', `
  <p>模型的 <code>kind</code> 指定求解方式。请粘贴单个模型，研究计划和导出记录有各自的入口。</p>
  <p>“数据与算力”载入论文表 1。调整 parameters 可同时求解社会最优和市场均衡。计算采用浮点数，个别参数省略时使用表 1 的值。<a href="/data-compute">查看图表与核验记录</a>。</p>
  <p><code>policy.innovation_compute</code> 求解给定补贴率的市场均衡。要比较不同补贴率，可前往<a href="/research">政策研究</a>。</p>
  <p><code>static.competitive</code> 支持声明家庭、企业和市场。<code>equilibrium.capacity</code> 另有生产容量上限。</p>
  <p><code>optimization.separable</code> 描述单个主体的优化问题。求解时请区分最优解、一阶条件候选点和未收敛三种结果。</p>
  <h3>纯交换模型</h3>
  <p>纯交换模型采用 Cobb–Douglas 偏好和精确分数。编辑不会更改实验页的参数。</p>
  <p><code>goods</code> 列出 2 至 12 种商品。<code>numeraire</code> 是其中一种，价格固定为 1。</p>
  <p><code>agents</code> 包含 1 至 32 位消费者，每人有唯一的 <code>id</code>。<code>shares</code> 和 <code>endowment</code> 必须显式列出全部商品。</p>
  <p>每个支出份额严格为正，各人的份额之和恰为 1。禀赋允许为 0，但每人至少拥有一种商品，且每种商品都有正供给。精确分数请加引号，如 <code>"2/3"</code>。</p>
  <p>“编译方程”输出矩阵与右端项，行、列按 goods 的顺序排列，计价物对应的方程替换为价格归一化。</p>`)

let claimJob, lastSearch
function clearSearch() {
  claimJob?.abort()
  lastSearch = null
  $('search').disabled = false
  $('load-witness').hidden = $('apply-witness').hidden = $('save-search').hidden = true
  $('summary').innerHTML = '<p class="empty">设置命题后，点击“搜索反例”。</p>'
}
function showSearch(report) {
  const {checked, violations, directions, witness} = report
  const tally = [
    ['价格上升', directions.increases], ['保持不变', directions.unchanged], ['价格下降', directions.decreases],
  ].map(([name,value]) => `<div><span>${name}</span><strong>${value}</strong></div>`).join('')
  $('summary').innerHTML = `
    <h3>${witness ? '找到反例' : '当前网格未发现反例'}</h3>
    <p>共检验 ${checked} 组符合条件的偏好，其中 ${violations} 组违反命题。</p>
    <div class="tally">${tally}</div>`
  if (!witness) {
    $('summary').insertAdjacentHTML('beforeend', '<p class="tip">这只涵盖指定的有限网格，不能据此推出一般性结论。可在转移实验中查看价格变化公式和 Lean 证明。</p>')
    return
  }
  const [a,b] = witness.model.agents.map(i => i.shares.x)
  const p = witness.baseline.prices.x, q = witness.after.prices.x
  const change = num(witness.price_changes.x)
  $('summary').insertAdjacentHTML('beforeend', `
    <h3>一组可复核的反例</h3>
    <p>A 的份额为 ${a}，B 为 ${b}。转移 ${witness.transfer.amount} 单位 y 后，x 的相对价格${change === 0 ? '保持在' : '从 ' + p + (change > 0 ? ' 上升到' : ' 下降到')} ${q}。</p>
    <p class="tip">两组解都通过预算、最优支出份额和出清核验。下载结果可查看精确价格、消费与各项残差。</p>`)
  const fits = [a,b].every(value => {
    const [n,d='1'] = value.split('/')
    return num(value) >= .05 && num(value) <= .95 && (BigInt(n)*100n) % BigInt(d) === 0n
  })
  $('apply-witness').hidden = !fits
  $('load-witness').hidden = fits
}
async function runSearch() {
  clearSearch()
  claimJob = new AbortController()
  const signal = claimJob.signal
  const grid = $('grid').value.trim().split(/[,，\s]+/).filter(Boolean)
  const args = {...inputs(), claim: {effect: $('effect').value, when: $('when').value}, grid}
  $('search').disabled = true
  set('summary', '正在检验每组偏好…')
  try {
    const report = await call('search_counterexample', args, signal)
    if (signal.aborted) return
    lastSearch = {format_version: '2', tool: 'search_counterexample', arguments: args, result: report}
    showSearch(report)
    $('save-search').hidden = false
  } catch (error) {
    if (!signal.aborted) set('summary', describe(error))
  } finally {
    if (!signal.aborted) $('search').disabled = false
  }
}
$('search').onclick = runSearch
for (const id of ['when','effect','grid']) $(id).oninput = clearSearch
$('save-search').onclick = () => download('EconSpec-search.json', lastSearch)
$('apply-witness').onclick = () => {
  for (const i of lastSearch.result.witness.model.agents) {
    $('alpha' + i.id).value = Math.round(num(i.shares.x) * 100)
  }
  location.hash = 'lab'
  schedule(0)
}
$('load-witness').onclick = () => {
  loadEditor(pretty(lastSearch.result.witness.model_after))
  editRun('solve_equilibrium')
  location.hash = 'editor'
}

let editorJob, editorOutput
function clearEditor() {
  editorJob?.abort()
  editorOutput = null
  $('save-editor').hidden = true
  set('result-heading', '计算结果')
  $('result').innerHTML = '<p class="empty">编辑完模型后，点击“求解模型”或“编译方程”。</p>'
}
function loadEditor(value) {
  clearEditor()
  $('spec').value = value
  $('spec').scrollTop = 0
}
function compiledSummary(kind) {
  switch (kind) {
    case 'economy.system':
      return ['主体与市场条件', '从每个主体的目标和约束生成一阶条件。请核对乘子方向和留作复查的方程。']
    case 'network.competitive':
      return ['生产网络条件', '中间投入和最终消费都占用产量。请核对禀赋、技术和利润归属。']
    case 'trade.heckscher_ohlin':
    case 'trade.compute_data':
      return ['贸易模型条件', '请分别核对两国的生产条件、预算和国际收支。']
    case 'varieties.dixit_stiglitz':
      return ['垄断竞争与自由进入', '检查定价、品种数量和进入占用的真实资源。']
    case 'exchange.cobb_douglas':
      return ['归一化价格方程', 'matrix × p = rhs，商品顺序见 goods。market_matrix 保留所有市场的出清条件。']
    case 'static.competitive':
      return ['静态竞争经济方程', 'equations 列出原始条件与来源。diagnostics 中的结构秩仅用于检查方程与变量的对应关系。']
    case 'optimization.separable':
      return ['KKT 条件', 'constraints 给出松弛量和乘子，stationarity 给出一阶条件。求解后还要检查可行性和最优性。']
    case 'equilibrium.capacity':
      return ['容量约束与均衡条件', 'allocation 给出资源配置的 KKT 条件，recovery 说明如何恢复工资、利润和影子价格。']
    case 'policy.innovation_compute':
      return ['创新算力补贴方程', 'equations 列出部门决策、财政收支和家庭预算，derivation 说明化简步骤。']
    case 'policy.instrument_mix':
      return ['组合政策与容量条件','请核对税基、产权归属、三项补贴、实物上限和许可证收支。']
    case 'policy.households':
      return ['异质家庭的决策和市场条件','逐组核对劳动、利润与税负归属，以及人均消费和数据出售条件。']
    case 'data_compute.xie_wei_li_2026':
      return ['式（15）至（18）', '社会最优和市场均衡共用技术与福利函数，决策权重见 weights。']
    default:
      return ['编译结果', '已生成模型条件。请另行求解并核对结果。']
  }
}
function solutionSummary(kind, result) {
  // A successful HTTP request can carry a failed solve or an unverified candidate.
  const {checks, status, converged} = result
  if (status === 'multiple_candidates') {
    return ['多个一阶候选点', '已保留通过核验的不同候选点。需另行判定哪些点符合最优性和均衡要求。', true]
  }
  if (status === 'multiple_equilibria') {
    return ['存在多个数值均衡', '已保留各组通过核验的候选解。未指定均衡选择规则，暂停福利比较。', true]
  }
  if (status === 'not_converged' || converged === false) {
    return ['求解未收敛', '本次未得到通过核验的解。请检查约束、变量尺度和起点。未收敛无法判定问题是否有解。', true]
  }
  const valid = kind === 'data_compute.xie_wei_li_2026' ?
    checks?.planner?.valid && checks?.market?.valid : checks?.valid
  if (valid === false) {
    return ['核验未通过', '请查看 checks 中未满足的条件和残差。当前结果不能作为已核验的解。', true]
  }
  if (valid !== true) return ['求解结果', '缺少完整的核验状态，请查看下方记录。', true]
  switch (kind) {
    case 'economy.system':
      return ['一阶条件候选点', '私人成本与收益、约束和附加方程已回代。最优性、存在性与唯一性仍需另证。', true]
    case 'network.competitive':
      return ['生产网络均衡', '要素和中间投入、利润分配、家庭预算与市场出清通过核验。']
    case 'trade.heckscher_ohlin':
      return result.solver?.trade_pattern === 'indeterminate' ?
        ['贸易方向未确定', '结果选取了无贸易配置。现有条件不能唯一确定贸易方向。', true] :
        ['要素禀赋与贸易', '请在 solver.production 查看各国是否专业化，在 comparison 中比较封闭经济。']
    case 'trade.compute_data':
      return ['算力与数据贸易', '可分别与开放数据、禁止跨境读取和免关税情景比较。']
    case 'varieties.dixit_stiglitz':
      return ['品种与进入均衡', '对照基准和等额劳动壁垒，区分许可费返还与真实资源耗费。']
    case 'optimization.separable':
      if (status === 'candidate') {
        return ['一阶条件候选点', '数值 KKT 核验通过，但缺少最优性充分条件。这个点可能是极小值。', true]
      }
      if (status !== 'optimal' || checks.status !== 'optimal') {
        return ['优化结果', '请核对一阶条件和最优性判定。', true]
      }
      return result.solver?.method === 'active_set_rational' ?
        ['线性最优解', '使用有理数精确求解线性 KKT 系统，可行性与乘子通过核验。显示的小数可能经过舍入。'] :
        ['数值最优解', '数值 KKT 核验通过且满足凹性充分条件。尚未检验最优解的唯一性。']
    case 'equilibrium.capacity':
      return ['容量约束下的均衡', '家庭与企业的 KKT 条件和市场出清通过数值核验。容量约束' +
        (result.capacity_binding ? '已绑定。' : '有余量。')]
    case 'policy.innovation_compute':
      return ['创新算力补贴均衡', '内点解通过数值核验。checks 包含政府收支、部门决策和家庭预算的残差。']
    case 'policy.instrument_mix':
      return ['组合政策均衡','配置和收支通过数值核验。comparison 将保留制度的无补贴市场和仅保留容量的市场分开。']
    case 'policy.households':
      return result.comparison ?
        ['异质家庭均衡','政策和零补贴均衡均通过核验。请在 comparison 中查看逐组福利变化。'] :
        ['异质家庭均衡','当前配置已通过核验，基准缺少单一、可比较的均衡。',true]
    case 'data_compute.xie_wei_li_2026':
      return ['社会最优与市场均衡', '两种制度均通过数值核验。checks 包含数量、价格和最优条件的回代残差。']
    case 'static.competitive':
      if (result.arithmetic === 'mixed') {
        return ['生产均衡', '价格、配置和企业决策通过数值核验。部分平方根采用浮点近似，相对容差为 ' +
          checks.relative_tolerance + '。']
      }
      if (result.arithmetic === 'exact') {
        return ['生产均衡', '价格、配置和企业决策通过精确核验。']
      }
      // A static model without firms uses the exact exchange backend.
      if (result.firms) break
      // fall through
    case 'exchange.cobb_douglas':
      return ['纯交换均衡', '价格与配置通过精确核验，计价物价格为 1。']
  }
  return ['求解结果', '请在 checks 中查看已核验的条件和精度。']
}
async function editRun(name) {
  clearEditor()
  editorJob = new AbortController()
  const signal = editorJob.signal
  const source = $('spec').value
  const solve = name === 'solve_equilibrium'
  set('result-heading', solve ? '求解结果' : '编译结果')
  set('result','正在计算…')
  try {
    // Preserve the input lexemes, including long decimals and any duplicate keys.
    const raw = await call(name, '{"model":' + source + '}', signal, true)
    if (signal.aborted) return
    const result = JSON.parse(raw)
    // The policy compiler returns the underlying model, so use the requested kind.
    const kind = JSON.parse(source).kind ?? 'exchange.cobb_douglas'
    const [heading, header, caution] = solve ? solutionSummary(kind, result) : compiledSummary(kind)
    set('result-heading', heading)
    $('result').innerHTML = '<p class="tip"></p><pre></pre>'
    $('result').querySelector('p').textContent = header
    $('result').querySelector('p').classList.toggle('error', !!caution)
    $('result').querySelector('pre').textContent = pretty(result)
    // Preserve the original numbers on both sides of the record for lossless replay.
    editorOutput = `{"format_version":"2","tool":"${name}","arguments":{"model":${source}},"result":${raw}}\n`
    $('save-editor').hidden = false
  } catch (error) {
    if (signal.aborted) return
    $('result').innerHTML = '<p class="error"></p>'
    $('result').querySelector('p').textContent = describe(error)
  }
}
$('load-lab').onclick = () => loadEditor(pretty(inputs().model))
$('load-data').onclick = async () => {
  try {
    const {model} = await call('data_compute_example', {})
    loadEditor(pretty(model))
    editRun('solve_equilibrium')
  } catch (error) { alertUser(describe(error)) }
}
$('load-three').onclick = async () => {
  try {
    const response = await fetch('/three_goods.json')
    if (!response.ok) throw new Error('无法读取示例。')
    loadEditor(await response.text())
  } catch (error) { alertUser(describe(error)) }
}
$('spec').oninput = clearEditor
window.addEventListener('beforeprint', () => set('print-spec', $('spec').value))
$('solve').onclick = () => editRun('solve_equilibrium')
$('compile').onclick = () => editRun('compile_model')
$('save-editor').onclick = () => download('EconSpec-result.json', editorOutput)

function navigate() {
  const page = ['lab','claims','editor'].find(id => location.hash === '#' + id) || 'lab'
  for (const section of document.querySelectorAll('.page')) section.hidden = section.id !== page
  for (const link of document.querySelectorAll('nav a')) {
    if (link.hash === '#' + page) link.setAttribute('aria-current','page')
    else link.removeAttribute('aria-current')
  }
  alertUser()
  if (page === 'claims') {
    const {transfer, model} = inputs()
    const [a,b] = model.agents.map(agent => agent.endowment)
    set('fixed', `沿用转移实验的初始禀赋 A (${a.x}, ${a.y})、B (${b.x}, ${b.y})，从 B 向 A 转移 ${transfer.amount} 单位 y。`)
    runSearch()
  } else if (page === 'editor' && !$('spec').value) {
    loadEditor(pretty(inputs().model))
    editRun('solve_equilibrium')
  } else if (page === 'lab') renderChart()
  window.scrollTo(0,0)
}
window.addEventListener('hashchange', navigate)
navigate()
