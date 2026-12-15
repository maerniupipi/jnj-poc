<script setup>
import { computed, nextTick, onMounted, reactive, ref } from 'vue'
import { onBeforeRouteLeave, useRoute, useRouter } from 'vue-router'
import { api } from '../api/backend.js'
import { formatDate, showToast } from '../store.js'
import {
  ORG_DIMENSION, MAX_RULE_VALUES, defaultSelection, filterOptions, filterUsers, formatRows, grantsNothing, groupPayload,
  groupsOfUser, hiddenModels, isUnrestrictedRole, matchesPrefix, orgCoverage, orgSelection, prefixCoverage,
  prefixSuggestion, primaryDimension, publicModels, roleLabel, ruleSummary, scopeModeLabel, selectAllValues, splitCodes,
  switchDimension, userScopeStatus,
} from '../utils/dataPermission.js'

// 选项列表最多渲染这么多行，组织编码可能上千个，全画出来滚动会卡；靠搜索缩小
const OPTION_RENDER_LIMIT = 300

const route = useRoute()
const router = useRouter()

const tab = ref(route.query.tab === 'users' ? 'users' : 'groups')
const loading = ref(true)
const groups = ref([])
const users = ref([])
const dimensions = ref([])
const options = ref([])
const optionsNote = ref('')
const optionsLabel = ref('')
const optionsLoading = ref(false)

// ---------------------------------------------------------------- 权限组编辑
const selectedId = ref('')
const form = reactive(emptyForm())
const baseline = ref('')
const saving = ref(false)
const deleting = ref(false)
const formError = ref('')
const nameInput = ref(null)

const optionSearch = ref('')
const onlyPicked = ref(false)
const memberSearch = ref('')
const prefixInput = ref('')

function emptyForm() {
  return { id: '', isNew: false, name: '', description: '', all_data: false, dimension: ORG_DIMENSION, codes: [], prefixes: [], others: [], member_ids: [], updated_at: '' }
}

const editing = computed(() => !!form.id || form.isNew)
const current = computed(() => groups.value.find(g => g.id === selectedId.value) || null)
const dirty = computed(() => editing.value && JSON.stringify(groupPayload(form)) !== baseline.value)
const userById = computed(() => Object.fromEntries(users.value.map(u => [u.id, u])))
const dimensionLabel = computed(() => dimensions.value.find(d => d.id === form.dimension)?.label || optionsLabel.value || '组织')
const labelOf = id => dimensions.value.find(d => d.id === id)?.label || (id === form.dimension ? dimensionLabel.value : id)
const optionByValue = computed(() => Object.fromEntries(options.value.map(o => [String(o.value), o])))
const hidden = computed(() => hiddenModels(dimensions.value, form.dimension))
const shared = computed(() => publicModels(dimensions.value, form.dimension))

const isPicked = value => form.codes.includes(String(value)) || matchesPrefix(value, form.prefixes)
const filteredOptions = computed(() => {
  const list = filterOptions(options.value, optionSearch.value)
  return onlyPicked.value ? list.filter(o => isPicked(o.value)) : list
})
const shownOptions = computed(() => filteredOptions.value.slice(0, OPTION_RENDER_LIMIT))
const coverage = computed(() => orgCoverage(options.value, form.codes, form.prefixes))
const suggestion = computed(() => prefixSuggestion(options.value, optionSearch.value, form.prefixes))
const formGrantsNothing = computed(() => grantsNothing(groupPayload(form)))
const prefixCount = prefix => prefixCoverage(options.value, [prefix]).count
// 列表里标出是哪个前缀覆盖了这个编码，管理员才知道要删哪个标签
const coveringPrefix = value => form.prefixes.find(p => String(value).startsWith(p)) || ''
// 全选按筛选后的完整列表算，不只是渲染出来的前几百行
const unpickedCount = computed(() => filteredOptions.value.filter(o => !isPicked(o.value)).length)
const hasSelection = computed(() => form.codes.length > 0 || form.prefixes.length > 0)
const allSelected = computed(() => options.value.length > 0 && options.value.every(o => isPicked(o.value)))

function selectAll() {
  const next = selectAllValues(filteredOptions.value, form.codes, form.prefixes)
  if (next.length > MAX_RULE_VALUES) {
    showToast(`一条规则最多 ${MAX_RULE_VALUES} 个取值，请改用前缀整批添加，或先搜索缩小范围`)
    return
  }
  form.codes = next
}

function clearSelection() {
  form.codes.splice(0)
  form.prefixes.splice(0)
}

// 成员候选只列受数据权限约束的启用账号；管理员类不受限，列出来只会让人误以为要加
const memberCandidates = computed(() => {
  const list = filterUsers(
    users.value.filter(u => u.is_active !== false && !isUnrestrictedRole(u.role)),
    memberSearch.value,
  )
  // 已选的排前面，改成员时一眼能看到现状
  return [...list].sort((a, b) => Number(form.member_ids.includes(b.id)) - Number(form.member_ids.includes(a.id)))
})
const unknownMembers = computed(() => form.member_ids.filter(id => !userById.value[id]))

// ---------------------------------------------------------------- 按账号
const userFilter = ref('any')
const userSearch = ref('')
const scopeUserId = ref('')
const scopeResult = ref(null)
const scopeLoading = ref(false)
const scopeError = ref('')
const joinGroupId = ref('')
const membershipBusy = ref(false)

const activeUsers = computed(() => users.value.filter(u => u.is_active !== false))
const statusOf = computed(() => Object.fromEntries(activeUsers.value.map(u => [u.id, userScopeStatus(u, groups.value)])))
const statusCounts = computed(() => {
  const counts = { all: 0, restricted: 0, deny: 0 }
  for (const status of Object.values(statusOf.value)) counts[status] += 1
  return counts
})
const userCandidates = computed(() => {
  const list = filterUsers(activeUsers.value, userSearch.value)
  return userFilter.value === 'any' ? list : list.filter(u => statusOf.value[u.id] === userFilter.value)
})
const scopeUser = computed(() => userById.value[scopeUserId.value] || null)
const scopeUserGroups = computed(() => groupsOfUser(groups.value, scopeUserId.value))
const joinableGroups = computed(() => groups.value.filter(g => !(g.member_ids || []).includes(scopeUserId.value)))

