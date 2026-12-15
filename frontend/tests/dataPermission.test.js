import test from 'node:test'
import assert from 'node:assert/strict'
import {
  MAX_RULE_VALUES,
  ROLE_OPTIONS,
  buildRules,
  defaultSelection,
  filterOptions,
  filterUsers,
  grantsNothing,
  groupPayload,
  hiddenModels,
  publicModels,
  isUnrestrictedRole,
  orgCoverage,
  orgSelection,
  groupsOfUser,
  prefixSuggestion,
  userScopeStatus,
  prefixCoverage,
  primaryDimension,
  roleScopeHint,
  ruleSummary,
  scopeModeLabel,
  selectAllValues,
  splitCodes,
  stableRules,
  switchDimension,
  userLabel,
} from '../src/utils/dataPermission.js'
import { api, setAccessToken } from '../src/api/backend.js'

test('manual codes split on commas, enumeration comma, whitespace and dedupe', () => {
  assert.deepEqual(splitCodes('A01, B02，C03、A01\nD04  E05'), ['A01', 'B02', 'C03', 'D04', 'E05'])
  assert.deepEqual(splitCodes('  '), [])
  assert.deepEqual(splitCodes(undefined), [])
})

test('org rule round-trips through the editing state', () => {
  const rules = [{ dimension: 'org', op: 'in', values: ['A01', 'B02'] }]
  const state = orgSelection(rules)
  assert.deepEqual(state.codes, ['A01', 'B02'])
  assert.deepEqual(state.prefixes, [])
  assert.deepEqual(buildRules(state), rules)
  const prefix = orgSelection([{ dimension: 'org', op: 'prefix', values: ['CN1'] }])
  assert.deepEqual(prefix.prefixes, ['CN1'])
  assert.deepEqual(buildRules(prefix), [{ dimension: 'org', op: 'prefix', values: ['CN1'] }])
})

test('codes and prefixes coexist in one group and are saved as two rules', () => {
  const rules = buildRules({ codes: ['A01', ' A01 ', ''], prefixes: ['CN'] })
  assert.deepEqual(rules, [
    { dimension: 'org', op: 'in', values: ['A01'] },
    { dimension: 'org', op: 'prefix', values: ['CN'] },
  ])
  assert.deepEqual(buildRules({ codes: [], prefixes: [] }), [])
  // 接口写入的多条同类规则合并
  const merged = orgSelection([
    { dimension: 'org', op: 'in', values: ['A'] }, { dimension: 'org', op: 'in', values: ['B', 'A'] },
    { dimension: 'org', op: 'prefix', values: ['C'] },
  ])
  assert.deepEqual([merged.codes, merged.prefixes], [['A', 'B'], ['C']])
})

test('rules this page does not edit are preserved', () => {
  const other = { dimension: 'bu', op: 'in', values: ['ONC'] }
  const state = orgSelection([other, { dimension: 'org', op: 'in', values: ['A01'] }])
  assert.deepEqual(state.codes, ['A01'])
  assert.deepEqual(state.others, [other])
  assert.deepEqual(buildRules({ ...state, codes: [] }), [other])
})

test('group payload trims text, dedupes members and builds rules', () => {
  const body = groupPayload({
    name: '  华东经理 ', description: ' 覆盖下级 ', all_data: 0,
    codes: ['A01'], prefixes: [], others: [], member_ids: ['u1', 'u2', 'u1'],
  })
  assert.deepEqual(body, {
    name: '华东经理',
    description: '覆盖下级',
    all_data: false,
    rules: [{ dimension: 'org', op: 'in', values: ['A01'] }],
    member_ids: ['u1', 'u2'],
  })
})

test('rule summary reads like the list label', () => {
  assert.equal(ruleSummary({ all_data: true, rules: [{ dimension: 'org', op: 'in', values: ['A'] }] }), '全部数据')
  assert.equal(ruleSummary({ rules: [{ dimension: 'org', op: 'in', values: ['A', 'B', 'C'] }] }), '组织 3 个')
  assert.equal(ruleSummary({ rules: [{ dimension: 'org', op: 'prefix', values: ['CN1', 'CN2'] }] }), '组织前缀 2 个')
  assert.equal(ruleSummary({ rules: [] }), '未设置范围')
  assert.equal(ruleSummary({ rules: [{ dimension: 'org', op: 'in', values: [] }] }), '未设置范围')
  assert.equal(
    ruleSummary({ rules: [{ dimension: 'org', op: 'in', values: ['A'] }, { dimension: 'bu', op: 'in', values: ['X'] }] }, id => ({ org: '组织', bu: 'BU' })[id]),
    '组织 1 个 且 BU 1 个',
  )
  assert.equal(
    ruleSummary({ rules: [{ dimension: 'org', op: 'in', values: ['A'] }, { dimension: 'org', op: 'prefix', values: ['C'] }] }),
    '组织 1 个 或 组织前缀 1 个',
  )
})

