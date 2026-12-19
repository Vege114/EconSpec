const $ = id => document.getElementById(id)
const fields = {
  eta1: ['生产数据弹性', 'η₁'],
  eta2: ['创新数据弹性', 'η₂'],
  chi_s: ['存储成本', 'χₛ', [0.1, 0.2, 0.3, 0.4, 0.5]],
  chi_c: ['算力成本', 'χc', [0.1, 0.2, 0.3, 0.4, 0.5]],
  gamma: ['品种替代弹性', 'γ', [1.5, 2, 2.5, 3, 4, 5]],
  N: ['初始品种数', 'N', [0.5, 1, 2, 3, 4, 5]],
  theta: ['知识溢出参数', 'θ', [0, 0.25, 0.5, 0.75, 0.85, 1]],
  phi: ['隐私成本', 'φ', [0, 0.01, 0.05, 0.1, 0.2, 0.5]],
  rate: ['补贴率', 'τ', [0.05, 0.25, 0.6]],
}
const names = ['横轴', '纵轴', '第三维']
const metrics = {delta_W: '福利变化', sharing_gain: '共享改善指标', budget_slack: '预算余额'}
const baselines = Object.keys(fields).filter(k => k !== 'rate')
const label = k => fields[k][0] + ' ' + fields[k][1]
const choices = () => Object.keys(fields).map(k => new Option(label(k) + (k === 'rate' ? '（%）' : ''), k))
const criterion = key => key === 'higher_quantity' ? '共享量增加' : '共享量更接近社会最优'
const node = (tag, text, cls) => {
  const el = document.createElement(tag)
  if (text != null) el.textContent = text
  if (cls) el.className = cls
  return el
}
const percent = value => {
  const [base, exponent = 0] = String(value).split('e')
  return Number(base + 'e' + (Number(exponent) + 2))
}
const fmt = (key, value) => key === 'rate' ? percent(value) + '%' : String(value)
const signed = (x, digits = 6) => {
  if (!Number.isFinite(x)) return '—'
  const small = x !== 0 && (Math.abs(x) < 10 ** -digits || Math.abs(x) > 1e6)
  return (x > 0 ? '+' : '') + (small ? x.toExponential(3) : x.toFixed(digits))
}
const pointLabel = (p, omit) => data.axes.filter(a => a.parameter !== omit)
  .map(({parameter: k}) => fields[k][1] + ' ' + fmt(k, p.coordinates[k])).join(' · ')
const tokens = i => $('values-' + i).value.trim().split(/[\s,，]+/).filter(Boolean)
const activeAxes = () => names.map((_, i) => $('axis-' + i).value).filter(Boolean)
const pageSize = 8
let preset, data, raw, pending
let indices = [], frame = null, page = 0

