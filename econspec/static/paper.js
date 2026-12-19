'use strict'

const $ = id=>document.getElementById(id)
const offline = !!$('payload').textContent.trim()
const keys = ['d','K_c','kappa','delta_N','log_c','privacy','W']
const names = {
  d:'共享数据量', K_c:'总算力', kappa:'创新算力占比', delta_N:'新增知识', log_c:'消费福利',
  privacy:'隐私成本项', W:'总福利', D_f:'非敏感数据', K_c1:'生产算力', K_c2:'创新算力',
  L_s:'存储劳动', L_c:'算力劳动', L_1:'生产劳动', L_2:'创新劳动', kappa_cn:'新企业生产算力占比',
  c:'消费量', p_v:'中间品价格', pi:'单条产品线利润', p_D1:'生产数据价', p_D2:'创新数据价',
  p_Kc:'算力价格', p_d:'数据收购价', w:'工资', eta1:'生产数据弹性', eta2:'创新数据弹性',
  gamma:'品种替代弹性', N:'初始知识', phi:'隐私成本系数', theta:'知识外溢',
  chi_s:'存储单位劳动', chi_c:'算力单位劳动', beta1:'生产数字化程度', q_c:'新算法效率',
  planner:'社会最优', market:'市场均衡', production:'仅供生产', mixed:'混合转售',
  innovation:'仅供创新', protected:'数据权保护', compute:'算力约束紧', both:'两项均紧',
  closed:'闭源', open:'开源', profit:'进入者收益', L_a:'研发劳动', delta_A:'算法增量', p_e:'能源价格'
}
const symbol = {
  d:'d', K_c:'K<sub>c</sub>', kappa:'κ', delta_N:'ΔN', log_c:'ln c', privacy:'−ϕ(d)', W:'W',
  D_f:'D<sub>f</sub>', K_c1:'K₁', K_c2:'K₂', L_s:'Lₛ', L_c:'L<sub>c</sub>', L_1:'L₁', L_2:'L₂', kappa_cn:'κₙ',
  eta1:'η₁', eta2:'η₂', gamma:'γ', N:'N', phi:'φ', theta:'θ', chi_s:'χₛ', chi_c:'χ<sub>c</sub>', beta1:'β₁', q_c:'q<sub>c</sub>'
}
const condition = {printed:'表 1 成本 · 刊载式', inferred:'推断成本 · 刊载式', foc:'推断成本 · 边际条件', figure:'图形重建假说'}
const figures = {2:'初始知识',3:'生产数据弹性',4:'创新数据弹性',5:'数据共享的分界',6:'品种替代弹性',7:'隐私成本',9:'生产数字化',10:'算法开源'}
const figuresShort = {2:'初始知识',3:'生产弹性',4:'创新弹性',5:'低隐私成本',6:'替代弹性',7:'隐私成本',9:'数字化',10:'算法开源'}
const tabNames = {2:'基准模型',3:'数据转售',A1:'数据合成'}
const regimes = ['planner','market']
const settings = {
  eta1:[.05,.95,.01], eta2:[.05,.95,.01], gamma:[1.5,6,.1], phi:[0,1,.01],
  chi_s:[.05,1,.01], chi_c:[.05,1,.01], N:[.1,5,.1], theta:[0,1,.01]
}
let data, current, job, timer
let figNum = '2', tabNum = '2', mode = 'printed', onlyErrors = false, inferred = false
let showRefs = true
const positions = new Map()
const n = (x,d=4) => x == null ? '—' : (Math.abs(x)<.5*10**-d ? 0 : x).toFixed(d).replace('-','−')
const signed = (x,d=4) => (x>=.5*10**-d ? '+' : '')+n(x,d)
const percent = (x,d=2) => n(100*x,d)+'%'
const sci = x => x===0 ? '0' : x.toExponential(2).replace('e-', 'e−')
const label = k => names[k]+(symbol[k] ? ' <i>'+symbol[k]+'</i>' : '')
const count = obj => obj.matched+' / '+obj.total
const tone = (ok, text) => `<span class="pill ${ok?'ok':'diff'}">${text}</span>`
const box = html => `<section class="panel">${html}</section>`
const head = (title, sub, actions='') => `<div class="heading"><div><h1>${title}</h1><p>${sub}</p></div>${actions}</div>`
const row = (a,b='') => `<div class="row">${a}${b}</div>`
const grid = (heads, rows, cls='') => `<div class="scroll"><table class="${cls}"><thead><tr>${heads.map(x=>`<th>${x}</th>`).join('')}</tr></thead><tbody>${rows.map(values=>`<tr>${values.map((v,j)=>j ? `<td>${v}</td>` : `<th scope="row">${v}</th>`).join('')}</tr>`).join('')}</tbody></table></div>`
const note = (s, warning=false) => `<p class="note${warning?' caution':''}">${s}</p>`
const sectionSwitch = (items, selected, prefix, title) => `<div class="switch" aria-label="${title}">${Object.entries(items).map(([id,text])=>`<a href="#${prefix}-${id}" ${id===selected?'aria-current="true"':''}>${text}</a>`).join('')}</div>`
const citation = () => `${data.source.authors.join('、')}，${data.source.publication}，DOI ${data.source.doi}`
const eq = text => `<div class="equation">${text}</div>`
const download = (filename, text, type='application/json') => {
  const link = document.createElement('a')
  link.href = URL.createObjectURL(new Blob([text], {type}))
  link.download = filename
  link.click()
  setTimeout(()=>URL.revokeObjectURL(link.href), 1000)
}
const saveJSON = (filename, obj) => download(filename, JSON.stringify(obj,null,2)+'\n')
const saveCSV = (filename, rows) => {
  const fields = [...new Set(rows.flatMap(x => Object.keys(x)))]
  const escape = value => `"${String(value ?? '').replaceAll('"','""')}"`
  download(filename, [fields, ...rows.map(r=>fields.map(k=>r[k]))].map(r=>r.map(escape).join(',')).join('\n')+'\n','text/csv;charset=utf-8')
}
async function call(tool, args, signal) {
  const response = await fetch('/api/'+tool, {method:'POST',body:JSON.stringify(args),headers:{'Content-Type':'application/json'},signal})
  const body = await response.json()
  if (!response.ok) throw new Error(body.error?.message || '本机计算失败')
  return body
}
function error(message='') {
  $('error').hidden = !message
  $('error').textContent = message
}
function legend(f,refs=true) {
  return `<div class="legend"><span><b></b>${names[f.regimes[0]]}</span><span><b></b>${names[f.regimes[1]]}</span>${refs?'<span><em></em>原图读数</span>':''}</div>`
}
function tabDescription(id,t) {
  if (id==='2') return note(`唯一超出半个末位的数是社会最优总算力。由单位劳动预算得 d + K<sub>c</sub> = 5，求解得 ${n(t.results.planner.K_c,9)}，原表为 2.5663。单凭这处小偏差不能判定计算过程。`)
  if (id==='3') {
    const identity = t.published_checks.mixed.mixed_identity
    return note(`混合转售的 7 项均超出舍入范围。由附录（二）混合分支的后两式消去转售份额，必须有 60κ + 61κΔN = 40ΔN。等价的两项比值在表中为 ${n(identity.left,6)} 与 ${n(identity.right,6)}，即使每项允许 ±0.00005，区间也不相交。仅供生产列另有一项消费福利小偏差。`,true)
  }
  return note('取 β = ζ₁ = ζ₂ = 0.5。由 D<sub>f</sub> ≤ βK<sub>c</sub>，算力约束紧时必有 K<sub>c</sub> = 2D<sub>f</sub>。两列原文分别隐含 1.2050、1.3334，与刊载总算力 0.5646、0.6020 不符。',true)
}
function branchNotes(id,t) {
  if (id==='2') {
    return `<h3>参数的独立检查</h3><p>附录（一）给出 r = β/(α + β) = 0.46。由所列公式计算 η = r / [(1 − r)² + r] = ${n(data.elasticity.eta,6)}，文中报 0.6494。基准复现使用表 1 的 η₁ = η₂ = 0.65。</p>`
  }
  if (id==='3') {
    return `<h3>候选解还需满足哪些价格条件</h3>`+t.columns.map(k=>{
      const z = t.results[k]
      return `<p><b>${names[k]}</b>　${z.note}${k==='mixed'?` 求得 ψ₂ = ${n(z.psi,6)}。`:''}</p>`
    }).join('')
  }
  return `<h3>约束和消费口径</h3>
    <p>附录给出边际弹性。复现将两种部门的产出分别乘以 D<sub>f</sub><sup>ζ₁</sup> 和 D<sub>f</sub><sup>ζ₂</sup>，保留基准模型的算力分配条件。结果是方程候选解，需另查约束。</p>`+
    grid(['约束情形','分支条件','合成算力价','价格上限','价格条件'],['compute','storage','both'].map(k=>{
      const z=t.results[k]
      return [k==='storage'?'存储约束紧':names[k],tone(z.case_passed,z.case_passed?'满足':'不满足'),n(z.p_fc),n(z.p_fc_upper),tone(z.price_passed,z.price_passed?'满足':'不满足')]
    }))+
    `<p>若合成算力价格高于非敏感数据的边际收益上限，中介不会按该价格足量采购。${id==='A1_inferred'?'另作诊断，在仅算力受限列，若只在计算消费时把消费者数据也换为非敏感数据，ln c 变成 '+n(t.results.compute.log_c_using_Df_twice)+'，W 变成 '+n(t.results.compute.W_using_Df_twice)+'，可对上原表。该替换未用于主解。':''}</p>`
}
function tableGrid(t, filter=false) {
  const cells = t.cells.filter(c=>!filter||!c.passed)
  if (!cells.length) return '<p class="copy">本表所有项目均落在半个末位内。</p>'
  return grid(['情形','指标','原文','计算','计算 − 原文','四位小数'],cells.map(c=>[
    names[c.column],label(c.metric),n(c.published),n(c.computed,6),signed(c.error,6),
    tone(c.passed,c.passed?'吻合':'有差异')
  ]),'detail-table')
}
function renderTables() {
  const id = tabNum==='A1' && inferred ? 'A1_inferred' : tabNum
  const t=data.tables[id]
  $('tables').innerHTML = head('逐项核对论文数值','以原表最后一位的一半为界。数值吻合只核对该单元格，分支条件单独判断。','<button id="download-table">导出本表 CSV</button>')+
    sectionSwitch(Object.fromEntries(Object.entries(tabNames).map(([k,v])=>[k,`表 ${k}　${v}`])),tabNum,'tables','表格')+
    box(row(`<h2>表 ${tabNum}　${tabNames[tabNum]} ${tone(t.matched===t.total,count(t)+' 吻合')}</h2>`,
      `<div class="actions">${tabNum==='A1'?`<label>单位成本 <select id="cost"><option value="0">表 1 的 0.2</option><option value="1" ${inferred?'selected':''}>推断的 0.5</option></select></label>`:''}<label><input id="differences" type="checkbox" ${onlyErrors?'checked':''}> 只看差异</label></div>`)+
      tabDescription(id,t)+tableGrid(t,onlyErrors)+`<p class="fine">原文第 ${t.page} 页。按未截断的计算值对照，容许绝对偏差 ≤ 0.00005。</p>`)+
    box(`<div class="copy">${branchNotes(id,t)}</div>`)
  $('differences').onchange = e=>{onlyErrors=e.target.checked;renderTables()}
  if ($('cost')) $('cost').onchange = e=>{inferred=e.target.value==='1';renderTables()}
  $('download-table').onclick = ()=>saveCSV(`table-${id}.csv`,t.cells.map(c=>({table:id,...c})))
}
const palette=['#106757','#bd512b']
function axisFormat(value, span) {
  const digits=span<.02 ? 4 : span<.2 ? 3 : span<2 ? 2 : 1
  return n(value,digits)
}
function chart(f, group, metric, {refs=true, print=false, cursor=0}={}) {
  const points=group.points, lo=points[0].x, hi=points.at(-1).x
  const key=f.evaluated_keys[metric]||metric
  const samples=f.checks.filter(c=>c.parameter===group.parameter&&c.metric===metric)
  const values=points.flatMap(pt=>f.regimes.map(k=>pt[k][key]))
  if (refs) values.push(...samples.map(c=>c.y))
  let bottom=Math.min(...values), top=Math.max(...values)
  const margin=Math.max((top-bottom)*.09,1e-6)
  top+=margin
  bottom-=margin
  const span=top-bottom
  const x=value=>56+305*(value-lo)/(hi-lo)
  const y=value=>16+155*(top-value)/span
  const path=k=>points.map((pt,i)=>`${i===0?'M':'L'}${x(pt.x).toFixed(2)} ${y(pt[k][key]).toFixed(3)}`).join('')
  let axes='', lines='', dots=''
  for(let i=0;i<=4;i++) {
    const v=bottom+span*i/4, u=lo+(hi-lo)*i/4
    const px=x(u), py=y(v)
    axes+=`<path d="M56 ${py}H361" stroke="#e1e8e4"/><text x="48" y="${py+4}" text-anchor="end">${axisFormat(v,span)}</text>`
    axes+=`<text x="${px}" y="191" text-anchor="middle">${Number(u.toFixed(3))}</text>`
  }
  for (const [i,k] of f.regimes.entries()) {
    lines+=`<path d="${path(k)}" stroke="${palette[i]}" stroke-width="2.3" ${i?'stroke-dasharray="6 4"':''} fill="none"/>`
    if(refs) for (const c of samples.filter(z=>z.regime===k)) {
      dots+=`<circle cx="${x(c.x)}" cy="${y(c.y)}" r="3.5" stroke="${palette[i]}" fill="white" stroke-width="1.7"><title>${names[k]} · ${c.x}，原图 ${c.y} ± ${c.tolerance}</title></circle>`
    }
  }
  const pt=points[cursor]
  const guide=print?'':`<g class="guide" transform="translate(${x(pt.x)},0)"><path d="M0 14V171" stroke="#839790" stroke-dasharray="3 3"/>${f.regimes.map((k,i)=>`<circle cx="0" cy="${y(pt[k][key])}" r="4.4" fill="${palette[i]}" stroke="white" stroke-width="1.4"/>`).join('')}</g>`
  const attrs=print?'':`data-parameter="${group.parameter}" data-key="${key}" data-top="${top}" data-span="${span}"`
  const special=key!==metric?' · 诊断值':''
  return `<div class="chart" ${attrs}>
    <h3>${label(metric)}${special}${f.figure==='5'?` <span>随 ${label(group.parameter)} 变化</span>`:''}</h3>
    <svg viewBox="0 0 386 202" role="img" aria-label="${names[metric]}随${names[group.parameter]}变化">${axes}${lines}${dots}${guide}</svg>
    ${print?'':`<div class="readout">${f.regimes.map(k=>`<span>${names[k]} <b>${n(pt[k][key],5)}</b></span>`).join('')}</div>`}
  </div>`
}
function moveCursor(f,group,index) {
  const p=group.points[index], key=group.parameter
  const x=56+305*index/(group.points.length-1)
  positions.set(f.figure+'-'+key,index)
  $('range-'+key).value=index
  $('range-'+key).setAttribute('aria-valuetext',n(p.x,2))
  $('x-'+key).textContent=n(p.x,2)
  for(const card of $('figures').querySelectorAll('.chart[data-parameter="'+key+'"]')) {
    const {top,span,key:k}=card.dataset
    const guide=card.querySelector('.guide')
    guide.setAttribute('transform',`translate(${x},0)`)
    f.regimes.forEach((r,i)=>{
      const v=p[r][k]
      guide.querySelectorAll('circle')[i].setAttribute('cy',16+155*(top-v)/span)
      card.querySelectorAll('.readout b')[i].textContent=n(v,5)
    })
  }
}
function computeBars(z) {
  const max = Math.max(...regimes.map(key=>z[key].K_c))
  return `<div class="bars">${regimes.map(key=>{
    const x=z[key], split=600*x.K_c1/max, end=600*x.K_c/max
    return `<div class="bar">${row(`<strong>${names[key]}</strong>`,`<span>总算力 <b>${n(x.K_c)}</b></span>`)}
    <svg viewBox="0 0 600 21" role="img" aria-label="${names[key]}，生产 ${n(x.K_c1)}，创新 ${n(x.K_c2)}">
    <rect width="600" height="21" fill="#edf1ee"/><rect width="${split}" height="21" fill="#a6c9c0"/>
    <rect x="${split}" width="${end-split}" height="21" fill="#146558"/></svg>
    <div class="bar-detail"><span>生产 ${n(x.K_c1)}</span><span>创新 ${n(x.K_c2)} <strong>${percent(x.kappa)}</strong></span></div></div>`
  }).join('')}</div>`
}
function comparison(z) {
  return grid(['指标','社会最优','市场均衡','最优 − 市场'], keys.map(key=>[
    label(key), n(z.planner[key],6), n(z.market[key],6), signed(z.planner_minus_market[key],6)
  ]),'compare')
}
function welfare(z) {
  const w=z.planner_minus_market.W, fixed=z.fixed_market_data
  const ratio=w>1e-9 ? percent(fixed.reallocation_gain/w,1) : '—'
  return `<div class="welfare"><div class="big">${n(w,5)}</div>
    <p>保持市场隐私成本不变，达到社会最优福利所需的等价消费增幅为 <b>${percent(z.consumption_equivalent)}</b>。</p>
    <div class="breakdown">
      ${row('先重分配现有算力', `<b>${signed(fixed.reallocation_gain,5)}</b>`)}
      ${row('再调整存储与算力总量', `<b>${signed(fixed.storage_adjustment_gain,5)}</b>`)}
    </div>
    <p class="fine">第一步保持共享量不变，将创新份额调到 ${percent(fixed.kappa)}，可弥补 ${ratio} 的差距。分解依赖调整顺序。</p></div>`
}
function overview(z) {
  current=z
  const diff=z.planner_minus_market
  const base=Object.keys(settings).every(k=>z.model.parameters[k]===data.model.parameters[k])
  const max=Math.max(z.planner.residual,z.market.residual)
  const param=Object.entries(z.model.parameters).map(([k,v])=>`<span><i>${symbol[k]}</i> ${n(v,2)}</span>`).join('')
  const sentence=(key,a,b,d=4)=>Math.abs(diff[key]) < .5*10**-d ? '与社会最优相近' : `${diff[key]>0?a:b} ${n(Math.abs(diff[key]),d)}`
  const headline=Math.abs(diff.kappa)<.00005 ? '创新算力占比相近' : `市场创新算力占比${diff.kappa>0?'低':'高'} ${n(Math.abs(diff.kappa)*100,2)} 个百分点`
  $('overview-body').innerHTML=`
    <div class="params">${tone(base,base?'表 1 基准':'自定义参数')}${param}</div>
    <div class="twocol">
      ${box(row('<h2>算力分配</h2>','<a href="#figures-3">查看弹性变化 ↗</a>')+computeBars(z)+
      note(`<strong>${headline}</strong><br>相对社会最优，市场总算力${sentence('K_c','少','多')}，新增知识${sentence('delta_N','少','多')}。`))}
      ${box(row('<h2>福利差距</h2>', '<span class="fine">社会最优 − 市场均衡</span>')+welfare(z))}
    </div>
    <div class="twocol">
      ${box(row('<h2>两种制度的数值解</h2>', '<a href="#tables-2">核对表 2 ↗</a>')+comparison(z)+
        `<p class="fine">隐私成本以负值列示。总福利为消费对数与该项之和。</p>`)}
      ${box(row('<h2>均衡核验</h2>',tone(max<1e-9,`最大残差 ${sci(max)}`))+
        `<p class="copy">式（15）至（18）决定劳动和算力分配。按原始生产函数重算产出，并回代预算、定价和零利润条件。</p>`+
        grid(['市场价格','以消费品计价'],['p_d','p_Kc','p_D1','p_D2','w'].map(k=>[names[k],n(z.market[k],6)]))+
        `<a class="more" href="#methods">查看方程与核验明细 ↗</a>`)}
    </div>
    <div class="footnote"><span>${base?'表 1 参数取自刊页 43。':'当前结果为反事实。'} ${offline?'离线版可在比较静态页逐点查看曲线。':'修改参数只影响本页和当前解的核验。'}</span></div>`
}
function controls() {
  if(offline) {
    $('offline-action').hidden=false
    return
  }
  $('home').href='/'
  $('home').title='返回一般均衡实验室'
  $('tune').hidden=false
  $('tune').onclick=()=>{
    $('inputs').hidden=!$('inputs').hidden
    $('tune').setAttribute('aria-expanded',String(!$('inputs').hidden))
    $('tune').textContent=$('inputs').hidden ? '调整参数' : '收起参数'
  }
  const p=data.model.parameters
  $('sliders').innerHTML=Object.entries(settings).map(([k,[a,b,step]])=>
    `<label>${row(`<span>${label(k)}</span>`,`<output id="v-${k}">${n(p[k],2)}</output>`)}<input id="p-${k}" type="range" min="${a}" max="${b}" step="${step}" value="${p[k]}" aria-label="${names[k]}"></label>`
  ).join('')
  function update() {
    clearTimeout(timer)
    job?.abort()
    job=new AbortController()
    const signal=job.signal
    const parameters={}
    for(const k in settings) {
      parameters[k]=Number($('p-'+k).value)
      $('v-'+k).textContent=n(parameters[k],2)
    }
    $('overview-body').setAttribute('aria-busy','true')
    $('export-result').disabled=true
    error()
    timer=setTimeout(async()=>{
      try {
        const z=await call('solve_equilibrium',{model:{kind:data.model.kind,parameters}},signal)
        if(!signal.aborted) {
          overview(z)
          if(!$('methods').hidden) renderMethods()
          $('export-result').disabled=false
        }
      } catch(e) {
        if(!signal.aborted) error(`求解失败，保留上一次结果。${e.message}`)
      } finally {
        if(!signal.aborted) $('overview-body').setAttribute('aria-busy','false')
      }
    },60)
  }
  $('sliders').oninput=update
  $('no-privacy').onclick=()=>{ $('p-phi').value=0; update() }
  $('low-privacy').onclick=()=>{ $('p-phi').value=.01; update() }
  $('reset').onclick=()=>{
    for(const k in settings) $('p-'+k).value=p[k]
    update()
  }
}
function figNote(f) {
  const c=data.summary.crossings
  const text={
    2:'当初始知识从 0.1 增至 5，新增知识和福利上升。两种制度的共享量均小幅下降，市场的创新算力占比一直较低。',
    3:'生产部门更重视数据时，共享量和创新算力占比上升。总福利先降后升，隐私成本抵消了部分产出收益。',
    4:'提高创新部门的数据弹性使其更依赖数据，算力份额下降。新增知识先降后升。图中负的隐私项已经计入总福利。',
    5:`固定 φ = 0.01。单独提高 η₁，市场数据量在 ${n(c.eta1.x,6)} 附近从不足转为过量。单独提高 η₂ 时，方向相反，交点约为 ${n(c.eta2.x,6)}。交点由方程求根得到。`,
    6:'品种替代性增强时，市场的共享量上升，社会最优共享量下降。两者的创新算力占比和新增知识都在下降。',
    7:'隐私成本系数提高，共享数据量下降。由劳动预算可知总算力随之增加，但新增知识仍有所下降。'
  }
  if(text[f.figure]) return text[f.figure]
  const cost = f.mode==='printed'?'沿用表 1 的两个单位成本 0.2。':'将两个单位成本改为 0.5，属于推断。'
  if(f.figure==='9') return `补设创新数字化程度 β₂ = 0.5。${cost}`+({
    printed:'按附录（七）命题的劳动分配式直接计算，与图示有差异。',
    inferred:'只修改成本，市场生产劳动条件仍按附录命题计算。',
    foc:'从上文工资条件恢复生产劳动的系数 1 − 1/γ，五项配置与图吻合。按生产函数计算的福利仍有差距。',
    figure:'恢复工资条件的系数，再仅在福利计算中把创新劳动指数从 1 − β₂ 换为 1 − η₂。此为诊断假说，表中原始 W 另存。'
  })[f.mode]
  return `补设开源创新增益 A = 2。${cost}`+({
    printed:'闭源照录（A.30）至（A.32）。此时 d + Kc = 5，原图约为 2。',
    inferred:'仅改成本，保留（A.31）中乘积整体为指数的写法。闭源结果与原图有差异。',
    foc:'根据 CES 边际收益重新推导闭源算力分配。按此口径，算法效率提高时闭源总算力小幅下降。',
    figure:'闭源按另一种括号位置读取（A.31），保留（A.30）原式。开源福利比原图约高 0.02。图形贴近不代表满足全部边际条件。'
  })[f.mode]
}
function sampleGrid(f) {
  return grid(['横轴','指标','制度','原图','重算','偏差','读图公差'],f.checks.map(c=>[
    `${symbol[c.parameter]} = ${c.x}`,names[c.metric],names[c.regime],n(c.y,5),n(c.computed,5),tone(c.passed,signed(c.error,5)),n(c.tolerance,5)
  ]))
}
function graphGrid(f,print=false) {
  const cursor = group => {
    const key = group.parameter
    const index=group.points.findIndex(p=>p.x===(data.model.parameters[key]??(key==='beta1'?.5:2.5)))
    return positions.get(f.figure+'-'+key) ?? (index>=0?index:Math.floor(group.points.length/2))
  }
  const inputs = f.series.map(group=>{
    const key=group.parameter, i=cursor(group)
    const apply=offline||!(key in settings)?'':`<button id="apply-${key}" aria-label="带入${names[key]}的当前取值重新求解">带入模型</button>`
    return `<div class="cursor"><label for="range-${key}">${label(key)}</label>
      <input id="range-${key}" type="range" min="0" max="${group.points.length-1}" step="1" value="${i}" aria-valuetext="${n(group.points[i].x,2)}">
      <output for="range-${key}" id="x-${key}">${n(group.points[i].x,2)}</output>${apply}</div>`
  }).join('')
  const cols=f.metrics.length===6?'three':'two'
  const graphs=f.series.map(g=>f.metrics.map(k=>chart(f,g,k,{print,refs:print||showRefs,cursor:cursor(g)})).join('')).join('')
  return (print?'':`<div class="cursorline">${inputs}</div>`)+`<div class="charts ${cols}">${graphs}</div>`
}
function modeGrid(fig) {
  return grid(['核对口径','单位劳动成本','读数吻合','最大方程残差'],Object.entries(data.figures[fig]).map(([k,f])=>[
    condition[k],n(f.parameters.chi_s,1),count(f),sci(f.max_residual)
  ]))
}
function renderFigure() {
  const variants=data.figures[figNum], f=variants[mode]||variants.printed
  const other=Object.keys(variants).length>1
  const select=other?`<label>计算口径 <select id="mode">${Object.keys(variants).map(k=>`<option value="${k}" ${mode===k?'selected':''}>${condition[k]}</option>`).join('')}</select></label>`:''
  const toggle=`<label><input id="refs" type="checkbox" ${showRefs?'checked':''}> 叠加原图读数</label>`
  const choice=Object.fromEntries(Object.entries(figuresShort).map(([k,v])=>[k,`${k}　${v}`]))
  $('figures').innerHTML=head('比较静态','一次只改变一个参数。拖动滑块或在任一面板上移动，联动查看同一横坐标的结果。','<button id="download-curve">导出曲线 CSV</button>')+
    sectionSwitch(choice,figNum,'figures','论文图号')+
    box(row(`<h2>图 ${figNum}　${figures[figNum]} ${tone(f.matched===f.total,count(f)+' 点吻合')}</h2>`,`<div class="actions">${select}${toggle}</div>`)+
      note(figNote(f),other)+legend(f,showRefs)+graphGrid(f))+
    (other ? box('<h2>四组假设的对照</h2>'+modeGrid(figNum)+'<p class="fine">残差检验各自选用的方程。图形重建使用了原图线索，不能视作独立验证。</p>'):'')+
    box(`<details><summary>逐点核对原图　${f.total} 个读数</summary>
      <p class="copy">从原图坐标刻度和线条中心提取，容许三个纵向像素及横向一像素对应的纵向偏差。此公差只反映读图精度。</p>${sampleGrid(f)}</details>`)
  if (other) $('mode').onchange=e=>{mode=e.target.value;renderFigure()}
  $('refs').onchange=e=>{showRefs=e.target.checked;renderFigure()}
  const rows=[]
  for(const group of f.series) {
    const key=group.parameter
    $('range-'+key).oninput=e=>moveCursor(f,group,Number(e.target.value))
    if ($('apply-'+key)) $('apply-'+key).onclick=()=>{
      const x=group.points[Number($('range-'+key).value)].x
      for (const k in settings) $('p-'+k).value=k===key ? x : f.parameters[k]
      if ($('inputs').hidden) $('tune').click()
      $('sliders').dispatchEvent(new Event('input'))
      location.hash='overview'
    }
    for(const card of $('figures').querySelectorAll(`.chart[data-parameter="${key}"] svg`)) {
      function point(e) {
        const box=card.getBoundingClientRect()
        const ratio=((e.clientX-box.left)/box.width*386-56)/305
        moveCursor(f,group,Math.round(Math.max(0,Math.min(1,ratio))*(group.points.length-1)))
      }
      card.onpointermove=e=>{if(e.pointerType==='mouse') point(e)}
      card.onclick=point
    }
    for(const pt of group.points) for(const k of f.regimes)
      rows.push({figure:figNum,mode:f.mode,parameter:key,x:pt.x,regime:k,...pt[k],W_plotted:pt[k][f.evaluated_keys.W||'W']})
  }
  $('download-curve').onclick=()=>saveCSV(`figure-${figNum}-${f.mode}.csv`,rows)
}
const extensionNames = {
  growth:'数据、存储与算力的动态积累',privacy:'算力与隐私风险',
  uncontrolled:'未明确产权的数据',knowledge:'算法知识创新',energy:'能源消耗'
}
const sectionNumbers={growth:'三',privacy:'四',uncontrolled:'五',knowledge:'七',energy:'九'}
function extra(kind) {
  const cases=data.illustrations.filter(item=>item.scenario.kind===kind)
  const title=`<h2>（${sectionNumbers[kind]}）${extensionNames[kind]}</h2>`
  const sub={
    growth:'设人口增长率 n = 0.02，贴现率 ρ = 0.04，折旧率 δ = 0.05，η = 0.6，β = 0.5。改变每单位产出产生的数据量 α，按附录（四）列出的规则选择平衡增长路径。',
    privacy:'附录（五）允许算力影响隐私。设成本为 φd²(1 + K<sub>c</sub>)<sup>λ</sup>/2。算力增长时，λ = −1 降低风险，λ = 1 放大风险。',
    uncontrolled:'附录（六）将不可控数据免费用于生产和创新。额外弹性均为 0.3，额外隐私成本系数为 0.1。',
    knowledge:'设初始算法知识 A = 1，研发数据弹性 ω = 0.5，数据由三部门共享。分别按附录（八）所写的目标与约束求解，以及直接解方程（A.25）。',
    energy:'单位能耗 ε = 1，能源收入返还家庭。比较按所有产品线计费出清，与按第 54 页原式仅把原有 N 条生产线及创新计入能源出清的结果。'
  }
  const cols={
    growth:['数据产生 α','保存方式','存储投资率','算力投资率','消费占比','条件核查'],
    privacy:['λ','制度','共享量','总算力','创新占比','福利'],
    uncontrolled:['不可控数据','自愿共享','创新占比','新增知识','隐私成本项','福利'],
    knowledge:['求解依据','研发劳动','数据量','算法增量','新增知识','福利'],
    energy:['出清口径','供给上限','能源价','全口径需求','新增知识','福利']
  }
  const rows=cases.map(({scenario:{settings:s},result:z})=>{
    switch(kind) {
      case 'growth':return [s.alpha,z.regime==='full'?'全部':'部分',percent(z.s_s),percent(z.s_c),percent(z.consumption_share),!z.feasible?'不可行':z.kkt_consistent?'通过':'负乘子']
      case 'privacy':return [s.exponent,names[s.regime],n(z.d),n(z.K_c),percent(z.kappa),n(z.W)]
      case 'uncontrolled':return [s.D_hat,n(z.d),percent(z.kappa),n(z.delta_N),n(z.privacy),n(z.W)]
      case 'knowledge':return [s.variant==='foc'?'目标函数':'刊载方程',n(z.L_a),n(z.d),n(z.delta_A),n(z.delta_N),n(z.W,3)]
      case 'energy':return [s.variant==='all'?'全部产品线':'原式',s.E,n(z.p_e),n(z.energy_all),n(z.delta_N),n(z.W)]
    }
  })
  const result={
    growth:'α = 0.1 时按原文判为全存，但在 D = Kₛ 的路径上影子价格为负。α = 0.28 时两项投资率之和超过 1，消费不可行。这里检验的是平衡增长路径，未求任意初值的动态过渡。',
    privacy:'市场决策未内部化算力对消费者隐私的影响。以上为指定函数的内点数值解，未证明对任意风险函数都成立。',
    uncontrolled:'消费受益与外部隐私损失共同影响福利。本组参数下，从 0 增至 1 时福利提高，继续增至 8 后低于基准。',
    knowledge:'刊载方程的解未通过目标函数的一阶条件检验，不能据此称为最优解。两组计算均保留在结果文件。',
    energy:'按原式、E = 2.5 时，全口径用能超过上限，且须另退还新产品线费用才能使预算配平。全口径情形是另设的核算假定。'
  }
  return title+`<p class="copy">${sub[kind]}</p>`+grid(cols[kind],rows)+`<p class="fine">${result[kind]}</p>`
}
function renderExtensions() {
  $('extensions').innerHTML=head('理论拓展','正文第四节共有九项拓展。这里区分原文提供数值的四项和另设参数的五项。','<button id="download-extras">下载算例 JSON</button>')+
    box('<h2>有论文数值可核对的拓展</h2><div class="links"><a href="#tables-3">（一）数据转售　表 3 ↗</a><a href="#tables-A1">（二）数据合成　表 A1 ↗</a><a href="#figures-9">（六）生产数字化　图 9 ↗</a><a href="#figures-10">（八）算法开源　图 10 ↗</a></div>')+
    note('以下参数为复算者自行设定，展示方程的含义与适用条件。论文没有为这些情形提供对应数值。',true)+
    Object.keys(extensionNames).map(key=>box(extra(key))).join('')
  $('download-extras').onclick=()=>saveJSON('extension-experiments.json',data.illustrations)
}
function equations() {
  return `<h2>两个未知数，两条方程</h2>
    <p>用 s 表示存储劳动份额，用 κ 表示创新部门的算力份额。两部门可同时使用同一份数据，但需要分配总算力。</p>`+
    eq('d = s/χₛ　　K = (1 − s)/χ<sub>c</sub>　　K₁ = (1 − κ)K　　K₂ = κK')+
    eq('ΔN = N<sup>θ</sup> d<sup>η₂</sup> K₂<sup>1−η₂</sup>　　r = ΔN/(N + ΔN)　　Γ = η₁ + 1/(γ − 1)')+
    eq('ln c = Γ ln(N + ΔN) + η₁ ln d + (1 − η₁) ln K₁　　W = ln c − φd²/2')+
    `<p>社会最优采用 (a, b) = (Γ, 1)，市场均衡采用 (1/γ, 1 − 1/γ)。两种制度的福利评价相同。式（15）至（18）可统一写成</p>`+
    eq('(arη₂ + bη₁) / s = φs / χₛ² + [ar(1 − η₂) + b(1 − η₁)] / (1 − s)')+
    eq('ar(1 − η₂) / κ = b(1 − η₁) / (1 − κ)')+
    `<p>固定 r 时，第二式给出 κ，第一式在 (0, 1) 上有唯一的 s。消去零创新的边界因子后，以 ln(ΔN/N) 为自变量二分求根。最后回代原始 CES 产出、预算和价格条件。</p>`
}
function proofText() {
  return `<h2>Lean 核验哪些结论</h2><ol>
    <li>在文中的定义域内，Γ − 1/(γ − 1) = η₁ &gt; 0。</li>
    <li>φ = 0 且有两组内点解时，按文中创新技术，市场创新算力占比较低，市场共享量减最优值与 η₁ − η₂ 同号。</li>
    <li>表 2 社会最优列的 d、K<sub>c</sub>、κ 同时落在末位 ±0.00005 内时，无法同时满足劳动预算和列出的最优条件。</li>
    <li>表 3 混合转售列的 κ 和 ΔN 在各自的舍入区间内，无法同时满足附录（二）的后两式。</li>
    </ol><p>这些证明只涉及参数、方程和舍入区间的代数关系。浮点求解、转录准确性与刊载差异的成因都在证明范围之外。</p>`
}
function evidence() {
  return `<h2>如何核对原文</h2>
    <p>表格直接录入刊载的四位小数。图 2–7、9、10 用原 PDF 内嵌图像的坐标刻度校准，在 38 个面板上独立读取 178 个点。图 1、8 为机制示意，未纳入曲线检验。</p>
    <p>读图公差按三个纵向像素，加一个横向像素对应的纵向偏差计算。抽样吻合不能说明每个点都相同。图 9、10 的推断成本与公式变体依赖图形线索，另作标注。</p>
    <p>基准模型将方程两边之差除以两边绝对值中的较大值。两边都为零时残差记零，对数消费与福利检查的分母下限为 1。容许误差为 10⁻⁹。数值残差和相对论文的误差分别记录。</p>`
}
function highPrecision() {
  const checks=data.independent_check
  return '<h2>独立复算表 2</h2><p class="copy">另一套算法用 60 位十进制运算，从存储、生产算力和创新算力各占三分之一劳动出发。对存储和创新的劳动份额使用牛顿法，按单个品种重新聚合消费。这里始终核对表 1 基准。</p>'+
    grid(['制度','迭代次数','梯度最大绝对值','七项指标最大差'],regimes.map(r=>[names[r],checks[r].iterations,sci(Number(checks[r].gradient_norm)),sci(checks[r].max_absolute_error)]))
}
function renderMethods() {
  const checked=data.proof.status==='checked'
  const detail=regimes.map(key=>{
    const check=current.checks[key]
    return `<details><summary>${names[key]}　${Object.keys(check.residuals).length} 项　最大 ${sci(check.residual)}</summary>`+
      grid(['回代项目','归一化残差'],Object.entries(check.residuals).map(([id,v])=>[id,sci(v)]))+'</details>'
  }).join('')
  $('methods').innerHTML=head('核验方法','数值解、读图比较和 Lean 代数证明分别检查。','<button id="download-summary">导出核验摘要</button>')+
    box(`<div class="copy">${equations()}</div>`)+
    box(`<h2>模型结果页当前解的方程残差</h2>${detail}`)+box(highPrecision())+
    box(`<div class="copy">${proofText()}</div>
      <div class="actions"><button id="lean-download">下载 DataCompute.lean</button>${offline?'':'<button class="primary" id="lean-run">运行 Lean 核验</button>'}
      <span id="lean-status" role="status">${checked?'已通过四项核验 · '+data.proof.lean:'此报告尚未运行 Lean 核验'}</span></div>`)+
    box(`<div class="copy">${evidence()}<h3>来源</h3><p>${data.source.title}<br>${citation()}</p><p class="fine">PDF SHA-256　${data.source.pdf_sha256}</p></div>`)
  $('download-summary').onclick=()=>saveJSON('replication-summary.json',data.summary)
  $('lean-download').onclick=()=>download('DataCompute.lean',data.proof.source,'text/plain;charset=utf-8')
  if (!offline) $('lean-run').onclick=async()=>{
    const button=$('lean-run'), status=$('lean-status')
    button.disabled=true
    status.textContent='正在检查证明和公理依赖…'
    try {
      data.proof=await call('check_paper_lean',{})
      status.textContent='已通过四项核验 · '+data.proof.lean
    } catch(e) { status.textContent=`未完成核验。${e.message}` }
    finally { button.disabled=false }
  }
}
function compactTable(id) {
  const t=data.tables[id]
  return grid(['原文 / 重算',...t.columns.map(k=>names[k])],t.metrics.map(key=>[
    names[key],...t.columns.map(k=>{
      const cell=t.cells.find(c=>c.metric===key&&c.column===k)
      return `<span class="${cell.passed?'':'miss'}">${n(cell.published)} / ${n(cell.computed)}</span>`
    })
  ]),'compact')
}
function synthesisComparison() {
  const base=data.tables.A1, alternative=data.tables.A1_inferred
  return grid(['指标','算力紧 · 原表','成本 0.2','成本 0.5','均紧 · 原表','成本 0.2','成本 0.5'],
    base.metrics.map(metric=>[names[metric],...base.columns.flatMap(column=>{
      const cells=[base,alternative].map(t=>t.cells.find(c=>c.metric===metric&&c.column===column))
      return [n(cells[0].published),...cells.map(c=>'<span class="'+(c.passed?'':'miss')+'">'+n(c.computed)+'</span>')]
    })]),'compact')
}
function endsTable(f) {
  const g=f.series[0], key=g.parameter
  const points=g.points
  const indices=[0,.25,.5,.75,1].map(x=>Math.round((points.length-1)*x))
  return grid([label(key), ...f.metrics.map(m=>names[m])],indices.map(i=>[
    n(points[i].x,2),...f.metrics.map(m=>f.regimes.map(k=>n(points[i][k][m])).join(' / '))
  ]),'compact')
}
function figPage(id) {
  const choices=data.figures[id], f=choices.figure||choices.printed
  let after=''
  if(choices.figure) {
    after=grid(['核对口径','表 1 成本与刊载式','仅改成本','边际条件','图形重建'],
      [['读数吻合',...Object.values(choices).map(count)]])+
      `<p>${id==='9'?'按生产函数原定义计算福利，6 个福利读数全部超出公差。CSV 同时保留 W 和 W_chart。':'表 1 成本下 d + K 应为 5，图中约为 2。重建把（A.31）的效率项按 q 的 1 − 1/γ 次方再乘以 1 − η₁ 计算。'}</p>`
  } else if(id==='5') {
    after=f.series.map(g=>{
      const key=g.parameter, cross=g.crossing
      const samples=[g.points[0], g.points[Math.floor(g.points.length/2)],g.points.at(-1)]
      return `<h3>${label(key)}　交点 ${n(cross.x,6)}</h3>`+
        grid([symbol[key],'最优数据量','市场数据量','市场 − 最优','判断'],samples.map(pt=>{
          const gap=pt.market.d-pt.planner.d
          return [n(pt.x,2),n(pt.planner.d,6),n(pt.market.d,6),signed(gap,6),gap>0?'共享过量':'共享不足']
        }))+`<p>交点共享量为 ${n(cross.d,6)}，两种制度的数量差绝对值为 ${sci(Math.abs(cross.gap))}。</p>`
    }).join('')+`<p>这两个交点均取其他参数为表 1 的值，并将 φ 固定为 0.01。不能将其外推到其他隐私成本或两种弹性同时变化的情形。</p>`
  } else if(f.metrics.length===4) {
    after=`<h3>部分网格值　社会最优 / 市场均衡</h3>`+endsTable(f)
  } else {
    after=`<p>附图按原图的指标与顺序重算。负的隐私成本项直接加到消费福利上，所得总福利以自然对数效用计量。</p>`
  }
  const x=f.series.map(g=>`${label(g.parameter)} ∈ [${g.points[0].x}, ${g.points.at(-1).x}]`).join('　')
  const intro=`<p>${x}。${choices.figure?'图中采用条件重建。下表列出四种口径的吻合点数。':'其他参数依表 1'+(id==='5'?'，另设 φ = 0.01':'')+'。'}</p>`
  return intro+row(legend(f),tone(f.matched===f.total,`${count(f)} 个原图读数吻合`))+
    graphGrid(f,true)+note(figNote(f),!!choices.figure)+after+
    `<p class="fine">所选方程的最大数值残差为 ${sci(f.max_residual)}。圆点为原图独立读数，详细偏差见 figure_checks.csv。</p>`
}
function printPages() {
  const z=data.baseline, t=data.tables, pages=[]
  function add(kicker,title,contents) {
    pages.push(`<article class="sheet"><div class="print-mast"><b>EconSpec</b><span>数据与算力经济　/　论文复现</span></div>
      <div class="eyebrow">${kicker}</div><h1>${title}</h1><div class="print-content">${contents}</div>
      <div class="folio"><span>谢丹夏、魏文石、李尧　《管理世界》2026 年第 3 期</span><b>${String(pages.length+1).padStart(2,'0')}</b></div></article>`)
  }
  const gain=z.fixed_market_data.reallocation_gain
  const f=data.summary.figures
  const baseChecks=[2,3,4,5,6,7].map(id=>f[id].printed)
  const total=key=>baseChecks.reduce((sum,z)=>sum+z[key],0)
  add('一般均衡模型　/　基准结果','数据与算力经济',
    `<p class="lead">按表 1 的设定，市场投入的总算力更多，分给创新的算力却更少。创新部门的算力占比从社会最优的 ${percent(z.planner.kappa)} 降到市场均衡的 ${percent(z.market.kappa)}，新增知识减少 ${n(z.planner_minus_market.delta_N)}。</p>`+
    computeBars(z)+`<h2>两种制度的配置</h2>`+comparison(z)+
    note(`<b>固定共享量，重新分配算力</b>　保持市场的数据量与算力总量，将创新占比调至 ${percent(z.fixed_market_data.kappa)}，福利提高 ${n(gain,6)}，弥补原差距的 ${percent(gain/z.planner_minus_market.W,1)}。这一分解取决于调整顺序。`)+
    `<h2>复现结论</h2>`+
    grid(['对照项','按原文核对','如何解读'],[
      ['表 2',count(t['2']),'最优总算力有末位差异'],['图 2–7',total('matched')+' / '+total('total'),'按原图逐点检查读图公差'],
      ['表 3',count(t['3']),'混合列两项无法同时满足方程'],['表 A1',count(t.A1),'改用推断成本后吻合 '+count(t.A1_inferred)+' 项'],
      ['图 9、10',count(f[9].printed)+'，'+count(f[10].printed),'还需补设参数，另列条件重建']
    ])+`<p class="fine">数值表按四位小数对照，图形按独立读数比较。打印报告保留基准设定，网页调参不会改变这些值。</p>`)
  add('式（1）至（18）　/　表 1、表 2','基准方程与数值核验',
    `<p>η₁ = η₂ = 0.65，χₛ = χ<sub>c</sub> = 0.20，γ = 2.5，N = 1，θ = 0.85，φ = 0.10。总劳动和消费品价格均归一化为 1。</p>`+
    equations()+`<h2>表 2　按四位小数对照</h2>`+compactTable('2')+tabDescription('2',t['2'])+
    branchNotes('2',t['2'])+`<p class="fine">60 位十进制牛顿法独立复算的最大差为 ${sci(Math.max(...Object.values(data.independent_check).map(x=>x.max_absolute_error)))}。橙色标出超出 ±0.00005 的单元格。</p>`)
  const audit=t['3'].published_checks.mixed
  add('表 3　/　附录（二）','转售市场的条件与候选解',
    `<p>无转售时，同一份数据可由两个部门使用。允许转售后，用 ψ₂ 表示中介直接供给创新部门的数据份额。逐分支求解，再检查价格条件。每格为原文值与重算值。</p>`+
    compactTable('3')+tabDescription('3',t['3'])+
    `<h3>允许四位小数舍入后，等式仍无法成立</h3>`+
    eq('0.6κ / (1 − κ) = 0.4ΔN / (1 + 0.35ΔN)')+
    `<p>取原表 κ = 0.3932、ΔN = 1.1114，各自允许 ±0.00005。左侧范围为 [${audit.mixed_identity.left_range.map(v=>n(v,7)).join(', ')}]，右侧范围为 [${audit.mixed_identity.right_range.map(v=>n(v,7)).join(', ')}]。</p>`+
    branchNotes('3',t['3'])+`<p>按重算结果，仅供生产的福利约为混合转售候选值的 ${percent(t['3'].results.production.W/t['3'].results.mixed.W)}。对这两列，原表中的“低于一半”不再成立。该比较仍取决于角点交易限制。</p>`)
  add('表 A1　/　附录（三）','合成数据的两种成本设定',
    `<p>令非敏感数据量受存储和算力共同约束，D<sub>f</sub> = min(d, βK<sub>c</sub>)。沿用表 1 参数并取 β = ζ₁ = ζ₂ = 0.5。上限或价格条件未通过的列只作为方程候选。</p>`+
    `<h3>逐项比较　橙色表示超出四舍五入范围</h3>`+synthesisComparison()+
    tabDescription('A1',t.A1)+
    `<h3>推断成本 0.5　${count(t.A1_inferred)} 项吻合</h3>
     <p>对照原表的 d 与 D<sub>f</sub>，若两类投入的单位劳动成本相同，且算力用尽，成本应为 1 / (d + 2D<sub>f</sub>)。两列均给出约 0.5。这个推断借用了待核对的数据。</p>
     <p>下表另查推断成本下的分支条件。若按表 1 的 0.2 直接计算，只有两项均紧的候选满足这里的数量和价格检验。</p>`+
    branchNotes('A1_inferred',t.A1_inferred))
  for(const [id,title] of Object.entries(figures)) {
    add(`图 ${id}　/　${data.figures[id].figure?'条件重建与原式对照':'比较静态'}`,title,figPage(id))
  }
  add('自设算例　/　正文第四节','动态积累与数据外部性',
    note('以下五项拓展没有对应的刊载数值。除所列新增参数与口径外，静态算例沿用表 1。')+
    extra('growth')+extra('privacy')+extra('uncontrolled'))
  add('自设算例　/　复核说明','算法创新与能源约束',
    extra('knowledge')+extra('energy')+proofText()+
    `<p class="fine">${data.proof.status==='checked'?'本次使用 Lean 4 完成四项核验，已检查公理依赖。':'此文件未运行 Lean，可使用下方命令单独核验。'}</p>`+
    `<h3>重新运行</h3>`+eq('<code>python3 -m econspec reproduce --output output/replication --check</code>')+
    `<p>在已配置 Lean 的项目环境中执行。纯数值复现只需 Python 3.11 及以上，可省略 --check。机器可读结果含原表、曲线、读图公差、残差与假设。数字为独立复算结果。</p>`+
    `<p class="fine">${data.source.title}<br>${citation()}</p>`)
  $('print-pages').innerHTML=pages.join('')
}
function navigate() {
  const [view,id]=location.hash.slice(1).split('-')
  const active=['tables','figures','extensions','methods'].includes(view) ? view : 'overview'
  for(const section of document.querySelectorAll('.view')) section.hidden=section.id!==active
  for(const link of document.querySelectorAll('nav a')) {
    if(link.hash==='#'+active) link.setAttribute('aria-current','page')
    else link.removeAttribute('aria-current')
  }
  if(active==='tables') {
    tabNum=Object.hasOwn(tabNames,id)?id:'2'
    onlyErrors=false
    inferred=false
    renderTables()
  } else if(active==='figures') {
    figNum=Object.hasOwn(figures,id)?id:'2'
    mode='printed'
    renderFigure()
  } else if(active==='extensions') renderExtensions()
  else if(active==='methods') renderMethods()
  window.scrollTo(0,0)
}
async function start() {
  if (offline) data=JSON.parse($('payload').textContent)
  else {
    const response=await fetch('/paper.json')
    if(!response.ok) throw new Error('未能读取复现结果，请检查本机服务。')
    data=await response.json()
  }
  $('runtime').textContent=offline?'离线报告':'本机求解'
  $('loading').hidden=true
  overview(data.baseline)
  controls()
  $('export-result').onclick=()=>saveJSON('data-compute.json',{format_version:'2',tool:'solve_equilibrium',arguments:{model:current.model},result:current})
  window.addEventListener('hashchange',navigate)
  window.addEventListener('beforeprint',printPages)
  $('print').onclick=()=>window.print()
  $('print').disabled=false
  $('print').title='打印基准报告，实验参数不会改变报告中的对照数据'
  navigate()
  document.body.dataset.ready='true'
}
start().catch(e=>{
  $('loading').hidden=true
  error(e.message)
  console.error(e)
})