test('coverage of codes plus prefixes is a union and prefix suggestions need two matches', () => {
  const options = [{ value: 'CN10', rows: 5 }, { value: 'CN11', rows: 7 }, { value: 'US1', rows: 100 }]
  assert.deepEqual(orgCoverage(options, ['CN10', 'US1'], ['CN1']), { count: 3, rows: 112 })
  assert.deepEqual(orgCoverage(options, [], []), { count: 0, rows: null })
  assert.deepEqual(prefixSuggestion(options, ' CN1 ', []), { prefix: 'CN1', count: 2, rows: 12 })
  assert.equal(prefixSuggestion(options, 'US', []), null)
  assert.equal(prefixSuggestion(options, 'CN1', ['CN1']), null)
  assert.equal(prefixSuggestion(options, '', []), null)
})

test('user scope status mirrors the backend resolution', () => {
  const groups = [
    { id: 'g1', all_data: false, rules: [{ dimension: 'org', op: 'in', values: ['A'] }], member_ids: ['u1'] },
    { id: 'g2', all_data: false, rules: [], member_ids: ['u2'] },
    { id: 'g3', all_data: true, rules: [], member_ids: ['u3'] },
  ]
  assert.equal(userScopeStatus({ id: 'u1', role: 'user' }, groups), 'restricted')
  assert.equal(userScopeStatus({ id: 'u2', role: 'user' }, groups), 'deny')
  assert.equal(userScopeStatus({ id: 'u3', role: 'user' }, groups), 'all')
  assert.equal(userScopeStatus({ id: 'u9', role: 'knowledge_reviewer' }, groups), 'deny')
  assert.equal(userScopeStatus({ id: 'u9', role: 'admin' }, groups), 'all')
  assert.deepEqual(groupsOfUser(groups, 'u1').map(g => g.id), ['g1'])
})

test('groups without values and without all data grant nothing', () => {
  assert.equal(grantsNothing({ all_data: false, rules: [] }), true)
  assert.equal(grantsNothing({ all_data: false, rules: [{ dimension: 'org', op: 'in', values: [] }] }), true)
  assert.equal(grantsNothing({ all_data: true, rules: [] }), false)
  assert.equal(grantsNothing({ rules: [{ dimension: 'org', op: 'in', values: ['A'] }] }), false)
})

test('prefix coverage counts matching codes and their rows', () => {
  const options = [
    { value: 'CN10', rows: 5 }, { value: 'CN11', rows: 7 }, { value: 'US1', rows: 100 }, { value: 'CN2', rows: null },
  ]
  assert.deepEqual(prefixCoverage(options, ['CN1']), { count: 2, rows: 12 })
  assert.deepEqual(prefixCoverage(options, ['CN2']), { count: 1, rows: null })
  assert.deepEqual(prefixCoverage(options, []), { count: 0, rows: null })
})

test('option and user search match code, label, name and role', () => {
  const options = [{ value: 'CN10', label: '华东' }, { value: 'US1', label: '' }]
  assert.deepEqual(filterOptions(options, 'cn').map(o => o.value), ['CN10'])
  assert.deepEqual(filterOptions(options, '华东').map(o => o.value), ['CN10'])
  assert.equal(filterOptions(options, '').length, 2)

  const users = [
    { id: '1', username: 'zhang', display_name: '张三', role: 'user' },
    { id: '2', username: 'ops', display_name: 'ops', role: 'admin' },
  ]
  assert.deepEqual(filterUsers(users, '张').map(u => u.id), ['1'])
  assert.deepEqual(filterUsers(users, '管理员').map(u => u.id), ['2'])
  assert.equal(userLabel(users[0]), '张三（zhang）')
  assert.equal(userLabel(users[1]), 'ops')
})

test('roles, scope modes and hidden models', () => {
  assert.equal(isUnrestrictedRole('admin'), true)
  assert.equal(isUnrestrictedRole('data_source_admin'), true)
  assert.equal(isUnrestrictedRole('user'), false)
  assert.equal(scopeModeLabel('all'), '不受限')
  assert.equal(scopeModeLabel('restricted'), '受限')
  assert.equal(scopeModeLabel('deny'), '无权限')
  const dimensions = [{
    id: 'org',
    uncovered_models: [{ id: 'nts', label: 'NTS', public: false }, { id: 'lt', label: 'LT', public: true }],
  }]
  assert.deepEqual(hiddenModels(dimensions).map(m => m.id), ['nts'])
  assert.deepEqual(publicModels(dimensions).map(m => m.id), ['lt'])
  assert.deepEqual(publicModels([]), [])
  assert.deepEqual(hiddenModels([], 'org'), [])
})

