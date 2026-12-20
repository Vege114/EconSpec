import { $, el, row, svg, load, post, download } from '/lab.js'

const models = {
  production_network: {
    name:'生产网络', kind:'network.competitive', verifier:'verify_network',
    question:'农场生产率提高后，工具会更便宜吗？',
    setup:'农场用工具生产粮食，工坊用粮食生产工具。劳动和资本由两组家庭持有，以粮食为计价物。',
    controls:[
      ['农场生产率','parameters.farm_A.value',1,10,0.25],
      ['工坊生产率','firms.1.productivity',1,10,0.25]
    ],
    render:network
  },
  factor_trade: {
    name:'要素与贸易', kind:'trade.heckscher_ohlin', verifier:'verify_factor_trade',
    question:'哪一国出口资本密集品？',
    setup:'两国使用相同技术和消费份额，产品自由贸易，劳动和资本留在本国。以布匹为计价物。',
    controls:[
      ['北国资本禀赋','countries.0.capital',20,300,1],
      ['机器生产的资本份额','goods.0.capital_share',0.1,0.9,0.05]
    ],
    render:factors
  },
  compute_trade: {
    name:'跨境数据与算力', kind:'trade.compute_data', verifier:'verify_trade',
    question:'放宽跨境数据许可，两国都会受益吗？',
    setup:'两国交易算力并收取数据许可费。居民承担本国数据被境外读取的隐私损失。南方工资固定为 1。',
    controls:[
      ['北方读取南方数据的比例上限','countries.0.inbound_access',0,1,0.01],
      ['南方居民的隐私成本系数','countries.1.outbound_privacy',0,0.8,0.01]
    ],
    render:compute
  },
  varieties: {
    name:'品种与进入', kind:'varieties.dixit_stiglitz', verifier:'verify_varieties',
    question:'许可费和等额合规成本，哪种留下更多品种？',
    setup:'厂商在垄断竞争下自由进入。许可费返还给家庭，合规成本消耗劳动。品种数按连续量计算。',
    controls:[
      ['每家企业的许可费','parameters.entry_fee',0,6,0.1],
      ['品种间替代弹性','parameters.sigma',1.2,6,0.1]
    ],
    render:varieties
  },
  economic_system: {
    name:'自定义方程', kind:'economy.system', verifier:'verify_system',
    question:'企业的用工上限何时起作用？',
    setup:'家庭在消费与闲暇之间选择，企业在用工上限内生产。家庭拥有企业的全部利润。消费品价格为 1。',
    controls:[
      ['企业生产率','parameters.A.value',1,4,0.1],
      ['用工上限','parameters.cap.value',0.1,0.9,0.05]
    ],
    render:system
  }
}
const custom = 'economic_system'
const operations = {validate:'validate_model',compile:'compile_model',solve:'export_experiment'}
const messages = {validate:'正在校验输入…',compile:'正在编译原始条件…',solve:'正在求解并核验…'}
const drafts = new Map()
let current, request, auditJob, loading, timer
const pretty = obj => JSON.stringify(obj,null,2)
const plain = x => x === null || x === undefined ? '—' : typeof x === 'object' ? JSON.stringify(x) : String(x)
const fmt = (x, sign = false, digits = 6) => {
  if (!Number.isFinite(x)) return '—'
  const small = x && (Math.abs(x) < 10 ** -digits || Math.abs(x) > 1e6)
  return (sign && x > 0 ? '+' : '') + (small ? x.toExponential(3) : String(Number(x.toFixed(digits))))
}
const delta = x => fmt(x,true)
const residual = x => Number.isFinite(x) ? (x === 0 ? '0' : x.toExponential(3)) : '—'
const linkButton = (text,click) => {
  const b = el('button',text,'text')
  b.type='button'
  b.onclick=click
  return b
}
function parseJSON(raw, name) {
  let obj
  try { obj=JSON.parse(raw) } catch (e) { throw new Error(name+' 的 JSON 格式不正确。'+e.message) }
  if (!obj || typeof obj !== 'object' || Array.isArray(obj)) throw new Error(name+'必须是 JSON 对象。')
  return obj
}
function pathValue(obj, path) {
  return path.split('.').reduce((target,k)=>target[k],obj)
}
function setValue(obj, path, value) {
  const keys=path.split('.'), last=keys.pop()
  const target=keys.reduce((node,k)=>node[k],obj)
  target[last]=value
}
function setBusy() {
  for (const key of Object.keys(operations)) $(key).disabled=!!request
  $('candidate').disabled=!!request
  $('verify').disabled=!!request || !!auditJob
  $('tamper').disabled=$('restore').disabled=!!request
  $('output').setAttribute('aria-busy',String(!!request))
  $('verification').setAttribute('aria-busy',String(!!auditJob))
}
function stop() {
  clearTimeout(timer)
  request?.abort()
  auditJob?.abort()
  request=auditJob=null
  setBusy()
}
function invalidate() {
  stop()
  Object.assign(current,{validation:null,compiled:null,solution:null,record:null,candidate:'',checks:null,
    modified:'',filter:'',role:'all',equation:'',error:'',auditError:''})
  $('progress').textContent='输入已修改。请重新校验、编译或求解。'
  paint()
}
function reset() {
  current.manual=false
  current.reference='open'
  current.text=pretty(current.example)
  $('model').value=current.text
  buildControls()
  invalidate()
  calculate('solve')
}
function buildControls() {
  const knobs=$('knobs')
  knobs.replaceChildren()
  if (current.manual) return
  const spec=JSON.parse(current.text)
  for (const [title,path,min,max,step] of current.meta.controls) {
    const label=el('label'), heading=el('span',null,'row')
    const input=el('input'), display=el('output')
    input.id='knob-'+knobs.childElementCount
    label.htmlFor=input.id
    Object.assign(input,{type:'range',min,max,step,value:pathValue(spec,path)})
    input.setAttribute('aria-label',title)
    display.setAttribute('for',input.id)
    display.textContent=input.value
    heading.append(el('span',title),display)
    label.append(heading,input)
    input.oninput=()=>{
      display.textContent=input.value
      setValue(spec,path,input.valueAsNumber)
      current.text=pretty(spec)
      $('model').value=current.text
      invalidate()
      $('progress').textContent='参数已更新，即将重新计算…'
      timer=setTimeout(()=>calculate('solve'),220)
    }
    knobs.append(label)
  }
}
async function openModel() {
  const id=location.hash.slice(1)
  const key=Object.hasOwn(models,id)?id:'production_network'
  const meta=models[key]
  stop()
  loading?.abort()
  loading=null
  current=null
  $('editor').disabled=$('reset').disabled=$('save-model').disabled=true
  for (const k of ['normalized','answer','equations','verification','error','download','print']) $(k).hidden=true
  $('pending').hidden=false
  $('model').value=''
  $('knobs').replaceChildren()
  $('kind').textContent=meta.kind
  $('title').textContent=meta.question
  $('status').textContent=''
  $('assumptions').textContent=meta.setup
  $('knob-help').textContent=''
  $('progress').textContent='正在读取示例…'
  $('checker').textContent=meta.verifier
  document.title=meta.name+' · EconSpec 模型工作台'
  for (const tab of $('tabs').children) {
    if (tab.hash==='#'+key) tab.setAttribute('aria-current','page')
    else tab.removeAttribute('aria-current')
  }
  if (!drafts.has(key)) {
    const job=loading=new AbortController()
    try {
      const example=await load('/'+key+'.json',job.signal)
      if (job!==loading) return
      drafts.set(key,{key,meta,example})
    } catch {
      if (job===loading) {
        $('progress').textContent=''
        $('error').hidden=false
        $('error').textContent='无法读取模型示例，请检查本机服务后刷新页面。'
      }
      return
    }
  }
  current=drafts.get(key)
  $('editor').disabled=$('reset').disabled=$('save-model').disabled=false
  if (!current.text && !current.manual) reset()
  else {
    $('model').value=current.text
    $('progress').textContent=current.record?'':'已恢复本页中保留的输入。'
    buildControls()
    paint()
  }
}
async function calculate(action) {
  stop()
  const job=request=new AbortController()
  current.error=''
  $('error').hidden=true
  $('progress').textContent=messages[action]
  setBusy()
  try {
    const model=parseJSON(current.text,'模型')
    if (model.kind!==current.meta.kind) throw new Error('请选用与模型 kind 对应的标签。本页要求 '+current.meta.kind+'。')
    // Preserve the editor's decimal literals for the server's lossless decoder.
    const {data,raw}=await post(operations[action],'{"model":'+current.text+'}',job.signal)
    if (request!==job) return
    if (action==='validate') {
      current.validation=data
      $('progress').textContent='输入通过校验。此步骤只检查设定。'
    } else if (action==='compile') {
      current.compiled=data
      $('progress').textContent='已编译方程。此步骤未调用求解器。'
    } else {
      current.record=raw
      current.compiled=data.result.compiled
      current.solution=data.result.solution
      current.modified=current.auditError=''
      current.candidate=current.solution.candidate ? pretty(current.solution.candidate) : ''
      current.checks=current.solution.candidate ? current.solution.checks : null
      $('progress').textContent='已生成复算记录。'
    }
    paint()
    if (action==='compile') focusEquations()
  } catch (e) {
    if (request!==job) return
    current.error=e.message
    $('progress').textContent=''
    $('error').hidden=false
    $('error').textContent=e.message
  } finally {
    if (request===job) { request=null; setBusy() }
  }
}
function paint() {
  const {meta,manual,solution,compiled,validation,record,error}=current
  $('title').textContent=manual?meta.name+' · 自定义输入':meta.question
  $('input-heading').textContent=manual?'模型输入':'调整示例'
  $('knobs').hidden=manual
  $('knob-help').textContent=manual?'已改用手动输入。恢复示例可重新使用滑块，当前编辑将被替换。':
    '拖动滑块会自动重算。直接编辑 JSON 后请手动求解。切换标签时保留本页输入。'
  $('assumptions').textContent=manual?'按当前 JSON 中的参数和约束计算。编译结果列出方程、变量与来源。':meta.setup
  $('error').hidden=!error
  $('error').textContent=error
  $('download').hidden=!record
  $('print').hidden=!compiled
  $('normalized').hidden=!validation
  if (validation) $('normalized-json').textContent=pretty(validation)
  $('pending').hidden=!!solution
  $('answer').hidden=!solution
  $('equations').hidden=$('verification').hidden=!compiled
  $('status').classList.remove('caution')
  $('status').textContent=compiled?'已编译':validation?'输入已校验':'待计算'
  $('answer-title').textContent='计算结果'
  if (solution) showSolution(solution)
  if (compiled) {
    $('candidate').value=current.candidate
    $('restore').hidden=$('tamper').hidden=!solution?.candidate
    showEquations(compiled)
    showAudit()
  }
}

