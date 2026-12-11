import test from 'node:test'
import assert from 'node:assert/strict'
import {
  buildPreviewQuery,
  cleanMetricForType,
  formatCell,
  formatValueMap,
  joinAliases,
  matchesSearch,
  metricNames,
  parseValueMap,
  reportFromError,
  splitAliases,
  uniqueId,
} from '../src/utils/semanticLayer.js'
import { ApiError, api } from '../src/api/backend.js'

test('aliases accept comma, Chinese comma, enumeration comma and newlines', () => {
  assert.deepEqual(splitAliases('销售额, 业绩、 业绩，IMS\n实际'), ['销售额', '业绩', 'IMS', '实际'])
  assert.deepEqual(splitAliases('  '), [])
  assert.equal(joinAliases(['销售额', '业绩']), '销售额、业绩')
  assert.equal(joinAliases(undefined), '')
})

test('value_map round-trips through business=table lines', () => {
  const map = parseValueMap('BIO=EN\n WCH = EU \n\n坏行\n=X')
  assert.deepEqual(map, { BIO: 'EN', WCH: 'EU' })
  assert.equal(formatValueMap(map), 'BIO=EN\nWCH=EU')
  assert.equal(formatValueMap(null), '')
})

test('cells format ratio as percent and amount with thousands separators', () => {
  assert.equal(formatCell(0.12345, 'ratio'), '12.35%')
  assert.equal(formatCell('0.5', 'ratio'), '50.00%')
  assert.equal(formatCell(1234567.891, 'amount'), '1,234,567.89')
  assert.equal(formatCell('9876543.2100', 'amount'), '9,876,543.21')
  assert.equal(formatCell(null, 'amount'), '—')
  assert.equal(formatCell('BIO', 'ratio'), 'BIO')
  assert.equal(formatCell(42, 'count'), '42')
})

test('preview query drops empty parts and keeps the chosen time form', () => {
  assert.deepEqual(buildPreviewQuery({
    metrics: ['act'], dimensions: [], filters: [{ dimension: 'bu', op: 'in', values: 'BIO、WCH' }, { dimension: '', op: 'in', values: 'x' }],
    timeMode: 'window', window: 'ytd', anchor: '', start: '', end: '', orderField: '', orderDesc: true, limit: '',
  }), {
    metrics: ['act'],
    dimensions: [],
    filters: [{ dimension: 'bu', op: 'in', values: ['BIO', 'WCH'] }],
    time: { window: 'ytd' },
  })
  assert.deepEqual(buildPreviewQuery({
    metrics: ['achi'], dimensions: ['bu'], filters: [], timeMode: 'range', start: '2026-01', end: '2026-03',
    orderField: 'achi', orderDesc: false, limit: '10',
  }), {
    metrics: ['achi'], dimensions: ['bu'], filters: [],
    time: { start: '2026-01', end: '2026-03' },
    order_by: [{ field: 'achi', desc: false }],
    limit: 10,
  })
  const none = buildPreviewQuery({ metrics: ['act'], dimensions: [], filters: [], timeMode: 'default', window: 'month', anchor: '2026-02' })
  assert.equal('time' in none, false)
})

test('switching metric type removes fields of the other types', () => {
  const metric = { id: 'x', label: 'X', type: 'simple', model: 'sales', measure: 'amount', time_scope: 'window', expr: '{a}', sql: 'SELECT 1', dimensions: ['bu'], hidden: true }
  assert.deepEqual(cleanMetricForType({ ...metric }, 'derived'), { id: 'x', label: 'X', type: 'derived', expr: '{a}', hidden: true })
  assert.deepEqual(cleanMetricForType({ ...metric }, 'template'), { id: 'x', label: 'X', type: 'template', model: 'sales', sql: 'SELECT 1', dimensions: ['bu'], hidden: true })
  assert.deepEqual(cleanMetricForType({ ...metric }, 'simple'), { id: 'x', label: 'X', type: 'simple', model: 'sales', measure: 'amount', time_scope: 'window', hidden: true })
})

test('unique ids, search matching and metric label lookup', () => {
  assert.equal(uniqueId('new_metric', [{ id: 'new_metric' }, { id: 'new_metric_2' }]), 'new_metric_3')
  assert.equal(uniqueId('new_model', []), 'new_model')
  assert.equal(matchesSearch({ id: 'achi', label: '达成率', aliases: ['完成率'] }, '完成'), true)
  assert.equal(matchesSearch({ id: 'achi', label: '达成率' }, 'gap'), false)
  assert.deepEqual(metricNames({ metrics: ['act', 'achi'], labels: { act: '实际销售额' } }), ['实际销售额', 'achi'])
  assert.deepEqual(metricNames({ metrics: ['act'], labels: ['销售额'] }), ['销售额'])
})

