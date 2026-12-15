// 数据权限页的纯函数：规则读写、摘要、筛选。和界面分开，便于 node --test 直接测。

export const ORG_DIMENSION = 'org'

export const ROLE_LABEL = {
  admin: '管理员',
  user: '普通用户',
  knowledge_reviewer: '知识审核员',
  data_source_admin: '数据源管理员',
}

// 账号管理页的角色下拉，顺序即显示顺序
export const ROLE_OPTIONS = Object.entries(ROLE_LABEL).map(([value, label]) => ({ value, label }))

// 选角色时的一句话提示：让管理员知道这个角色受不受数据权限约束
export function roleScopeHint(role) {
  if (role === 'user') return '普通用户受数据权限约束，需要在『数据权限』里加入权限组才能查业务数据'
  if (role === 'knowledge_reviewer') return '知识审核员同样受数据权限约束，需要加入权限组才能查业务数据'
  if (isUnrestrictedRole(role)) return '不受数据权限限制，可以看到全部业务数据'
  return ''
}

// 与后端 UNRESTRICTED_ROLES 一致：这两类角色不看权限组，加进组也不起作用
export const UNRESTRICTED_ROLES = ['admin', 'data_source_admin']

export const SCOPE_MODE_LABEL = { all: '不受限', restricted: '受限', deny: '无权限' }

export function isUnrestrictedRole(role) {
  return UNRESTRICTED_ROLES.includes(role)
}

export function roleLabel(role) {
  return ROLE_LABEL[role] || role || ''
}

export function scopeModeLabel(mode) {
  return SCOPE_MODE_LABEL[mode] || mode || '—'
}

// 手填编码：逗号、中文逗号、顿号、空白、换行都当分隔符，去重保序
export function splitCodes(text) {
  const seen = new Set()
  for (const item of String(text || '').split(/[,，、;；\s]+/)) {
    const clean = item.trim()
    if (clean) seen.add(clean)
  }
  return [...seen]
}

// 把组的规则拆成编辑态：所选维度的「指定取值」和「按前缀」可以同时存在，后端对同一维度的多条规则取并集；
// 多条同类规则（接口写入的）合并成一份。其他维度的规则原样保留到 others，保存时带回去。
export function orgSelection(rules, dimension = ORG_DIMENSION) {
  const codes = new Set()
  const prefixes = new Set()
  const others = []
  for (const rule of rules || []) {
    if (rule?.dimension === dimension && (rule.op === 'in' || rule.op === 'prefix' || !rule.op)) {
      for (const value of rule.values || []) (rule.op === 'prefix' ? prefixes : codes).add(String(value))
    } else if (rule) {
      others.push(rule)
    }
  }
  return { codes: [...codes], prefixes: [...prefixes], others }
}

// 编辑态拼回规则：空的一类不生成规则（空的 in 等于一行都看不到，不如不写）
export function buildRules({ codes = [], prefixes = [], others = [] } = {}, dimension = ORG_DIMENSION) {
  const clean = list => [...new Set(list.map(v => String(v).trim()).filter(Boolean))]
  const rules = []
  const inValues = clean(codes)
  const prefixValues = clean(prefixes)
  if (inValues.length) rules.push({ dimension, op: 'in', values: inValues })
  if (prefixValues.length) rules.push({ dimension, op: 'prefix', values: prefixValues })
  return [...rules, ...others]
}

export function groupPayload(form) {
  return {
    name: String(form.name || '').trim(),
    description: String(form.description || '').trim(),
    all_data: !!form.all_data,
    rules: stableRules(buildRules(form, form.dimension || ORG_DIMENSION)),
    member_ids: [...new Set(form.member_ids || [])],
  }
}

// 规则顺序不影响语义（同维度并集、跨维度交集）。排序后再比较，切换编辑维度时不会误判成「有未保存的修改」
export function stableRules(rules) {
  const key = rule => `${rule.dimension}|${rule.op || 'in'}|${[...(rule.values || [])].sort().join(',')}`
  return [...(rules || [])].sort((a, b) => key(a).localeCompare(key(b)))
}

// 切换编辑的维度：先把当前编辑态拼回完整规则，再按新维度拆开，
// 其他维度的规则（包括还没保存的修改）都留在 others 里，保存时一并带回去
export function switchDimension(form, dimension) {
  const rules = buildRules(form, form.dimension || ORG_DIMENSION)
  return { dimension, ...orgSelection(rules, dimension) }
}

// 一个组默认编辑哪条维度：跟着已有规则走，没有规则时用组织
export function primaryDimension(rules, fallback = ORG_DIMENSION) {
  return (rules || []).find(rule => rule?.dimension)?.dimension || fallback
}

// 列表里的一句话摘要，如「组织 3 个」「组织前缀 2 个」「全部数据」。同一维度的规则是并集用「或」，不同维度是交集用「且」
export function ruleSummary(group, labelOf = id => (id === ORG_DIMENSION ? '组织' : id)) {
  if (group?.all_data) return '全部数据'
  const byDimension = new Map()
  for (const rule of group?.rules || []) {
    if (!(rule.values || []).length) continue
    const label = labelOf(rule.dimension)
    const text = rule.op === 'prefix' ? `${label}前缀 ${rule.values.length} 个` : `${label} ${rule.values.length} 个`
    byDimension.set(rule.dimension, [...(byDimension.get(rule.dimension) || []), text])
  }
  const parts = [...byDimension.values()].map(list => list.join(' 或 '))
  return parts.length ? parts.join(' 且 ') : '未设置范围'
}