function makeField(parent, text, id, type) {
  const group = node('label', text)
  const element = node(type === 'select' ? 'select' : 'input')
  if (type !== 'select') {
    element.type = type
    element.required = true
    if (type === 'number') element.step = 'any'
  }
  element.id = id
  group.append(element)
  parent.append(group)
  return element
}
function buildControls() {
  names.forEach((axis, i) => {
    const row = node('div')
    const dimension = makeField(row, axis, 'axis-' + i, 'select')
    if (i === 2) dimension.append(new Option('不分层', ''))
    dimension.append(...choices())
    const list = makeField(row, '取值', 'values-' + i, 'text')
    list.setAttribute('aria-label', axis + '取值')
    list.setAttribute('aria-describedby', 'axis-note')
    $('dimensions').append(row)
    dimension.addEventListener('input', () => {
      const key = dimension.value
      setValues(i, key ? fields[key][2] ?? preset.axes[0].values : [])
    })
  })
  for (const k of baselines) makeField($('constants'), label(k), 'base-' + k, 'number')
  makeField($('constants'), '目标区间宽度', 'precision', 'number')
}
function setValues(i, values) {
  const rate = $('axis-' + i).value === 'rate'
  $('values-' + i).value = values.map(value => rate ? percent(value) : value).join(', ')
}
function loadExample(third) {
  $('sharing').value = preset.sharing
  $('rate').value = percent(preset.rate)
  $('budget').value = preset.budget ?? ''
  $('precision').value = preset.precision ?? 1e-6
  for (const k of baselines) $('base-' + k).value = preset.base.parameters[k]
  const axes = [...preset.axes]
  if (third) axes.push({parameter: 'rate', values: fields.rate[2]})
  names.forEach((_,i) => {
    $('axis-' + i).value = axes[i]?.parameter ?? ''
    setValues(i, axes[i]?.values ?? [])
  })
  setup()
  run()
}
function setup() {
  const keys = activeAxes()
  const rateAxis = keys.indexOf('rate')
  $('rate').disabled = $('fixed-rate').hidden = rateAxis !== -1
  $('scanned-rate').hidden = rateAxis === -1
  $('scanned-rate').textContent = rateAxis === -1 ? '' : '补贴率按' + names[rateAxis] + '扫描'
  $('values-2').disabled = keys.length === 2
  for (const k of baselines) $('base-' + k).disabled = keys.includes(k)
  const sizes = keys.map((_, i) => tokens(i).length)
  $('size').textContent = keys.map(k => fields[k][0]).join(' × ') + '　' +
    sizes.join(' × ') + ' = ' + sizes.reduce((a,b)=>a*b) + ' 个样本'
}
function readNumber(value, key, source) {
  const parsed = /^([+-]?(?:\d+\.?\d*|\.\d+))(?:e([+-]?\d+))?$/i.exec(value)
  if (!parsed) throw new Error(source + '需要有限小数。')
  // Shift percentages in decimal notation so 0.7% becomes exactly the same input as 0.007.
  const n = Number(parsed[1] + 'e' + (Number(parsed[2] ?? 0) - (key === 'rate' ? 2 : 0)))
  if (!Number.isFinite(n) || (!n && /[1-9]/.test(parsed[1]))) throw new Error(source + '超出数值范围。')
  if (key === 'rate' && !(n > 0 && n < 1)) throw new Error('补贴率须大于 0% 且小于 100%。')
  if (['eta1','eta2'].includes(key) && !(n > 0 && n < 1)) throw new Error(source + '须大于 0 且小于 1。')
  if (key === 'theta' && !(n >= 0 && n <= 1)) throw new Error(source + '须在 0 到 1 之间。')
  if (['phi','budget'].includes(key) && n < 0) throw new Error(source + '不能为负。')
  if (['chi_s','chi_c','N','precision'].includes(key) && n <= 0) throw new Error(source + '须大于 0。')
  if (key === 'gamma' && n <= 1) throw new Error(source + '须大于 1。')
  return n
}
function readSettings() {
  const keys = activeAxes()
  if (new Set(keys).size !== keys.length) throw new Error('每个扫描轴需要选择不同的参数。')
  const axes = keys.map((k,i) => {
    const terms = tokens(i)
    if (terms.length < 2 || terms.length > 101) throw new Error(names[i] + '需要 2 至 101 个取值。')
    const values = terms.map(v => readNumber(v, k, names[i] + '的' + fields[k][0]))
    if (values.some((v,j) => j && v <= values[j-1])) throw new Error(names[i] + '取值必须严格递增。')
    return {parameter:k, values}
  })
  if (axes.reduce((n,a)=>n*a.values.length,1) > 4096) throw new Error('网格超过 4096 个样本，请减少扫描点。')
  const base = structuredClone(preset.base)
  for (const k of baselines) {
    if (!keys.includes(k)) base.parameters[k] = readNumber($('base-' + k).value, k, fields[k][0])
  }
  const spec = {base, sharing:$('sharing').value, axes}
  if (!keys.includes('rate')) spec.rate = readNumber($('rate').value, 'rate', '补贴率')
  if ($('budget').value) spec.budget = readNumber($('budget').value, 'budget', '财政预算')
  const precision = readNumber($('precision').value, 'precision', '目标区间宽度')
  if (precision !== 1e-6) spec.precision = precision
  return spec
}
function invalidate() {
  pending?.abort()
  pending = null
  data = raw = null
  $('run').disabled = false
  $('outcome').setAttribute('aria-busy', 'false')
  $('outcome').hidden = $('exports').hidden = $('error').hidden = true
}
function fail(message) {
  $('progress').textContent = ''
  $('error').hidden = false
  $('error').textContent = message
  $('error').scrollIntoView({block:'nearest'})
}
async function run() {
  invalidate()
  let spec
  try { spec = readSettings() }
  catch (error) {
    $('axes').open = true
    fail(error.message)
    return
  }
  const job = pending = new AbortController()
  $('outcome').setAttribute('aria-busy','true')
  $('run').disabled = true
  $('progress').textContent = '逐点核对无补贴基准、社会最优与政策均衡，并定位变号区间…'
  try {
    const response = await fetch('/api/export_regions', {
      method:'POST', signal:job.signal, headers:{'Content-Type':'application/json'},
      body:JSON.stringify(spec)
    })
    const body = await response.text()
    if (pending !== job) return
    const record = JSON.parse(body)
    if (!response.ok || record.error) {
      const {code, path, message} = record.error ?? {}
      $('axes').open = true
      fail(code === 'result_too_large' ? '复算记录过大，请减少扫描点。' :
        [path, message || code || '计算失败，请检查参数。'].filter(Boolean).join(' · '))
      return
    }
    raw = body
    data = record.result
    $('progress').textContent = ''
    $('outcome').hidden = false
    display()
    $('exports').hidden = false
  } catch {
    if (pending === job) {
      $('outcome').hidden = true
      fail('无法读取计算结果，请检查本机服务是否运行。')
    }
  } finally {
    if (pending === job) {
      pending = null
      $('run').disabled = false
      $('outcome').setAttribute('aria-busy','false')
    }
  }
}


