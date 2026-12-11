import test from 'node:test'
import assert from 'node:assert/strict'
import {
  ROLE_OPTIONS,
  buildRules,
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
  roleScopeHint,
  ruleSummary,
  scopeModeLabel,
  splitCodes,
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
