import test from 'node:test'
import assert from 'node:assert/strict'
import { dateBoundary, transcript } from '../src/utils/historyReview.js'

test('the transcript keeps all messages and restores original questions missing a message', () => {
  const messages = [
    { id: 'answer', run_id: 'a', created_at: '2025-08-01T01:00:00Z', role: 'assistant', content: '答' },
    { id: 'loose', run_id: null, created_at: '2025-08-01T02:00:00Z', role: 'user', content: '追问' },
    { id: 'later', run_id: null, created_at: '2025-08-01T03:00:00Z', role: 'assistant', content: '补充' },
  ]
  const turns = [{ key: 'r:a', asked_at: '2025-08-01T01:00:00Z', question: '原问题' }, { key: 'm:loose' }]
  const list = transcript({ messages, turns })
  assert.deepEqual(list.map(m => [m.key, m.content]), [['r:a', '原问题'], ['r:a', '答'], ['m:loose', '追问'], ['', '补充']])
  assert.equal(messages.length, 3)
})

test('the end-date filter includes the entire last day in local time', () => {
  const since = new Date(dateBoundary('2025-08-01'))
  const until = new Date(dateBoundary('2025-08-01', true))
  assert.equal(since.getHours(), 0)
  assert.equal(until.getHours(), 0)
  assert.equal(until.getDate(), since.getDate() + 1)
  assert.equal(dateBoundary(''), undefined)
})