const classes = {
  rise: ['↑','同时改善，量增'],
  fall: ['↓','同时改善，量减'],
  lost: ['−','福利下降'],
  no: ['·','其他未同时改善'],
  over: ['超','超出预算'],
  uncertain: ['?','接近容差'],
  failed: ['×','未求解'],
}
function group(p) {
  if (p.status !== 'verified') return 'failed'
  if (p.within_budget === false) return 'over'
  if (p.joint === null) return 'uncertain'
  if (!p.joint) return p.delta_W < 0 ? 'lost' : 'no'
  return p.delta_d > 0 ? 'rise' : 'fall'
}
function at(x, y, z = indices[2] ?? 0) {
  const [, vertical, depth] = data.axes
  return data.points[(x * vertical.values.length + y) * (depth?.values.length ?? 1) + z]
}
function indexOfPoint(coords) {
  return data.axes.map(a => a.values.indexOf(coords[a.parameter]))
}
function nearest(values, value) {
  return values.reduce((i, v, j) => Math.abs(v - value) < Math.abs(values[i] - value) ? j : i, 0)
}
function showPoint(p) {
  const cells = indexOfPoint(p.coordinates)
  const redraw = cells[2] !== indices[2] || outside(cells)
  indices = cells
  if (outside(cells)) frame = crop()
  inspect(redraw)
  $('region-map').focus({preventScroll:true})
  $('region-map').scrollIntoView({block:'nearest'})
}
function inspect(redraw) {
  const p = at(...indices)
  indices.forEach((v,i) => { $(['x','y','slice'][i]).value = v })
  if (redraw) draw()
  position()
  const valid = p.status === 'verified'
  const verdict = group(p) === 'no' ? '未同时改善' : classes[group(p)][1]
  $('point-status').textContent = pointLabel(p) + ' · ' + verdict
  $('selected-status').textContent = verdict
  $('selected-status').classList.toggle('caution', p.feasible_joint !== true)
  $('numbers').replaceChildren()
  function line(title, value, cls) {
    const row = node('div')
    row.append(node('dt',title), node('dd',value,cls))
    $('numbers').append(row)
  }
  line('补贴率',fmt('rate',p.rate))
  $('explanation').classList.toggle('caution', p.feasible_joint !== true)
  if (!valid) {
    $('explanation').textContent = '本点未求解，结论待定。' + p.error.code + ' · ' + p.error.path
    return
  }
  const tone = value => Math.abs(value) <= data.summary.sign_tolerance ? '' : value > 0 ? 'up' : 'down'
  line('福利变化 ΔW',signed(p.delta_W),tone(p.delta_W))
  line('共享量变化 Δd',signed(p.delta_d))
  line('共享差距缩小量',signed(p.gap_gain),tone(p.gap_gain))
  line('补贴支出',signed(p.subsidy).replace('+',''))
  if (data.budget !== null) line('预算余额',signed(p.budget_slack),p.within_budget ? '' : 'down')
  line('最大残差',p.residual.toExponential(2))
  const reason = p.joint === null ? '变化接近容差，尚不能判定。' :
    p.joint ? (p.delta_d < 0 ? '共享量下降，但与社会最优的差距缩小，福利也上升。' :
      '福利提高，共享量增加。' + (p.gap_gain > 0 ? '与社会最优的差距缩小。' : '共享量没有更接近社会最优。')) :
      (p.delta_W < -data.summary.sign_tolerance ? '与无补贴市场相比，福利下降。' : '共享量未达到所选改善标准。')
  $('explanation').textContent = reason +
    (data.budget === null ? '' : p.within_budget ? '补贴支出在预算内。' : '补贴支出超过预算。')
}

