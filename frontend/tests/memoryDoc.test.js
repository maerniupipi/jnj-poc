import test from 'node:test'
import assert from 'node:assert/strict'
import { EMPTY_SECTION_NOTE, SECTION_ORDER, TEMPLATE, compose, parse, reconcile, sectionLabel, sortEntries } from '../src/utils/memoryDoc.js'

const entry = (id, category, content, created_at) => ({ id, category, content, created_at })

test('the document has the sections of the memory panel, in order', () => {
  const entries = sortEntries([
    entry('d', 'recent', '近期提问偏好：指标侧重同比', '2026-08-04'),
    entry('b', 'about', '负责华东区和 CL', '2026-08-02'),
    entry('a', 'address', '称呼：罗氏小伙伴', '2026-08-01'),
    entry('c', 'preference', '先给结论', '2026-08-03'),
  ])
  assert.equal(
    compose(entries),
    '## 称呼\n- 称呼：罗氏小伙伴\n\n## 关于我\n- 负责华东区和 CL\n\n## 偏好\n- 先给结论\n\n## 口径约定\n\n## 在做的事\n- 近期提问偏好：指标侧重同比\n',
  )
})

test('rows written by older versions render under the section they belong to', () => {
  assert.equal(sectionLabel('scope'), '口径约定')
  assert.equal(sectionLabel('metric_definition'), '口径约定')
  assert.equal(sectionLabel('terminology'), '口径约定')
  assert.equal(sectionLabel('recent'), '在做的事')
  const entries = sortEntries([
    entry('a', 'metric_definition', '销售额不含税', '2026-08-01'),
    entry('b', 'convention', '库存分配按 FEFO 原则', '2026-08-02'),
    entry('c', 'scope', '默认按当年 YTD', '2026-08-03'),
  ])
  assert.equal(
    compose(entries),
    '## 称呼\n\n## 关于我\n\n## 偏好\n\n## 口径约定\n- 销售额不含税\n- 库存分配按 FEFO 原则\n- 默认按当年 YTD\n\n## 在做的事\n',
  )
})

test('every section is shown as soon as the document holds anything', () => {
  assert.equal(compose([]), '')
  assert.equal(
    compose([entry('a', 'address', '称呼：罗总', '2026-08-01')]),
    '## 称呼\n- 称呼：罗总\n\n## 关于我\n\n## 偏好\n\n## 口径约定\n\n## 在做的事\n',
  )
  assert.equal(
    compose([entry('x', '汇报口径', '只看含税口径', '2026-08-01')]),
    `${SECTION_ORDER.map((label) => `## ${label}\n\n`).join('')}## 汇报口径\n- 只看含税口径\n`,
  )
})

test('reading marks the empty sections; the text handed to the editor does not', () => {
  const entries = [entry('a', 'scope', '默认按当年 YTD', '2026-08-01')]
  const shown = compose(entries, { placeholders: true })
  assert.equal(shown.split(EMPTY_SECTION_NOTE).length - 1, SECTION_ORDER.length - 1)
  assert.ok(shown.includes(`## 口径约定\n- 默认按当年 YTD`))
  assert.ok(!compose(entries).includes(EMPTY_SECTION_NOTE))
  assert.deepEqual(parse(compose(entries)), [{ category: 'convention', content: '默认按当年 YTD' }])
})

test('a document survives a round trip through compose and parse', () => {
  const entries = sortEntries([
    entry('a', 'preference', '先给结论', '2026-08-01'),
    entry('b', 'convention', '销售额不含税\n口径与财报一致', '2026-08-02'),
    entry('c', 'address', '称呼：罗总', '2026-08-03'),
  ])
  assert.deepEqual(
    parse(compose(entries)),
    entries.map(({ category, content }) => ({ category, content })),
  )
})

test('the default template parses into one item per section', () => {
  const items = parse(TEMPLATE)
  assert.equal(items.length, 5)
  assert.deepEqual(
    items.map((item) => item.category),
    ['address', 'about', 'preference', 'convention', 'ongoing'],
  )
})

test('a plain line under a heading is a memory too, the way 称呼 is written', () => {
  assert.deepEqual(parse('## 称呼\n罗氏小伙伴'), [{ category: 'address', content: '罗氏小伙伴' }])
})

