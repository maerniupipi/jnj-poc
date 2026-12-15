import test from 'node:test'
import assert from 'node:assert/strict'
import { buLabel, kpiCards, pct, periodLabel, scopeText, signedPct, signedWan, wan } from '../src/utils/imsBoard.js'

test('amounts are shown in 万元 and missing values as a dash', () => {
  assert.equal(wan(74734865.24), '7,473.5')
  assert.equal(wan(null), '—')
  assert.equal(signedWan(-9056677.17), '-905.7')
  assert.equal(signedWan(12000), '+1.2')
})

test('percentages keep the sign where direction matters', () => {
  assert.equal(pct(0.8919), '89.2%')
  assert.equal(signedPct(0.0571), '+5.7%')
  assert.equal(signedPct(-0.082), '-8.2%')
  assert.equal(signedPct(undefined), '—')
})

test('period and BU labels', () => {
  assert.equal(periodLabel('ytd', '2026-11'), '2026 年 1–11 月累计')
  assert.equal(periodLabel('qtd', '2026-11'), '2026 年 10–11 月（Q4 累计）')
  assert.equal(periodLabel('qtd', '2026-10'), '2026 年 10 月（Q4）')
  assert.equal(periodLabel('month', '2026-03'), '2026 年 3 月')
  assert.equal(buLabel('BIO'), '生物外科（BIO）')
  assert.equal(buLabel('XYZ'), 'XYZ')
})

test('ytd cards compare annual progress with time progress', () => {
  const cards = kpiCards({
    window: 'ytd', time_progress: 11 / 12,
    kpis: { ims_act: 74734865.24, ims_act_ly: 70700000, ims_yoy: 0.0571, ims_bp: 83791542.41, ims_achi: 0.8919, ims_annual_achi: 0.8087 },
  })
  assert.deepEqual(cards.map(c => c.key), ['act', 'yoy', 'achi', 'annual'])
  assert.equal(cards[0].value, '7,473.5')
  assert.equal(cards[2].tone, 'down')
  assert.equal(cards[3].note, '时间进度 91.7% · 落后')
})

test('month window swaps the annual card for gap', () => {
  const cards = kpiCards({ window: 'month', kpis: { ims_gap: -50000 } })
  assert.equal(cards[3].key, 'gap')
  assert.equal(cards[3].value, '-5.0')
  assert.equal(cards[3].tone, 'down')
})

test('scope text tells restricted viewers they see a subset', () => {
  assert.equal(scopeText({ mode: 'all' }), '全部数据')
  assert.equal(scopeText({ mode: 'restricted', description: '辖区 001：组织属于「102011001010001」' }), '数据范围：辖区 001：组织属于「102011001010001」')
  assert.equal(scopeText({ mode: 'deny' }), '无数据权限')
})

test('only the IMS board is listed and old DDI links land on it', async () => {
  const { SYSTEM_BOARDS, findSystemBoard } = await import('../src/workspace.js')
  assert.deepEqual(SYSTEM_BOARDS.map(b => b.id), ['ims-overview'])
  assert.equal(findSystemBoard('ddi-trend').id, 'ims-overview')
  assert.equal(findSystemBoard('ims-overview').name, 'IMS 业绩概览')
  assert.equal(findSystemBoard('nope'), null)
})

test('board API passes window and anchor as query', async () => {
  const { api } = await import('../src/api/backend.js')
  const previous = globalThis.fetch
  const urls = []
  globalThis.fetch = async url => { urls.push(String(url)); return new Response('{}', { status: 200, headers: { 'Content-Type': 'application/json' } }) }
  try {
    await api.imsOverview({ window: 'qtd', anchor: '2026-11' })
    await api.imsOverview()
    assert.deepEqual(urls, ['/api/v2/workspace/system-boards/ims-overview?window=qtd&anchor=2026-11', '/api/v2/workspace/system-boards/ims-overview?window=ytd'])
  } finally {
    globalThis.fetch = previous
  }
})
