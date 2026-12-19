import { $, el, row as tableRow, svg, download, load, post } from '/lab.js'

const button = (text, click, cls = 'text') => {
  const b = el('button', text, cls)
  b.type = 'button'
  b.onclick = click
  return b
}
function row(parent, cells) {
  const tr = tableRow(cells)
  parent.append(tr)
  return tr
}
function item(parent, title, detail) {
  const line = el('div'), dd = el('dd')
  dd.append(detail)
  line.append(el('dt', title), dd)
  parent.append(line)
  return dd
}
function options(id, values, title = v => v) {
  $(id).replaceChildren(...values.map((v,i) => new Option(title(v,i), v)))
}
function format(value, sign = false, digits = 6) {
  if (!Number.isFinite(value)) return '—'
  const abs = Math.abs(value)
  const short = abs > 1e6 || (abs > 0 && abs < 10 ** -digits)
  return (sign && value > 0 ? '+' : '') + (short ? value.toExponential(3) : value.toFixed(digits))
}
const signed = v => format(v, true)
const tone = v => v > 1e-10 ? 'up' : v < -1e-10 ? 'down' : ''
const delta = v => el('b', signed(v), tone(v))
const residual = v => Number.isFinite(v) ? v.toExponential(2) : '—'
const translate = (x, power) => {
  const [base, exp = 0] = String(x).toLowerCase().split('e')
  return base + 'e' + (Number(exp) + power)
}
const percent = v => Number(translate(v, 2))
const capLabel = v => v == null ? '不限' : String(v)
const shockLabel = id => id === 'base' ? '主设定' : id
const basisLabel = b => b === 'net' ? '净筹资额' : '补贴总额'
const capValues = () => $('capacities').value.trim().split(/[，,\s]+/).filter(Boolean)
const tech = {eta1:'生产弹性', eta2:'创新弹性', chi_s:'存储成本', chi_c:'算力成本',
  gamma:'替代弹性', N:'初始品种数', theta:'知识溢出', phi:'隐私成本'}
const rates = {production_compute:'生产算力补贴', innovation_compute:'创新算力补贴',
  data_purchase:'数据采购补贴', data_income_tax:'数据所得税', household_data_share:'家庭数据收益权',
  public_rent_share:'政府租金份额'}
const groups = {population:'人口份额', labor_share:'劳动份额', profit_share:'利润份额',
  tax_share:'税款份额', phi:'隐私成本'}
