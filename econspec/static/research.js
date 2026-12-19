const $ = id => document.getElementById(id)
const example = $('question').value
const colors = ['#106757', '#b94b21', '#4269aa', '#8e4381', '#6a7034', '#526773']
const dashes = ['', '8 4', '2 4', '10 4 2 4', '6 3', '14 4']
const titles = {
  delta_W: '福利变化 ΔW',
  delta_d: '共享量变化 Δd',
  gap_gain: '共享差距缩小量',
  sharing_slope: '共享方向判据',
}
const common = ['eta1', 'eta2', 'phi']
const editablePaths = {
  focus: 'focus_rate',
  sharing: 'assumptions.sharing',
  ...Object.fromEntries(common.map(id => [id, 'model.parameters.' + id])),
}
let draft, experiment, rawRecord, preparedQuestions, origins
let scenario = 0
let busy = false
let zoom = null
const selected = () => experiment.series[scenario]
const point = () => selected().points[Number($('cursor').value)]
const num = (value, digits = 6) => Number.isFinite(value) ? value.toFixed(digits) : '—'
const signed = value => (value > 0 ? '+' : '') + num(value)
const pct = (rate, digits = 4) => Number((rate * 100).toFixed(digits)) + '%'
const exp = value => value === 0 ? '0' : value.toExponential(2)
const sign = value => Math.abs(value) <= experiment.summary.sign_tolerance ? '' : value > 0 ? 'up' : 'down'
const caseName = i => i === 0 ? '主设定' : '对照 ' + i
const caseLabel = (s, i) => caseName(i) + ' · η₁ ' + s.eta1 + ' / η₂ ' + s.eta2
const status = p => !p.rate ? '无补贴基准' : p.joint === true ? '同时改善' : p.joint === false ? '未同时改善' : '接近容差'
const modeText = mode => mode === 'higher_quantity' ? '共享量增加' : '共享量更接近社会最优'
const node = (tag, text, cls) => {
  const el = document.createElement(tag)
  if (text != null) el.textContent = text
  if (cls) el.className = cls
  return el
}
function line(title, description) {
  const row = node('div')
  row.append(node('dt', title), node('dd', description))
  return row
}
function button(text, action, cls) {
  const b = node('button', text, cls)
  b.type = 'button'
  b.addEventListener('click', action)
  return b
}
function svg(tag, attrs, text) {
  const el = document.createElementNS('http://www.w3.org/2000/svg', tag)
  for (const [k, v] of Object.entries(attrs)) el.setAttribute(k, v)
  if (text != null) el.textContent = text
  return el
}
function showError(message, path) {
  $('error').textContent = message
  $('error').hidden = !message
  $('question').setAttribute('aria-invalid', String(!!message && path === 'question'))
  if (message) $('error').scrollIntoView({block: 'nearest'})
}
async function post(endpoint, data, message) {
  busy = true
  showError('')
  $('progress').textContent = message
  const controls = $('setup').querySelectorAll('input,textarea,select,button')
  for (const el of controls) el.disabled = true
  try {
    const response = await fetch('/api/' + endpoint, {
      method: 'POST',
      headers: {'Content-Type': 'application/json'},
      body: JSON.stringify(data),
    })
    const raw = await response.text()
    const result = JSON.parse(raw)
    if (!response.ok || result.error) {
      const {path, message, code} = result.error || {}
      const label = path === 'question' ? '请核对研究问题' : path
      showError([label, message || code || '请求未完成，请检查研究计划。'].filter(Boolean).join(' · '), path)
      return
    }
    return {raw, result}
  } catch {
    showError('无法读取研究结果。请检查本机 EconSpec 服务是否运行，再试一次。')
  } finally {
    $('progress').textContent = ''
    for (const el of controls) el.disabled = false
    busy = false
  }
}