// ---------------------------------------------------------------- 读取
async function loadAll() {
  loading.value = true
  // 各接口互不依赖，单个失败不影响其他部分可用
  const [groupRes, userRes, dimRes] = await Promise.allSettled([
    api.dataPermissionGroups(), api.users(), api.dataPermissionDimensions(),
  ])
  if (groupRes.status === 'fulfilled') groups.value = groupRes.value.items || []
  else showToast('权限组加载失败：' + groupRes.reason.message)
  if (userRes.status === 'fulfilled') users.value = userRes.value.items || []
  else showToast('账号列表加载失败：' + userRes.reason.message)
  if (dimRes.status === 'fulfilled') dimensions.value = dimRes.value.items || []
  loading.value = false
  // 取值列表跟着选中组的维度走，resetForm 会去读
  if (groups.value.length) selectGroup(groups.value[0].id, { force: true })
  else loadOptions(form.dimension)
  const wanted = String(route.query.user || '')
  if (wanted && userById.value[wanted]) {
    tab.value = 'users'
    loadScope(wanted)
  }
}

async function reloadGroups(selectId) {
  groups.value = (await api.dataPermissionGroups()).items || []
  if (selectId && groups.value.some(g => g.id === selectId)) selectGroup(selectId, { force: true })
  else if (groups.value.length) selectGroup(groups.value[0].id, { force: true })
  else resetForm(null)
}

function resetForm(group, { isNew = false } = {}) {
  Object.assign(form, emptyForm())
  formError.value = ''
  optionSearch.value = ''
  onlyPicked.value = false
  memberSearch.value = ''
  prefixInput.value = ''
  if (group) {
    const dimension = primaryDimension(group.rules)
    Object.assign(form, {
      id: group.id,
      name: group.name,
      description: group.description || '',
      all_data: !!group.all_data,
      dimension,
      ...orgSelection(group.rules, dimension),
      member_ids: [...(group.member_ids || [])],
      updated_at: group.updated_at || '',
    })
  }
  form.isNew = isNew
  baseline.value = group || isNew ? JSON.stringify(groupPayload(form)) : ''
  loadOptions(form.dimension)
}

// 取值列表按维度读；连切两个维度时，晚到的旧结果不能覆盖新选择
let optionsTicket = 0
async function loadOptions(dimension) {
  const ticket = ++optionsTicket
  optionsLoading.value = true
  try {
    const result = await api.dataPermissionOptions(dimension)
    if (ticket !== optionsTicket) return
    options.value = result.items || []
    optionsNote.value = result.note || ''
    optionsLabel.value = result.dimension?.label || ''
    // 这个维度还没选过取值 → 默认全选，管理员只需取消勾选要排除的项
    form.codes = defaultSelection(options.value, form.codes, form.prefixes)
  } catch (error) {
    if (ticket !== optionsTicket) return
    options.value = []
    optionsLabel.value = ''
    optionsNote.value = `读取${dimensionLabel.value}取值失败：` + error.message
  } finally {
    if (ticket === optionsTicket) optionsLoading.value = false
  }
}

// 换维度编辑：已填的其他维度规则不丢，切回去还在
function changeDimension(dimension) {
  if (!dimension || dimension === form.dimension) return
  Object.assign(form, switchDimension(form, dimension))
  optionSearch.value = ''
  onlyPicked.value = false
  prefixInput.value = ''
  loadOptions(dimension)
}

function confirmDiscard() {
  return !dirty.value || window.confirm('当前权限组有未保存的修改，放弃这些修改？')
}

function selectGroup(id, { force = false } = {}) {
  if (!force && id === selectedId.value && !form.isNew) return
  if (!force && !confirmDiscard()) return
  selectedId.value = id
  resetForm(groups.value.find(g => g.id === id) || null)
}

function syncQuery() {
  const query = tab.value === 'users'
    ? { tab: 'users', ...(scopeUserId.value ? { user: scopeUserId.value } : {}) }
    : {}
  router.replace({ query }).catch(() => {})
}

function selectTab(key) {
  if (key === tab.value) return
  // 离开权限组页签时不留半截修改：账号页签里改成员会重新读取权限组，未保存的内容会被冲掉
  if (tab.value === 'groups' && !confirmDiscard()) return
  if (tab.value === 'groups') {
    if (form.isNew) reloadGroups(selectedId.value)
    else if (dirty.value || form.id) resetForm(current.value)
  }
  tab.value = key
  if (key === 'users' && scopeUserId.value) loadScope(scopeUserId.value)
  syncQuery()
}

// 新建只在本地开一张空表单，保存时才真正创建；中途放弃不留空组
function openCreate() {
  if (form.isNew) { nameInput.value?.focus(); return }
  if (!confirmDiscard()) return
  selectedId.value = ''
  resetForm(null, { isNew: true })
  nextTick(() => nameInput.value?.focus())
}

function discard() {
  if (form.isNew) {
    if (!confirmDiscard()) return
    if (groups.value.length) selectGroup(groups.value[0].id, { force: true })
    else resetForm(null)
    return
  }
  resetForm(current.value)
}

async function save() {
  if (!editing.value || saving.value) return
  const body = groupPayload(form)
  if (!body.name) { formError.value = '请填写名称'; nameInput.value?.focus(); return }
  if (groups.value.some(g => g.name === body.name && g.id !== form.id)) {
    formError.value = `已有同名权限组「${body.name}」`
    return
  }
  saving.value = true
  formError.value = ''
  try {
    if (form.isNew) {
      const result = await api.createDataPermissionGroup(body)
      await reloadGroups(result.item.id)
      showToast(`已创建权限组「${body.name}」`)
    } else {
      await api.updateDataPermissionGroup(form.id, body)
      await reloadGroups(form.id)
      showToast('已保存')
    }
  } catch (error) {
    formError.value = error.message
  } finally {
    saving.value = false
  }
}