const fields = {policies:{id:'方案名', ...rates}, shocks:{id:'情景名', ...tech}, groups:{id:'家庭组', ...groups}}
const limits = {policies:8, shocks:6, groups:16}
const entries = id => Array.from($(id).children)
const input = (entry, key) => entry.querySelector('input[name="'+key+'"]')
const errors = {
  invalid_id:'请检查名称的长度和字符。', duplicate_id:'请为各行使用不同的名称。',
  duplicate_policy:'两项政策的设置相同，请修改或删除其中一项。',
  duplicate_shock:'情景与主设定或其他扰动相同，请检查各项取值。',
  empty_shock:'每个扰动情景至少要修改一个参数。', invalid_capacity:'算力上限必须是严格递减的正数。',
  invalid_grid:'请填写 1 至 12 档算力上限。', grid_size:'组合超过 96 个样本，请减少方案、情景或上限。',
  invalid_number:'请使用有限小数或分数。', share_sum:'人口、劳动、利润和税款四列份额各自必须精确加总为 1。可使用分数。',
  invalid_share:'各组份额应在 0 到 1 之间。', invalid_population:'每组人口份额至少为 0.00000001。',
  invalid_rate:'请检查各项比例的范围。', numeric_range:'这些数值超出可靠的计算范围。'
}
function apiError(error) {
  const {code, path, message} = error
  return [path, errors[code] || message || code].filter(Boolean).join(' · ')
}
let base, active, draft, planning
const experiments = {
  portfolio:{name:'portfolio', title:'不同情景下，哪套政策更稳健？', endpoint:'export_portfolio',
    file:'policy_portfolio', load:loadPortfolio, read:readPortfolio, render:renderPortfolio, submit:'compare'},
  households:{name:'households', title:'补贴创新算力后，哪些家庭受益？', endpoint:'export_experiment',
    file:'households', load:loadHouseholds, read:readHouseholds, render:renderHouseholds, submit:'solve'}
}
const {portfolio, households} = experiments
function controls() {
  $('reset').disabled = !active.example
  $('print').hidden = $('download').hidden = !active.record
  $('csv').hidden = !active.record || (active === households && !active.record.result.solution.comparison)
}
function invalidate(exp, message = '设定已修改，请重新计算。') {
  exp.pending?.abort()
  exp.pending = exp.record = exp.body = null
  $(exp.submit).disabled = false
  $(exp.name+'-results').hidden = $(exp.name+'-error').hidden = true
  $(exp.name+'-progress').textContent = message
  controls()
}
function fail(exp, message) {
  invalidate(exp,'')
  const target = $(exp.name+'-error')
  target.textContent = message
  target.hidden = false
  if (active === exp) target.scrollIntoView({block:'nearest'})
}
async function run(exp) {
  invalidate(exp, '正在求解并核验各项设定…')
  const job = exp.pending = new AbortController()
  $(exp.submit).disabled = true
  try {
    const {raw, data} = await post(exp.endpoint, exp.read(), job.signal)
    if (exp.pending !== job) return
    exp.record = data
    exp.body = raw
    exp.render(data.result)
    $(exp.name+'-progress').textContent = ''
    $(exp.name+'-results').hidden = false
    controls()
  } catch (error) {
    if (exp.pending === job) {
      if (exp === portfolio) $('menu').open = true
      fail(exp, error.detail ? apiError(error.detail) : error.message || '计算失败，请检查本机服务和设定。')
    }
  } finally {
    if (exp.pending === job) {
      $(exp.submit).disabled = false
      exp.pending = null
    }
  }
}
async function switchTo(name) {
  active = experiments[name]
  const exp = active
  $('title').textContent = exp.title
  for (const e of Object.values(experiments)) {
    $(e.name).hidden = e !== exp
    $('show-'+e.name).setAttribute('aria-pressed', String(e === exp))
  }
  controls()
  if (exp.example || exp.loading) return
  exp.loading = true
  $(name+'-progress').textContent = '正在读取示例…'
  try {
    const [model, example] = await Promise.all([load('/data_compute.json'), load('/'+exp.file+'.json')])
    base = model
    exp.example = example
    $(name+'-inputs').disabled = false
    if (exp === portfolio) $('prepare').disabled = false
    exp.load(example)
    run(exp)
  } catch {
    fail(exp, '无法载入示例，请检查本机服务后刷新页面。')
  } finally { exp.loading = false }
}