function updateCriterion() {
  const mode = $('sharing').value
  $('criterion').textContent = '同时改善的条件是' + modeText(mode) + '，且福利高于无补贴市场。'
  $('questions').replaceChildren(...preparedQuestions.map(q =>
    line(q.label, q.key === 'sharing' ? modeText(mode) + '。' : q.proposal)))
}
function rates(focus) {
  // Keep the initial grid, replacing only an extra focus outside the 5% steps.
  const regular = draft.rates.filter(r => r !== draft.focus_rate || Number.isInteger(r * 20))
  return [...new Set([...regular, focus])].sort((a,b) => a-b)
}
function percentInput(rate) {
  const value = Number((rate * 100).toPrecision(14))
  return value === 100 && rate < 1 ? rate * 100 : value
}
function focusRate() {
  const x = $('focus').valueAsNumber
  return x === percentInput(draft.focus_rate) ? draft.focus_rate : x / 100
}
function initialValue({path, value}) {
  if (path === 'focus_rate') return percentInput(value) + '%'
  if (path === 'assumptions.sharing') return modeText(value)
  const question = preparedQuestions.find(q => path === 'assumptions.' + q.key)
  return question ? question.proposal : String(value)
}
function renderOrigins(items) {
  origins = new Map(items.map(item => [item.path, item]))
  const explicit = items.filter(item => item.source === 'explicit').length
  $('origin-title').textContent = '查看初始设定来源（' + explicit + ' 项来自问题，' +
    (items.length - explicit) + ' 项为默认值）'
  $('provenance').replaceChildren(...items.map(item => {
    const source = item.source === 'explicit' ? '问题指定“' + item.evidence + '”' : '默认值'
    return line(item.label, initialValue(item) + ' · ' + source)
  }))
}
function describeSources() {
  for (const [id, path] of Object.entries(editablePaths)) {
    const item = origins.get(path)
    const input = $(id)
    const value = id === 'focus' ? focusRate() : id === 'sharing' ? input.value : input.valueAsNumber
    const changed = !Number.isNaN(value) && value !== item.value
    const specified = item.source === 'explicit'
    const mismatch = changed && specified
    const label = $('source-' + id)
    const source = specified ? '问题指定' : '默认值'
    label.textContent = mismatch ? '与问题指定的' + initialValue(item) + '不符，请修改问题或重置参数。' :
      changed ? '已修改 · ' + source + ' ' + initialValue(item) : source
    label.classList.toggle('specified', specified)
    label.classList.toggle('down', mismatch)
    input.setCustomValidity(mismatch ? label.textContent : '')
  }
}
function describeGrid() {
  const focus = focusRate()
  if (!(focus > 0 && focus < 1)) {
    $('grid-note').textContent = '关注补贴率须大于 0% 且小于 100%。'
    return
  }
  const grid = rates(focus)
  $('grid-note').textContent = '补贴率从 0% 到 ' + pct(grid.at(-1)) + '，含关注点共 ' + grid.length +
    ' 个取值。每组弹性均按同一网格求解。'
}
function resetParameters() {
  const p = draft.model.parameters
  for (const id of common) $(id).value = p[id]
  $('focus').value = percentInput(draft.focus_rate)
  $('sharing').value = draft.assumptions.sharing
  $('other-params').textContent = '家庭禀赋 1 单位劳动。存储成本 ' + p.chi_s + '，算力成本 ' + p.chi_c +
    '，替代弹性 ' + p.gamma + '，初始品种数 ' + p.N + '，知识溢出参数 ' + p.theta + '。'
  $('alternatives').replaceChildren(...draft.alternative_elasticities.map((pair, i) => {
    const section = node('div', null, 'params')
    for (const id of ['eta1','eta2']) {
      const label = node('label', caseName(i + 1) + (id === 'eta1' ? ' · 生产弹性' : ' · 创新弹性'))
      const input = node('input')
      input.id = id + '-' + i
      input.type = 'number'
      input.required = true
      input.min = 0
      input.max = 1
      input.step = 'any'
      input.inputMode = 'decimal'
      input.value = pair[id]
      label.append(input)
      section.append(label)
    }
    return section
  }))
  updateCriterion()
  describeGrid()
  describeSources()
}
async function prepare() {
  if (busy) return
  draft = null
  $('study').hidden = true
  const question = $('question').value.trim().replace(/[\r\n]+/g, ' ')
  const response = await post('plan_research', {question}, '正在读取问题与待确认项…')
  if (!response) return
  draft = response.result.plan
  preparedQuestions = response.result.questions
  renderOrigins(response.result.provenance)
  resetParameters()
  $('study').hidden = false
}
function checkPairs(pairs) {
  const seen = new Set()
  for (const [i, {eta1, eta2}] of pairs.entries()) {
    if (!(eta1 > 0 && eta1 < 1 && eta2 > 0 && eta2 < 1)) {
      return caseName(i) + '的两项数据弹性都须大于 0 且小于 1。'
    }
    const key = eta1 + '/' + eta2
    if (seen.has(key)) return caseName(i) + '与其他情形重复，请在“弹性对照与其他参数”中调整。'
    seen.add(key)
  }
}
async function solve() {
  if (busy || !draft || $('study').hidden) return
  const plan = structuredClone(draft)
  plan.assumptions.sharing = $('sharing').value
  for (const id of common) plan.model.parameters[id] = $(id).valueAsNumber
  plan.focus_rate = focusRate()
  if (!(plan.focus_rate > 0 && plan.focus_rate < 1)) {
    return showError('关注补贴率须大于 0% 且小于 100%。')
  }
  plan.rates = rates(plan.focus_rate)
  plan.alternative_elasticities = plan.alternative_elasticities.map((_,i) => ({
    eta1: $('eta1-' + i).valueAsNumber, eta2: $('eta2-' + i).valueAsNumber,
  }))
  const error = checkPairs([plan.model.parameters, ...plan.alternative_elasticities])
  if (error) return showError(error)
  plan.confirmed = true
  const response = await post('export_research', {plan}, '正在求解各组均衡并核验收支…')
  if (!response) return
  // Save the original response so a JSON download is not reformatted by the browser.
  rawRecord = response.raw
  experiment = response.result.result
  $('setup').hidden = true
  $('actions').hidden = false
  $('report').hidden = false
  renderReport()
  $('study-title').focus({preventScroll:true})
  window.scrollTo(0, 0)
}