async function removeGroup() {
  if (!form.id || deleting.value) return
  const count = current.value?.member_ids?.length || 0
  const warn = count ? `\n\n组内 ${count} 个账号将失去本组授予的数据范围；没有其他组的普通账号将看不到业务数据。` : ''
  if (!window.confirm(`删除权限组「${current.value?.name || form.name}」？${warn}`)) return
  deleting.value = true
  try {
    await api.deleteDataPermissionGroup(form.id)
    showToast('权限组已删除')
    baseline.value = JSON.stringify(groupPayload(form))
    await reloadGroups('')
  } catch (error) {
    formError.value = '删除失败：' + error.message
  } finally {
    deleting.value = false
  }
}

function toggleIn(list, value) {
  const index = list.indexOf(value)
  if (index >= 0) list.splice(index, 1)
  else list.push(value)
}

function addPrefix(prefix) {
  if (prefix && !form.prefixes.includes(prefix)) form.prefixes.push(prefix)
}

function addSuggestedPrefix() {
  if (!suggestion.value) return
  addPrefix(suggestion.value.prefix)
  optionSearch.value = ''
}

// 搜索框回车：能当前缀就按前缀加；只剩一个结果就直接勾上
function onSearchEnter() {
  if (suggestion.value) { addSuggestedPrefix(); return }
  const only = filteredOptions.value.length === 1 ? filteredOptions.value[0] : null
  if (only && !matchesPrefix(only.value, form.prefixes)) {
    toggleIn(form.codes, String(only.value))
    optionSearch.value = ''
  }
}

function addManualPrefixes() {
  for (const prefix of splitCodes(prefixInput.value)) addPrefix(prefix)
  prefixInput.value = ''
}

function setManualCodes(text) {
  form.codes = splitCodes(text)
}

// ---------------------------------------------------------------- 按账号：查看与调整所属组
async function loadScope(userId) {
  // 换了账号先清掉上一个人的结果，免得读取期间看到的是别人的范围
  if (userId !== scopeUserId.value) {
    scopeResult.value = null
    joinGroupId.value = ''
  }
  scopeUserId.value = userId
  scopeError.value = ''
  syncQuery()
  if (!userId) { scopeResult.value = null; return }
  scopeLoading.value = true
  try {
    const result = await api.userDataScope(userId)
    // 连点两个账号时，晚到的旧结果不能覆盖新选择
    if (scopeUserId.value === userId) scopeResult.value = result
  } catch (error) {
    if (scopeUserId.value === userId) {
      scopeResult.value = null
      scopeError.value = error.message
    }
  } finally {
    if (scopeUserId.value === userId) scopeLoading.value = false
  }
}

async function changeMembership(group, join) {
  const userId = scopeUserId.value
  if (!group || !userId || membershipBusy.value) return
  const memberIds = join
    ? [...new Set([...(group.member_ids || []), userId])]
    : (group.member_ids || []).filter(id => id !== userId)
  membershipBusy.value = true
  try {
    await api.updateDataPermissionGroup(group.id, {
      name: group.name,
      description: group.description || '',
      all_data: !!group.all_data,
      rules: group.rules || [],
      member_ids: memberIds,
    })
    joinGroupId.value = ''
    await reloadGroups(selectedId.value)
    await loadScope(userId)
    showToast(join ? `已加入「${group.name}」` : `已移出「${group.name}」`)
  } catch (error) {
    showToast((join ? '加入失败：' : '移出失败：') + error.message)
  } finally {
    membershipBusy.value = false
  }
}

function openGroup(id) {
  tab.value = 'groups'
  selectGroup(id, { force: true })
  syncQuery()
}

function memberCount(group) {
  return (group.member_ids || []).length
}

onBeforeRouteLeave(() => confirmDiscard())
onMounted(loadAll)
</script>