test('data permission endpoints use the admin prefix and encode ids', async () => {
  const previousFetch = globalThis.fetch
  const requests = []
  globalThis.fetch = async (url, options) => {
    requests.push({ url: String(url), method: options.method, body: options.body })
    return new Response(JSON.stringify({ items: [] }), { status: 200, headers: { 'Content-Type': 'application/json' } })
  }
  try {
    setAccessToken('perm-token')
    await api.dataPermissionGroups()
    await api.createDataPermissionGroup({ name: 'a' })
    await api.updateDataPermissionGroup('g/1', { name: 'b' })
    await api.deleteDataPermissionGroup('g/1')
    await api.userDataScope('u 1')
    await api.dataPermissionDimensions()
    await api.dataPermissionOptions()
    assert.deepEqual(requests.map(r => `${r.method} ${r.url}`), [
      'GET /api/v2/admin/data-permissions/groups',
      'POST /api/v2/admin/data-permissions/groups',
      'PUT /api/v2/admin/data-permissions/groups/g%2F1',
      'DELETE /api/v2/admin/data-permissions/groups/g%2F1',
      'GET /api/v2/admin/data-permissions/users/u%201/scope',
      'GET /api/v2/admin/data-permissions/dimensions',
      'GET /api/v2/admin/data-permissions/options?dimension=org',
    ])
    assert.equal(requests[2].body, JSON.stringify({ name: 'b' }))
  } finally {
    setAccessToken('')
    globalThis.fetch = previousFetch
  }
})

test('role options list every role and hint which ones are scoped', () => {
  assert.deepEqual(ROLE_OPTIONS.map(o => o.label), ['管理员', '普通用户', '知识审核员', '数据源管理员'])
  assert.match(roleScopeHint('user'), /数据权限/)
  assert.match(roleScopeHint('knowledge_reviewer'), /受数据权限约束/)
  assert.match(roleScopeHint('admin'), /不受数据权限限制/)
  assert.match(roleScopeHint('data_source_admin'), /不受数据权限限制/)
})

test('role update hits the dedicated endpoint with only the role', async () => {
  const previousFetch = globalThis.fetch
  const requests = []
  globalThis.fetch = async (url, options) => {
    requests.push({ url: String(url), method: options.method, body: options.body })
    return new Response(JSON.stringify({ id: 'u/1', role: 'user' }), { status: 200, headers: { 'Content-Type': 'application/json' } })
  }
  try {
    await api.updateUserRole('u/1', 'user')
    assert.deepEqual(requests, [{ url: '/api/v2/auth/users/u%2F1/role', method: 'PUT', body: JSON.stringify({ role: 'user' }) }])
  } finally {
    globalThis.fetch = previousFetch
  }
})

test('group payload builds rules for the dimension being edited', () => {
  const body = groupPayload({
    name: '仅生物外科', description: '', all_data: false, dimension: 'bu',
    codes: ['BIO'], prefixes: [], others: [], member_ids: ['u1'],
  })
  assert.deepEqual(body.rules, [{ dimension: 'bu', op: 'in', values: ['BIO'] }])
  // 没写维度时仍按组织，保持既有行为
  assert.deepEqual(groupPayload({ name: 'x', codes: ['A01'] }).rules, [{ dimension: 'org', op: 'in', values: ['A01'] }])
})

test('switching the edited dimension keeps the other dimensions rules', () => {
  const bu = { dimension: 'bu', op: 'in', values: ['BIO'] }
  const form = { dimension: 'org', codes: ['A01'], prefixes: ['CN'], others: [bu], member_ids: [] }
  const switched = switchDimension(form, 'bu')
  assert.equal(switched.dimension, 'bu')
  assert.deepEqual(switched.codes, ['BIO'])
  assert.deepEqual(switched.prefixes, [])
  assert.deepEqual(switched.others, [
    { dimension: 'org', op: 'in', values: ['A01'] },
    { dimension: 'org', op: 'prefix', values: ['CN'] },
  ])
  // 两个维度都在，后端按「且」处理
  const rules = groupPayload({ ...form, ...switched, name: 'g' }).rules
  assert.deepEqual(rules.map(r => r.dimension), ['bu', 'org', 'org'])
  // 切回组织，原来的取值和前缀都还在
  const back = switchDimension({ ...form, ...switched }, 'org')
  assert.deepEqual(back.codes, ['A01'])
  assert.deepEqual(back.prefixes, ['CN'])
  assert.deepEqual(back.others, [bu])
})

