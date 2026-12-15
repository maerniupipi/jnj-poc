import test from 'node:test'
import assert from 'node:assert/strict'
import { REPORT_SECTIONS, chartPinSource, pinState, reportPinSource } from '../src/utils/boardPin.js'
import { api, setAccessToken } from '../src/api/backend.js'

test('chart pin needs a run and a chart type, and only sends a usable cursor', () => {
  assert.equal(chartPinSource(), null)
  assert.equal(chartPinSource({ runId: 'run_1' }), null)
  assert.equal(chartPinSource({ chartType: 'bar' }), null)
  assert.deepEqual(chartPinSource({ runId: 'run_1', chartType: 'bar' }), {
    kind: 'answer_chart', run_id: 'run_1', chart_type: 'bar',
  })
  assert.deepEqual(chartPinSource({ runId: 'run_1', chartType: 'bar', cursor: 12, title: ' 各 BU 销售额 ' }), {
    kind: 'answer_chart', run_id: 'run_1', chart_type: 'bar', chart_cursor: 12, title: '各 BU 销售额',
  })
  // 后端要求 cursor >= 1，缺失或非法就不带，让后端取最近一张
  for (const cursor of [0, -3, 1.5, null, undefined, '7']) {
    assert.equal(chartPinSource({ runId: 'r', chartType: 'bar', cursor }).chart_cursor, undefined)
  }
  assert.equal(chartPinSource({ runId: 'r', chartType: 'bar', title: 'x'.repeat(200) }).title.length, 120)
})

test('report pin keeps the report version and only the whitelisted view state', () => {
  const source = { kind: 'report', run_id: 'run_1', report_id: 'rep_1', report_revision: 3, section: 'report' }
  assert.equal(reportPinSource(null, {}), null)
  assert.equal(reportPinSource({ kind: 'answer_chart', run_id: 'r' }, {}), null)
  assert.equal(reportPinSource({ ...source, report_revision: undefined }, {}), null)
  const state = { window: 'ytd', current_period: '2026-11', filters: { bu: 'BIO' }, junk: 'x', nested: { a: 1 } }
  assert.deepEqual(reportPinSource(source, state), { ...source, section: 'report', state: { window: 'ytd', current_period: '2026-11', filters: { bu: 'BIO' } } })
  assert.equal(reportPinSource(source, state, 'kpis').section, 'kpis')
  assert.deepEqual(pinState(undefined), {})
  assert.deepEqual(REPORT_SECTIONS.map(s => s.id), ['report', 'trend', 'contribution', 'kpis'])
})

test('adding an item posts the pin source to the board items endpoint', async () => {
  const previousFetch = globalThis.fetch
  const requests = []
  globalThis.fetch = async (url, options) => {
    requests.push({ url: String(url), method: options.method, body: options.body })
    return new Response(JSON.stringify({ board: { id: 'b/1', name: '看板' } }), { status: 200, headers: { 'Content-Type': 'application/json' } })
  }
  try {
    setAccessToken('pin-token')
    const source = { kind: 'answer_chart', run_id: 'run_1', chart_type: 'bar' }
    const result = await api.addWorkspaceItem('b/1', source)
    assert.deepEqual(requests, [{
      url: '/api/v2/workspace/boards/b%2F1/items', method: 'POST', body: JSON.stringify(source),
    }])
    assert.equal(result.board.name, '看板')
  } finally {
    setAccessToken('')
    globalThis.fetch = previousFetch
  }
})