<template>
  <div class="page-shell wide-page">
    <div class="dp-page">
      <header class="page-head">
        <div>
          <div class="eyebrow">权限</div>
          <h1>数据权限</h1>
          <p>按组织、BU、省份等维度限定普通账号能看到的业务数据：把账号加入权限组，账号能看到所属各组范围的合集。没加入任何组的普通账号看不到业务数据；管理员和数据源管理员不受限。</p>
        </div>
      </header>

      <nav class="dp-tabs" aria-label="数据权限分区">
        <button type="button" :aria-pressed="tab === 'groups'" @click="selectTab('groups')">权限组 <small>{{ groups.length }}</small></button>
        <button type="button" :aria-pressed="tab === 'users'" @click="selectTab('users')">
          按账号 <small v-if="statusCounts.deny" class="warn" title="没有数据权限的账号">{{ statusCounts.deny }} 个无权限</small>
        </button>
      </nav>

      <div v-if="loading" class="loading-state compact">正在读取…</div>

      <!-- ============================== 权限组 ============================== -->
      <div v-else-if="tab === 'groups'" class="dp-layout">
        <nav class="dp-index" aria-label="权限组列表">
          <button class="btn-p dp-new-btn" type="button" @click="openCreate">＋ 新建权限组</button>
          <div class="dp-index-list">
            <button v-if="form.isNew" type="button" class="dp-item chosen" @click="nameInput?.focus()">
              <span class="dp-item-main"><b>{{ form.name.trim() || '新权限组' }}</b><small>未保存</small></span>
            </button>
            <button v-for="g in groups" :key="g.id" type="button" class="dp-item" :class="{ chosen: !form.isNew && g.id === selectedId }" @click="selectGroup(g.id)">
              <span class="dp-item-main">
                <b><i v-if="grantsNothing(g)" class="dp-flag" title="未设置范围，成员看不到业务数据"></i>{{ g.name }}</b>
                <small>{{ memberCount(g) }} 人 · {{ ruleSummary(g, labelOf) }}</small>
              </span>
              <span v-if="g.all_data" class="dp-tag all">全部数据</span>
            </button>
            <div v-if="!groups.length && !form.isNew" class="dp-empty-guide">
              <b>还没有权限组</b>
              <span>一个权限组 = 一块数据范围 + 一批账号。比如「华东区经理」：范围选华东各辖区，成员选华东的经理。</span>
            </div>
          </div>
        </nav>

        <section class="dp-content">
          <div v-if="!editing" class="dp-empty-guide center">
            <b>选择左侧的权限组，或新建一个</b>
          </div>

          <form v-else class="dp-form" @submit.prevent="save">
            <header class="dp-form-head">
              <div class="dp-title-fields">
                <input ref="nameInput" v-model="form.name" class="dp-title-input" maxlength="128" placeholder="权限组名称，如「华东区经理」" aria-label="权限组名称" @input="formError = ''" />
                <input v-model="form.description" class="dp-desc-input" maxlength="1000" placeholder="添加说明（可选）" aria-label="说明" />
              </div>
              <div class="dp-head-side">
                <small v-if="form.updated_at" class="muted">更新于 {{ formatDate(form.updated_at) }}</small>
                <button v-if="!form.isNew" class="btn-text danger" type="button" :disabled="deleting" @click="removeGroup">{{ deleting ? '删除中…' : '删除' }}</button>
              </div>
            </header>

            <!-- 数据范围 -->
            <section class="dp-sec">
              <h3>① 能看哪些数据</h3>
              <div class="dp-seg" role="radiogroup" aria-label="数据范围">
                <button type="button" role="radio" :aria-checked="!form.all_data" @click="form.all_data = false">按{{ dimensionLabel }}限定</button>
                <button type="button" role="radio" :aria-checked="form.all_data" @click="form.all_data = true">全部数据</button>
              </div>

              <p v-if="form.all_data" class="dp-note">本组成员能看到所有{{ dimensionLabel }}的业务数据，和管理员的数据视野相同。</p>

              <template v-else>
                <label class="field"><span>按哪个维度限定 <em>同一组内不同维度需同时满足</em></span>
                  <select class="dp-input" :value="form.dimension" aria-label="权限维度" @change="changeDimension($event.target.value)">
                    <option v-for="d in dimensions" :key="d.id" :value="d.id">{{ d.label }}（可过滤 {{ d.models.length }} 类数据）</option>
                    <option v-if="!dimensions.length" :value="form.dimension">{{ dimensionLabel }}</option>
                  </select>
                </label>
                <!-- 已选摘要 -->
                <div class="dp-picked" :class="{ empty: formGrantsNothing }">
                  <div class="dp-picked-head">
                    <b v-if="formGrantsNothing">还没选{{ dimensionLabel }}，成员看不到任何业务数据</b>
                    <b v-else-if="options.length">已覆盖 {{ coverage.count }} 个{{ dimensionLabel }}<template v-if="coverage.rows !== null"> · {{ formatRows(coverage.rows) }} 行数据</template></b>
                    <b v-else>已选 {{ form.codes.length + form.prefixes.length }} 项</b>
                    <button v-if="!formGrantsNothing" class="btn-text" type="button" @click="clearSelection">清空</button>
                  </div>
                  <div v-if="!formGrantsNothing" class="dp-chips">
                    <span v-for="p in form.prefixes" :key="'p:' + p" class="dp-chip prefix" :title="`所有以 ${p} 开头的${dimensionLabel}，包括以后新增的`">
                      <span class="mono">{{ p }}*</span><small v-if="options.length">{{ prefixCount(p) }} 个</small>
                      <button type="button" :aria-label="`移除前缀 ${p}`" @click="toggleIn(form.prefixes, p)">×</button>
                    </span>
                    <span v-for="code in form.codes" :key="'c:' + code" class="dp-chip" :class="{ unknown: options.length && !optionByValue[code] }" :title="options.length && !optionByValue[code] ? '业务库里没有这个取值' : ''">
                      <span class="mono">{{ code }}</span>
                      <button type="button" :aria-label="`移除 ${code}`" @click="toggleIn(form.codes, code)">×</button>
                    </span>
                  </div>
                </div>

                <!-- 选择器：读得到业务库取值时 -->
                <p v-if="optionsLoading" class="dp-note" role="status">正在读取{{ dimensionLabel }}的取值…</p>
                <div v-else-if="options.length" class="dp-picker">
                  <div class="dp-picker-bar">
                    <input v-model="optionSearch" class="dp-input mono" type="search" :placeholder="`搜索${dimensionLabel}（编码或名称）；输入开头可整批添加`" :aria-label="`搜索${dimensionLabel}取值`" @keydown.enter.prevent="onSearchEnter" />
                    <label class="dp-only"><input v-model="onlyPicked" type="checkbox" />只看已选</label>
                    <button class="btn-g" type="button" :disabled="!unpickedCount" :title="`选中当前筛选出的全部 ${filteredOptions.length} 个取值，不止列表里显示的那些`" @click="selectAll">{{ optionSearch.trim() ? '全选筛选结果' : '全选' }}{{ unpickedCount ? `（${unpickedCount}）` : '' }}</button>
                    <button class="btn-text" type="button" :disabled="!hasSelection" @click="clearSelection">清空</button>
                  </div>
                  <p v-if="allSelected" class="dp-note">已全选 {{ options.length }} 个{{ dimensionLabel }}，本组成员能看到该维度的全部数据；<b>取消勾选即为排除</b>。业务库以后新增的取值不会自动包含，需要回来补勾。</p>
                  <div v-if="suggestion" class="dp-suggest">
                    <span>以 <b class="mono">{{ suggestion.prefix }}</b> 开头的有 {{ suggestion.count }} 个{{ dimensionLabel }}<template v-if="suggestion.rows !== null">（{{ formatRows(suggestion.rows) }} 行）</template>，整批添加后以后新增的下级也自动包含</span>
                    <button class="btn-g" type="button" @click="addSuggestedPrefix">整批添加</button>
                  </div>
                  <div class="dp-pick-list" role="group" :aria-label="`${dimensionLabel}取值`">
                    <label v-for="o in shownOptions" :key="o.value" class="dp-pick" :class="{ covered: matchesPrefix(o.value, form.prefixes) }" :title="matchesPrefix(o.value, form.prefixes) ? `已由前缀 ${coveringPrefix(o.value)}* 包含；要去掉请删除上方的前缀标签` : ''">
                      <input
                        type="checkbox"
                        :checked="isPicked(o.value)"
                        :disabled="matchesPrefix(o.value, form.prefixes)"
                        @change="toggleIn(form.codes, String(o.value))"
                      />
                      <span class="mono">{{ o.value }}</span>
                      <span v-if="o.label" class="dp-pick-label">{{ o.label }}</span>
                      <small v-if="o.rows !== null && o.rows !== undefined">{{ formatRows(o.rows) }} 行</small>
                    </label>
                    <p v-if="!shownOptions.length" class="muted dp-empty-line">{{ onlyPicked ? '还没有选中的取值' : '没有匹配的取值' }}</p>
                    <p v-else-if="filteredOptions.length > shownOptions.length" class="muted dp-empty-line">还有 {{ filteredOptions.length - shownOptions.length }} 个未显示，输入关键字缩小范围</p>
                  </div>
                </div>

                <!-- 读不到业务库取值时：手填 -->
                <div v-else class="dp-manual">
                  <p class="dp-note">{{ optionsNote || `暂时读不到${dimensionLabel}取值` }}。可以直接填写。</p>
                  <label class="field"><span>指定{{ dimensionLabel }}取值 <em>逗号或换行分隔</em></span>
                    <textarea :value="form.codes.join(', ')" rows="2" class="mono" placeholder="例如：A01, A02" @change="setManualCodes($event.target.value)"></textarea>
                  </label>
                  <div class="dp-prefix-row">
                    <input v-model="prefixInput" class="dp-input mono" placeholder="按编码开头整批添加，如 A0" aria-label="编码前缀" @keydown.enter.prevent="addManualPrefixes" />
                    <button class="btn-g" type="button" :disabled="!prefixInput.trim()" @click="addManualPrefixes">添加</button>
                  </div>
                </div>

                <p v-if="form.others.length" class="dp-note">本组另有 {{ form.others.length }} 条其他维度的规则（{{ form.others.map(r => labelOf(r.dimension)).join('、') }}），需要同时满足；把上方维度切到对应项即可编辑，不切则原样保留。</p>

                <details v-if="hidden.length" class="dp-hidden">
                  <summary>另有 {{ hidden.length }} 类数据本组成员看不到 <span>（没有{{ dimensionLabel }}信息，无法按{{ dimensionLabel }}过滤）</span></summary>
                  <p>{{ hidden.map(m => m.label || m.id).join('、') }}</p>
                  <small>如需开放给所有人，在<router-link :to="{ name: 'admin-semantic' }">语义层</router-link>里把对应模型设为「公开数据」。</small>
                </details>
                <details v-if="shared.length" class="dp-shared">
                  <summary>另有 {{ shared.length }} 类公开数据，所有账号都能查到全量 <span>（没有{{ dimensionLabel }}信息，不按范围过滤）</span></summary>
                  <p>{{ shared.map(m => m.label || m.id).join('、') }}</p>
                  <small>要收回，在<router-link :to="{ name: 'admin-semantic' }">语义层</router-link>里取消对应模型的「公开数据」。</small>
                </details>
              </template>
            </section>

            <!-- 成员 -->
            <section class="dp-sec">
              <h3>② 哪些账号 <em>{{ form.member_ids.length }} 人</em></h3>
              <div v-if="form.member_ids.length" class="dp-chips">
                <span v-for="id in form.member_ids" :key="id" class="dp-chip person" :class="{ unknown: !userById[id] }">
                  <span>{{ userById[id] ? (userById[id].display_name || userById[id].username) : '已删除的账号' }}</span>
                  <small v-if="userById[id] && isUnrestrictedRole(userById[id].role)" title="该账号的角色本来就不受数据权限限制">不受限</small>
                  <small v-else-if="userById[id]?.is_active === false">已停用</small>
                  <button type="button" :aria-label="`移出 ${userById[id]?.username || id}`" @click="toggleIn(form.member_ids, id)">×</button>
                </span>
                <button v-if="unknownMembers.length" class="btn-text" type="button" @click="form.member_ids = form.member_ids.filter(id => userById[id])">移除已删除的账号</button>
              </div>
              <input v-model="memberSearch" class="dp-input" type="search" placeholder="搜索姓名或账号，勾选加入" aria-label="搜索账号" />
              <div class="dp-pick-list members" role="group" aria-label="可加入的账号">
                <label v-for="u in memberCandidates" :key="u.id" class="dp-pick">
                  <input type="checkbox" :checked="form.member_ids.includes(u.id)" @change="toggleIn(form.member_ids, u.id)" />
                  <span>{{ u.display_name || u.username }}</span>
                  <code v-if="u.display_name && u.display_name !== u.username">{{ u.username }}</code>
                  <span class="dp-pick-label">{{ roleLabel(u.role) }}</span>
                </label>
                <p v-if="!memberCandidates.length" class="muted dp-empty-line">{{ memberSearch ? '没有匹配的账号' : '还没有普通账号，先到「账号管理」添加' }}</p>
              </div>
              <p class="muted dp-hint">只列出受数据权限约束的账号；管理员、数据源管理员本来就能看全部数据，不需要加入。</p>
            </section>

            <div class="dp-savebar" :class="{ dirty }">
              <p v-if="formError" class="dp-error-text" role="alert">{{ formError }}</p>
              <span v-else class="muted">{{ form.isNew ? '填好名称、范围和成员后创建' : dirty ? '有未保存的修改' : '已保存 · 成员下一次提问按新范围取数' }}</span>
              <div class="dp-savebar-actions">
                <button class="btn-g" type="button" :disabled="saving || (!dirty && !form.isNew)" @click="discard">{{ form.isNew ? '取消' : '放弃修改' }}</button>
                <button class="btn-p" type="submit" :disabled="saving || (!dirty && !form.isNew)">{{ saving ? '正在保存…' : form.isNew ? '创建权限组' : '保存' }}</button>
              </div>
            </div>
          </form>
        </section>
      </div>

      <!-- ============================== 按账号 ============================== -->
      <div v-else class="dp-layout">
        <nav class="dp-index" aria-label="账号列表">
          <input v-model="userSearch" class="dp-input" type="search" placeholder="搜索姓名、账号或角色" aria-label="搜索账号" />
          <div class="dp-filter" role="radiogroup" aria-label="按权限状态筛选">
            <button type="button" role="radio" :aria-checked="userFilter === 'any'" @click="userFilter = 'any'">全部 {{ activeUsers.length }}</button>
            <button type="button" role="radio" class="deny" :aria-checked="userFilter === 'deny'" @click="userFilter = 'deny'">无权限 {{ statusCounts.deny }}</button>
            <button type="button" role="radio" :aria-checked="userFilter === 'restricted'" @click="userFilter = 'restricted'">受限 {{ statusCounts.restricted }}</button>
            <button type="button" role="radio" :aria-checked="userFilter === 'all'" @click="userFilter = 'all'">不受限 {{ statusCounts.all }}</button>
          </div>
          <div class="dp-index-list">
            <button v-for="u in userCandidates" :key="u.id" type="button" class="dp-item" :class="{ chosen: u.id === scopeUserId }" @click="loadScope(u.id)">
              <span class="dp-item-main"><b>{{ u.display_name || u.username }}</b><small>{{ u.username }} · {{ roleLabel(u.role) }}</small></span>
              <span :class="['dp-mode-badge', 'sm', statusOf[u.id]]">{{ scopeModeLabel(statusOf[u.id]) }}</span>
            </button>
            <p v-if="!userCandidates.length" class="muted dp-empty-line">没有符合条件的账号</p>
          </div>
        </nav>

        <section class="dp-content">
          <div v-if="!scopeUser" class="dp-empty-guide center">
            <b>选择左侧的账号</b>
            <span>查看它能看到哪些数据，并直接调整它所在的权限组。</span>
          </div>
          <div v-else class="dp-scope">
            <header class="dp-form-head">
              <div>
                <h2>{{ scopeUser.display_name || scopeUser.username }}</h2>
                <small class="muted">{{ scopeUser.username }} · {{ roleLabel(scopeUser.role) }}</small>
              </div>
              <span :class="['dp-mode-badge', statusOf[scopeUser.id]]">{{ scopeModeLabel(statusOf[scopeUser.id]) }}</span>
            </header>

            <template v-if="isUnrestrictedRole(scopeUser.role)">
              <p class="dp-note">{{ roleLabel(scopeUser.role) }}不受数据权限限制，能看到全部业务数据。若要限制它，先到<router-link :to="{ name: 'users' }">账号管理</router-link>把角色改为「普通用户」，再在这里加入权限组。</p>
            </template>

            <template v-else>
              <section class="dp-sec">
                <h3>能看到</h3>
                <p v-if="scopeLoading && !scopeResult" class="muted" role="status">正在读取…</p>
                <p v-else-if="scopeError" class="dp-error-text" role="alert">{{ scopeError }}</p>
                <p v-else-if="statusOf[scopeUser.id] === 'deny'" class="dp-warn">看不到任何业务数据。{{ scopeUserGroups.length ? '所在的组都还没设置范围。' : '把它加入一个权限组即可。' }}</p>
                <p v-else class="dp-scope-desc">{{ scopeResult?.scope?.mode === 'all' ? '全部业务数据' : scopeResult?.scope?.description || '—' }}</p>
                <p v-if="statusOf[scopeUser.id] === 'restricted' && hidden.length" class="muted dp-hint">另外 {{ hidden.map(m => m.label || m.id).join('、') }} 没有{{ dimensionLabel }}信息，该账号查不到。</p>
              </section>

              <section class="dp-sec">
                <h3>所在权限组 <em>{{ scopeUserGroups.length }} 个，能看到的是各组的合集</em></h3>
                <ul v-if="scopeUserGroups.length" class="dp-membership">
                  <li v-for="g in scopeUserGroups" :key="g.id">
                    <button type="button" class="dp-link" @click="openGroup(g.id)">{{ g.name }}</button>
                    <small>{{ ruleSummary(g, labelOf) }}</small>
                    <button class="btn-text danger" type="button" :disabled="membershipBusy" @click="changeMembership(g, false)">移出</button>
                  </li>
                </ul>
                <div class="dp-join">
                  <select v-model="joinGroupId" :disabled="!joinableGroups.length || membershipBusy" aria-label="选择要加入的权限组">
                    <option value="">{{ joinableGroups.length ? '选择要加入的权限组…' : groups.length ? '已在所有权限组中' : '还没有权限组' }}</option>
                    <option v-for="g in joinableGroups" :key="g.id" :value="g.id">{{ g.name }}（{{ ruleSummary(g, labelOf) }}）</option>
                  </select>
                  <button class="btn-p" type="button" :disabled="!joinGroupId || membershipBusy" @click="changeMembership(groups.find(g => g.id === joinGroupId), true)">{{ membershipBusy ? '处理中…' : '加入' }}</button>
                </div>
                <p class="muted dp-hint">调整立即生效，该账号下一次提问按新范围取数。</p>
              </section>
            </template>
          </div>
        </section>
      </div>
    </div>
  </div>