test('validation report survives a 422 through ApiError.body', async () => {
  const previousFetch = globalThis.fetch
  const requests = []
  globalThis.fetch = async (url, options) => {
    requests.push({ url: String(url), method: options.method, body: options.body })
    if (String(url).endsWith('/publish')) {
      return new Response(JSON.stringify({
        error: { code: 'semantic_invalid', message: '语义层校验未通过' },
        report: { ok: false, issues: [{ message: 'ghost 不存在', metric: 'act', dimension: null }] },
      }), { status: 422, headers: { 'Content-Type': 'application/json' } })
    }
    return new Response(JSON.stringify({ item: { version: 4 } }), { status: 200, headers: { 'Content-Type': 'application/json' } })
  }
  try {
    const error = await api.publishSemantic().catch(e => e)
    assert.ok(error instanceof ApiError)
    assert.equal(error.status, 422)
    assert.equal(reportFromError(error).issues[0].metric, 'act')
    assert.equal(reportFromError(new Error('x')), null)

    await api.rollbackSemantic(2)
    await api.saveSemanticDraft({ metrics: [] }, '改名')
    assert.deepEqual(requests.slice(1).map(r => [r.method, r.url]), [
      ['POST', '/api/v2/semantic/revisions/2/rollback'],
      ['PUT', '/api/v2/semantic/draft'],
    ])
    assert.deepEqual(JSON.parse(requests[2].body), { content: { metrics: [] }, note: '改名' })
  } finally {
    globalThis.fetch = previousFetch
  }
})

test('content diff counts added, removed and changed objects per kind', async () => {
  const { diffContent } = await import('../src/utils/semanticLayer.js')
  const base = { metrics: [{ id: 'a', label: 'A' }, { id: 'b' }], dimensions: [{ id: 'bu' }], models: [] }
  const next = { metrics: [{ id: 'a', label: 'A2' }, { id: 'c' }], dimensions: [{ id: 'bu' }], models: [{ id: 'm' }] }
  assert.deepEqual(diffContent(next, base), [
    { kind: 'metrics', label: '指标', added: ['c'], removed: ['b'], changed: ['a'] },
    { kind: 'models', label: '语义模型', added: ['m'], removed: [], changed: [] },
  ])
  assert.deepEqual(diffContent(base, base), [])
  assert.equal(diffContent(base, null), null)
})

test('dependencies list uses and used-by for metrics, dimensions and models', async () => {
  const { dependencies } = await import('../src/utils/semanticLayer.js')
  const content = {
    models: [{ id: 'sales', label: '销售' }],
    dimensions: [{ id: 'bu', label: 'BU', bindings: { sales: { expr: '{t}.bu' } } }],
    metrics: [
      { id: 'act', label: '实际', type: 'simple', model: 'sales', measure: 'amount' },
      { id: 'bp', label: '计划', type: 'simple', model: 'sales', measure: 'bp' },
      { id: 'achi', label: '达成率', type: 'derived', expr: '{act} / NULLIF({bp}, 0)' },
      { id: 'tpl', label: '模板', type: 'template', model: 'sales', dimensions: ['bu'] },
    ],
  }
  assert.deepEqual(dependencies(content, 'metrics', 'achi').uses.map(r => r.id), ['act', 'bp'])
  assert.deepEqual(dependencies(content, 'metrics', 'act').usedBy.map(r => r.id), ['achi'])
  assert.deepEqual(dependencies(content, 'dimensions', 'bu').usedBy.map(r => r.id), ['tpl'])
  const model = dependencies(content, 'models', 'sales')
  assert.deepEqual(model.usedBy.map(r => `${r.kind}:${r.id}`), ['metrics:act', 'metrics:bp', 'metrics:tpl', 'dimensions:bu'])
})

test('renameReferences follows ids across metrics, dimensions and models', async () => {
  const { renameReferences } = await import('../src/utils/semanticLayer.js')
  const content = {
    data_boundaries: { sales: '2026-11' },
    models: [{ id: 'sales' }],
    dimensions: [{ id: 'bu', bindings: { sales: { expr: '{t}.bu' } } }],
    metrics: [
      { id: 'act', type: 'simple', model: 'sales' },
      { id: 'achi', type: 'derived', expr: '{act} / NULLIF({act_ly}, 0) + {act}' },
      { id: 'tpl', type: 'template', model: 'sales', dimensions: ['bu'] },
    ],
  }
  assert.equal(renameReferences(content, 'metrics', 'act', 'ims_act'), 2)
  assert.equal(content.metrics[1].expr, '{ims_act} / NULLIF({act_ly}, 0) + {ims_act}')
  assert.equal(renameReferences(content, 'dimensions', 'bu', 'business_unit'), 1)
  assert.deepEqual(content.metrics[2].dimensions, ['business_unit'])
  assert.equal(renameReferences(content, 'models', 'sales', 'ims'), 4)
  assert.deepEqual(Object.keys(content.dimensions[0].bindings), ['ims'])
  assert.deepEqual(content.data_boundaries, { ims: '2026-11' })
  assert.equal(content.metrics[0].model, 'ims')
  assert.equal(renameReferences(content, 'metrics', 'x', 'x'), 0)
})