function field(key, title, value, type, optional = false) {
  const label = el('label'), entry = el('input')
  label.append(el('span', title), entry)
  entry.name = key
  entry.type = type
  entry.required = !optional
  entry.value = value ?? ''
  if (type === 'number') entry.step = 'any'
  return label
}
function addEntry(id, values, fixed = false) {
  const entry = el('div',null,'entry')
  for (const [key, title] of Object.entries(fields[id])) {
    const text = key === 'id' || (id === 'groups' && key !== 'phi')
    const editableShock = id === 'shocks' && !fixed && key !== 'id'
    const label = field(key,title,values[key],text ? 'text' : 'number',editableShock)
    const widget = label.querySelector('input')
    widget.disabled = fixed && key === 'id'
    if (key === 'id') widget.maxLength = id === 'groups' ? 48 : 32
    if (id === 'policies' && !text) {
      widget.min = 0
      widget.max = 100
    }
    entry.append(label)
  }
  if (!fixed) {
    const remove = button('移除', () => {
      entry.remove()
      invalidate(id === 'groups' ? households : portfolio)
      editorState()
    })
    entry.append(remove)
  }
  $(id).append(entry)
}
function editorState() {
  for (const [id, add] of [['policies','add-policy'],['shocks','add-shock'],['groups','add-group']]) {
    const list = entries(id)
    $(add).disabled = list.length >= limits[id]
    list.forEach((entry, i) => {
      const remove = entry.querySelector('button')
      if (remove) {
        remove.hidden = list.length === 1
        remove.setAttribute('aria-label','移除第 '+(i+1)+' 行'+fields[id].id)
      }
      if (id === 'shocks' && i) {
        for (const key of Object.keys(tech)) input(entry,key).placeholder = input(list[0],key).value
      }
    })
  }
  const counts = [entries('policies').length, entries('shocks').length, capValues().length]
  const total = counts.reduce((a,b)=>a*b)
  $('size').textContent = counts.join(' × ') + ' = ' + total + ' 个样本'
  $('size').classList.toggle('down', total > 96)
}
function policyFields(p) {
  const values = {id:p.id}
  for (const k of Object.keys(rates)) {
    values[k] = percent(p.subsidies?.[k] ?? p[k] ?? (k === 'household_data_share' ? 1 : 0))
  }
  return values
}
function loadPortfolio(spec) {
  $('budget-basis').value = spec.budget_basis || 'gross'
  $('budget').value = spec.budget ?? ''
  $('capacities').value = (spec.capacities || [null]).map(capLabel).join(', ')
  $('policies').replaceChildren()
  $('shocks').replaceChildren()
  for (const p of spec.policies) addEntry('policies', policyFields(p))
  addEntry('shocks',{id:'base', ...base.parameters, ...spec.base.parameters}, true)
  for (const s of spec.shocks || []) addEntry('shocks',{id:s.id, ...s.parameters})
  editorState()
}
function loadHouseholds(spec) {
  $('rate').value = percent(spec.rate)
  $('groups').replaceChildren()
  for (const h of spec.households) addEntry('groups',h)
  const inputs = $('technology-fields')
  inputs.replaceChildren()
  for (const [k, title] of Object.entries(tech)) {
    if (k !== 'phi') inputs.append(field(k,title,spec.base.parameters[k] ?? base.parameters[k],'number'))
  }
  editorState()
}
function inputs(entry) {
  return Object.fromEntries(Array.from(entry.querySelectorAll('input'))
    .filter(e => e.value.trim() !== '').map(e => [e.name,e.value.trim()]))
}
function readPortfolio() {
  const capacities = capValues().map((v,i) => {
    if (v === '不限' && i === 0) return null
    if (v === '不限') throw new Error('「不限」只可在第一档填写。')
    return v
  })
  const policies = entries('policies').map(entry => {
    const {id,...values} = inputs(entry), p = {id, subsidies:{}}
    for (const [key, value] of Object.entries(values)) {
      const ratio = translate(value,-2)
      if (key === 'household_data_share' && Number(ratio) <= 0) throw new Error('家庭数据收益权必须大于 0%。')
      if (!key.endsWith('_share') && Number(ratio) >= 1) throw new Error(rates[key]+'必须小于 100%。')
      const target = ['production_compute','innovation_compute','data_purchase'].includes(key) ? p.subsidies : p
      target[key] = ratio
    }
    return p
  })
  const [main,...shocks] = entries('shocks').map(entry => {
    const {id,...parameters} = inputs(entry)
    return {id,parameters}
  })
  if (policies.length * (1+shocks.length) * capacities.length > 96) throw new Error(errors.grid_size)
  return {base:{kind:base.kind,parameters:main.parameters}, policies,shocks,capacities,
    budget:$('budget').value || null,budget_basis:$('budget-basis').value}
}
function readHouseholds() {
  if ($('rate').valueAsNumber >= 100) throw new Error('补贴率必须小于 100%。')
  return {model:{kind:households.example.kind,base:{kind:base.kind,parameters:inputs($('technology-fields'))},
    rate:translate($('rate').value,-2),households:entries('groups').map(inputs)}}
}