function renderReport() {
  const {summary, question, series, findings, assumptions, open_questions, focus_answer} = experiment
  $('verify-lean').checked = false
  $('bundle-progress').textContent = ''
  $('bundle-error').hidden = true
  $('asked').textContent = question
  $('primary-answer').textContent = focus_answer.primary.text
  $('scenario-answer').textContent = focus_answer.scenarios.text
  $('grid-answer').textContent = '全部正补贴样本 · ' + experiment.answer.text + '共 ' +
    summary.positive_rates + ' 个样本，' + summary.joint_improvements + ' 个同时改善，' +
    summary.joint_rejections + ' 个未同时改善，' + summary.undetermined_positive + ' 个待定。'
  $('summary').textContent = summary.verified + ' / ' + summary.attempted + ' 个样本通过核验'
  $('summary').classList.toggle('caution', !!summary.unsolved)
  $('findings').replaceChildren(...findings.map(f => node('li', f.text)))
  $('basis').textContent = '仅补贴创新部门的算力，以当期定额税筹资。以无政策市场为基准，按“' +
    modeText(assumptions.sharing) + '”判定共享改善，福利取对数消费减隐私成本。' +
    '计入无补贴基准后，' + summary.unsolved + ' 个样本未求解。网格计数不能解释为政策成功概率。'
  $('questions-open').replaceChildren(...open_questions.map(q => node('li', q)))
  $('scenario').replaceChildren(...series.map((s,i) => new Option(caseLabel(s,i), i)))
  $('legend').replaceChildren(...series.map((s,i) => {
    const b = button(caseLabel(s,i), () => chooseCase(i))
    const icon = svg('svg', {'viewBox':'0 0 26 10', 'aria-hidden':'true'})
    icon.append(svg('line', {x1:0,x2:26,y1:5,y2:5,stroke:colors[i],
      'stroke-width':2.6,'stroke-dasharray':dashes[i] || 'none'}))
    b.prepend(icon)
    return b
  }))
  $('cursor').max = series[0].points.length - 1
  $('cursor').value = series[0].points.findIndex(p => p.rate === experiment.focus_rate)
  $('metric').value = 'delta_W'
  zoom = null
  chooseCase(0)
}
function chooseCase(i) {
  scenario = i
  $('scenario').value = i
  Array.from($('legend').children).forEach((b,j) => b.setAttribute('aria-pressed', j === i))
  const s = selected()
  $('table-scenario').textContent = caseLabel(s, i)
  $('point-rows').replaceChildren(...s.points.map((p,j) => {
    const tr = node('tr')
    const th = node('td')
    const pick = button(pct(p.rate), () => {
      selectPoint(j)
      $('cursor').focus()
    }, 'text')
    th.append(pick)
    tr.append(th)
    if (p.status !== 'verified') {
      const td = node('td', '未求解 · ' + p.error.message, 'down')
      td.colSpan = 7
      tr.append(td)
    } else {
      const state = p.rate ? (p.joint == null ? '未定' : p.joint ? '是' : '否') : '基准'
      tr.append(node('td',num(p.d)), node('td',signed(p.gap_gain), sign(p.gap_gain)),
        node('td',num(p.W)), node('td',signed(p.delta_W), sign(p.delta_W)),
        node('td',exp(p.government_balance)), node('td',exp(p.residual)), node('td',state))
    }
    return tr
  }))
  const unresolved = s.unresolved_intervals.length
  $('cross-note').textContent = caseName(i) + '下' + (s.crossings.length ?
    '检测到以下变号位置。' : '未检测到变号位置。') + (unresolved ? '另有 ' + unresolved + ' 个区间未确定。' : '')
  $('crossings').replaceChildren(...s.crossings.map(c => {
    const where = pct(c.estimate, 6)
    const label = titles[c.metric] + '在 ' + where + ' 附近' + (c.from_sign > 0 ? '由正转负。' : '由负转正。')
    return node('li', label)
  }))
  const p = s.model.parameters
  const residuals = s.points.filter(x => x.status === 'verified').map(v => v.residual)
  const branch = s.branch_checks
  const margins = Object.values(branch.minimum_margins)
  $('evidence').replaceChildren(
    line('当前参数', 'η₁ = ' + p.eta1 + '，η₂ = ' + p.eta2 + '，φ = ' + p.phi +
      '，χₛ = ' + p.chi_s + '，χc = ' + p.chi_c + '，γ = ' + p.gamma + '，N = ' + p.N + '，θ = ' + p.theta),
    line('零补贴复原', s.zero_recovery.valid ? '通过，与原始市场的最大绝对差为 ' + exp(s.zero_recovery.max_difference) + '。' :
      '未能核验基准。' + s.zero_recovery.error.message),
    line('独立核验', '已检查资源、部门决策、价格、净利润及预算。' + (residuals.length ?
      '该组已求解样本的最大残差为 ' + exp(Math.max(...residuals)) + '。' : '该组无通过核验的样本。')),
    line('约束边界', (margins.length ? '劳动和算力份额、创新净价比中最小值为 ' +
      exp(Math.min(...margins.map(m => m.value))) + '。' : '') + '相邻样本出现 ' +
      branch.switches.length + ' 次分支切换，' + branch.unresolved_intervals.length + ' 个区间未定。'),
    line('适用范围', '只求补贴率低于 100% 的内点解，未设置额外的容量上限。符号判断容差为 ' +
      exp(experiment.summary.sign_tolerance) + '。'),
    line('方程来源', '谢丹夏、魏文石、李尧（2026）《数据与算力经济》。定额税与补贴为本次新增假设。'),
  )
  renderWitnesses()
  selectPoint(Number($('cursor').value))
}