test('switching dimension back and forth is not an unsaved change', () => {
  const rules = [
    { dimension: 'org', op: 'in', values: ['A01'] },
    { dimension: 'bu', op: 'in', values: ['BIO'] },
  ]
  const form = { name: 'g', description: '', all_data: false, member_ids: [], ...orgSelection(rules, 'org'), dimension: 'org' }
  const before = JSON.stringify(groupPayload(form))
  const there = switchDimension(form, 'bu')
  const back = switchDimension({ ...form, ...there }, 'org')
  assert.equal(JSON.stringify(groupPayload({ ...form, ...back })), before)
  assert.deepEqual(
    stableRules([{ dimension: 'bu', op: 'in', values: ['B'] }, { dimension: 'org', op: 'in', values: ['A'] }]),
    [{ dimension: 'bu', op: 'in', values: ['B'] }, { dimension: 'org', op: 'in', values: ['A'] }],
  )
})

test('a group opens on the dimension its rules already use', () => {
  assert.equal(primaryDimension([{ dimension: 'bu', op: 'in', values: ['BIO'] }]), 'bu')
  assert.equal(primaryDimension([{ dimension: 'province', op: 'in', values: ['Jiangsu'] }]), 'province')
  assert.equal(primaryDimension([]), 'org')
  assert.equal(primaryDimension(undefined), 'org')
  assert.equal(primaryDimension([{ op: 'in', values: ['A'] }], 'bu'), 'bu')
})

test('hidden and public models follow the selected dimension', () => {
  const dimensions = [
    { id: 'org', uncovered_models: [{ id: 'nts', label: 'NTS', public: true }, { id: 'lt', label: 'LT', public: true }] },
    { id: 'bu', uncovered_models: [{ id: 'lt', label: 'LT', public: true }, { id: 'cal', label: '日历', public: false }] },
  ]
  assert.deepEqual(hiddenModels(dimensions, 'org'), [])
  assert.deepEqual(publicModels(dimensions, 'org').map(m => m.id), ['nts', 'lt'])
  assert.deepEqual(hiddenModels(dimensions, 'bu').map(m => m.id), ['cal'])
  assert.deepEqual(publicModels(dimensions, 'bu').map(m => m.id), ['lt'])
})

test('select all merges the filtered values and skips the ones a prefix already covers', () => {
  const options = [{ value: 'CN10' }, { value: 'CN11' }, { value: 'US1' }]
  assert.deepEqual(selectAllValues(options, ['US1'], []), ['US1', 'CN10', 'CN11'])
  assert.deepEqual(selectAllValues(options, ['CN10', 'CN10'], []), ['CN10', 'CN11', 'US1'])
  assert.deepEqual(selectAllValues(options, [], ['CN']), ['US1'])
  assert.deepEqual(selectAllValues(options, [], ['CN', 'US']), [])
  assert.deepEqual(selectAllValues([], ['A'], []), ['A'])
  assert.deepEqual(selectAllValues(undefined, undefined, undefined), [])
  assert.equal(MAX_RULE_VALUES, 2000)
})

test('a dimension nobody picked yet defaults to every value checked', () => {
  const options = [{ value: 'BIO' }, { value: 'WCH' }, { value: 'ENDO' }]
  assert.deepEqual(defaultSelection(options, [], []), ['BIO', 'WCH', 'ENDO'])
  // 已有选择原样保留，绝不悄悄扩大谁的范围
  assert.deepEqual(defaultSelection(options, ['BIO'], []), ['BIO'])
  assert.deepEqual(defaultSelection(options, [], ['CN']), [])
  // 读不到取值、或超过单条规则上限时不自动全选（存不下）
  assert.deepEqual(defaultSelection([], [], []), [])
  const many = Array.from({ length: MAX_RULE_VALUES + 1 }, (_, i) => ({ value: `V${i}` }))
  assert.deepEqual(defaultSelection(many, [], []), [])
})

test('option values are read for the selected dimension', async () => {
  const previousFetch = globalThis.fetch
  const requests = []
  globalThis.fetch = async (url, options) => {
    requests.push({ url: String(url), method: options.method })
    return new Response(JSON.stringify({ items: [] }), { status: 200, headers: { 'Content-Type': 'application/json' } })
  }
  try {
    setAccessToken('perm-token')
    await api.dataPermissionOptions('bu')
    await api.dataPermissionOptions('province')
    assert.deepEqual(requests.map(r => r.url), [
      '/api/v2/admin/data-permissions/options?dimension=bu',
      '/api/v2/admin/data-permissions/options?dimension=province',
    ])
  } finally {
    setAccessToken('')
    globalThis.fetch = previousFetch
  }
})