const branch = {unlimited:'未设上限', slack:'尚有余量', threshold:'恰在临界值', binding:'上限起约束作用'}
const statusLabel = {eligible:'合格',over_budget:'超出预算',undetermined:'待定'}
const metric = {
  neutral:p => p.vs_neutral.delta_W, baseline:p => p.vs_baseline.delta_W, gap:p => p.vs_neutral.gap_gain,
  compute:p => p.candidate.K_c2, rent:p => p.cash.capacity_rent, gross:p => p.cash.gross, net:p => p.cash.net
}
const result = () => portfolio.record.result
const policyLabel = policy => {
  const parts = []
  for (const [key,name] of Object.entries(rates)) {
    const v = policy.subsidies[key] ?? policy[key]
    if (v !== (key === 'household_data_share' ? 1 : 0)) parts.push(name+' '+percent(v)+'%')
  }
  return parts.join('、') || '不补贴、不征数据所得税，家庭持有全部收益权与租金'
}
function rank() {
  const r = result()
  const group = $('scope').value === 'all' ? r : r.by_capacity[Number($('scope').value)]
  const best = group.recommendation
  const where = group === r ? '全部情景与上限' :
    group.capacity == null ? '不设上限的各情景' : '上限为 '+group.capacity+' 的各情景'
  $('winner').textContent = best ? where+'中首选 '+best.policy+'，最小福利变化为 '+signed(best.score) :
    where+'中，没有通过全部检验的方案'
  $('ranking').replaceChildren()
  for (const policy of group.ranking) {
    const p = r.points[policy.worst_index]
    const detail = el('div',policy.policy)
    detail.append(el('span', policyLabel(r.policies.find(v => v.id === policy.policy))))
    const jump = p ? button(shockLabel(p.shock)+' · '+capLabel(p.capacity),()=>selectPoint(p.index,true)) : '—'
    const tr = row($('ranking'),[detail,delta(policy.score),format(policy.max_gross),format(policy.max_net),
      el('b',statusLabel[policy.status],policy.status === 'eligible' ? 'up' : 'down'),jump])
    tr.classList.toggle('ineligible',policy.status !== 'eligible')
  }
  $('rank-note').textContent = '当前范围内有 '+group.ranking.filter(p=>p.status==='eligible').length+
    ' 个方案满足核验和预算要求。每项福利变化均与只保留同一算力上限的市场相比。最低增益相同时，优先最高补贴总额较低的方案，再按输入顺序选择。'
}
function bar(value, max, signedScale = true) {
  const graph = svg('svg',{viewBox:'0 0 200 16',preserveAspectRatio:'none','aria-hidden':'true'})
  const zero = signedScale ? 100 : 0
  const width = max ? Math.abs(value) / max * (200-zero) : 0
  graph.append(svg('rect',{x:value < 0 ? zero-width : zero,y:2,width,height:12,rx:1,
    class:!signedScale ? 'level' : value < 0 ? 'loss' : 'gain'}))
  if (signedScale) graph.append(svg('line',{x1:zero,x2:zero,y1:0,y2:16,class:'bar-axis'}))
  return graph
}
function findPoint(policy, shock, cap) {
  return result().points.find(p => p.policy === policy && p.shock === shock && p.capacity === cap)
}
function matrix() {
  const {points,policies,capacities,shocks,by_cell} = result()
  const shock = $('shock').value, key = $('metric').value
  const metricName = $('metric').selectedOptions[0].textContent
  const signedScale = ['neutral','baseline','gap','net'].includes(key)
  const max = Math.max(0,...points.filter(p=>p.status==='verified').map(p=>Math.abs(metric[key](p))))
  const params = shocks.find(s=>s.id===shock).parameters
  $('scenario').textContent = shockLabel(shock)+' · '+metricName+'。'+
    Object.entries(tech).map(([k,v]) => v+' '+params[k]).join('，')+'。'
  const table = $('matrix')
  const head = el('thead'), body = el('tbody'), foot = el('tfoot')
  const titles = el('tr')
  titles.append(el('th','方案 ＼ 上限'),...capacities.map(v=>el('th',capLabel(v))))
  head.append(titles)
  for (const policy of policies) {
    const tr = el('tr')
    tr.append(el('th',policy.id))
    for (const cap of capacities) {
      const p = findPoint(policy.id, shock, cap)
      const valid = p.status === 'verified'
      const value = valid ? metric[key](p) : null
      const label = valid ? (p.within_budget === false ? '超 ' : '') + format(value, signedScale,4) : '未求解'
      const action = button(label,()=>selectPoint(p.index,true),'cell')
      action.dataset.index = p.index
      action.setAttribute('aria-label',policy.id+'，上限 '+capLabel(cap)+'，'+metricName+' '+label)
      action.classList.toggle('unavailable', !valid || p.within_budget === false)
      if (valid) action.append(bar(value,max,signedScale))
      const cell=el('td')
      cell.append(action)
      tr.append(cell)
    }
    body.append(tr)
  }
  row(foot,['已知情景时首选',...capacities.map(cap=>{
    const choice=by_cell.find(c=>c.capacity===cap && c.shock===shock)
    return choice.policy ?? '无合格方案'
  })])
  table.replaceChildren(head,body,foot)
  $('matrix-note').textContent = '点击数值核对样本。横条按全部样本的最大绝对值缩放。'+
    (signedScale?'左负右正。':'')+'「超」表示超出预算。末行在情景和上限都已知时，按共同参照的福利变化选择，切换指标不会改变排序。'
}
function thresholds(r) {
  const gaps = r.unresolved_intervals
  $('switch-count').textContent = '已核验 '+r.switches.length+' 个上限临界点，'+gaps.length+' 个相邻区间待定'
  $('thresholds').hidden = !r.switches.length && !gaps.length
  $('switches').replaceChildren()
  const link = index => button(capLabel(r.points[index].capacity),()=>selectPoint(index,true))
  const reasons = {unsolved_endpoint:'端点未求解',inconsistent_branch:'两侧状态不一致',
    unverified_threshold:'临界点未通过核验',unsolved_threshold:'临界点未求解'}
  for (const s of [...r.switches,...gaps]) {
    row($('switches'),[s.policy,shockLabel(s.shock),link(s.upper_index),
      format(s.capacity),link(s.lower_index),s.checks?.valid ? '通过' : reasons[s.reason] || '待定'])
  }
}
function contrast(title, change) {
  const panel = el('div'), heading = el('div',null,'row')
  const verdict = change.joint == null ? '接近容差' : change.joint ? '同时改善' : '未同时改善'
  heading.append(el('h3',title),el('span',verdict,change.joint?'badge':'badge caution'))
  const list = el('dl',null,'ledger')
  item(list,'福利变化',delta(change.delta_W))
  item(list,'共享量变化',signed(change.delta_d))
  item(list,'共享差距缩小量',delta(change.gap_gain))
  item(list,'创新算力变化',signed(change.delta_K_c2))
  item(list,'补贴总额变化',signed(change.delta_subsidy))
  item(list,'许可证租金变化',signed(change.delta_capacity_rent))
  panel.append(heading,list)
  return panel
}
function ledger(id, data, labels) {
  const list = $(id)
  list.replaceChildren()
  for (const [k,title] of Object.entries(labels)) item(list,title,format(data[k]))
  item(list,'核验最大残差',residual(data.checks.residual))
}
function inspect(p) {
  document.querySelectorAll('#matrix .cell').forEach(b=>{
    b.setAttribute('aria-pressed', String(Number(b.dataset.index) === p.index))
  })
  const ok = p.status === 'verified'
  const tag = $('point-status'), note = $('interpretation')
  tag.classList.toggle('caution',!ok || p.within_budget === false)
  note.classList.toggle('caution',!ok || p.within_budget === false)
  $('point-details').hidden = !ok
  const which = p.policy+' · '+shockLabel(p.shock)+' · 上限 '+capLabel(p.capacity)+'。'
  if (!ok) {
    tag.textContent = '未求解'
    note.textContent = which+'该样本未通过计算，请检查参数。'+apiError(p.error)
    return
  }
  tag.textContent = branch[p.candidate.capacity_branch]+' · '+
    (p.within_budget == null ? '不限预算' : p.within_budget ? '预算内' : '超出预算')
  note.textContent = which+'实际创新算力 '+format(p.candidate.K_c2)+'，许可证总租金 '+format(p.cash.capacity_rent)+'。'+
    (p.budget_slack == null ? '' : '按'+basisLabel(result().budget_basis)+'计算，预算余量 '+signed(p.budget_slack)+'。')+
    (result().baseline_reversals.includes(p.index) ? '在现有税制和产权下增加补贴会提高福利，整套方案相对于共同参照却降低福利。' : '')
  $('contrasts').replaceChildren(contrast('只撤销补贴，保留税制与产权',p.vs_baseline),
    contrast('只保留上限，比较整套方案',p.vs_neutral))
  ledger('cash',p.cash,{production_subsidy:'生产算力补贴',innovation_subsidy:'创新算力补贴',data_subsidy:'数据采购补贴',
    gross:'补贴总额',data_tax:'数据所得税',public_data_revenue:'公共数据收入',public_rent:'政府租金',
    household_rent:'家庭租金',net:'净筹资额',government_balance:'政府收支差额'})
  ledger('real',p.real,{storage_labor:'存储劳动',production_labor:'生产算力劳动',innovation_labor:'创新算力劳动',
    total_labor:'劳动合计',consumption:'消费', privacy_loss:'隐私成本',welfare:'福利'})
  $('allocations').replaceChildren()
  for (const [key,title] of Object.entries({neutral:'只保留上限',baseline:'只撤销补贴',candidate:'当前政策',planner:'社会最优'})) {
    const a = p[key]
    const checks = key === 'candidate' ? p.checks : p.reference_checks[key]
    row($('allocations'),[title,format(a.d),format(a.K_c2),format(a.c),format(a.W),residual(checks.residual)])
  }
}
function selectPoint(index, focus = false) {
  const r=result(), p=r.points[index]
  const redraw = $('shock').value !== p.shock || !$('matrix').firstChild
  $('inspect-shock').value = $('shock').value = p.shock
  $('policy').value=p.policy
  $('cap').value=r.capacities.indexOf(p.capacity)
  if (redraw) matrix()
  inspect(p)
  if (focus) {
    $('inspector').focus({preventScroll:true})
    $('inspector').scrollIntoView({block:'start'})
  }
}
function renderPortfolio(r) {
  const s = r.summary
  $('verified').textContent = s.verified+' / '+s.attempted+' 个样本通过核验'
  $('verified').classList.toggle('caution',s.unsolved > 0)
  $('summary').textContent = '按'+basisLabel(r.budget_basis)+'计，预算'+capLabel(r.budget)+'。全部样本中，'+
    s.over_budget+' 个样本超支，'+s.unsolved+' 个未求解。在 '+s.positive_subsidy+' 个已核验的正补贴样本中，相对共同参照有 '+
    s.joint_improvements+' 个同时改善福利与共享，'+s.joint_rejections+' 个未同时改善，'+s.undetermined+' 个接近容差。'
  const indexes = r.capacities.map((_,i)=>i)
  options('scope',['all',...indexes],i=>i==='all'?'全部上限':'上限 '+capLabel(r.capacities[i]))
  options('cap',indexes,i=>capLabel(r.capacities[i]))
  for (const id of ['shock','inspect-shock']) options(id,r.shocks.map(x=>x.id),shockLabel)
  options('policy',r.policies.map(x=>x.id))
  $('metric').value='neutral'
  for (const [id,index] of [['positive',r.witness],['negative',r.counterexample],['reversal',r.baseline_reversals[0]]]) {
    $(id).hidden = index == null
    $(id).onclick = () => selectPoint(index)
  }
  rank()
  thresholds(r)
  $('matrix').replaceChildren()
  selectPoint(r.recommendation?.indices[0] ?? r.witness ?? 0)
}