test('formulaText mirrors the backend wording', async () => {
  const { formulaText } = await import('../src/utils/semanticLayer.js')
  const content = {
    models: [{ id: 'nts', table: 'ads_nts', measures: [{ id: 'act', agg: 'sum', expr: '{t}.nts_amt', filter: "{t}.bp_type = 'FBP'" }] }],
    metrics: [
      { id: 'nts_act', label: 'NTS 实际', type: 'simple', model: 'nts', measure: 'act' },
      { id: 'nts_plan', label: 'NTS 计划', type: 'simple', model: 'nts', measure: 'act', time_scope: 'full_year' },
      { id: 'achi', type: 'derived', expr: '{nts_act} / NULLIF({nts_plan}, 0)' },
    ],
  }
  assert.equal(formulaText(content, content.metrics[0]), "SUM(nts_amt)，表 ads_nts，限 bp_type = 'FBP'")
  assert.match(formulaText(content, content.metrics[1]), /取当年全年$/)
  assert.equal(formulaText(content, content.metrics[2]), 'NTS 实际 / NULLIF(NTS 计划, 0)')
})

test('issuesFor matches by metric field or whole-word id in the message', async () => {
  const { issuesFor } = await import('../src/utils/semanticLayer.js')
  const issues = [
    { metric: 'act', message: '编译失败' },
    { metric: null, message: '派生指标 achi 引用了不存在的指标 nope' },
    { metric: null, message: '维度 bu_extra 绑定了不存在的模型 ghost' },
  ]
  assert.equal(issuesFor(issues, 'metrics', 'act').length, 1)
  assert.equal(issuesFor(issues, 'metrics', 'achi').length, 1)
  assert.equal(issuesFor(issues, 'dimensions', 'bu').length, 0)
  assert.equal(issuesFor(issues, 'models', 'ghost').length, 1)
})

const graphContent = {
  models: [{ id: 'sales', label: '销售', table: 'ads_sales', joins: [{ id: 'product', table: 'dim_product', on: 'x' }], measures: [{ id: 'amount', agg: 'sum', expr: '{t}.amount' }, { id: 'bp', agg: 'sum', expr: '{t}.bp' }] }],
  dimensions: [{ id: 'bu', label: 'BU', bindings: { sales: { expr: '{t}.bu' } } }],
  metrics: [
    { id: 'act', label: '实际', type: 'simple', model: 'sales', measure: 'amount' },
    { id: 'plan', label: '计划', type: 'simple', model: 'sales', measure: 'bp' },
    { id: 'achi', label: '达成率', type: 'derived', expr: '{act} / NULLIF({plan}, 0)' },
    { id: 'mid', label: '中间量', type: 'simple', model: 'sales', measure: 'amount', hidden: true },
  ],
}

test('buildSemanticGraph maps models, metrics, dimensions and their relations', async () => {
  const { buildSemanticGraph } = await import('../src/utils/semanticLayer.js')
  const g = buildSemanticGraph(graphContent)
  const ids = g.nodes.map(n => n.id)
  assert.ok(ids.includes('model:sales') && ids.includes('metric:achi') && ids.includes('dim:bu'))
  assert.equal(ids.includes('measure:sales.amount'), false)
  assert.equal(ids.includes('table:ads_sales'), false)
  const edge = (s, t) => g.links.find(l => l.source === s && l.target === t)
  assert.equal(edge('metric:act', 'model:sales').label, '取自')
  assert.equal(edge('metric:achi', 'metric:act').label, '引用')
  assert.equal(edge('metric:achi', 'metric:plan').label, '引用')
  assert.equal(edge('dim:bu', 'model:sales').label, '绑定')
  assert.equal(g.categories.length, 5)
})

test('buildSemanticGraph expands measures and tables on demand', async () => {
  const { buildSemanticGraph } = await import('../src/utils/semanticLayer.js')
  const g = buildSemanticGraph(graphContent, { showMeasures: true, showTables: true })
  const ids = g.nodes.map(n => n.id)
  assert.ok(ids.includes('measure:sales.amount') && ids.includes('table:ads_sales') && ids.includes('table:dim_product'))
  const edge = (s, t) => g.links.find(l => l.source === s && l.target === t)
  assert.equal(edge('model:sales', 'table:ads_sales').label, '对应')
  assert.equal(edge('model:sales', 'table:dim_product').label, '关联')
  assert.equal(edge('model:sales', 'measure:sales.amount').label, '含')
  assert.equal(edge('metric:act', 'measure:sales.amount').label, '用度量')
})

test('buildSemanticGraph focus keeps only the node and its direct neighbors', async () => {
  const { buildSemanticGraph } = await import('../src/utils/semanticLayer.js')
  const g = buildSemanticGraph(graphContent, { focus: 'metric:achi' })
  assert.deepEqual(g.nodes.map(n => n.id).sort(), ['metric:achi', 'metric:act', 'metric:plan'])
  assert.equal(g.links.length, 2)
})

test('buildSemanticGraph can drop hidden intermediate metrics', async () => {
  const { buildSemanticGraph } = await import('../src/utils/semanticLayer.js')
  assert.ok(buildSemanticGraph(graphContent).nodes.some(n => n.id === 'metric:mid'))
  assert.equal(buildSemanticGraph(graphContent, { includeHidden: false }).nodes.some(n => n.id === 'metric:mid'), false)
})
