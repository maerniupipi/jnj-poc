// 系统默认看板「IMS 业绩概览」的展示逻辑：金额换算、百分比、指标卡。和组件分开，便于 node --test 直接测。

export const WINDOW_OPTIONS = [
  { value: 'ytd', label: '年度累计' },
  { value: 'qtd', label: '季度累计' },
  { value: 'month', label: '当月' },
]

export const BU_LABELS = { BIO: '生物外科', WCH: '伤口闭合', ENDO: '内镜' }

export const buLabel = code => (BU_LABELS[code] ? `${BU_LABELS[code]}（${code}）` : String(code ?? '未分类'))

const isNumber = value => typeof value === 'number' && Number.isFinite(value)

// 金额统一按万元展示：数据是元，看板上七八位数的元不好读
export function wan(value, digits = 1) {
  if (!isNumber(value)) return '—'
  return (value / 10000).toLocaleString('zh-CN', { minimumFractionDigits: digits, maximumFractionDigits: digits })
}

export function pct(value, digits = 1) {
  return isNumber(value) ? `${(value * 100).toFixed(digits)}%` : '—'
}

// 带正负号，同比、Gap 这类方向比大小更重要
export function signedPct(value, digits = 1) {
  if (!isNumber(value)) return '—'
  const text = `${(value * 100).toFixed(digits)}%`
  return value > 0 ? `+${text}` : text
}

export function signedWan(value, digits = 1) {
  if (!isNumber(value)) return '—'
  const text = wan(value, digits)
  return value > 0 ? `+${text}` : text
}

export const trend = value => (!isNumber(value) || value === 0 ? 'flat' : value > 0 ? 'up' : 'down')

export function monthLabel(value) {
  const [year, month] = String(value || '').split('-')
  return year && month ? `${year} 年 ${Number(month)} 月` : String(value || '')
}

export function periodLabel(window, anchor) {
  const [year, month] = String(anchor || '').split('-').map(Number)
  if (!year || !month) return ''
  if (window === 'ytd') return `${year} 年 1–${month} 月累计`
  if (window === 'qtd') {
    const start = Math.floor((month - 1) / 3) * 3 + 1
    return start === month ? `${year} 年 ${month} 月（Q${Math.ceil(month / 3)}）` : `${year} 年 ${start}–${month} 月（Q${Math.ceil(month / 3)} 累计）`
  }
  return monthLabel(anchor)
}

// 指标卡：前三张固定；第四张年度累计看全年进度（对比时间进度），其余窗口看 Gap
export function kpiCards(board) {
  const k = board?.kpis || {}
  const increment = isNumber(k.ims_act) && isNumber(k.ims_act_ly) ? k.ims_act - k.ims_act_ly : null
  const cards = [
    { key: 'act', label: 'IMS 实际销售额', value: wan(k.ims_act), unit: '万元', note: `去年同期 ${wan(k.ims_act_ly)} 万元` },
    { key: 'yoy', label: '同比增长', value: signedPct(k.ims_yoy), unit: '', note: `增量 ${signedWan(increment)} 万元`, tone: trend(k.ims_yoy) },
    { key: 'achi', label: '计划达成率', value: pct(k.ims_achi), unit: '', note: `计划 ${wan(k.ims_bp)} 万元`,
      tone: isNumber(k.ims_achi) ? (k.ims_achi >= 1 ? 'up' : 'down') : 'flat' },
  ]
  if (board?.window === 'ytd') {
    const ahead = isNumber(k.ims_annual_achi) && isNumber(board.time_progress) ? k.ims_annual_achi - board.time_progress : null
    cards.push({
      key: 'annual', label: '全年预算达成率', value: pct(k.ims_annual_achi), unit: '',
      note: `时间进度 ${pct(board.time_progress)}${ahead === null ? '' : ahead >= 0 ? ' · 领先' : ' · 落后'}`,
      tone: trend(ahead),
    })
  } else {
    cards.push({ key: 'gap', label: 'Gap（实际 − 计划）', value: signedWan(k.ims_gap), unit: '万元',
      note: board?.window === 'qtd' ? `季度时间进度 ${pct(board.time_progress)}` : '负数表示未达成', tone: trend(k.ims_gap) })
  }
  return cards
}

// 看板顶部的数据范围说明：受限账号要一眼知道看到的不是全量
export function scopeText(scope) {
  if (!scope || scope.mode === 'all') return '全部数据'
  if (scope.mode === 'deny') return '无数据权限'
  return `数据范围：${scope.description || '受限'}`
}