function diagnostic(title, run) {
  const card=el('div'), solver=run.solver
  const status = run.converged && run.checks.valid ? '均衡已核验' :
    run.status === 'multiple_equilibria' ? '存在多个均衡' : '未收敛'
  card.append(el('h3',title+' · '+status,run.converged ? '' : 'down'))
  card.append(el('p','检查 '+solver.samples+' 个样本，找到 '+solver.roots_found+' 个根，'+
    solver.failed_samples+' 个样本失败，'+solver.unresolved_brackets+' 个区间未定位。'))
  for (const [i, entry] of (run.converged ? [run] : run.equilibria).entries()) {
    card.append(el('p','候选 '+(i+1)+' 的存储劳动为 '+format(entry.candidate.L_s)+
      '，最大残差 '+residual(entry.checks.residual)+'。','fine'))
  }
  if (solver.truncated) card.append(el('p','候选数已达上限，搜索提前结束。','down'))
  if (solver.first_error) card.append(el('p',apiError(solver.first_error),'down'))
  return card
}
function inspectGroup() {
  const id = $('group').value
  const record = households.record, r=record.result.solution
  const h = record.arguments.model.households.find(h=>h.id===id)
  $('hh-description').textContent = id+' 组的人口份额为 '+h.population+'，税款份额为 '+h.tax_share+
    '，隐私成本系数为 '+h.phi+'。'
  const before=r.baseline.candidate.households[id], after=r.candidate.households[id]
  const changes = r.comparison.households[id]
  $('income').replaceChildren()
  for (const [key,title] of Object.entries({labor_income:'劳动收入',profit:'净利润',data_income:'数据收入',tax:'定额税',
    c:'消费',d:'共享量',privacy:'隐私效用',W:'福利'})) {
    const change=changes['delta_'+key]
    row($('income'),[title,format(before[key]),format(after[key]),key==='W'?delta(change):signed(change)])
  }
  for (const b of $('bars').children) b.setAttribute('aria-pressed',String(b.dataset.id===id))
}
function renderHouseholds({solution:r}) {
  const v=r.comparison, tag=$('hh-status')
  $('diagnostics').replaceChildren(diagnostic('无补贴',r.baseline),diagnostic('当前补贴率',r))
  $('distribution').hidden=$('hh-inspector').hidden=!v
  tag.classList.toggle('caution',!v)
  if (!v) {
    const multiple=[r,r.baseline].some(q=>q.status==='multiple_equilibria')
    tag.textContent = multiple ? '多个均衡' : '未收敛'
    $('hh-title').textContent = '暂时无法比较家庭福利'
    $('hh-summary').textContent = multiple ? '数值搜索发现多个通过核验的均衡。未自动选择其中任何一个。' :
      '未能在两种设定下都定位到可比较的均衡。请查看下方诊断。'
    return
  }
  const ids=households.record.arguments.model.households.map(h=>h.id)
  tag.textContent = '两种设定均通过核验'
  $('hh-title').textContent = '人口加权福利变化 '+signed(v.delta_W)
  $('hh-summary').textContent = '创新算力补贴率 '+percent(r.candidate.rate)+'%，定额税总额 '+format(r.candidate.tax)+
    '。受益组为 '+(v.gainers.join('、')||'无')+'，受损组为 '+(v.losers.join('、')||'无')+
    '。按人均福利变化判断，容差为 '+v.sign_tolerance+'。'
  $('bars').replaceChildren()
  $('effects').replaceChildren()
  const max = Math.max(...ids.map(id=>Math.abs(v.households[id].delta_W)))
  options('group',ids)
  for (const id of ids) {
    const change=v.households[id]
    const visit = () => { $('group').value=id; inspectGroup() }
    const b = button('',visit,'group-bar')
    b.dataset.id=id
    b.append(el('b',id),bar(change.delta_W,max),delta(change.delta_W))
    $('bars').append(b)
    row($('effects'),[button(id,visit),signed(change.delta_c),signed(change.delta_d),delta(change.delta_W),delta(change.weighted_delta_W)])
  }
  row($('effects'),['人口加权',signed(v.delta_c),signed(v.delta_d),delta(v.delta_W),delta(v.delta_W)])
  inspectGroup()
}