function renderWitnesses() {
  $('witness').replaceChildren()
  for (const [kind, name] of [['counterexample','反例'], ['witness','同时改善的例子']]) {
    const witness = experiment[kind]
    if (!witness) continue
    const {eta1, eta2} = witness.model.parameters
    const i = experiment.series.findIndex(s => s.eta1 === eta1 && s.eta2 === eta2)
    const j = experiment.series[i].points.findIndex(p => p.rate === witness.rate)
    const item = node('div')
    item.append(node('h3','全部正补贴样本中的' + name),node('p',caseLabel(experiment.series[i],i) + '，补贴率 ' + pct(witness.rate) + '。'),
      button('查看该样本', () => {
        $('cursor').value = j
        chooseCase(i)
        $('cursor').focus()
        $('explore').scrollIntoView({block:'start'})
      }))
    $('witness').append(item)
  }
}
function selectPoint(j) {
  $('cursor').value = j
  if (zoom && (j < zoom.first || j > zoom.last)) zoom = null
  const p = point(), s = selected()
  $('rate').textContent = pct(p.rate)
  $('cursor').setAttribute('aria-valuetext', '补贴率 ' + pct(p.rate))
  $('units').textContent = pct(p.rate) + ' 补贴 · 消费品计价'
  $('current').textContent = p.status === 'verified' ? status(p) : '未求解'
  $('current').classList.toggle('caution', p.status !== 'verified' || p.joint === false)
  Array.from($('point-rows').children).forEach((tr,index) => {
    tr.classList.toggle('selected', index === j)
    tr.querySelector('button').setAttribute('aria-pressed', index === j)
  })
  drawChart()
  $('stats').replaceChildren()
  $('ledger').replaceChildren()
  $('interpretation').classList.toggle('caution', p.status !== 'verified')
  if (p.status !== 'verified') {
    $('interpretation').textContent = p.error.path + ' · ' + p.error.message
    $('ledger').append(line('当前样本','无法核验收支。'))
    return
  }
  const stats = [
    ['共享量 d',num(p.d),'无补贴 ' + num(s.baseline.d)],
    ['共享差距缩小量',signed(p.gap_gain),'最优 d = ' + num(s.planner.d),sign(p.gap_gain)],
    ['福利变化 ΔW',signed(p.delta_W),'当前 W = ' + num(p.W),sign(p.delta_W)],
    ['创新算力占比 κ',pct(p.kappa,2),'无补贴 ' + pct(s.baseline.kappa,2)],
  ]
  for (const [label, value, detail, cls] of stats) {
    const el = node('div')
    el.append(node('span',label), node('b',value,cls), node('span',detail))
    $('stats').append(el)
  }
  $('interpretation').textContent = !p.rate ? '当前是无补贴基准。选择正补贴率可以比较共享量与福利。' :
    '相对无补贴市场，数据共享量变化 ' + signed(p.delta_d) + '，与社会最优值的距离由 ' +
    num(Math.abs(s.baseline.d-s.planner.d)) + ' 变为 ' + num(Math.abs(p.d-s.planner.d)) + '，福利变化 ' + signed(p.delta_W) + '。'
  const z = p.solution
  $('ledger').replaceChildren(...[
    ['生产部门按原价支付',z.production_payment],['创新算力原价账单',z.compute_bill],
    ['创新部门净支付',z.entrant_payment],['政府补贴支出',p.subsidy],
    ['家庭定额税',p.tax],['家庭净分红',z.household_profit],['政府收支差',p.government_balance],
  ].map(([key, value]) => line(key,num(value))))
}

