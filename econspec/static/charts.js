// The solver supplies all prices and equilibrium bundles. Floats are for plotting only.
const green = '#126558', teal = '#148475', clay = '#cd7147', ink = '#61746f'
const lineColor = '#e5ebe7'
function num(rate) {
  const [a, b = '1'] = String(rate).split('/')
  return Number(a) / Number(b)
}
const tidy = (n, places = 4) => Number(n.toFixed(places)).toString()
const line = (x1, y1, x2, y2, stroke = lineColor, style = '') =>
  `<line x1="${x1}" y1="${y1}" x2="${x2}" y2="${y2}" stroke="${stroke}" ${style}/>`
const text = (x, y, label, anchor = 'middle', color = ink, style = '') =>
  `<text x="${x}" y="${y}" text-anchor="${anchor}" fill="${color}" ${style}>${label}</text>`
const dot = (x, y, r, fill, stroke = '#fff', width = 2) =>
  `<circle cx="${x}" cy="${y}" r="${r}" fill="${fill}" stroke="${stroke}" stroke-width="${width}"/>`
function scaleY(a, b) {
  const lo = Math.min(a, b), hi = Math.max(a, b)
  const span = hi - lo || hi * 0.2
  const raw = span / 4
  const exp = 10 ** Math.floor(Math.log10(raw))
  const step = [1, 1.5, 2, 2.5, 3, 4, 5, 6, 8, 10].find(k => k * exp >= raw * 0.9999999) * exp
  const start = a === b ? Math.max(0, a - step * 2) : Math.floor(lo / step + 1e-9) * step
  const count = a === b ? 4 : Math.ceil((hi - start) / step - 1e-9)
  const ticks = Array.from({length: count + 1}, (_, i) => start + i * step)
  const decimals = Math.max(2, Math.ceil(-Math.log10(step)) + 1)
  return {ticks, min: start - 0.28 * step, max: start + (count + 0.22) * step, decimals}
}

function priceDigits(result) {
  const a = num(result.baseline.prices.x), b = num(result.after.prices.x)
  let digits = 4
  while (result.price_changes.x !== '0' && digits < 8 && a.toFixed(digits) === b.toFixed(digits)) digits++
  return digits
}

function drawPrice(svg, result, points) {
  const width = svg.clientWidth, height = svg.clientHeight
  if (!width || !height) return
  const narrow = width < 410
  const first = num(points[0].prices.x), last = num(points.at(-1).prices.x)
  const ymax = num(points.at(-1).amount)
  const {ticks, min, max, decimals} = scaleY(first, last)
  const left = Math.max(42, 13 + ticks.at(-1).toFixed(decimals).length * 7)
  const right = width - 14, top = 27, bottom = height - 43
  const x = t => left + t / ymax * (right - left)
  const y = p => bottom - (p - min) / (max - min) * (bottom - top)
  const amt = num(result.transfer.amount), current = num(result.after.prices.x)
  const cx = x(amt), cy = y(current)
  const linePoints = points.map(t => `${x(num(t.amount))},${y(num(t.prices.x))}`).join(' ')
  svg.classList.add('price')
  svg.setAttribute('aria-label', `从 B 向 A 转移 ${amt} 时，相对价格为 ${result.after.prices.x}。点击横轴范围可改变转移量。`)
  const plot = [
    `<defs><linearGradient id="wash" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0%" stop-color="#2eaa8c" stop-opacity=".20"/>
      <stop offset="100%" stop-color="#2eaa8c" stop-opacity=".022"/>
    </linearGradient></defs>`,
    text(0, 15, '相对价格 pₓ / pᵧ', 'start'),
    text((left + right) / 2, height - 3, '转移量 τ（单位 y）'),
  ]
  for (const tick of ticks) {
    plot.push(line(left, y(tick), right, y(tick)), text(left - 11, y(tick) + 4, tick.toFixed(decimals), 'end'))
  }
  const count = ymax <= 5 ? ymax : (narrow ? 4 : 5)
  for (let i = 0; i <= count; i++) {
    const t = i * ymax / count
    plot.push(text(x(t), bottom + 18, tidy(t, 2)))
  }
  plot.push(
    line(left, bottom, right, bottom, '#d1dcd7'),
    `<polygon points="${left},${bottom} ${linePoints} ${right},${bottom}" fill="url(#wash)"/>`,
    line(left, y(first), right, y(first), '#8daba2', 'stroke-dasharray="5 5"'),
    `<polyline points="${linePoints}" fill="none" stroke="${teal}" stroke-width="2.8" stroke-linejoin="round" stroke-linecap="round"/>`,
    dot(left, y(first), 4, '#fff', teal), dot(right, y(last), 4, '#fff', teal),
    line(cx, cy, cx, bottom, teal, 'stroke-dasharray="4 4" stroke-width="1.2"'),
    dot(cx, cy, 10, '#13827224', 'none'), dot(cx, cy, 5.5, green, 'white', 2.5),
  )
  const p = current.toFixed(priceDigits(result))
  const label = `τ ${amt.toFixed(1)}   ·   p ${p}`
  const boxWidth = 15 + label.length * 6.7
  const above = cy > top + 39
  const offset = Math.sign(last - first) * (above ? -1 : 1) * boxWidth * (narrow ? .4 : .17)
  const bx = Math.max(left - 4, Math.min(right - boxWidth + 6, cx - boxWidth / 2 + offset))
  const by = above ? cy - 50 : cy + 18
  plot.push(`<rect x="${bx}" y="${by}" width="${boxWidth}" height="29" rx="6" fill="${green}"/>`,
    text(bx + boxWidth / 2, by + 19, label, 'middle', 'white', 'font-weight="550" xml:space="preserve"'))
  svg.innerHTML = plot.join('')
  return px => Math.max(0, Math.min(1, (px - left) / (right - left)))
}