// 组内没有任何有取值的规则且没开全部数据 = 成员一行都看不到，界面要提醒
export function grantsNothing(group) {
  return !group?.all_data && !(group?.rules || []).some(rule => (rule.values || []).length)
}

export function matchesPrefix(value, prefixes) {
  const text = String(value ?? '')
  return (prefixes || []).some(prefix => prefix && text.startsWith(prefix))
}

// 前缀能覆盖到多少个已知编码、多少行，帮管理员确认前缀没写错
export function prefixCoverage(options, prefixes) {
  let count = 0
  let rows = 0
  let rowsKnown = false
  for (const option of options || []) {
    if (!matchesPrefix(option.value, prefixes)) continue
    count += 1
    if (typeof option.rows === 'number') {
      rows += option.rows
      rowsKnown = true
    }
  }
  return { count, rows: rowsKnown ? rows : null }
}

// 指定编码 + 前缀合起来覆盖了多少个已知编码、多少行（并集，不重复计）
export function orgCoverage(options, codes, prefixes) {
  const picked = new Set((codes || []).map(String))
  let count = 0
  let rows = 0
  let rowsKnown = false
  for (const option of options || []) {
    if (!picked.has(String(option.value)) && !matchesPrefix(option.value, prefixes)) continue
    count += 1
    if (typeof option.rows === 'number') {
      rows += option.rows
      rowsKnown = true
    }
  }
  return { count, rows: rowsKnown ? rows : null }
}

// 搜索框里的关键字能当前缀用时给出建议：至少匹配 2 个编码、且还没加过
export function prefixSuggestion(options, keyword, prefixes = []) {
  const prefix = String(keyword || '').trim()
  if (!prefix || prefixes.includes(prefix)) return null
  const coverage = prefixCoverage(options, [prefix])
  return coverage.count >= 2 ? { prefix, ...coverage } : null
}

export function filterOptions(options, keyword) {
  const q = String(keyword || '').trim().toLowerCase()
  if (!q) return options || []
  return (options || []).filter(option => String(option.value).toLowerCase().includes(q)
    || String(option.label || '').toLowerCase().includes(q))
}

// 后端单条规则的取值上限（RuleInput.values 的 max_length），超了会被拒
export const MAX_RULE_VALUES = 2000

// 全选：把当前筛选出的取值并入已选（去重保序）。已被前缀覆盖的跳过——前缀已经包含它们，
// 再勾一遍只会让规则里多出冗余取值。传进来的应是筛选后的完整列表，不只是渲染出来的那几百行。
export function selectAllValues(options, codes = [], prefixes = []) {
  const picked = new Set((codes || []).map(String))
  for (const option of options || []) {
    const value = String(option.value)
    if (!matchesPrefix(value, prefixes)) picked.add(value)
  }
  return [...picked]
}

// 打开一个还没选过取值的维度时默认全选：管理员只要取消勾选要排除的那几项。
// 已有选择（含前缀）原样保留，绝不悄悄扩大谁的范围；取值超过单条规则上限时不自动全选，
// 因为存不下，留空让管理员改用前缀或搜索。
export function defaultSelection(options, codes = [], prefixes = []) {
  if ((codes || []).length || (prefixes || []).length) return [...(codes || [])]
  const list = options || []
  if (!list.length || list.length > MAX_RULE_VALUES) return []
  return selectAllValues(list, [], [])
}

export function userLabel(user) {
  if (!user) return ''
  const name = user.display_name || user.username || user.id
  return user.display_name && user.username && user.display_name !== user.username ? `${name}（${user.username}）` : name
}

export function filterUsers(users, keyword) {
  const q = String(keyword || '').trim().toLowerCase()
  if (!q) return users || []
  return (users || []).filter(user => [user.display_name, user.username, roleLabel(user.role)]
    .some(text => String(text || '').toLowerCase().includes(q)))
}

export function groupsOfUser(groups, userId) {
  return (groups || []).filter(group => (group.member_ids || []).includes(userId))
}

// 与后端 scope_from_groups 一致：不受限角色 / 任一组全部数据 → all；有带取值规则的组 → restricted；否则 deny
export function userScopeStatus(user, groups) {
  if (!user) return 'deny'
  if (isUnrestrictedRole(user.role)) return 'all'
  const mine = groupsOfUser(groups, user.id)
  if (mine.some(group => group.all_data)) return 'all'
  return mine.some(group => !grantsNothing(group)) ? 'restricted' : 'deny'
}

// 某维度套不上、又没设为公开的语义模型：受限账号查这些会被拒绝
export function hiddenModels(dimensions, dimension = ORG_DIMENSION) {
  const target = (dimensions || []).find(item => item.id === dimension)
  return (target?.uncovered_models || []).filter(model => !model.public)
}

// 没有该维度、已设为公开的语义模型：所有账号都看全量，不按范围过滤
export function publicModels(dimensions, dimension = ORG_DIMENSION) {
  const target = (dimensions || []).find(item => item.id === dimension)
  return (target?.uncovered_models || []).filter(model => model.public)
}

export function formatRows(rows) {
  return typeof rows === 'number' ? rows.toLocaleString('zh-CN') : ''
}