function svg(tag, attrs, text) {
  const s = document.createElementNS('http://www.w3.org/2000/svg', tag)
  for (const [k,v] of Object.entries(attrs)) s.setAttribute(k,v)
  if (text != null) s.textContent = text
  return s
}
function crop() {
  return data.axes.slice(0,2).map((axis,i) => {
    const count = Math.min(7, axis.values.length)
    const lo = Math.max(0, Math.min(indices[i]-3, axis.values.length-count))
    return [lo, lo + count]
  })
}
function outside(cells) {
  return frame?.some(([min,max],i) => cells[i] < min || cells[i] >= max)
}
let position = () => {}
function draw() {
  if (!data || $('outcome').hidden) return
  const map = $('region-map')
  const [horizontal, vertical, depth] = data.axes
  const metric = $('metric').value
  const joint = metric === 'joint'
  const [[x0,x1],[y0,y1]] = frame ?? [[0,horizontal.values.length],[0,vertical.values.length]]
  const width = Math.max(210,Math.floor(map.clientWidth))
  const height = Math.min(435,Math.max(280,Math.round(width*0.8)))
  const left = width < 420 ? 47 : 64
  const top = 28, right = width-24, bottom = height-49
  const dx = (right-left)/(x1-x0), dy = (bottom-top)/(y1-y0)
  const X = i => left + (i-x0) * dx, Y = j => top + (y1-1-j) * dy
  const max = joint ? 0 : Math.max(0, ...data.points.map(p => Math.abs(p[metric] ?? 0)))
  const counts = Object.fromEntries(Object.keys(classes).map(k=>[k,0]))
  const ink = (value, t) => {
    const end = value < 0 ? [174,79,41] : [16,103,87]
    return 'rgb(' + end.map((c,i)=>Math.round(t*c + (1-t)*[232,240,235][i])).join(',') + ')'
  }
  const pad = Math.min(1,dx/12,dy/12)
  const marked = dx >= 13 && dy >= 12
  const blocks = svg('g',{})
  for (let i=0; i<horizontal.values.length; i++) {
    for (let j=0; j<vertical.values.length; j++) {
      const p = at(i,j), category = group(p)
      counts[category]++
      if (i < x0 || i >= x1 || j < y0 || j >= y1) continue
      const categorical = joint || p.status !== 'verified'
      const intensity = max && !categorical ? Math.abs(p[metric])/max : 0
      const mark = svg('rect',{
        x:X(i)+pad,y:Y(j)+pad,width:dx-2*pad,height:dy-2*pad,rx:pad*1.5,
        class:'cell ' + (categorical ? category : ''),'data-x':i,'data-y':j
      })
      if (!categorical) mark.setAttribute('fill',ink(p[metric],intensity))
      mark.append(svg('title',{},pointLabel(p) + ' · ' + classes[category][1] +
        (p.status === 'verified' ? ' · ΔW ' + signed(p.delta_W) + ' · Δd ' + signed(p.delta_d) : '')))
      blocks.append(mark)
      if (marked && category !== 'no' && categorical) {
        const glyph = ['rise','fall'].includes(category) ? 'gain' : 'loss'
        blocks.append(svg('text',{x:X(i)+dx/2,y:Y(j)+dy/2+4,'text-anchor':'middle',class:'glyph '+glyph},classes[category][0]))
      }
    }
  }
  const text = (x,y,str,anchor='middle',cls='') =>
    svg('text',{x,y,'text-anchor':anchor,class:cls},str)
  const axisName = axis => label(axis.parameter)
  map.setAttribute('viewBox','0 0 ' + width + ' ' + height)
  map.replaceChildren(svg('title',{id:'map-label'},axisName(horizontal) + '与' + axisName(vertical) + '的' +
    $('metric').selectedOptions[0].textContent),blocks,
    text(0,16,axisName(vertical),'start','axis'),
    text((left+right)/2,height-4,axisName(horizontal),'middle','axis'))
  function ticks(axis, from, to, slots, fn) {
    const values = axis.values.map(v=>fmt(axis.parameter, Number(v.toPrecision(4))))
    const short = new Set(values).size !== values.length || values.some(s=>s.length>6)
    const step = Math.ceil((to-from-1) / Math.max(1,Math.floor(slots)-1))
    const n = Math.floor((to-from-1) / step) + 1
    for (let k=0; k<n; k++) {
      const i = from + Math.round((to-from-1)*k/(n-1))
      map.append(fn(i, short ? '#' + (i+1) : values[i]))
    }
    return short
  }
  const tx = ticks(horizontal,x0,x1,(right-left-dx)/49+1,(i,s)=>text(X(i)+dx/2,bottom+18,s))
  const ty = ticks(vertical,y0,y1,(bottom-top-dy)/24+1,(j,s)=>text(left-7,Y(j)+dy/2+4,s,'end'))
  const contour = $('contour').value
  $('contour-note').hidden = !contour
  if (contour) {
    const location = (edge, axis, index) => {
      const a = axis.values[index], b = axis.values[index+1]
      return index + (edge.coordinates[axis.parameter]-a)/(b-a)
    }
    const lines = svg('g',{}), halos = svg('g',{})
    for (const seg of data.contours.segments) {
      const [i,j,k] = seg.cell
      if (seg.metric !== contour || (depth && indices[2] !== k)) continue
      if (i < x0 || i+1 >= x1 || j < y0 || j+1 >= y1) continue
      const [[ax,ay],[bx,by]] = seg.boundaries.map(n => {
        const edge = data.boundaries[n]
        return [X(location(edge,horizontal,i))+dx/2,Y(location(edge,vertical,j))+dy/2]
      })
      const line = {x1:ax,y1:ay,x2:bx,y2:by}
      halos.append(svg('line',{...line,class:'contour halo'}))
      lines.append(svg('line',{...line,class:'contour segment'}))
    }
    map.append(halos,lines)
    $('contour-note').textContent = $('contour').selectedOptions[0].textContent +
      ' · 此视图共 ' + lines.childElementCount + ' 段。只连接已定位的变号区间中点。折线为近似，空白处也可能存在交点。'
  }
  const markers = ['selected','selected-inner'].map(cls=>svg('rect',{class:cls}))
  map.append(...markers)
  position = () => {
    markers.forEach((rect,i)=>{
      const gap = Math.min(i*1.5,dx/5,dy/5)
      rect.setAttribute('x',X(indices[0])+gap)
      rect.setAttribute('y',Y(indices[1])+gap)
      rect.setAttribute('width',dx-2*gap)
      rect.setAttribute('height',dy-2*gap)
    })
  }
  position()
  const key = $('key')
  key.replaceChildren()
  function legend(cls, symbol, description) {
    const item = node('li')
    item.append(node('b',symbol,cls),node('span',description))
    key.append(item)
  }
  if (!joint) {
    if (max && metric !== 'subsidy') legend('legend-low','−',signed(-max,3))
    legend('legend-zero','0','零')
    if (max) legend('legend-high','+',signed(max,3))
  }
  for (const [key, count] of Object.entries(counts)) {
    if (count && (joint || key === 'failed')) legend(key, classes[key][0], classes[key][1]+' '+count)
  }
  const layer = depth ? label(depth.parameter)+' '+fmt(depth.parameter,depth.values[indices[2]])+' · ' : ''
  $('slice-count').textContent = layer + (frame ? '已放大，计数仍含整层。' : '') +
    (joint ? '本层 '+ (horizontal.values.length*vertical.values.length) +' 个样本。' :
      '各层共用线性色阶，范围按全部样本的最大绝对值确定。') +
    (tx || ty ? '带 # 的刻度为取值序号。' : '')
  $('zoom').setAttribute('aria-pressed',String(!!frame))
  $('zoom').textContent = frame ? '显示全部' : '放大选区'
}


