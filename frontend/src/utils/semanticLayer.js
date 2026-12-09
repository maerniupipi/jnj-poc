// 语义层管理页用到的纯函数：不碰 Vue 与网络，方便用 node --test 直接测

export const UNIT_OPTIONS = [
  { value: '', label: '（无）' },
  { value: 'amount', label: '金额' },
  { value: 'ratio', label: '比率' },
  { value: 'count', label: '计数' },
  { value: 'quantity', label: '数量' },
  { value: 'month', label: '月数' },
]
export const METRIC_TYPES = [
  { value: 'simple', label: '简单（simple）' },
  { value: 'derived', label: '派生（derived）' },
  { value: 'template', label: '模板（template）' },
]
export const TIME_SCOPES = [
  { value: 'window', label: '按查询时间窗口（window）' },
  { value: 'full_year', label: '整年（full_year）' },
  { value: 'none', label: '不限时间（none）' },
]
export const AGGREGATIONS = ['sum', 'count', 'count_distinct', 'min', 'max', 'avg']
export const GRAINS = ['month', 'day']
export const FILTER_OPS = [
  { value: 'in', label: '属于（in）' },
  { value: 'not_in', label: '不属于（not_in）' },
  { value: 'eq', label: '等于（eq）' },
  { value: 'ne', label: '不等于（ne）' },
]
export const TIME_WINDOWS = [
  { value: 'month', label: '当月（month）' },
  { value: 'mtd', label: '月至今（mtd）' },
  { value: 'qtd', label: '季度至今（qtd）' },
  { value: 'ytd', label: '年至今（ytd）' },
]
// 内置时间维度由后端从模型 time.expr 派生，内容里不会出现，试算时要手动补上
export const BUILTIN_DIMENSIONS = [
  { id: 'month', label: '月份' },
  { id: 'year', label: '年份' },
]
export const ERROR_KINDS = {
  unknown: '名称不认识',
  unsupported_dimension: '维度不支持',
  out_of_scope: '超出语义层范围',
  invalid: '参数不合法',
  time: '时间口径有误',
  definition: '定义错误',
  execution: '执行失败',
  no_executor: '未配置直连数据源',
}

const TYPE_FIELDS = {
  simple: ['model', 'measure', 'time_scope'],
  derived: ['expr'],
  template: ['model', 'sql', 'dimensions'],
}

export function unitLabel(unit) {
  return UNIT_OPTIONS.find(option => option.value === (unit || ''))?.label || unit
}

export function splitAliases(text) {
  const parts = String(text || '').split(/[,，、\n]/).map(part => part.trim()).filter(Boolean)
  return [...new Set(parts)]
}

export function joinAliases(list) {
  return Array.isArray(list) ? list.join('、') : ''
}

export function parseValueMap(text) {
  const map = {}
  for (const line of String(text || '').split('\n')) {
    const index = line.indexOf('=')
    if (index <= 0) continue
    const key = line.slice(0, index).trim()
    const value = line.slice(index + 1).trim()
    if (key) map[key] = value
  }
  return map
}

export function formatValueMap(map) {
  if (!map || typeof map !== 'object') return ''
  return Object.entries(map).map(([key, value]) => `${key}=${value}`).join('\n')
}

// MySQL 的 DECIMAL 经后端 _cell 转成字符串返回，所以数字字符串也要按数值格式化
function toNumber(value) {
  if (typeof value === 'number') return Number.isFinite(value) ? value : null
  if (typeof value === 'string' && /^-?\d+(\.\d+)?(e[-+]?\d+)?$/i.test(value.trim())) return Number(value)
  return null
}

export function formatCell(value, unit) {
  if (value === null || value === undefined || value === '') return '—'
  const number = toNumber(value)
  if (number === null) return String(value)
  if (unit === 'ratio') return `${(number * 100).toFixed(2)}%`
  if (unit === 'amount') return number.toLocaleString('en-US', { maximumFractionDigits: 2 })
  return String(value)
}