// Both consumptions share one point; B's coordinates are measured from the upper right.
function drawBox(svg, result) {
  const width = svg.clientWidth, height = svg.clientHeight
  if (!width || !height) return
  svg.classList.remove('price')
  const [a, b] = result.model_after.agents
  const {allocations, prices, incomes} = result.after
  const X = num(a.endowment.x) + num(b.endowment.x)
  const Y = num(a.endowment.y) + num(b.endowment.y)
  const ax = num(allocations.A.x), ay = num(allocations.A.y)
  const bx = num(allocations.B.x), by = num(allocations.B.y)
  const left = width < 400 ? 27 : 46, right = width - left
  const top = 20, bottom = height - 48
  const x = v => left + v / X * (right - left)
  const y = v => bottom - v / Y * (bottom - top)
  const cx = x(ax), cy = y(ay)
  const ex = x(num(a.endowment.x)), ey = y(num(a.endowment.y))
  svg.setAttribute('aria-label', `埃奇沃思盒。转移后 A 的均衡消费为 (${tidy(ax)}, ${tidy(ay)})，B 为 (${tidy(bx)}, ${tidy(by)})。`)
  const plot = [
    `<defs><clipPath id="box-clip"><rect x="${left}" y="${top}" width="${right-left}" height="${bottom-top}"/></clipPath></defs>`,
    text(left - 4, bottom + 15, 'A', 'end', green, 'font-weight="bold"'),
    text(right + 4, top - 4, 'B', 'start', clay, 'font-weight="bold"'),
    text(right, bottom + 16, `x = ${X}`, 'end'),
    text(left, top - 5, `y = ${Y}`, 'start'),
    `<rect x="${left}" y="${top}" width="${right-left}" height="${bottom-top}" fill="#fcfdfc" stroke="#b9cbc5"/>`,
  ]
  for (let i = 1; i < 5; i++) {
    plot.push(line(x(i*X/5), top, x(i*X/5), bottom), line(left, y(i*Y/5), right, y(i*Y/5)))
  }
  plot.push('<g clip-path="url(#box-clip)">')
  const income = num(incomes.A), price = num(prices.x)
  plot.push(line(left, y(income), right, y(income - price * X), '#58716b', 'stroke-width="1.6" stroke-dasharray="6 4"'))
  for (const [person, quantity, other, stroke] of [[a, ax, ay, teal], [b, bx, by, clay]]) {
    const ratio = num(person.shares.x) / num(person.shares.y)
    const curve = []
    // Include the actual point of tangency and sample more finely near either edge.
    const xs = [quantity]
    for (let i = 0; i <= 480; i++) xs.push(X * (1 - Math.cos(Math.PI * i / 480)) / 2)
    for (const u of xs.sort((a, b) => a - b)) {
      const v = u ? Math.min(Y * 2, other * (quantity / u) ** ratio) : 2 * Y
      curve.push(person === a ? `${x(u)},${y(v)}` : `${x(X-u)},${y(Y-v)}`)
    }
    plot.push(`<polyline points="${curve.join(' ')}" fill="none" stroke="${stroke}" stroke-width="2.2"/>`)
  }
  plot.push('</g>', dot(ex, ey, 5, '#fff', '#516d66', 2.3), dot(cx, cy, 5.6, green))
  const same = allocations.A.x === a.endowment.x && allocations.A.y === a.endowment.y
  const near = !same && Math.hypot(ex - cx, ey - cy) < 26
  const label = (px, py, name, color) => text(px + (px > right - 34 ? -10 : 10),
    py + (py < top + 18 ? 16 : -9), name, px > right - 34 ? 'end' : 'start', color, 'font-weight="bold"')
  plot.push(label(cx, cy, same ? 'E = ω' : 'E', green))
  if (near) {
    const dx = cx > right - 34 ? 12 : -12
    plot.push(text(ex + dx, ey + (ey > bottom - 14 ? -5 : 13), 'ω', 'middle', ink, 'font-weight="bold"'))
  } else if (!same) plot.push(label(ex, ey, 'ω', ink))
  const ly = height - 7
  if (width >= 455) {
    const start = width / 2 - 205
    for (const [i, stroke] of [teal, clay].entries()) {
      const lx = start + i * 118
      plot.push(line(lx, ly-4, lx+15, ly-4, stroke, 'stroke-width="2"'), text(lx+20, ly, `${i ? 'B' : 'A'} 无差异曲线`, 'start'))
    }
    plot.push(text(start + 238, ly, 'ω 禀赋    ·    E 均衡    ·    虚线为预算线', 'start'))
  } else {
    plot.push(text(width / 2, ly, 'ω 禀赋     ·     E 均衡     ·     虚线为预算线'))
  }
  svg.innerHTML = plot.join('')
}

export { num, priceDigits, drawPrice, drawBox }