function renderIntervals() {
  const key = $('edge-axis').value, metric = $('edge-metric').value
  const all = [...data.boundaries,...data.unresolved_intervals].filter(edge =>
    (!key || edge.parameter === key) && (!metric || edge.metric === metric))
  const start = page * pageSize
  const end = Math.min(start+pageSize, all.length)
  $('edges').hidden = !all.length
  $('intervals').replaceChildren(...all.slice(start,end).map(edge=>{
    const k = edge.parameter
    const [lo,hi] = edge.edge.map(i=>data.points[i])
    const nearest = !edge.error && Math.abs(edge.estimate-lo.coordinates[k]) > Math.abs(edge.estimate-hi.coordinates[k]) ? hi : lo
    const direction = edge.error ? '未定位 · ' + edge.error.code : edge.from_sign > 0 ? '正转负' : '负转正'
    const row = node('tr')
    // Preserve both endpoints even when rounded percentages would coincide.
    const ends = [edge.lower,edge.upper].map(v => fmt(k,v))
    const raw = k === 'rate' && (ends[0] === ends[1] || data.precision < 1e-12)
    row.append(node('td',raw ? '补贴率（比例）' : fields[k][0]),node('td',pointLabel(lo,k)),
      node('td',metrics[edge.metric]),node('td',direction,edge.error?'down':''),
      node('td',raw ? edge.lower : ends[0]),node('td',raw ? edge.upper : ends[1]))
    const visit = node('button',fmt(k,nearest.coordinates[k]),'text')
    visit.type = 'button'
    visit.addEventListener('click',()=>showPoint(nearest))
    const cell=node('td')
    cell.append(visit)
    row.append(cell)
    return row
  }))
  $('paging').hidden = all.length <= pageSize
  $('prev').disabled = start === 0
  $('next').disabled = end === all.length
  $('range').textContent = all.length ? '第 ' + (start+1) + '–' + end + ' 项，共 ' + all.length + ' 项。' :
    '当前条件下没有已记录的变号区间。'
}
function display() {
  const {summary:s, axes, boundary_coverage:c, revised_claim:claim, budget} = data
  $('headline').textContent = s.attempted+' 组设定中，'+s.joint_improvements+' 组同时改善' +
    (budget === null ? '' : '，其中 '+s.feasible_improvements+' 组在预算内')
  $('verified').textContent = s.verified+' / '+s.attempted+' 个样本通过核验'
  $('verified').classList.toggle('caution',!!s.unsolved)
  const rate = axes.some(a=>a.parameter==='rate') ? '多档补贴率' : '补贴率 '+fmt('rate',data.rate)
  $('context').textContent = rate+' · '+(budget === null ? '不限预算' : '财政预算 '+budget)+
    '。与同参数零补贴市场相比，要求福利提高且'+criterion(data.sharing)+'。' +
    s.joint_rejections+' 组未同时改善，'+s.undetermined+' 组接近容差，'+s.unsolved+' 组未求解。'
  $('slice-label').hidden = axes.length === 2
  indices = axes.map(({parameter:k,values},i)=>{
    const control = $(['x','y','slice'][i])
    if (i<2) $(i ? 'y-title':'x-title').textContent = label(k)
    control.replaceChildren(...values.map((v,j)=>new Option((i===2 ? fields[k][0]+' ' : '')+fmt(k,v), j)))
    return nearest(values, k === 'rate' ? data.rate ?? preset.rate : data.base.parameters[k])
  })
  $('zoom').hidden = axes.slice(0,2).every(a=>a.values.length<=7)
  frame = null
  $('metric').value = 'joint'
  $('contour').value = ''
  $('contour').querySelector('[value="budget_slack"]').disabled = budget === null
  for (const type of ['witness','counterexample']) $(type).hidden = !data[type]
  $('sample-note').textContent = data.witness || data.counterexample ?
    '样本选自全部切片。反例针对“所有网格点都同时改善”的猜想。' +
    (budget === null ? '' : '预算是否满足另行列示。') : ''
  inspect(true)
  $('coverage').textContent = '全部切片共 '+c.edges+' 对相邻样本，'+c.verified_edges+' 对两端均已核验。' +
    '发现 '+c.sign_changes+' 个变号区间，已定位 '+c.resolved+' 个，目标宽度为 '+data.precision+'。'
  $('incomplete').hidden = !c.unsolved_edges && !c.unresolved && !c.omitted && !c.near_zero_pairs
  $('incomplete').textContent = [
    c.unsolved_edges && c.unsolved_edges+' 对样本因端点未求解而跳过',
    c.near_zero_pairs && c.near_zero_pairs+' 次指标比较因端点接近零而未细化',
    c.unresolved && c.unresolved+' 个区间未定位',
    c.omitted && c.omitted+' 个变号区间超出计算上限，未列入表格',
  ].filter(Boolean).join('，') + '。'
  $('edge-axis').replaceChildren(new Option('全部参数',''),...axes.map(({parameter:k})=>new Option(label(k),k)))
  $('edge-metric').replaceChildren(new Option('全部指标',''),
    ...Object.entries(metrics).filter(([k])=>k!=='budget_slack' || budget!==null).map(([k,name])=>new Option(name,k)))
  page = 0
  renderIntervals()
  const limits = claim.conditions.map(({parameter:k,lower,upper,count}) =>
    fields[k][1]+' '+fmt(k,lower)+(count > 1 ? ' 至 '+fmt(k,upper)+'（'+count+' 个值）' : ''))
  $('claim').textContent = (limits.length ? limits.join('，')+'。' : '') + claim.text +
    (budget === null ? '' : '此命题仅针对两项改善，不保证满足财政预算。')
  $('obligations').replaceChildren(...claim.proof_obligations.map(o=>node('li',o)))
  const fixed = baselines.filter(k=>!axes.some(a=>a.parameter===k)).map(k=>label(k)+' = '+data.base.parameters[k])
  $('assumptions').textContent = '补贴只用于创新部门的算力采购，政府向家庭征收当期定额税。固定参数为'+
    fixed.join('、')+'。福利与共享的符号容差为 '+s.sign_tolerance+'。'
}