export function buildPreviewQuery(form) {
  const query = {
    metrics: [...(form.metrics || [])],
    dimensions: [...(form.dimensions || [])],
    filters: (form.filters || [])
      .filter(item => item.dimension && splitAliases(item.values).length)
      .map(item => ({ dimension: item.dimension, op: item.op || 'in', values: splitAliases(item.values) })),
  }
  if (form.timeMode === 'window' && form.window) {
    query.time = { window: form.window, ...(form.anchor?.trim() ? { anchor: form.anchor.trim() } : {}) }
  } else if (form.timeMode === 'range' && (form.start || form.end)) {
    query.time = { ...(form.start ? { start: form.start } : {}), ...(form.end ? { end: form.end } : {}) }
  }
  if (form.orderField) query.order_by = [{ field: form.orderField, desc: Boolean(form.orderDesc) }]
  const limit = Number.parseInt(form.limit, 10)
  if (limit > 0) query.limit = limit
  return query
}

// 切换类型时清掉别的类型才用的字段，否则 JSON 里残留的 sql / expr 会让人误以为还在生效
export function cleanMetricForType(metric, type) {
  const keep = new Set(TYPE_FIELDS[type] || [])
  for (const fields of Object.values(TYPE_FIELDS)) {
    for (const field of fields) if (!keep.has(field)) delete metric[field]
  }
  metric.type = type
  if (type === 'simple' && !metric.time_scope) metric.time_scope = 'window'
  if (type === 'template' && !Array.isArray(metric.dimensions)) metric.dimensions = []
  return metric
}

export function uniqueId(base, items) {
  const taken = new Set((items || []).map(item => item.id))
  if (!taken.has(base)) return base
  let index = 2
  while (taken.has(`${base}_${index}`)) index += 1
  return `${base}_${index}`
}

export function matchesSearch(item, keyword) {
  const needle = String(keyword || '').trim().toLowerCase()
  if (!needle) return true
  return [item.id, item.label, item.table, ...(item.aliases || [])]
    .some(text => String(text || '').toLowerCase().includes(needle))
}

// 聊天证据区用：labels 可能是「列 id → 中文名」的对象，也可能已经是名称数组
export function metricNames(semantic) {
  const metrics = Array.isArray(semantic?.metrics) ? semantic.metrics : []
  const labels = semantic?.labels
  if (Array.isArray(labels)) return labels.map(String)
  return metrics.map(id => (labels && typeof labels === 'object' && labels[id]) || id)
}

export function reportFromError(error) {
  return error?.body?.report || null
}

const KIND_LABELS = { metrics: '指标', dimensions: '维度', models: '语义模型' }

// 版本条用：按 id 比较两份内容，回答「这次改了哪些对象」，不做字段级 diff
export function diffContent(current, base) {
  if (!base) return null
  const result = []
  for (const [kind, label] of Object.entries(KIND_LABELS)) {
    const before = new Map((base[kind] || []).map(item => [item.id, JSON.stringify(item)]))
    const after = new Map((current?.[kind] || []).map(item => [item.id, JSON.stringify(item)]))
    const added = [...after.keys()].filter(id => !before.has(id))
    const removed = [...before.keys()].filter(id => !after.has(id))
    const changed = [...after.keys()].filter(id => before.has(id) && before.get(id) !== after.get(id))
    if (added.length || removed.length || changed.length) result.push({ kind, label, added, removed, changed })
  }
  return result
}

// ---------------- 依赖关系、改名、可读公式、按对象筛问题 ----------------

const REF = /\{([a-z][a-z0-9_]*)\}/g

export function metricRefs(expr) {
  return [...new Set([...String(expr || '').matchAll(REF)].map(m => m[1]))]
}

function ref(content, kind, id) {
  const item = (content?.[kind] || []).find(x => x.id === id)
  return { kind, id, label: item?.label || id, missing: !item }
}

/**
 * 对象之间的依赖：uses = 它用到了谁，usedBy = 谁用到了它。
 * 改名、删除前给人看影响面，免得改完保存才发现别处断了。
 */