function chartLayout() {
  const width = Math.max(210, $('chart-container').clientWidth)
  const points = selected().points
  const first = zoom?.first ?? 0
  const last = zoom?.last ?? points.length - 1
  return {width, left:width < 480 ? 55 : 76, right:width-19, top:24, bottom:width < 480 ? 207 : 246,
    first, last, minRate:points[first].rate, maxRate:points[last].rate}
}
function drawChart() {
  if (!experiment || $('report').hidden) return
  const chart = $('chart')
  const key = $('metric').value
  $('slope-note').hidden = key !== 'sharing_slope'
  const {width,left,right,top,bottom,first,last,minRate,maxRate} = chartLayout()
  $('zoom').setAttribute('aria-pressed', Boolean(zoom))
  $('zoom').textContent = zoom ? '显示全部' : '放大选点附近'
  const visible = s => s.points.slice(first,last+1)
  const values = experiment.series.flatMap(s => visible(s).filter(p => p.status === 'verified').map(p => p[key]))
  const min = Math.min(0, ...values)
  const max = Math.max(0, ...values)
  const span = (max - min) || 1
  const unit = 10 ** Math.floor(Math.log10(span / 5))
  const step = [1,2,2.5,5,10].find(x => x*unit >= span/5) * unit
  const low = Math.floor(min/step), high = max === min ? low + 1 : Math.ceil(max/step)
  const x = rate => left + (right - left)*(rate-minRate)/(maxRate-minRate)
  const y = value => top + (bottom - top)*(high - value/step)/(high-low)
  const title = titles[key] + '与补贴率的关系'
  chart.setAttribute('viewBox', '0 0 ' + width + ' ' + (bottom+36))
  chart.replaceChildren(svg('title',{id:'chart-title'},title),svg('desc',{id:'chart-description'},
    '横轴为补贴率，纵轴为' + titles[key] + '。每条曲线对应一组生产与创新数据弹性。逐点数据见下方表格。'))
  chart.append(svg('text',{x:left,y:13},titles[key]))
  for (let j=low; j<=high; j++) {
    const v = j*step
    let label = String(Number(v.toPrecision(4)))
    if (label.length > 7) label = v.toExponential(1)
    chart.append(svg('line',{x1:left,x2:right,y1:y(v),y2:y(v),class:j ? 'tick' : 'axis'}),
      svg('text',{x:left-8,y:y(v)+4,'text-anchor':'end'},label))
  }
  // Use integer percentage steps, reserving space for both actual endpoints.
  const tickSpacing = width < 400 ? 40 : 52
  const tickStep = [1,2,5,10,20,25,50,100].find(v => (right-left)*v/100/(maxRate-minRate) >= tickSpacing)
  const ticks = [minRate,maxRate]
  for (let n=tickStep; n<100; n+=tickStep) {
    const pos = x(n/100)
    if (pos-left >= tickSpacing && right-pos >= tickSpacing) ticks.push(n/100)
  }
  for (const rate of ticks) {
    chart.append(svg('text',{x:x(rate),y:bottom+21,'text-anchor':'middle'},pct(rate,2)))
  }
  const cursorX = x(point().rate)
  chart.append(svg('line',{x1:cursorX,x2:cursorX,y1:top,y2:bottom,class:'guide'}))
  const order = experiment.series.map((_,i) => i).filter(i => i !== scenario)
  for (const i of [...order, scenario]) {
    const points = visible(experiment.series[i])
    let path = '', start = true
    for (const p of points) {
      if (p.status !== 'verified') {
        start = true
        continue
      }
      path += (start ? 'M' : 'L') + x(p.rate) + ' ' + y(p[key]) + ' '
      start = false
    }
    chart.append(svg('path',{d:path,fill:'none',stroke:colors[i],
      'stroke-width':i === scenario ? 2.8 : 2,'stroke-linejoin':'round','stroke-linecap':'round',
      'stroke-dasharray':dashes[i] || 'none'}))
    for (const p of points) {
      if (p.status !== 'verified') continue
      const active = p.rate === point().rate
      const marker = svg('circle',{cx:x(p.rate), cy:y(p[key]), r:active ? 5 : i === scenario ? 2.5 : 1.7,
        fill:active ? colors[i] : 'white',stroke:active ? 'white' : colors[i],'stroke-width':active ? 1.8 : 1.3})
      marker.append(svg('title',{},caseName(i) + ' · 补贴率 ' + pct(p.rate) + ' · ' + signed(p[key])))
      chart.append(marker)
    }
  }
  chart.append(svg('text',{x:right,y:13,'text-anchor':'end',class:'active'},'补贴率 ' + pct(point().rate)))
}