test('a heading the sections do not know becomes its own category', () => {
  assert.deepEqual(parse('## 汇报口径\n- 只看含税口径'), [
    { category: '汇报口径', content: '只看含税口径' },
  ])
})

test('text before any heading falls into the write API default category', () => {
  assert.deepEqual(parse('先给结论'), [{ category: 'preference', content: '先给结论' }])
})

test('an edited bullet updates its row rather than replacing it', () => {
  const existing = [entry('m1', 'preference', '先给结论', '2026-08-01')]
  const plan = reconcile(parse('## 偏好\n- 先给结论，再给口径'), existing)
  assert.deepEqual(plan.create, [])
  assert.deepEqual(plan.revoke, [])
  assert.equal(plan.update.length, 1)
  assert.equal(plan.update[0].entry.id, 'm1')
  assert.equal(plan.update[0].content, '先给结论，再给口径')
})

test('editing a legacy row in place keeps that row and its history', () => {
  const existing = [
    entry('m1', 'scope', '默认按当年 YTD', '2026-08-01'),
    entry('m2', 'metric_definition', '销售额不含税', '2026-08-02'),
  ]
  const plan = reconcile(parse('## 口径约定\n- 默认按去年 YTD\n- 销售额不含税'), existing)
  assert.deepEqual(plan.create, [])
  assert.deepEqual(plan.revoke, [])
  assert.equal(plan.update.length, 1)
  assert.equal(plan.update[0].entry.id, 'm1')
  assert.equal(plan.update[0].entry.category, 'scope')
  assert.equal(plan.update[0].content, '默认按去年 YTD')
})

test('reordering a section rewrites nothing, because untouched text claims its own row', () => {
  const existing = [
    entry('m1', 'preference', '先给结论', '2026-08-01'),
    entry('m2', 'preference', '再列口径', '2026-08-02'),
  ]
  const plan = reconcile(parse('## 偏好\n- 再列口径\n- 先给结论'), existing)
  assert.deepEqual(plan, { create: [], update: [], revoke: [] })
})

test('replacing one bullet reuses its row, so the old text stays in that row history', () => {
  const existing = [
    entry('m1', 'preference', '先给结论', '2026-08-01'),
    entry('m2', 'preference', '再列口径', '2026-08-02'),
  ]
  const plan = reconcile(parse('## 偏好\n- 先给结论\n- 最后给SQL'), existing)
  assert.deepEqual(plan.create, [])
  assert.deepEqual(plan.revoke, [])
  assert.equal(plan.update.length, 1)
  assert.equal(plan.update[0].entry.id, 'm2')
  assert.equal(plan.update[0].content, '最后给SQL')
})

test('a bullet added past the end of a section creates a new row under that section key', () => {
  const existing = [
    entry('m1', 'scope', '默认按当年 YTD', '2026-08-01'),
  ]
  const plan = reconcile(parse('## 口径约定\n- 默认按当年 YTD\n- 库存分配按 FEFO 原则'), existing)
  assert.deepEqual(plan.update, [])
  assert.deepEqual(plan.revoke, [])
  assert.deepEqual(plan.create, [{ category: 'convention', content: '库存分配按 FEFO 原则' }])
})

test('dropping a whole section revokes every row it held, whatever key they used', () => {
  const existing = [
    entry('m1', 'preference', '先给结论', '2026-08-01'),
    entry('m2', 'terminology', '大盘指全国合计', '2026-08-02'),
    entry('m3', 'scope', '默认按当年 YTD', '2026-08-03'),
  ]
  const plan = reconcile(parse('## 偏好\n- 先给结论'), existing)
  assert.deepEqual(plan.create, [])
  assert.deepEqual(plan.update, [])
  assert.deepEqual(
    plan.revoke.map((item) => item.id).sort(),
    ['m2', 'm3'],
  )
})

test('an unchanged document plans no writes at all', () => {
  const entries = sortEntries([
    entry('m1', 'preference', '先给结论', '2026-08-01'),
    entry('m2', 'scope', '默认按当年 YTD', '2026-08-02'),
    entry('m3', 'recent', '近期提问偏好：指标侧重同比', '2026-08-03'),
  ])
  const plan = reconcile(parse(compose(entries)), entries)
  assert.deepEqual(plan, { create: [], update: [], revoke: [] })
})