function clearDraft() {
  planning?.abort()
  planning = draft = null
  $('draft').hidden = $('issues').hidden = true
  $('planning').textContent = ''
  $('prepare').disabled = !portfolio.example
  $('confirmed').checked = false
  $('apply-plan').disabled = true
}
function proposalValue({path,value}) {
  if (path === 'mode') return {combined:'实施组合',separate:'分别实施',both:'组合与分别实施'}[value]
  if (path === 'budget_basis') return basisLabel(value)
  if (path === 'budget') return capLabel(value)
  if (path === 'capacities') return value.map(capLabel).join('、')
  if (path === 'neutral') return value ? '是' : '否'
  return percent(value)+'%'
}
async function prepare(event) {
  event.preventDefault()
  clearDraft()
  const job=planning=new AbortController()
  $('prepare').disabled=true
  $('planning').textContent='正在解析问题…'
  try {
    const {data:plan}=await post('plan_policies',{question:$('question').value},job.signal)
    if (planning !== job) return
    if (!plan.ready || !plan.spec) {
      $('planning').textContent = '请先澄清问题。原来的设定未改变。'
      $('issues').replaceChildren(...plan.issues.map(q=>el('p',(q.evidence ? '「'+q.evidence+'」' : '')+q.message)))
      $('issues').hidden = false
      return
    }
    draft=plan.spec
    $('draft').hidden=false
    $('planning').textContent='草案已生成。确认后只填入设定，仍需手动计算。'
    $('provenance').replaceChildren()
    for (const entry of plan.provenance) {
      const line = item($('provenance'),entry.label,String(proposalValue(entry)))
      line.append(el('span',entry.source==='explicit'?'问题指定 · '+entry.evidence:'默认值','fine'))
    }
    $('confirmations').replaceChildren(...plan.questions.map(q=>el('li',q.label+' '+q.proposal)))
  } catch (e) {
    if (planning === job) {
      $('planning').textContent=''
      $('issues').textContent=e.message
      $('issues').hidden=false
    }
  } finally {
    if (planning === job) {
      planning=null
      $('prepare').disabled=false
    }
  }
}
function applyDraft() {
  if (!draft || !$('confirmed').checked) return
  invalidate(portfolio,'已填入草案，尚未计算。请核对方案后点击「比较方案」。')
  loadPortfolio(draft)
  clearDraft()
  $('planner').open=false
  $('menu').open=true
  $('portfolio-form').scrollIntoView({block:'nearest'})
}