export function dependencies(content, kind, id) {
  const metrics = content?.metrics || []
  const dimensions = content?.dimensions || []
  const uses = []
  const usedBy = []
  if (kind === 'metrics') {
    const metric = metrics.find(m => m.id === id)
    if (metric?.type === 'derived') metricRefs(metric.expr).forEach(r => uses.push(ref(content, 'metrics', r)))
    if (metric?.model) uses.push(ref(content, 'models', metric.model))
    metrics.filter(m => m.type === 'derived' && metricRefs(m.expr).includes(id)).forEach(m => usedBy.push(ref(content, 'metrics', m.id)))
  } else if (kind === 'dimensions') {
    const dimension = dimensions.find(d => d.id === id)
    Object.keys(dimension?.bindings || {}).forEach(modelId => uses.push(ref(content, 'models', modelId)))
    metrics.filter(m => m.type === 'template' && (m.dimensions || []).includes(id)).forEach(m => usedBy.push(ref(content, 'metrics', m.id)))
  } else if (kind === 'models') {
    metrics.filter(m => m.model === id).forEach(m => usedBy.push(ref(content, 'metrics', m.id)))
    dimensions.filter(d => d.bindings && id in d.bindings).forEach(d => usedBy.push(ref(content, 'dimensions', d.id)))
  }
  return { uses, usedBy }
}

/**
 * 改 id 时把所有引用一起改掉，返回改动的引用个数。
 * 指标：派生公式里的 {old}；维度：模板指标声明的维度；模型：指标所属模型、维度绑定、数据边界。
 */
export function renameReferences(content, kind, oldId, newId) {
  if (!oldId || !newId || oldId === newId) return 0
  let count = 0
  if (kind === 'metrics') {
    const pattern = new RegExp(`\\{${oldId}\\}`, 'g')
    for (const m of content.metrics || []) {
      if (m.type !== 'derived' || !m.expr || !pattern.test(m.expr)) continue
      pattern.lastIndex = 0
      m.expr = m.expr.replace(pattern, () => { count += 1; return `{${newId}}` })
    }
  } else if (kind === 'dimensions') {
    for (const m of content.metrics || []) {
      const index = (m.dimensions || []).indexOf(oldId)
      if (index >= 0) { m.dimensions.splice(index, 1, newId); count += 1 }
    }
  } else if (kind === 'models') {
    for (const m of content.metrics || []) {
      if (m.model === oldId) { m.model = newId; count += 1 }
    }
    for (const d of content.dimensions || []) {
      if (d.bindings && oldId in d.bindings) {
        d.bindings = Object.fromEntries(Object.entries(d.bindings).map(([k, v]) => [k === oldId ? newId : k, v]))
        count += 1
      }
    }
    const bounds = content.data_boundaries
    if (bounds && oldId in bounds) {
      content.data_boundaries = Object.fromEntries(Object.entries(bounds).map(([k, v]) => [k === oldId ? newId : k, v]))
      count += 1
    }
  }
  return count
}

/** 和后端 formula_text 同一套规则，编辑时不用等发布就能看到公式。 */
export function formulaText(content, metric) {
  if (!metric) return ''
  if (metric.type === 'derived') {
    return String(metric.expr || '').replace(REF, (_, id) => (content?.metrics || []).find(m => m.id === id)?.label || id)
  }
  if (metric.type === 'template') return metric.description || '模板指标（按 SQL 模板计算）'
  const model = (content?.models || []).find(m => m.id === metric.model)
  const measure = model?.measures?.find(ms => ms.id === metric.measure)
  if (!model || !measure) return ''
  const strip = text => String(text || '').replaceAll('{t}.', '')
  let text = `${String(measure.agg || '').toUpperCase()}(${strip(measure.expr)})，表 ${model.table || '—'}`
  if (measure.filter) text += `，限 ${strip(measure.filter)}`
  if (metric.time_scope === 'full_year') text += '，取当年全年'
  if (metric.time_scope === 'none') text += '，不限时间'
  return text
}

/**
 * 从校验报告里挑出与某个对象相关的问题：指标优先看 issue.metric，
 * 结构错误没有 metric 字段，就按 id 作为完整词出现在消息里来认。
 */
export function issuesFor(issues, kind, id) {
  if (!id || !Array.isArray(issues)) return []
  const word = new RegExp(`(^|[^a-z0-9_])${id.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')}([^a-z0-9_]|$)`)
  return issues.filter(issue => (kind === 'metrics' && issue.metric === id) || (!issue.metric && word.test(issue.message || '')))
}