const heading = title => $('results').append(el('h3',title))
const note = description => $('results').append(el('p',description,'fine'))
function table(title, headers, rows, parent=$('results')) {
  const wrap=el('div',null,'scroll'), t=el('table'), head=el('thead'), tr=el('tr'), body=el('tbody')
  wrap.tabIndex=0
  wrap.setAttribute('role','region')
  wrap.setAttribute('aria-label',title)
  tr.append(...headers.map(text=>el('th',text)))
  head.append(tr)
  body.append(...rows.map(cells=>row(cells)))
  t.append(head,body)
  wrap.append(t)
  parent.append(wrap)
}
function bars(title, values, signed=false) {
  heading(title)
  const max=Math.max(0,...values.map(([,v])=>Math.abs(v)))
  for (const [name,value] of values) {
    const line=el('div',null,'bar')
    const chart=svg('svg',{viewBox:'0 0 200 16',preserveAspectRatio:'none','aria-hidden':'true'})
    const zero=signed?100:0
    const width=max ? Math.abs(value)/max*(200-zero) : 0
    chart.append(svg('rect',{x:0,y:3,width:200,height:10,rx:2,class:'track'}),
      svg('rect',{x:value<0?zero-width:zero,y:3,width,height:10,rx:2,class:value<0?'negative':'positive'}))
    if (signed) chart.append(svg('line',{x1:zero,x2:zero,y1:0,y2:16,class:'axis'}))
    line.append(el('span',name),chart,el('b',fmt(value,signed)))
    $('results').append(line)
  }
}
function showSolution(run) {
  $('results').replaceChildren()
  $('solution-json').textContent=pretty(run)
  const candidate=current.key===custom
  const valid=!!run.candidate && run.checks?.valid && run.converged!==false
  $('finding').classList.toggle('caution',!valid)
  $('status').classList.toggle('caution',!valid)
  if (!valid) {
    const multiple=run.status==='multiple_candidates'
    $('status').textContent=multiple?'多个候选点':run.converged===false?'未收敛':'核验未通过'
    $('finding').textContent=multiple?'找到多个候选点，未自动选择。可分别载入候选值并复查。':
      '本次求解没有找到通过核验的点。请检查初值、取值范围、方程和求解诊断。'
    if (multiple) {
      const choices=run.candidates.map(({candidate,checks},i)=>{
        const loadCandidate=linkButton('载入候选 '+(i+1),()=>{
          $('candidate').value=pretty(candidate)
          changeCandidate($('candidate').value,'已载入候选 '+(i+1)+'，求解报告仍保留全部候选。')
          $('verification').scrollIntoView({block:'start'})
          verify()
        })
        return [loadCandidate,Object.entries(candidate.values).map(([k,v])=>k+' = '+fmt(v)).join('，'),residual(checks.residual)]
      })
      table('不同初值得到的候选',['核验','变量','最大残差'],choices)
    }
    if (candidate) { bestResponses(run.candidates || []); systemSearch(run.solver) }
    else if (run.solver) $('results').append(el('pre',pretty(run.solver)))
    return
  }
  $('answer-title').textContent=candidate?'候选点':'市场结果'
  $('status').textContent=candidate?'候选点通过核验':'均衡通过核验'
  current.meta.render(run)
  if (run.checks?.optimality?.status==='profitable_deviation') {
    $('status').textContent='存在可行偏离'
    $('status').classList.add('caution')
    $('finding').textContent='一阶条件通过，但有主体能在不违反自身约束的情况下提高目标。'
    $('finding').classList.add('caution')
  }
  if (current.key!=='compute_trade') note('原求解值的最大残差为 '+residual(run.checks.residual)+'。下方可修改候选值并另行核验。')
}
function network(run) {
  const {prices,firms,incomes,allocations}=run.candidate
  const {goods,numeraire,returns_to_scale:scale}=current.compiled
  const shown=goods.find(g=>g!==numeraire) ?? goods[0]
  $('finding').textContent='以 '+numeraire+' 为计价物，'+shown+' 的价格为 '+fmt(prices[shown])+
    '。全部产品和要素市场均经核验，包括求解时略去的市场。'
  bars('产品与要素价格',Object.entries(prices))
  const returns={constant:'规模报酬不变',decreasing:'规模报酬递减'}
  heading('企业生产')
  table('企业生产',['企业','产量','利润','技术'],Object.entries(firms).map(([id,f])=>
    [id,fmt(f.output),fmt(f.profit),returns[scale[id]]??plain(scale[id])]))
  heading('家庭收入与消费量')
  table('家庭配置',['家庭','收入',...goods],Object.entries(incomes).map(([id,y])=>
    [id,fmt(y),...goods.map(g=>fmt(allocations[id][g]))]))
}
function factors(run) {
  const {candidate:z,proposition:p,autarky,comparison,counterfactuals}=run
  const goods=Object.keys(z.prices), countries=Object.entries(z.countries)
  const scenario={confirmed:'与预测一致',equal_intensity:'要素密集度相同',equal_abundance:'资本劳动比相同',unresolved:'未确认'}
  $('finding').textContent=p.status==='confirmed'?
    p.capital_abundant_country+' 的资本劳动比较高，净出口资本密集品 '+p.capital_intensive_good+'。':
    p.status==='equal_intensity'?'两种产品的资本份额相同，贸易方向无法唯一确定。这里报告无贸易的一个选择。':
    p.status==='equal_abundance'?'两国的资本劳动比相同，无法按要素丰裕度预测净出口方向。':'当前结果不足以确认出口方向。'
  const focus=p.capital_intensive_good ?? goods[0]
  bars(focus+' 净出口量',countries.map(([id,c])=>[id,c.goods[focus].net_exports]),true)
  heading('开放贸易与自给自足')
  table('实际收入',['国家','资本 / 劳动','自给实际收入','贸易实际收入','变动'],countries.map(([id,c])=>
    [id,fmt(p.capital_labor[id]),fmt(autarky.candidate.countries[id].real_income),fmt(c.real_income),
      fmt(comparison.countries[id].real_gain_percent,true,4)+'%']))
  heading('分别改变技术和资本分布')
  const names={main:'原设定',reverse_intensity:'对调资本份额',reverse_abundance:'对调丰裕方向',equal_abundance:'统一资本劳动比'}
  table('贸易方向',['情景','资本密集品','预测出口国','实际出口国','判断'],
    Object.entries({main:run,...counterfactuals}).map(([key,v])=>{
      const test=v.proposition
      return [names[key]??key,test.capital_intensive_good,test.predicted_exporter,test.observed_exporter,
        scenario[test.status]??test.status]
    }))
  note('反事实各自重新求解。下方独立核验使用原设定下的自由贸易候选值。')
}
function compute(run) {
  const names={open:'双方可读取全部数据',restricted:'禁止跨境读取',duty_free:'免除算力关税'}
  const line=el('div',null,'row'), select=el('select')
  select.id='comparison'
  select.setAttribute('aria-label','比较对象')
  select.append(...Object.entries(names).map(([key,title])=>new Option(title,key)))
  select.value=current.reference ?? 'open'
  line.append(el('h3','比较对象'),select)
  $('results').append(line)
  const render=()=>{
    while (line.nextSibling) line.nextSibling.remove()
    const key=current.reference=select.value
    const changes=Object.entries(run.comparison['vs_'+key])
    $('finding').textContent='当前设定减去「'+names[key]+'」的结果。'+changes.map(([id,d])=>
      id+' 福利变化 '+delta(d.delta_W)).join('，')+'。'
    bars('人均福利变化',changes.map(([id,d])=>[id,d.delta_W]),true)
    table('与所选情景比较',['国家','人均消费变化','隐私损失变化','读取比例变化'],changes.map(([id,d])=>
      [id,delta(d.delta_per_capita),delta(d.delta_privacy),delta(d.delta_access)]))
    const countries=Object.entries(run.candidate.countries)
    heading('当前跨境交易')
    table('算力与许可',['国家','读取比例','进口算力','许可费流入','许可费流出'],countries.map(([id,c])=>
      [id,fmt(c.access),fmt(c.imported_compute),fmt(c.royalty_inflow),fmt(c.royalty_outflow)]))
    note('外部收付同时包含算力贸易和跨境许可费。居民福利为人均消费的对数减去隐私损失。')
    note('原求解值的最大残差为 '+residual(run.checks.residual)+'，比较对象为 '+residual(run.reference_checks[key].residual)+'。')
  }
  select.onchange=render
  render()
}
function varieties(run) {
  const change=run.comparison.vs_labor_barrier
  $('finding').textContent='与把许可费全部改成等额合规劳动相比，当前品种数变化 '+
    delta(change.delta_varieties)+'，福利变化 '+delta(change.delta_W)+'。'
  const cases=[['当前设定',run.candidate],['无进入负担',run.baseline],['改为合规劳动',run.labor_barrier],['社会最优',run.planner]]
  bars('品种数',cases.map(([title,p])=>[title,p.varieties]))
  table('市场与规划者',['配置','单品产量','行业劳动','外部品','福利'],cases.map(([title,p])=>
    [title,fmt(p.output_per_firm),fmt(p.industry_labor),fmt(p.outside),fmt(p.W)]))
  note('当前价格为 '+fmt(run.candidate.price)+'，家庭收到许可费返还 '+fmt(run.candidate.rebate)+
    '。无进入负担情景将许可费与合规劳动设为零，仍保留固定生产成本。')
}
function bestResponse(a) {
  if (a.status==='profitable_deviation') {
    const d=a.deviation
    const choice=Object.entries(d.controls).map(([k,v])=>k+' = '+fmt(v)).join('，')
    return '可行偏离至 '+choice+'，目标增加 '+fmt(d.gain)
  }
  if (a.status==='sufficient_if_exact') return '若一阶条件精确成立，则为最优反应'
  const reasons=a.unresolved_checks.map(issue=>{
    if (issue==='objective_concavity') return '目标凹性未确认'
    if (issue==='nonzero_private_residuals') return '个体条件残差非零'
    if (issue.startsWith('constraint_shape.')) return '可行集凸性未确认'
    return '需复查约束或乘子'
  })
  return '尚未判定。'+Array.from(new Set(reasons)).join('，')
}
function bestResponses(points) {
  const curvature={affine:'仿射',concave:'凹',convex:'凸',unknown:'未判定'}
  const rows=points.flatMap(({checks},i)=>(checks.optimality?.agents||[]).map(a=>[
    i+1, a.agent, curvature[a.objective_curvature]||'未判定', bestResponse(a)
  ]))
  if (!rows.length) return
  heading('逐主体最优性')
  note('逐个改变本人的控制变量，保持其他选择和价格不变。偏离时只检查该主体的约束。')
  table('主体最优性',['候选','主体','目标曲率','核验结果'],rows)
}
function system(run) {
  const {values,multipliers}=run.candidate
  const noteText='核验覆盖已列出的条件，不能据此断言全局最优或解唯一。'
  if (!current.manual && Number.isFinite(values.h) && Number.isFinite(multipliers.mu_firm_cap)) {
    $('finding').textContent='企业用工 '+fmt(values.h)+'，上限的影子价格为 '+fmt(multipliers.mu_firm_cap)+
      '。'+noteText
  } else $('finding').textContent=noteText
  const names={p:'消费品价格',w:'工资',l:'劳动供给',h:'用工量',c:'消费',pi:'利润'}
  heading('变量与约束乘子')
  const rows=Object.entries(values).map(([id,v])=>[id,!current.manual && Object.hasOwn(names,id)?names[id]:'变量',fmt(v)])
  for (const [id,v] of Object.entries(multipliers)) rows.push([id,'乘子',fmt(v)])
  table('候选值',['标识','含义','数值'],rows)
  const slacks=Object.entries(run.checks.slacks)
  if (slacks.length) note('约束余量为 '+slacks.map(([k,v])=>k+' '+fmt(v)).join('，')+'。乘子为零时约束仍可能正好取等号。')
  bestResponses([run])
  systemSearch(run.solver)
}
function systemSearch(solver) {
  const attempts=solver.attempts
  const passed=attempts.filter(a=>a.outcome==='verified_candidate').length
  note('从 '+solver.starts+' 组初值出发，尝试 '+attempts.length+' 次，'+passed+
    ' 次通过核验，共 '+solver.distinct_candidates+' 个不同的候选点。')
  const outcomes={verified_candidate:'通过核验',rejected:'代回未通过',domain_error:'定义域错误',
    singular_step:'步长方程奇异',no_descent:'未找到下降步',numeric_error:'数值错误',iteration_limit:'达到迭代上限'}
  const details=el('details')
  details.append(el('summary','查看各组初值与约束的尝试记录'))
  table('数值求解过程',['初值序号','取等号的不等式','迭代','结果','未通过条件'],
    attempts.map(a=>[a.start+1,a.active.join('、')||'无',a.iterations,outcomes[a.outcome]??a.outcome,a.condition]),details)
  $('results').append(details)
}