function portfolioRows(r) {
  const header=['index','policy','shock','capacity','status','vs_neutral_delta_W','vs_baseline_delta_W',
    'vs_neutral_delta_d','vs_neutral_gap_gain','vs_neutral_joint','K_c2','capacity_branch','capacity_rent',
    'gross','net','budget','budget_basis','budget_slack','within_budget','error']
  return [header,...r.points.map(p=>[p.index,p.policy,p.shock,p.capacity,p.status,p.vs_neutral?.delta_W,
    p.vs_baseline?.delta_W,p.vs_neutral?.delta_d,p.vs_neutral?.gap_gain,p.vs_neutral?.joint,
    p.candidate?.K_c2,p.candidate?.capacity_branch,p.cash?.capacity_rent,p.cash?.gross,p.cash?.net,
    r.budget,r.budget_basis,p.budget_slack,p.within_budget,p.error?.code])]
}
function householdRows(record) {
  const r=record.result.solution
  const keys=['c','d','W','labor_income','profit','data_income','tax','privacy']
  return [['group','population','rate',...keys.flatMap(k=>['base_'+k,k,'delta_'+k]),'weighted_delta_W'],
    ...record.arguments.model.households.map(({id,population})=>{
      const a=r.baseline.candidate.households[id], b=r.candidate.households[id], c=r.comparison.households[id]
      return [id,population,r.candidate.rate,...keys.flatMap(k=>[a[k],b[k],c['delta_'+k]]),c.weighted_delta_W]
    })]
}
function csvCell(v) {
  if (v == null) return ''
  if (typeof v !== 'string') return String(v)
  const prefix = /^[=+@-]/.test(v) ? "'" : ''
  return '"' + prefix + v.replaceAll('"','""') + '"'
}
function save(ext) {
  if (!active.record) return
  let body=active.body
  if (ext === 'csv') {
    const rows = active===portfolio ? portfolioRows(result()) : householdRows(active.record)
    body=rows.map(values=>values.map(csvCell).join(',')).join('\r\n')+'\r\n'
  }
  download(body,active.name+'.'+ext,ext==='csv'?'text/csv':'application/json')
}