function save(ext) {
  if (!data) return
  let body = raw
  if (ext === 'csv') {
    const cols = [...new Set([...data.axes.map(a=>a.parameter),'rate','status','delta_W','delta_d',
      'gap_gain','sharing_gain','subsidy','budget_slack','within_budget','joint','feasible_joint','residual'])]
    const lines = [[...cols,'error'].join(',')]
    for (const p of data.points) {
      const values = cols.map(k => {
        const v = p.coordinates[k] ?? p[k]
        return typeof v === 'boolean' ? (v ? 'True' : 'False') : v
      })
      lines.push([...values,p.error?.code].join(','))
    }
    body = lines.join('\r\n')+'\r\n'
  }
  const blob = new Blob([body],{type:ext==='csv'?'text/csv;charset=utf-8':'application/json'})
  const link = node('a')
  link.href = URL.createObjectURL(blob)
  link.download = 'regions.'+ext
  link.click()
  setTimeout(()=>URL.revokeObjectURL(link.href),1000)
}

$('settings').addEventListener('input',()=>{
  invalidate()
  setup()
  $('progress').textContent = '设定已修改，请重新计算区域。'
})
$('axes').addEventListener('invalid',()=>{ $('axes').open=true },true)
$('settings').addEventListener('submit',event=>{ event.preventDefault(); run() })
$('reset').onclick = ()=>loadExample(false)
$('third-example').onclick = ()=>loadExample(true)
$('region-map').onclick = event => {
  const {x,y} = event.target.dataset
  if (x === undefined || !data) return
  indices[0]=Number(x)
  indices[1]=Number(y)
  inspect(false)
}
$('region-map').onkeydown = event => {
  const move={ArrowLeft:[0,-1],ArrowRight:[0,1],ArrowUp:[1,1],ArrowDown:[1,-1]}
  if (!data || !Object.hasOwn(move,event.key)) return
  event.preventDefault()
  const [i,step] = move[event.key]
  indices[i]=Math.max(0,Math.min(indices[i]+step,data.axes[i].values.length-1))
  const redraw=outside(indices)
  if (redraw) frame=crop()
  inspect(redraw)
}
for (const [i,id] of ['x','y','slice'].entries()) $(id).onchange = ()=>{
  indices[i] = Number($(id).value)
  const redraw = i===2 || outside(indices)
  if (outside(indices)) frame = crop()
  inspect(redraw)
}
$('zoom').onclick = ()=>{ frame = frame ? null : crop(); draw() }
$('metric').onchange = draw
$('contour').onchange = draw
for (const id of ['witness','counterexample']) $(id).onclick = ()=>showPoint(data[id].point)
for (const id of ['edge-axis','edge-metric']) $(id).onchange = ()=>{ page = 0; renderIntervals() }
$('prev').onclick = ()=>{ page--; renderIntervals() }
$('next').onclick = ()=>{ page++; renderIntervals() }
$('json').onclick = ()=>save('json')
$('csv').onclick = ()=>save('csv')
$('print').onclick = ()=>window.print()
window.addEventListener('beforeprint',draw)
window.addEventListener('afterprint',draw)
let lastWidth
new ResizeObserver(([entry])=>{
  if (entry.contentRect.width === lastWidth) return
  lastWidth = entry.contentRect.width
  requestAnimationFrame(draw)
}).observe($('region-map').parentElement)

async function initialize() {
  buildControls()
  $('progress').textContent = '正在读取示例参数…'
  try {
    const response = await fetch('/policy_regions.json')
    if (!response.ok) throw new Error()
    preset = await response.json()
    $('controls').disabled = false
    loadExample(false)
  } catch {
    fail('无法读取示例参数，请检查本机服务后重新加载页面。')
  }
}
initialize()