</template>

<style scoped>
.dp-page { margin: 0 auto; max-width: 1120px; }
.muted { color: var(--ink-2); font-size: 13px; }
.mono { font-family: var(--mono-font); font-size: 12.5px; }
/* 全局 .field input 会把复选框撑成整行宽，页面内统一改回原生大小 */
.dp-page input[type=checkbox] { width: 16px; height: 16px; flex: none; margin: 0; padding: 0; accent-color: var(--accent); }

.dp-tabs { display: flex; gap: 4px; border-bottom: 1px solid var(--line); margin-bottom: 14px; }
.dp-tabs button { border: 0; border-bottom: 2px solid transparent; background: none; padding: 9px 14px; font-size: 14px; color: var(--ink-2); display: inline-flex; align-items: center; gap: 6px; }
.dp-tabs button small { font-size: 11.5px; background: #f2f4f7; color: var(--ink-2); border-radius: 999px; padding: 0 7px; }
.dp-tabs button small.warn { background: #f8e5e5; color: var(--danger); }
.dp-tabs button[aria-pressed=true] { color: var(--accent); border-color: var(--accent); font-weight: 650; }
.dp-tabs button[aria-pressed=true] small:not(.warn) { background: var(--accent-soft); color: var(--accent); }

.dp-layout { display: grid; grid-template-columns: minmax(240px, 290px) minmax(0, 1fr); gap: 16px; align-items: start; }
.dp-index { background: var(--surface, #fff); border: 1px solid var(--line); border-radius: 12px; padding: 12px; display: flex; flex-direction: column; gap: 8px; position: sticky; top: 0; max-height: calc(100dvh - 160px); }
.dp-new-btn { width: 100%; }
.dp-index-list { flex: 1; overflow: auto; min-height: 0; margin: 0 -4px; padding: 0 4px; }
.dp-item { display: flex; align-items: center; justify-content: space-between; gap: 8px; width: 100%; border: 0; background: transparent; text-align: left; padding: 7px 9px; border-radius: 7px; }
.dp-item:hover { background: #f6f7f9; }
.dp-item.chosen { background: var(--accent-soft); }
.dp-item.chosen .dp-item-main b { color: var(--accent); }
.dp-item-main { display: grid; min-width: 0; }
.dp-item-main b { font-size: 13px; font-weight: 600; overflow-wrap: anywhere; }
.dp-item-main small { font-size: 11px; color: var(--ink-3); overflow-wrap: anywhere; }
.dp-flag { display: inline-block; width: 6px; height: 6px; border-radius: 50%; background: var(--warning); margin-right: 6px; vertical-align: middle; }
.dp-empty-line { padding: 8px 9px; margin: 0; font-size: 12.5px; }
.dp-empty-guide { display: grid; gap: 6px; padding: 14px 10px; font-size: 12.5px; color: var(--ink-2); line-height: 1.6; }
.dp-empty-guide b { color: var(--ink); font-size: 13.5px; }
.dp-empty-guide.center { text-align: center; padding: 70px 20px; }

.dp-filter { display: flex; flex-wrap: wrap; gap: 4px; }
.dp-filter button { border: 1px solid var(--line); background: #fff; border-radius: 999px; padding: 1px 9px; font-size: 11.5px; color: var(--ink-2); }
.dp-filter button[aria-checked=true] { border-color: var(--accent); color: var(--accent); background: var(--accent-soft); }
.dp-filter button.deny[aria-checked=true] { border-color: var(--danger); color: var(--danger); background: #f8e5e5; }

.dp-tag { font-size: 11px; padding: 0 7px; border-radius: 999px; background: #eef2f7; color: #4a5a6e; white-space: nowrap; line-height: 18px; flex: none; }
.dp-tag.all { background: #e7f4ee; color: var(--success); }

.dp-content { background: var(--surface, #fff); border: 1px solid var(--line); border-radius: 12px; padding: 16px 18px 0; min-width: 0; min-height: 300px; }
.dp-form, .dp-scope { display: grid; gap: 4px; }
.dp-scope { padding-bottom: 16px; }
.dp-form-head { display: flex; align-items: flex-start; justify-content: space-between; gap: 12px; padding-bottom: 10px; }
.dp-form-head h2 { font-size: 18px; margin: 0; }
.dp-form-head small { display: block; font-size: 12px; margin-top: 2px; }
.dp-title-fields { display: grid; gap: 2px; flex: 1; min-width: 0; }
.dp-title-input, .dp-desc-input { border: 1px solid transparent; border-radius: 7px; background: transparent; outline: 0; padding: 3px 7px; margin-left: -8px; width: 100%; }
.dp-title-input { font-size: 18px; font-weight: 650; color: var(--ink); }
.dp-desc-input { font-size: 12.5px; color: var(--ink-2); }
.dp-title-input::placeholder, .dp-desc-input::placeholder { color: var(--ink-3); opacity: .7; font-weight: 400; }
.dp-title-input:hover, .dp-desc-input:hover { border-color: var(--line); }
.dp-title-input:focus, .dp-desc-input:focus { border-color: var(--accent); background: #fff; }
.dp-head-side { display: flex; flex-direction: column; align-items: flex-end; gap: 4px; flex: none; }

.dp-sec { border-top: 1px solid var(--line); padding: 14px 0; display: grid; gap: 10px; min-width: 0; }
.dp-sec h3 { font-size: 13.5px; font-weight: 650; margin: 0; }
.dp-sec h3 em { font-style: normal; font-weight: 400; color: var(--ink-3); font-size: 12px; margin-left: 6px; }
.dp-hint { margin: 0; font-size: 12px; }

.dp-seg { display: inline-flex; justify-self: start; border: 1px solid var(--line-strong); border-radius: 9px; padding: 2px; background: #f6f7f9; }
.dp-seg button { border: 0; background: transparent; border-radius: 7px; padding: 5px 16px; font-size: 13px; color: var(--ink-2); }
.dp-seg button[aria-checked=true] { background: #fff; color: var(--accent); font-weight: 650; box-shadow: 0 1px 2px rgba(0, 0, 0, .08); }

.dp-picked { border: 1px solid var(--line); border-radius: 10px; padding: 9px 12px; display: grid; gap: 8px; background: #fbfbfc; }
.dp-picked.empty { border-color: #f0e2c4; background: #fdf8ee; }
.dp-picked.empty b { color: var(--warning); }
.dp-picked-head { display: flex; align-items: center; justify-content: space-between; gap: 8px; font-size: 13px; }

.dp-picker { display: grid; gap: 6px; }
.dp-picker-bar { display: flex; align-items: center; gap: 10px; }
.dp-picker-bar .dp-input { flex: 1; min-width: 0; }
.dp-only { display: inline-flex; align-items: center; gap: 6px; font-size: 12.5px; color: var(--ink-2); white-space: nowrap; cursor: pointer; }
.dp-suggest { display: flex; align-items: center; justify-content: space-between; gap: 10px; border: 1px dashed var(--accent); border-radius: 8px; padding: 6px 6px 6px 10px; font-size: 12.5px; background: var(--accent-soft); }
.dp-suggest .btn-g { flex: none; white-space: nowrap; min-height: 30px; padding: 4px 12px; }

.dp-input { width: 100%; border: 1px solid var(--line); border-radius: 8px; padding: 7px 10px; font-size: 13px; background: #fff; outline: 0; }
.dp-input:focus { border-color: var(--accent); }
.dp-manual { display: grid; gap: 8px; }
.dp-prefix-row { display: flex; align-items: center; gap: 8px; }
.dp-prefix-row .dp-input { flex: 1; min-width: 0; }
.dp-prefix-row .btn-g { flex: none; white-space: nowrap; }
.dp-pick-list { border: 1px solid var(--line); border-radius: 8px; max-height: 240px; overflow: auto; padding: 4px; }
.dp-pick-list.members { max-height: 220px; }
.dp-pick { display: flex; align-items: center; gap: 8px; padding: 5px 8px; border-radius: 6px; font-size: 13px; cursor: pointer; }
.dp-pick:hover { background: #f6f7f9; }
.dp-pick.covered { cursor: default; color: var(--ink-2); }
.dp-pick code { color: var(--ink-3); font-size: 12px; }
.dp-pick-label { color: var(--ink-2); font-size: 12px; }
.dp-pick small { margin-left: auto; color: var(--ink-3); font-size: 11.5px; font-variant-numeric: tabular-nums; white-space: nowrap; }

.dp-chips { display: flex; flex-wrap: wrap; align-items: center; gap: 6px; }
.dp-chip { display: inline-flex; align-items: center; gap: 4px; border: 1px solid var(--line-strong); border-radius: 999px; padding: 1px 4px 1px 10px; background: #fff; font-size: 12px; }
.dp-chip small { color: var(--ink-3); font-size: 11px; }
.dp-chip.prefix { border-color: var(--accent); background: var(--accent-soft); }
.dp-chip.unknown { border-style: dashed; color: var(--ink-3); }
.dp-chip button { border: 0; background: transparent; color: var(--ink-3); font-size: 15px; line-height: 1; padding: 0 4px; border-radius: 50%; }
.dp-chip button:hover { color: var(--accent); }

.dp-note { margin: 0; font-size: 12.5px; color: var(--ink-2); background: #f6f7f9; border-radius: 8px; padding: 8px 11px; line-height: 1.6; }
.dp-note a { color: var(--accent); margin: 0 2px; }
.dp-warn { margin: 0; font-size: 12.5px; color: var(--warning); background: #fdf3e1; border-radius: 8px; padding: 8px 11px; }
.dp-hidden { border: 1px solid #f0e2c4; background: #fdf8ee; border-radius: 8px; padding: 7px 12px; font-size: 12.5px; }
.dp-hidden summary { cursor: pointer; color: var(--warning); font-weight: 600; font-size: 12.5px; line-height: 1.6; margin-top: 0; }
.dp-hidden summary span { font-size: 12px; }
.dp-hidden summary span { color: var(--ink-2); font-weight: 400; }
.dp-hidden p { margin: 6px 0 2px; color: var(--ink); overflow-wrap: anywhere; }
.dp-hidden small { color: var(--ink-2); font-size: 12px; }
.dp-hidden a { color: var(--accent); margin: 0 2px; }
.dp-shared { border: 1px solid var(--line); background: #f6f7f9; border-radius: 8px; padding: 7px 12px; font-size: 12.5px; }
.dp-shared summary { cursor: pointer; color: var(--ink-2); font-weight: 600; font-size: 12.5px; line-height: 1.6; margin-top: 0; }
.dp-shared summary span { font-size: 12px; font-weight: 400; }
.dp-shared p { margin: 6px 0 2px; color: var(--ink); overflow-wrap: anywhere; }
.dp-shared small { color: var(--ink-2); font-size: 12px; }
.dp-shared a { color: var(--accent); margin: 0 2px; }
.dp-error-text { color: var(--danger); font-size: 13px; margin: 0; }

/* 保存条贴在表单底部，长表单也不用滚到最后才能保存 */
.dp-savebar { position: sticky; bottom: 0; z-index: 2; display: flex; align-items: center; justify-content: space-between; gap: 12px; border-top: 1px solid var(--line); background: var(--surface, #fff); padding: 12px 0 14px; margin-top: 2px; }
.dp-savebar.dirty { box-shadow: 0 -6px 12px -10px rgba(0, 0, 0, .25); }
.dp-savebar-actions { display: flex; gap: 8px; flex: none; }

.dp-mode-badge { font-size: 12px; font-weight: 650; padding: 3px 10px; border-radius: 999px; white-space: nowrap; background: #f2f4f7; color: var(--ink-2); flex: none; }
.dp-mode-badge.sm { font-size: 11px; font-weight: 600; padding: 0 7px; line-height: 18px; }
.dp-mode-badge.all { background: #e7f4ee; color: var(--success); }
.dp-mode-badge.restricted { background: #fdf3e1; color: var(--warning); }
.dp-mode-badge.deny { background: #f8e5e5; color: var(--danger); }
.dp-scope-desc { margin: 0; font-size: 13px; line-height: 1.7; overflow-wrap: anywhere; }
.dp-membership { list-style: none; margin: 0; padding: 0; display: grid; gap: 2px; }
.dp-membership li { display: flex; align-items: center; gap: 10px; padding: 6px 8px; border-radius: 7px; background: #f8f9fb; font-size: 13px; }
.dp-membership small { color: var(--ink-3); font-size: 12px; flex: 1; min-width: 0; overflow-wrap: anywhere; }
.dp-link { border: 0; background: none; padding: 0; color: var(--ink); font-weight: 600; font-size: 13px; }
.dp-link:hover { color: var(--accent); text-decoration: underline; }
.dp-join { display: flex; gap: 8px; align-items: center; }
.dp-join select { flex: 1; min-width: 0; border: 1px solid var(--line); border-radius: 8px; padding: 7px 10px; font-size: 13px; background: #fff; }
.dp-join .btn-p { flex: none; }

@media (max-width: 860px) {
  .dp-layout { grid-template-columns: 1fr; }
  .dp-index { position: static; max-height: 320px; }
  .dp-picker-bar, .dp-suggest, .dp-savebar { flex-wrap: wrap; }
}
</style>