for (const exp of Object.values(experiments)) {
  const form = $(exp.name+'-form')
  form.addEventListener('input',()=>{
    invalidate(exp)
    editorState()
  })
  form.addEventListener('invalid',e=>{
    const section=e.target.closest('details')
    if (section) section.open=true
  },true)
  form.onsubmit=e=>{ e.preventDefault(); run(exp) }
  $('show-'+exp.name).onclick=()=>{
    history.replaceState(null,'','#'+exp.name)
    switchTo(exp.name)
  }
}
for (const [id,key] of [['add-policy','policies'],['add-shock','shocks'],['add-group','groups']]) {
  $(id).onclick=()=>{
    if (entries(key).length>=limits[key]) return
    invalidate(key==='groups'?households:portfolio)
    addEntry(key,key==='policies'?policyFields({}):{})
    editorState()
    input($(key).lastChild,'id').focus()
  }
}
$('equal-tax').onclick=()=>{
  invalidate(households)
  for (const entry of entries('groups')) input(entry,'tax_share').value=input(entry,'population').value
}
$('group').onchange=inspectGroup
$('scope').onchange=rank
$('metric').onchange=()=>{ matrix(); inspect(selected()) }
function selected() {
  return findPoint($('policy').value,$('inspect-shock').value,result().capacities[Number($('cap').value)])
}
for (const id of ['shock','inspect-shock','cap','policy']) $(id).onchange=()=>{
  if (id==='shock') {
    $('inspect-shock').value=$('shock').value
    matrix()
  }
  selectPoint(selected().index)
}
$('example-question').onclick=()=>{
  clearDraft()
  $('question').value='生产算力补贴5%，创新算力补贴25%，数据采购补贴10%，数据所得税20%，家庭数据收益权80%，政府许可证租金份额50%，创新算力上限0.9，总额预算0.6，比较组合与分别实施和无政策。'
  $('question').focus()
}
$('question').oninput=clearDraft
$('question-form').onsubmit=prepare
$('confirmed').onchange=()=>{ $('apply-plan').disabled=!$('confirmed').checked }
$('apply-plan').onclick=applyDraft
$('reset').onclick=()=>{
  if (active===portfolio) clearDraft()
  active.load(active.example)
  run(active)
}
$('print').onclick=()=>window.print()
$('download').onclick=()=>save('json')
$('csv').onclick=()=>save('csv')
const fromHash=()=>switchTo(location.hash==='#households'?'households':'portfolio')
window.addEventListener('hashchange',fromHash)
fromHash()
