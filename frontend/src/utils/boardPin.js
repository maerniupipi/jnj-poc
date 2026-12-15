// 「加入看板」的入参构造。后端 PinSource 校验很严：chart_cursor 从 1 起、title 最长 120、
// state 只收白名单字段，所以在这里先归一，免得把界面状态整个塞过去被拒。

export const PIN_STATE_KEYS = [
  'filters', 'current_period', 'window', 'period', 'metric', 'dimension', 'visible_columns', 'chart_type',
]

export const REPORT_SECTIONS = [
  { id: 'report', label: '整份报告' },
  { id: 'trend', label: '趋势图' },
  { id: 'contribution', label: '贡献图' },
  { id: 'kpis', label: '核心指标卡' },
]

export function pinState(state) {
  const result = {}
  for (const key of PIN_STATE_KEYS) {
    if (state && state[key] !== undefined) result[key] = state[key]
  }
  return result
}

// 收藏当前这张图表：run_id + 图表样式定位到 chart.ready 事件里的那一张
export function chartPinSource({ runId, cursor, chartType, title } = {}) {
  if (!runId || !chartType) return null
  const source = { kind: 'answer_chart', run_id: runId, chart_type: chartType }
  if (Number.isInteger(cursor) && cursor >= 1) source.chart_cursor = cursor
  const text = String(title || '').trim().slice(0, 120)
  if (text) source.title = text
  return source
}

// 收藏交互报告：必须带报告 id 和版本，state 保留收藏时的筛选范围
export function reportPinSource(exportSource, state, section = 'report') {
  if (!exportSource || exportSource.kind !== 'report' || !exportSource.run_id) return null
  if (!exportSource.report_id || !exportSource.report_revision) return null
  return { ...exportSource, section, state: pinState(state) }
}