function showEquations(c) {
  const unknowns=c.diagnostics?.unknowns ?? Object.keys(c.variables ?? {}).length
  const active=c.equations.filter(e=>e.used_for_closure).length
  const rank=c.diagnostics?.structural_rank
  $('counts').textContent=unknowns+' 个未知量 · '+active+' 条参与求解 · '+(c.equations.length-active)+' 条额外核验'
  $('structure').textContent=(rank!=null?'结构秩为 '+rank+'，描述变量与方程的匹配，不保证解存在或唯一。':'')+
    (c.diagnostics?.dropped_market?'市场 '+c.diagnostics.dropped_market+' 留作额外核验。':'')+
    (c.reference?.article?c.reference.article+'。':'')+
    '选一条条件可查看原式与来源，点击变量名可查找相关方程。'
  $('compiled-json').textContent=pretty(c)
  $('search').value=current.filter
  $('role').value=current.role
  filterEquations()
}
function filterEquations() {
  const query=current.filter=$('search').value
  const role=current.role=$('role').value
  const terms=query.trim().toLowerCase().split(/\s+/)
  const matches=current.compiled.equations.filter(e=>{
    if (role!=='all' && Boolean(e.used_for_closure)!==(role==='solve')) return false
    const text=[e.id,e.expression,e.source,...(e.variables??[]),...(e.parameters??[])].map(plain).join(' ').toLowerCase()
    return terms.every(term=>text.includes(term))
  })
  const list=$('equation')
  list.replaceChildren(...matches.map(e=>new Option(e.id,e.id)))
  list.disabled=$('condition').hidden=matches.length===0
  $('found').textContent=matches.length ? '找到 '+matches.length+' 条条件' : '未找到匹配条件'
  if (!matches.length) return
  list.value=matches.some(e=>e.id===current.equation)?current.equation:matches[0].id
  describeEquation()
}
function equationFor(key) {
  // A data licence is checked separately for branch, feasibility and first-order conditions.
  const id=current.key==='compute_trade'?key.replace(/^license_(branch|feasibility|kkt)\./,'license.'):
    current.key===custom?key.replace(/^(dual|complementarity)\./,''):key
  return current.compiled.equations.find(eq=>eq.id===id)
}
function describeEquation() {
  current.equation=$('equation').value
  const eq=current.compiled.equations.find(e=>e.id===current.equation)
  if (!eq) return
  $('equation-id').textContent=eq.id
  $('used').textContent=eq.used_for_closure?'参与求解':'额外核验'
  $('expression').textContent=eq.expression
  $('source').textContent=plain(eq.source)+(eq.field && eq.field!==eq.source?' · '+eq.field:'')
  $('variables').replaceChildren(...(eq.variables??[]).map(v=>linkButton(v,()=>{
    $('role').value='all'
    $('search').value=v
    filterEquations()
  })))
  showEquationResidual()
}
function showEquationResidual() {
  const checks=current.checks
  const entries=Object.entries(checks?.residuals ?? {}).filter(([k])=>equationFor(k)?.id===current.equation)
  $('eq-residual').textContent=!checks?'尚未核验当前候选。':!entries.length?'没有同名残差项，请查阅完整核验结果。':
    entries.map(([k,x])=>(entries.length>1?k+' ':'')+residual(x)).join('，')
  $('eq-residual').classList.toggle('down',entries.some(([,v])=>Math.abs(v)>checks.tolerance))
}
function focusEquations(id) {
  if (id) {
    current.equation=id
    $('role').value='all'
    $('search').value=''
    filterEquations()
  }
  $('equations').focus({preventScroll:true})
  $('equations').scrollIntoView({block:'start'})
}
function showAudit() {
  const {checks,modified,auditError}=current
  const tag=$('audit-status'), summary=$('audit-summary')
  $('modified').textContent=modified
  $('audit-error').hidden=!auditError
  $('audit-error').textContent=auditError || ''
  $('audit-table').hidden=$('audit-details').hidden=!checks
  $('residuals').replaceChildren()
  $('checks-json').textContent=checks?pretty(checks):''
  tag.classList.toggle('caution',!checks?.valid)
  summary.classList.toggle('caution',!!checks && !checks.valid)
  showEquationResidual()
  if (!checks) {
    tag.textContent=auditJob?'正在核验':auditError?'无法核验':'待核验'
    summary.textContent=auditJob?'正在代回原始条件…':'输入候选值后可以单独核验。'
    return
  }
  tag.textContent=checks.valid?'当前候选通过核验':'当前候选未通过核验'
  const values=Object.entries(checks.residuals??{}).sort((a,b)=>Math.abs(b[1])-Math.abs(a[1]))
  summary.textContent='共 '+values.length+' 项检查，最大残差 '+residual(checks.residual)+
    (Number.isFinite(checks.tolerance)?'，容差 '+residual(checks.tolerance):'')+'。'
  if (checks.reason) summary.textContent+=plain(checks.reason)
  for (const a of checks.optimality?.agents||[]) summary.textContent+=' '+a.agent+' '+bestResponse(a)+'。'
  if (checks.optimality?.status==='profitable_deviation') {
    tag.textContent='一阶条件通过，存在可行偏离'
    tag.classList.add('caution')
    summary.classList.add('caution')
  }
  for (const [key,value] of values) {
    const eq=equationFor(key)
    const tr=row([eq?linkButton(key,()=>focusEquations(eq.id)):key,residual(value)])
    if (Number.isFinite(checks.tolerance) && Math.abs(value)>checks.tolerance) {
      tr.classList.add('down')
      tr.querySelector('button')?.classList.add('down')
    }
    $('residuals').append(tr)
  }
  $('audit-table').scrollTop=0
}
function changeCandidate(text, message) {
  auditJob?.abort()
  auditJob=null
  current.candidate=text
  current.checks=null
  current.modified=message
  current.auditError=''
  setBusy()
  showAudit()
}
async function verify() {
  auditJob?.abort()
  const job=auditJob=new AbortController()
  current.checks=null
  current.auditError=''
  setBusy()
  showAudit()
  try {
    parseJSON(current.candidate,'候选')
    const payload='{"model":'+current.text+',"candidate":'+current.candidate+'}'
    const {data}=await post(current.meta.verifier,payload,job.signal)
    if (auditJob===job) current.checks=data
  } catch (e) {
    if (auditJob===job) current.auditError=e.message
  } finally {
    if (auditJob===job) {
      auditJob=null
      setBusy()
      showAudit()
    }
  }
}
function testChange() {
  const z=structuredClone(current.solution.candidate)
  let target, key, path
  if (z.prices) {
    target=z.prices
    key=Object.keys(target).find(k=>k!==current.compiled.numeraire) ?? Object.keys(target)[0]
    path='prices.'+key
  } else if (z.countries) {
    const country=Object.keys(z.countries)[0]
    target=z.countries[country]
    key='wage'
    path='countries.'+country+'.wage'
  } else if (z.values) {
    target=z.values
    key=Object.hasOwn(target,'c')?'c':Object.keys(target)[0]
    path='values.'+key
  } else {
    target=z
    key=path='price'
  }
  const before=target[key]
  target[key]=before===0 ? 1 : before*1.05
  const text=pretty(z)
  $('candidate').value=text
  changeCandidate(text,'从原求解值出发，仅将 '+path+' 从 '+fmt(before)+' 改为 '+fmt(target[key])+'。')
  verify()
}

$('model').oninput=()=>{
  current.manual=true
  current.text=$('model').value
  invalidate()
}
$('reset').onclick=reset
for (const op of Object.keys(operations)) $(op).onclick=()=>calculate(op)
$('search').oninput=filterEquations
$('role').onchange=filterEquations
$('equation').onchange=describeEquation
$('clear-search').onclick=()=>{
  $('search').value=''
  $('role').value='all'
  filterEquations()
}
$('candidate').oninput=()=>changeCandidate($('candidate').value,'候选已手动修改。')
$('verify').onclick=verify
$('tamper').onclick=testChange
$('restore').onclick=()=>{
  $('candidate').value=pretty(current.solution.candidate)
  changeCandidate($('candidate').value,'已恢复原求解值。')
  current.checks=current.solution.checks
  showAudit()
}
$('download').onclick=()=>download(current.record,current.key+'-run.json')
$('save-model').onclick=()=>download(current.text,current.key+'.json')
$('print').onclick=()=>window.print()
window.addEventListener('hashchange',openModel)
openModel()