$('chart').addEventListener('click', e => {
  const {left,right,minRate,maxRate} = chartLayout()
  const rate = minRate + (e.clientX - $('chart').getBoundingClientRect().left - left)/(right-left)*(maxRate-minRate)
  const points = selected().points
  const j = points.reduce((best,p,i) =>
    Math.abs(p.rate-rate) < Math.abs(points[best].rate-rate) ? i : best, 0)
  selectPoint(j)
})
$('intake').addEventListener('submit', e => {
  e.preventDefault()
  prepare()
})
$('question').addEventListener('input', () => {
  draft = null
  $('study').hidden = true
  showError('')
  $('progress').textContent = '问题已修改，请重新生成研究计划。'
})
$('example').addEventListener('click', () => {
  $('question').value = example
  prepare()
})
// Editing an individual field and pressing Enter must not confirm the plan.
$('study').addEventListener('submit', e => e.preventDefault())
$('run').addEventListener('click', () => {
  if ($('study').reportValidity()) solve()
})
$('study').addEventListener('input', () => {
  showError('')
  describeSources()
})
$('reset').addEventListener('click', () => {
  showError('')
  resetParameters()
})
$('focus').addEventListener('input', describeGrid)
$('sharing').addEventListener('change',updateCriterion)
$('cursor').addEventListener('input', () => selectPoint(Number($('cursor').value)))
$('scenario').addEventListener('change', () => chooseCase(Number($('scenario').value)))
$('metric').addEventListener('change',drawChart)
$('zoom').addEventListener('click', () => {
  if (zoom) {
    zoom = null
  } else {
    const length = Math.min(9, selected().points.length)
    const first = Math.max(0, Math.min(Number($('cursor').value) - 4, selected().points.length - length))
    zoom = {first, last:first+length-1}
  }
  drawChart()
})
$('go-focus').addEventListener('click', () => selectPoint(selected().points.findIndex(p => p.rate === experiment.focus_rate)))
$('edit').addEventListener('click', () => {
  $('report').hidden = true
  $('actions').hidden = true
  $('setup').hidden = false
  $('question').focus()
  window.scrollTo(0, 0)
})
$('print').addEventListener('click', () => window.print())
function saveBlob(blob, name) {
  const url = URL.createObjectURL(blob)
  const a = node('a')
  a.href = url
  a.download = name
  a.click()
  setTimeout(() => URL.revokeObjectURL(url),1000)
}
$('download').addEventListener('click', () => {
  saveBlob(new Blob([rawRecord],{type:'application/json'}), 'research.json')
})
$('bundle').addEventListener('click', async () => {
  if ($('report').hidden || $('bundle').disabled) return
  const check = $('verify-lean').checked
  const progress = $('bundle-progress')
  const alert = $('bundle-error')
  const controls = [$('bundle'), $('verify-lean'), $('edit')]
  for (const el of controls) el.disabled = true
  alert.hidden = true
  progress.textContent = check ? '正在复算并运行本机 Lean 核验…' : '正在复算并生成研究包…'
  try {
    const plan = JSON.parse(rawRecord).arguments.plan
    const response = await fetch('/api/study.zip', {
      method: 'POST',
      headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({plan, check}),
    })
    if (!response.ok) {
      const {error} = await response.json()
      alert.textContent = ['研究包生成失败', error.path, error.code, error.message].filter(Boolean).join(' · ')
      if (['missing_lean', 'lean_version'].includes(error.code)) {
        alert.textContent += ' 请配置 Lean 4.24.0，或取消勾选后下载未经 Lean 核验的研究包。'
      }
    } else {
      saveBlob(await response.blob(), 'econspec-study.zip')
      progress.textContent = (check ? 'Lean 核验通过。' : '未运行 Lean 核验。') + '解压研究包后打开 index.html 阅读报告。'
      return
    }
  } catch {
    alert.textContent = '无法下载研究包。请检查本机 EconSpec 服务是否运行，再试一次。'
  } finally {
    for (const el of controls) el.disabled = false
  }
  progress.textContent = ''
  alert.hidden = false
  alert.scrollIntoView({block:'nearest'})
})
window.addEventListener('resize',drawChart)
window.addEventListener('beforeprint',drawChart)
window.addEventListener('afterprint',drawChart)
prepare()
