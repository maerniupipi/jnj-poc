<script setup>
import { computed, nextTick, onBeforeUnmount, onMounted, reactive, ref, watch } from 'vue'
import { onBeforeRouteLeave } from 'vue-router'
import { api } from '../api/backend.js'
import { formatDate, showToast } from '../store.js'
import {
  AGGREGATIONS, BUILTIN_DIMENSIONS, ERROR_KINDS, FILTER_OPS, GRAINS, METRIC_TYPES, TIME_SCOPES, TIME_WINDOWS, UNIT_OPTIONS,
  buildPreviewQuery, cleanMetricForType, dependencies, diffContent, formatCell, formatValueMap, formulaText, issuesFor,
  joinAliases, matchesSearch, parseValueMap, renameReferences, reportFromError, splitAliases, unitLabel,
} from '../utils/semanticLayer.js'
import SemanticGraph from '../components/SemanticGraph.vue'

const TABS = [
  { key: 'metrics', label: '指标', base: 'new_metric' },
  { key: 'dimensions', label: '维度', base: 'new_dimension' },
  { key: 'models', label: '语义模型', base: 'new_model' },
]
// 编辑三类对象 + 试算，同一排 tab：试算是验证用的，不该压在编辑区上方
const NAV_TABS = [...TABS, { key: 'trial', label: '试算' }, { key: 'graph', label: '图谱' }]
const STATUS_LABELS = { published: '已发布', draft: '草稿', archived: '已归档' }
// 列表和筛选里只放短名，完整的「简单（simple）」留给类型下拉
const TYPE_LABELS = { simple: '简单', derived: '派生', template: '模板' }

const layer = ref({ published: null, draft: null, derived: {} })
const content = ref(emptyLayer())
const baseline = ref('')
const note = ref('')
const loading = ref(true)
const busy = ref('')
const error = ref('')
const notice = ref('')
const report = ref(null)
const reportTitle = ref('')
const historyOpen = ref(false)
const revisions = ref([])
const tab = ref('metrics')
const search = ref('')
const typeFilter = ref('')
const selected = reactive({ metrics: 0, dimensions: 0, models: 0 })
const jsonOpen = ref(false)
const jsonText = ref('')
const jsonError = ref('')

const dirty = computed(() => !loading.value && JSON.stringify(content.value) !== baseline.value)
const items = computed(() => content.value[tab.value] || [])
const filtered = computed(() => items.value
  .map((item, index) => ({ item, index }))
  .filter(({ item }) => matchesSearch(item, search.value) && (tab.value !== 'metrics' || !typeFilter.value || item.type === typeFilter.value)))
const typeCounts = computed(() => Object.fromEntries(METRIC_TYPES.map(t => [t.value, content.value.metrics.filter(m => m.type === t.value).length])))
const current = computed(() => items.value[selected[tab.value]] || null)
const tabMeta = computed(() => TABS.find(t => t.key === tab.value))
const modelIds = computed(() => content.value.models.map(m => m.id))
const allDimensions = computed(() => [...BUILTIN_DIMENSIONS, ...content.value.dimensions.map(d => ({ id: d.id, label: d.label || d.id }))])
const changes = computed(() => diffContent(content.value, layer.value.published?.content))
const derivedInfo = computed(() => (tab.value === 'metrics' && current.value ? layer.value.derived?.[current.value.id] : null))
const KIND_NAMES = { metrics: '指标', dimensions: '维度', models: '语义模型' }

// 实时检查：编辑停顿后只编译不查库，问题直接落到对应对象上，不用等点「校验」
const liveReport = ref(null)
const liveChecking = ref(false)
let liveTimer = null
let liveSeq = 0
const currentIssues = computed(() => (current.value && tab.value !== 'trial' ? issuesFor(liveReport.value?.issues, tab.value, current.value.id) : []))
const deps = computed(() => (current.value && tab.value !== 'trial' ? dependencies(content.value, tab.value, current.value.id) : { uses: [], usedBy: [] }))
const liveFormula = computed(() => (tab.value === 'metrics' ? formulaText(content.value, current.value) : ''))
// 列表标记：相对已发布新增 / 修改过的对象，以及实时检查有问题的对象
const changedKeys = computed(() => {
  const keys = new Set()
  for (const c of changes.value || []) [...c.added, ...c.changed].forEach(id => keys.add(`${c.kind}:${id}`))
  return keys
})
function itemFlag(kind, item) {
  if (issuesFor(liveReport.value?.issues, kind, item.id).length) return 'error'
  if (changedKeys.value.has(`${kind}:${item.id}`)) return 'changed'
  return ''
}
const showUnbound = ref(false)
// 已发布版本里没有的对象 = 新建：新建时要定 id 和类型，高级设置默认展开
const isNewItem = computed(() => !!current.value && !(layer.value.published?.content?.[tab.value] || []).some(x => x.id === current.value.id))
// details 按对象重建，切换对象时展开状态跟着「是否新建」走
const formKey = computed(() => `${tab.value}:${selected[tab.value]}:${isNewItem.value}`)

function emptyLayer() {
  return { version: 1, dialect: 'mysql', data_boundaries: {}, models: [], dimensions: [], metrics: [] }
}
// 缺数组的旧内容补齐，否则表单里到处要判空；补齐后再记基线，避免一打开就显示「有未保存修改」
function normalize(raw) {
  const value = raw && typeof raw === 'object' ? JSON.parse(JSON.stringify(raw)) : emptyLayer()
  for (const key of ['models', 'dimensions', 'metrics']) if (!Array.isArray(value[key])) value[key] = []
  return value
}
function resetContent(raw) {
  content.value = normalize(raw)
  baseline.value = JSON.stringify(content.value)
  for (const t of TABS) selected[t.key] = 0
  if (jsonOpen.value) refreshJson()
}
function dimensionLabel(id) {
  return allDimensions.value.find(d => d.id === id)?.label || id
}
function modelOf(id) {
  return content.value.models.find(m => m.id === id) || null
}

function scheduleLiveCheck() {
  clearTimeout(liveTimer)
  liveTimer = setTimeout(runLiveCheck, 900)
}
async function runLiveCheck() {
  const seq = ++liveSeq
  liveChecking.value = true
  try {
    const result = await api.validateSemantic({ source: 'inline', content: content.value, probe: false })
    // 晚到的旧结果不能覆盖新结果
    if (seq === liveSeq) liveReport.value = result.report
  } catch {
    if (seq === liveSeq) liveReport.value = null
  } finally {
    if (seq === liveSeq) liveChecking.value = false
  }
}
watch(content, () => { if (!loading.value) scheduleLiveCheck() }, { deep: true })

async function loadLayer() {
  const result = await api.semanticLayer()
  layer.value = { published: result.published, draft: result.draft, derived: result.derived || {} }
  resetContent(result.draft?.content || result.published?.content)
  note.value = result.draft?.note || ''
}
async function loadRevisions() {
  revisions.value = (await api.semanticRevisions()).items || []
}

// 统一处理按钮动作：422 带校验报告的单独展示逐条原因，其余错误显示在页头
async function act(name, failTitle, fn) {
  busy.value = name
  error.value = ''
  notice.value = ''
  try {
    return await fn()
  } catch (e) {
    const failed = reportFromError(e)
    if (failed) showReport(failTitle, failed)
    else error.value = e.message
    return false
  } finally {
    busy.value = ''
  }
}
function showReport(title, value) {
  reportTitle.value = title
  report.value = value
}

async function saveDraft() {
  return act('save', '草稿结构有误，未保存', async () => {
    const result = await api.saveSemanticDraft(content.value, note.value.trim())
    layer.value.draft = result.item
    baseline.value = JSON.stringify(content.value)
    report.value = null
    notice.value = `草稿 v${result.item.version} 已保存`
    if (historyOpen.value) await loadRevisions()
    return true
  })
}
async function validate() {
  await act('validate', '校验失败', async () => {
    // 校验当前编辑中的内容，未保存的修改也能先看出问题
    const result = await api.validateSemantic({ source: 'inline', content: content.value })
    showReport(result.report.ok ? '校验通过' : '校验未通过', result.report)
  })
}
async function publish() {
  if (dirty.value) {
    if (!window.confirm('有未保存的修改，先保存为草稿再发布？')) return
    if (!(await saveDraft())) return
  }
  const draft = layer.value.draft
  if (!draft) { showToast('没有待发布的草稿'); return }
  if (!window.confirm(`发布草稿 v${draft.version}？发布后问答立即按新定义计算。`)) return
  await act('publish', '发布校验未通过，未发布', async () => {
    const result = await api.publishSemantic()
    await loadLayer()
    if (historyOpen.value) await loadRevisions()
    report.value = null
    notice.value = `已发布 v${result.item.version}`
  })
}
async function discardDraft() {
  const draft = layer.value.draft
  if (!draft || !window.confirm(`丢弃草稿 v${draft.version}？未保存的修改也会一起丢弃，编辑区回到已发布版本。`)) return
  await act('discard', '丢弃失败', async () => {
    await api.discardSemanticDraft()
    await loadLayer()
    if (historyOpen.value) await loadRevisions()
    notice.value = '草稿已丢弃'
  })
}
async function rollback(revision) {
  const extra = [layer.value.draft && '当前草稿会被删除', dirty.value && '未保存的修改会丢失'].filter(Boolean).join('，')
  if (!window.confirm(`回滚到 v${revision.version}？将以 v${revision.version} 的内容新建一个版本并立即发布${extra ? '；' + extra : ''}。`)) return
  await act('rollback', `回滚到 v${revision.version} 的校验未通过`, async () => {
    const result = await api.rollbackSemantic(revision.version)
    await loadLayer()
    await loadRevisions()
    report.value = null
    notice.value = `已回滚：v${result.item.version} 由 v${revision.version} 的内容发布`
  })
}
async function toggleHistory() {
  historyOpen.value = !historyOpen.value
  if (historyOpen.value) await act('history', '', loadRevisions)
}

function selectTab(key) {
  creating.open = false
  tab.value = key
  search.value = ''
  typeFilter.value = ''
}
// 新增先填一个小表单，确认后才加进去：以前点一下就插一个「新指标」，点几下多几个，还看不出加了什么
const CREATE_TYPES = [
  { value: 'simple', label: '简单', hint: '从一张表汇总一个数，如销售额' },
  { value: 'derived', label: '派生', hint: '用其他指标计算，如达成率 = 实际 ÷ 计划' },
  { value: 'template', label: '模板', hint: '公式写不出来时直接写 SQL' },
]
const creating = reactive({ open: false, label: '', id: '', type: 'simple', table: '', error: '' })
function openCreate() {
  Object.assign(creating, { open: true, label: '', id: '', type: 'simple', table: '', error: '' })
}
watch(() => [creating.label, creating.id, creating.type], () => { creating.error = '' })
function cancelCreate() {
  creating.open = false
}
function confirmCreate() {
  const label = creating.label.trim()
  const id = creating.id.trim()
  const list = content.value[tab.value]
  if (!label) { creating.error = '请填写名称'; return }
  if (!/^[a-z][a-z0-9_]{0,63}$/.test(id)) { creating.error = 'id 须小写字母开头，只含小写字母、数字、下划线'; return }
  if (list.some(x => x.id === id)) { creating.error = `已有同名${tabMeta.value.label} ${id}`; return }
  // 计算方式故意留空：实时检查会提示去填，免得默认值看起来像一个真能用的公式
  const item = {
    metrics: { id, label, type: creating.type, ...(creating.type === 'simple' ? { model: '', measure: '' } : creating.type === 'derived' ? { expr: '' } : { model: '', sql: '', dimensions: [] }) },
    dimensions: { id, label, values: [], bindings: {} },
    models: { id, label, table: creating.table.trim(), joins: [], measures: [] },
  }[tab.value]
  list.push(item)
  search.value = ''
  typeFilter.value = ''
  selected[tab.value] = list.length - 1
  creating.open = false
  // 新对象加在列表末尾，滚过去让人看到它
  nextTick(() => document.querySelector('.sl-index-list .sl-item.chosen')?.scrollIntoView({ block: 'nearest' }))
  const next = { metrics: '填好计算方式', dimensions: '填好取值和数据绑定', models: '补上时间列和度量' }[tab.value]
  notice.value = `已新建${tabMeta.value.label}「${label}」，${next}后保存草稿`
}
function removeItem() {
  const item = current.value
  if (!item) return
  const users = deps.value.usedBy.map(r => `${KIND_NAMES[r.kind]}「${r.label}」`)
  const warn = users.length ? `\n\n以下对象正在使用它，删除后会校验失败，需要一并调整：\n${users.join('、')}` : ''
  if (!window.confirm(`删除${tabMeta.value.label}「${item.label || item.id}」？${warn}`)) return
  const list = content.value[tab.value]
  list.splice(selected[tab.value], 1)
  selected[tab.value] = Math.max(0, Math.min(selected[tab.value], list.length - 1))
}

// 别名、可选文本字段：清空即删掉键，免得 JSON 里留一堆空串、也免得 dirty 判断误报
// 改 id 时同步改掉所有引用；格式不对或重名就退回原值
function renameCurrent(event) {
  const item = current.value
  const next = event.target.value.trim()
  const old = item.id
  if (next === old) return
  if (!/^[a-z][a-z0-9_]{0,63}$/.test(next)) {
    showToast('id 须小写字母开头，只含小写字母、数字、下划线')
    event.target.value = old
    return
  }
  if (content.value[tab.value].some(x => x !== item && x.id === next)) {
    showToast(`已有同名${tabMeta.value.label} ${next}`)
    event.target.value = old
    return
  }
  const count = renameReferences(content.value, tab.value, old, next)
  item.id = next
  notice.value = count ? `已把 id 改为 ${next}，并同步更新 ${count} 处引用` : `已把 id 改为 ${next}`
}
function openRef(r) {
  const index = content.value[r.kind].findIndex(x => x.id === r.id)
  if (index < 0) return
  selectTab(r.kind)
  selected[r.kind] = index
}
// 校验报告里点一条问题就跳到对应对象
function openIssue(issue) {
  if (issue.metric) return openRef({ kind: 'metrics', id: issue.metric })
  for (const kind of ['metrics', 'dimensions', 'models']) {
    const hit = content.value[kind].find(x => issuesFor([issue], kind, x.id).length)
    if (hit) return openRef({ kind, id: hit.id })
  }
}
function trialThis(metric) {
  trial.metrics.splice(0, trial.metrics.length, metric.id)
  trial.dimensions.splice(0)
  trial.filters.splice(0)
  // 有未保存修改时直接试算编辑中的内容，这正是「改完马上看数」想要的
  trial.source = dirty.value ? 'inline' : 'draft'
  selectTab('trial')
  runTrial()
}
function onKeydown(event) {
  if ((event.ctrlKey || event.metaKey) && event.key === 's') {
    event.preventDefault()
    if (dirty.value && !busy.value) saveDraft()
  }
}

function setList(target, key, text) {
  const list = splitAliases(text)
  if (list.length) target[key] = list
  else delete target[key]
}
function setFlag(target, key, on) {
  if (on) target[key] = true
  else delete target[key]
}
function setText(target, key, value) {
  if (value.trim()) target[key] = value.trim()
  else delete target[key]
}
function pushRow(target, key, row) {
  if (!Array.isArray(target[key])) target[key] = []
  target[key].push(row)
}
function vaRows(dim) {
  return Object.entries(dim.value_aliases || {})
}
function setVaAlias(dim, oldAlias, newAlias) {
  const va = dim.value_aliases || (dim.value_aliases = {})
  const canonical = va[oldAlias]
  delete va[oldAlias]
  const trimmed = newAlias.trim()
  if (trimmed) va[trimmed] = canonical
}
function setVaValue(dim, alias, value) {
  const va = dim.value_aliases || (dim.value_aliases = {})
  if (value.trim()) va[alias] = value.trim()
  else delete va[alias]
}
function addVaRow(dim) {
  if (!dim.value_aliases) dim.value_aliases = {}
  let key = '新别名', n = 1
  while (key in dim.value_aliases) key = `新别名${++n}`
  dim.value_aliases[key] = ''
}
function removeVaRow(dim, alias) {
  if (dim.value_aliases) delete dim.value_aliases[alias]
}
function toggleField(target, key, id) {
  if (!Array.isArray(target[key])) target[key] = []
  toggleIn(target[key], id)
}
function changeType(metric, event) {
  const type = event.target.value
  // 表达式和 SQL 模板往往写了很久，误切类型会被清掉，先确认
  const losing = [type !== 'derived' && metric.expr && '表达式', type !== 'template' && metric.sql && 'SQL 模板'].filter(Boolean)
  if (losing.length && !window.confirm(`切换类型会清掉当前的${losing.join('和')}，继续？`)) {
    event.target.value = metric.type
    return
  }
  cleanMetricForType(metric, type)
}
function toggleIn(list, id) {
  const index = list.indexOf(id)
  if (index >= 0) list.splice(index, 1)
  else list.push(id)
}
function insertRef(metric, event) {
  const id = event.target.value
  event.target.value = ''
  if (id) metric.expr = `${metric.expr || ''}{${id}}`
}

function bindingRows(dimension) {
  const ids = [...new Set([...modelIds.value, ...Object.keys(dimension.bindings || {})])]
  return ids.map(id => ({ id, model: modelOf(id), binding: dimension.bindings?.[id] || null }))
}
function setBinding(dimension, modelId, key, raw) {
  if (!dimension.bindings) dimension.bindings = {}
  const next = { ...(dimension.bindings[modelId] || {}) }
  if (key === 'expr') {
    if (raw.trim()) next.expr = raw.trim()
    else delete next.expr
  } else {
    const map = parseValueMap(raw)
    if (Object.keys(map).length) next.value_map = map
    else delete next.value_map
  }
  // expr 与 value_map 都空 = 该维度在此模型不可用，直接去掉绑定
  if (!next.expr && !next.value_map) delete dimension.bindings[modelId]
  else dimension.bindings[modelId] = next
}
function setTime(model, key, value) {
  const time = { ...(model.time || {}), [key]: value }
  // 没有 expr 的 time 后端视为无时间列，留着只会让人误以为配了
  if (!String(time.expr || '').trim()) delete model.time
  else model.time = time
}
function setBoundary(modelId, value) {
  if (!content.value.data_boundaries || typeof content.value.data_boundaries !== 'object') content.value.data_boundaries = {}
  if (value.trim()) content.value.data_boundaries[modelId] = value.trim()
  else delete content.value.data_boundaries[modelId]
}

function refreshJson() {
  jsonText.value = JSON.stringify(content.value, null, 2)
  jsonError.value = ''
}
function toggleJson(event) {
  jsonOpen.value = event.target.open
  if (jsonOpen.value) refreshJson()
}
function applyJson() {
  let parsed
  try { parsed = JSON.parse(jsonText.value) }
  catch (e) { jsonError.value = 'JSON 解析失败：' + e.message; return }
  if (!parsed || typeof parsed !== 'object' || Array.isArray(parsed)) { jsonError.value = '整份语义层必须是 JSON 对象'; return }
  content.value = normalize(parsed)
  for (const t of TABS) selected[t.key] = Math.min(selected[t.key], Math.max(0, content.value[t.key].length - 1))
  jsonError.value = ''
  notice.value = '已应用 JSON，记得保存草稿'
}

// ---------------- 试算 ----------------
const trial = reactive({
  source: 'draft', metrics: [], dimensions: [], filters: [], metricSearch: '',
  timeMode: 'window', window: 'ytd', anchor: '', start: '', end: '', orderField: '', orderDesc: true, limit: '',
})
const trialBusy = ref(false)
const trialError = ref('')
const trialResult = ref(null)
// 中间量后端不允许直接查询，列出来只会让人选了报错
const trialMetrics = computed(() => content.value.metrics.filter(m => !m.hidden && matchesSearch(m, trial.metricSearch)))
const resultTab = ref('table')
const trialFields = computed(() => [
  ...trial.dimensions.map(id => ({ id, label: dimensionLabel(id) })),
  ...trial.metrics.map(id => ({ id, label: content.value.metrics.find(m => m.id === id)?.label || id })),
])
const trialQuery = computed(() => buildPreviewQuery(trial))
const resultHeaders = computed(() => (trialResult.value?.columns || []).map(col => trialResult.value.labels?.[col] || dimensionLabel(col)))
const resultError = computed(() => trialResult.value?.error || null)

watch(trialFields, fields => {
  if (trial.orderField && !fields.some(f => f.id === trial.orderField)) trial.orderField = ''
})

function addFilter() {
  trial.filters.push({ dimension: '', op: 'in', values: '' })
}
function filterValues(id) {
  return content.value.dimensions.find(d => d.id === id)?.values || []
}
function toggleFilterValue(filter, value) {
  const list = splitAliases(filter.values)
  const index = list.indexOf(value)
  if (index >= 0) list.splice(index, 1)
  else list.push(value)
  filter.values = list.join('、')
}
async function runTrial() {
  if (!trial.metrics.length) { trialError.value = '至少选一个指标'; return }
  trialBusy.value = true
  trialError.value = ''
  try {
    const body = { source: trial.source, query: trialQuery.value, execute: true }
    if (trial.source === 'inline') body.content = content.value
    trialResult.value = await api.previewSemantic(body)
    // 出了数先看结果表；没出数（未配直连或报错）就先看 SQL
    resultTab.value = trialResult.value?.executed ? 'table' : 'sql'
  } catch (e) {
    trialResult.value = null
    trialError.value = e.message
  } finally {
    trialBusy.value = false
  }
}
async function copySql() {
  try {
    await navigator.clipboard.writeText(trialResult.value?.sql || '')
    showToast('SQL 已复制')
  } catch { showToast('复制失败，请手动选择文本') }
}

// ---------------- 离开提示 ----------------
function beforeUnload(event) {
  if (!dirty.value) return
  event.preventDefault()
  event.returnValue = ''
}
onBeforeRouteLeave(() => !dirty.value || window.confirm('语义层有未保存的修改，确定离开？'))
onMounted(async () => {
  window.addEventListener('beforeunload', beforeUnload)
  window.addEventListener('keydown', onKeydown)
  try { await loadLayer() }
  catch (e) { error.value = e.message }
  finally { loading.value = false }
  if (!error.value) runLiveCheck()
})
onBeforeUnmount(() => {
  window.removeEventListener('beforeunload', beforeUnload)
  window.removeEventListener('keydown', onKeydown)
  clearTimeout(liveTimer)
})
</script>

<template>
  <main class="sl-page">
    <!-- 顶栏：标题 + 版本状态 + 操作，一行看清「现在发布的是哪版、有没有没保存的改动」 -->
    <header class="sl-top">
      <div class="sl-title">
        <h1>语义层</h1>
        <p>定义指标、维度与语义模型。发布后，数据库问数按这份定义生成 SQL，口径不再由模型自写。</p>
      </div>
      <div class="sl-toolbar">
        <button class="btn-g" type="button" :disabled="!!busy || loading" @click="validate">{{ busy === 'validate' ? '校验中…' : '校验' }}</button>
        <button class="btn-g" type="button" :disabled="!!busy || loading || !dirty" @click="saveDraft">{{ busy === 'save' ? '保存中…' : '保存草稿' }}</button>
        <button class="btn-p" type="button" :disabled="!!busy || loading || (!layer.draft && !dirty)" @click="publish">{{ busy === 'publish' ? '发布中…' : '发布' }}</button>
      </div>
    </header>

    <section class="sl-status-bar" aria-label="版本">
      <div class="sl-status-line">
        <span v-if="layer.published" class="sl-pill pub">已发布 v{{ layer.published.version }}</span>
        <span v-else class="sl-pill">尚未发布</span>
        <span v-if="layer.published" class="muted">{{ formatDate(layer.published.published_at) }} · {{ layer.published.counts?.metrics ?? 0 }} 个指标 · {{ layer.published.counts?.dimensions ?? 0 }} 个维度 · {{ layer.published.counts?.models ?? 0 }} 个模型</span>
        <span class="sl-sep" aria-hidden="true"></span>
        <span v-if="layer.draft" class="sl-pill draft">草稿 v{{ layer.draft.version }}</span>
        <span v-if="layer.draft" class="muted">保存于 {{ formatDate(layer.draft.created_at) }}<template v-if="layer.draft.note"> · {{ layer.draft.note }}</template></span>
        <span v-else class="muted">无草稿，编辑以已发布版本为起点</span>
        <span v-if="dirty" class="sl-pill dirty">有未保存修改</span>
        <span class="sl-sep" aria-hidden="true"></span>
        <span v-if="liveChecking && !liveReport" class="muted">检查中…</span>
        <button v-else-if="liveReport && !liveReport.ok" type="button" class="sl-live bad" @click="showReport('实时检查发现问题', liveReport)">● {{ liveReport.issues.length }} 个问题，点击查看</button>
        <span v-else-if="liveReport" class="sl-live ok" title="编辑停顿后自动编译全部指标，不查库">● 定义可编译<template v-if="liveChecking">（检查中…）</template></span>
        <span class="sl-status-actions">
          <button class="btn-text" type="button" :aria-expanded="historyOpen" @click="toggleHistory">历史版本 {{ historyOpen ? '▴' : '▾' }}</button>
          <button v-if="layer.draft" class="btn-text danger" type="button" :disabled="!!busy" @click="discardDraft">丢弃草稿</button>
        </span>
      </div>
      <div v-if="dirty || layer.draft" class="sl-note-row">
        <input v-model="note" class="sl-note" maxlength="500" placeholder="改动说明（随草稿保存，发布后出现在历史版本里）" aria-label="改动说明" />
      </div>
      <p v-if="changes && changes.length" class="sl-diff">
        <b>相对已发布：</b>
        <span v-for="c in changes" :key="c.kind">{{ c.label }}<template v-if="c.added.length"> 新增 {{ c.added.join('、') }}</template><template v-if="c.removed.length"> 删除 {{ c.removed.join('、') }}</template><template v-if="c.changed.length"> 修改 {{ c.changed.join('、') }}</template></span>
      </p>
      <div v-if="historyOpen" class="sl-history">
        <p v-if="busy === 'history'" class="muted">正在读取…</p>
        <table v-else class="sl-table">
          <thead><tr><th>版本</th><th>状态</th><th>说明</th><th>创建</th><th>发布</th><th>指标 / 维度 / 模型</th><th></th></tr></thead>
          <tbody>
            <tr v-for="r in revisions" :key="r.version">
              <td>v{{ r.version }}</td>
              <td><span :class="['sl-pill', r.status === 'published' ? 'pub' : r.status === 'draft' ? 'draft' : '']">{{ STATUS_LABELS[r.status] || r.status }}</span></td>
              <td>{{ r.note || '—' }}</td>
              <td class="nowrap">{{ formatDate(r.created_at) }}</td>
              <td class="nowrap">{{ r.published_at ? formatDate(r.published_at) : '—' }}</td>
              <td class="nowrap">{{ r.counts?.metrics ?? 0 }} / {{ r.counts?.dimensions ?? 0 }} / {{ r.counts?.models ?? 0 }}</td>
              <td class="nowrap"><button v-if="r.status === 'archived'" class="btn-text" type="button" :disabled="!!busy" @click="rollback(r)">回滚到此版本</button></td>
            </tr>
            <tr v-if="!revisions.length"><td colspan="7" class="muted">暂无版本</td></tr>
          </tbody>
        </table>
      </div>
    </section>

    <p v-if="error" role="alert" class="sl-error">{{ error }}</p>
    <p v-if="notice" role="status" class="sl-notice">{{ notice }}</p>

    <section v-if="report" class="sl-card sl-report" :class="{ ok: report.ok }" aria-label="校验报告">
      <header><b>{{ reportTitle }}</b>
        <span class="muted"><template v-if="report.checked">共试编译 {{ report.checked }} 项</template><template v-if="report.issues?.length"> · {{ report.issues.length }} 个问题</template></span>
        <button class="btn-text" type="button" @click="report = null">关闭</button>
      </header>
      <p v-if="report.probed === false && report.probe_note" class="sl-probe">{{ report.probe_note }}</p>
      <table v-if="report.issues?.length" class="sl-table">
        <thead><tr><th>指标</th><th>维度</th><th>原因</th></tr></thead>
        <tbody><tr v-for="(issue, i) in report.issues" :key="i" class="sl-clickable" title="点击定位到该对象" @click="openIssue(issue)"><td class="mono">{{ issue.metric || '—' }}</td><td class="mono">{{ issue.dimension || '—' }}</td><td>{{ issue.message }}</td></tr></tbody>
      </table>
      <p v-else-if="report.ok" class="sl-ok-line">全部指标在各个可用维度下都能生成 SQL<template v-if="report.probed">，并已在业务库上验证表与字段存在</template>。</p>
    </section>

    <nav class="sl-tabs" aria-label="语义层分区">
      <button v-for="t in NAV_TABS" :key="t.key" type="button" :aria-pressed="tab === t.key" @click="selectTab(t.key)">
        {{ t.label }}<small v-if="t.key !== 'trial' && t.key !== 'graph'">{{ content[t.key].length }}</small>
      </button>
    </nav>

    <!-- 试算：左边搭查询，右边看结果 -->
    <div v-if="tab === 'trial'" class="sl-trial">
      <aside class="sl-builder" aria-label="试算条件">
        <div class="sl-run">
          <b>查询条件</b>
          <span v-if="trialError" class="sl-error-text">{{ trialError }}</span>
          <span v-else-if="!trial.metrics.length" class="muted">先选至少一个指标</span>
          <button class="btn-p" type="button" :disabled="trialBusy || !trial.metrics.length" @click="runTrial">{{ trialBusy ? '试算中…' : '试算' }}</button>
        </div>
        <section class="sl-block">
          <div class="sl-block-head"><h3>指标</h3><small>已选 {{ trial.metrics.length }}</small>
            <button v-if="trial.metrics.length" class="btn-text" type="button" @click="trial.metrics.splice(0)">清空</button></div>
          <input v-model="trial.metricSearch" class="sl-input" type="search" placeholder="搜索名称、别名或 id" aria-label="筛选试算指标" />
          <div class="sl-metric-list">
            <label v-for="m in trialMetrics" :key="m.id" class="sl-metric" :class="{ on: trial.metrics.includes(m.id) }">
              <input type="checkbox" :checked="trial.metrics.includes(m.id)" @change="toggleIn(trial.metrics, m.id)" />
              <span class="sl-metric-text"><b>{{ m.label || m.id }}</b><small>{{ m.id }} · {{ unitLabel(m.unit) }}</small></span>
            </label>
            <p v-if="!trialMetrics.length" class="muted sl-empty-line">没有匹配的指标</p>
          </div>
        </section>

        <section class="sl-block">
          <div class="sl-block-head"><h3>维度</h3><small>按哪些维度拆分，可不选</small></div>
          <div class="sl-chips">
            <button v-for="d in allDimensions" :key="d.id" type="button" class="sl-chip" :class="{ on: trial.dimensions.includes(d.id) }" :aria-pressed="trial.dimensions.includes(d.id)" @click="toggleIn(trial.dimensions, d.id)">{{ d.label }}</button>
          </div>
        </section>

        <section class="sl-block">
          <div class="sl-block-head"><h3>过滤</h3><button class="btn-text" type="button" @click="addFilter">＋ 添加</button></div>
          <p v-if="!trial.filters.length" class="muted sl-empty-line">不过滤，查全部范围</p>
          <div v-for="(f, i) in trial.filters" :key="i" class="sl-filter">
            <select v-model="f.dimension" class="sl-input" aria-label="过滤维度"><option value="">选择维度</option><option v-for="d in allDimensions" :key="d.id" :value="d.id">{{ d.label }}</option></select>
            <select v-model="f.op" class="sl-input" aria-label="过滤方式"><option v-for="op in FILTER_OPS" :key="op.value" :value="op.value">{{ op.label }}</option></select>
            <button class="sl-icon-btn" type="button" aria-label="移除这条过滤" @click="trial.filters.splice(i, 1)">×</button>
            <input v-model="f.values" class="sl-input sl-filter-values" placeholder="取值，多个用顿号或逗号分隔" aria-label="过滤取值" />
            <div v-if="filterValues(f.dimension).length" class="sl-value-picks">
              <button v-for="v in filterValues(f.dimension)" :key="v.value" type="button" class="sl-chip small" :class="{ on: splitAliases(f.values).includes(v.value) }" @click="toggleFilterValue(f, v.value)">{{ v.label || v.value }}</button>
            </div>
          </div>
        </section>

        <section class="sl-block">
          <div class="sl-block-head"><h3>时间</h3></div>
          <div class="sl-segment" role="radiogroup" aria-label="时间方式">
            <button v-for="m in [{ v: 'window', l: '时间窗口' }, { v: 'range', l: '起止月份' }, { v: 'default', l: '默认最新月' }]" :key="m.v" type="button" role="radio" :aria-checked="trial.timeMode === m.v" @click="trial.timeMode = m.v">{{ m.l }}</button>
          </div>
          <div v-if="trial.timeMode === 'window'" class="sl-pair">
            <select v-model="trial.window" class="sl-input" aria-label="时间窗口"><option v-for="w in TIME_WINDOWS" :key="w.value" :value="w.value">{{ w.label }}</option></select>
            <input v-model="trial.anchor" class="sl-input" placeholder="截止月 YYYY-MM，空 = 最新月" maxlength="10" aria-label="截止月份" />
          </div>
          <div v-else-if="trial.timeMode === 'range'" class="sl-pair">
            <input v-model="trial.start" class="sl-input" type="month" aria-label="起始月份" />
            <input v-model="trial.end" class="sl-input" type="month" aria-label="结束月份" />
          </div>
        </section>

        <details class="sl-block sl-more-options">
          <summary>更多选项 <small>排序、行数、数据版本</small></summary>
          <div class="sl-pair">
            <select v-model="trial.orderField" class="sl-input" aria-label="排序字段"><option value="">不排序</option><option v-for="f in trialFields" :key="f.id" :value="f.id">按 {{ f.label }}</option></select>
            <select v-model="trial.orderDesc" class="sl-input" :disabled="!trial.orderField" aria-label="排序方向"><option :value="true">从大到小</option><option :value="false">从小到大</option></select>
          </div>
          <div class="sl-pair">
            <input v-model="trial.limit" class="sl-input" type="number" min="1" placeholder="行数上限，空 = 不限" aria-label="行数上限" />
            <select v-model="trial.source" class="sl-input" aria-label="数据版本"><option value="draft">用草稿（无草稿用已发布）</option><option value="published">用已发布版本</option><option value="inline">用当前编辑（未保存）</option></select>
          </div>
        </details>

      </aside>

      <section class="sl-output" aria-label="试算结果">
        <div v-if="!trialResult" class="sl-placeholder">
          <b>结果会显示在这里</b>
          <p>在左侧选指标（可再选维度、过滤和时间），点「试算」。会看到语义层解析出的查询、生成的 SQL，以及在业务库上跑出的数。</p>
        </div>
        <template v-else>
          <div v-if="resultError" :class="['sl-result-error', { soft: resultError.kind === 'no_executor' }]" role="alert">
            <b>{{ ERROR_KINDS[resultError.kind] || '出错' }}</b>
            <p>{{ resultError.message }}</p>
            <p v-if="resultError.candidates?.length">候选：<span v-for="c in resultError.candidates" :key="c" class="sl-tag">{{ c }}</span></p>
          </div>
          <div v-if="trialResult.query || trialResult.sql" class="sl-result-tabs" role="tablist">
            <button v-if="trialResult.executed" type="button" role="tab" :aria-selected="resultTab === 'table'" @click="resultTab = 'table'">结果表 <small>{{ trialResult.rows.length }} 行</small></button>
            <button v-if="trialResult.sql" type="button" role="tab" :aria-selected="resultTab === 'sql'" @click="resultTab = 'sql'">生成的 SQL</button>
            <button v-if="trialResult.query" type="button" role="tab" :aria-selected="resultTab === 'query'" @click="resultTab = 'query'">解析后的查询</button>
            <span class="sl-result-meta muted">
              <template v-if="trialResult.source">{{ trialResult.source }}</template>
              <template v-if="trialResult.duration_ms != null"> · {{ trialResult.duration_ms }} ms</template>
              <template v-if="trialResult.truncated"> · 已截断</template>
            </span>
          </div>
          <p v-if="Object.keys(trialResult.time_ranges || {}).length" class="sl-ranges">
            <span class="muted">时间范围</span><span v-for="(range, key) in trialResult.time_ranges" :key="key" class="sl-tag">{{ key }}：{{ range }}</span>
          </p>
          <div v-if="resultTab === 'table' && trialResult.executed" class="sl-table-wrap">
            <table class="sl-table sl-result-table">
              <thead><tr><th v-for="(h, i) in resultHeaders" :key="i" :class="{ num: trialResult.units?.[trialResult.columns[i]] }">{{ h }}</th></tr></thead>
              <tbody>
                <tr v-for="(row, ri) in trialResult.rows" :key="ri"><td v-for="(cell, ci) in row" :key="ci" :class="{ num: trialResult.units?.[trialResult.columns[ci]] }">{{ formatCell(cell, trialResult.units?.[trialResult.columns[ci]]) }}</td></tr>
                <tr v-if="!trialResult.rows.length"><td :colspan="resultHeaders.length || 1" class="muted">没有数据</td></tr>
              </tbody>
            </table>
          </div>
          <div v-else-if="resultTab === 'sql' && trialResult.sql" class="sl-code">
            <div class="sl-code-head"><span class="muted">{{ trialResult.dialect }}</span><button class="btn-text" type="button" @click="copySql">复制</button></div>
            <pre class="mono">{{ trialResult.sql_pretty || trialResult.sql }}</pre>
          </div>
          <div v-else-if="resultTab === 'query' && trialResult.query" class="sl-code">
            <pre class="mono">{{ JSON.stringify(trialResult.query, null, 2) }}</pre>
          </div>
        </template>
      </section>
    </div>

    <!-- 图谱：只读知识图谱，底层定义不变 -->
    <div v-else-if="tab === 'graph'" class="sl-graph">
      <SemanticGraph :content="content" />
    </div>

    <!-- 编辑：左列表右表单 -->
    <template v-else>
      <div class="sl-layout">
        <nav class="sl-index" :aria-label="tabMeta.label + '列表'">
          <div class="sl-index-head">
            <input v-model="search" class="sl-input" type="search" :placeholder="'搜索' + tabMeta.label" :aria-label="'搜索' + tabMeta.label" />
            <button class="btn-g sl-add-btn" type="button" :aria-expanded="creating.open" @click="creating.open ? cancelCreate() : openCreate()">{{ creating.open ? '取消' : '＋ 新增' }}</button>
          </div>
          <form v-if="creating.open" class="sl-create" @submit.prevent="confirmCreate">
            <b>新建{{ tabMeta.label }}</b>
            <label class="field"><span>名称</span><input v-model="creating.label" placeholder="给人看的名字" autofocus /></label>
            <div v-if="tab === 'metrics'" class="sl-create-types" role="radiogroup" aria-label="指标类型">
              <button v-for="t in CREATE_TYPES" :key="t.value" type="button" role="radio" :aria-checked="creating.type === t.value" @click="creating.type = t.value">
                <b>{{ t.label }}</b><small>{{ t.hint }}</small>
              </button>
            </div>
            <label class="field"><span>id <em>系统内部用，小写字母、数字、下划线</em></span><input v-model="creating.id" class="mono" :placeholder="tab === 'metrics' ? '如 ims_gross_margin' : tab === 'dimensions' ? '如 sales_region' : '如 ims_returns'" /></label>
            <label v-if="tab === 'models'" class="field"><span>事实表</span><input v-model="creating.table" class="mono" placeholder="业务库里的表名" /></label>
            <p v-if="creating.error" class="sl-error-text">{{ creating.error }}</p>
            <div class="sl-create-actions"><button class="btn-p" type="submit">创建</button><button class="btn-text" type="button" @click="cancelCreate">取消</button></div>
          </form>
          <div v-if="tab === 'metrics'" class="sl-type-filter" role="radiogroup" aria-label="按类型筛选">
            <button type="button" role="radio" :aria-checked="!typeFilter" @click="typeFilter = ''">全部 {{ content.metrics.length }}</button>
            <button v-for="t in METRIC_TYPES" :key="t.value" type="button" role="radio" :aria-checked="typeFilter === t.value" @click="typeFilter = t.value">{{ TYPE_LABELS[t.value] || t.label }} {{ typeCounts[t.value] }}</button>
          </div>
          <div class="sl-index-list">
            <button v-for="{ item, index } in filtered" :key="tab + index" type="button" class="sl-item" :class="{ chosen: index === selected[tab] }" @click="selected[tab] = index">
              <span class="sl-item-main"><b><i v-if="itemFlag(tab, item)" :class="['sl-flag', itemFlag(tab, item)]" :title="itemFlag(tab, item) === 'error' ? '有问题' : '相对已发布有改动'"></i>{{ item.label || item.id }}</b><small class="mono">{{ item.id }}<template v-if="tab === 'models' && item.table"> · {{ item.table }}</template></small></span>
              <span v-if="tab === 'metrics'" class="sl-item-tags">
                <span :class="['sl-type', item.type]">{{ TYPE_LABELS[item.type] || item.type }}</span>
                <span v-if="item.hidden" class="sl-type hidden">中间量</span>
              </span>
              <span v-else-if="tab === 'models' && item.public" class="sl-item-tags"><span class="sl-type public" title="受限账号也能查">公开</span></span>
            </button>
            <p v-if="!filtered.length && !loading" class="muted sl-empty-line">{{ search || typeFilter ? '没有匹配项' : '暂无' + tabMeta.label }}</p>
          </div>
        </nav>

        <section class="sl-content">
          <p v-if="loading" role="status">正在读取…</p>
          <p v-else-if="!current" class="muted">选择左侧的{{ tabMeta.label }}，或点「新增」。</p>

          <template v-if="current">
            <header class="sl-form-head">
              <div>
                <h2>{{ current.label || current.id }}</h2>
                <small class="mono">{{ current.id }}</small>
                <span v-if="tab === 'metrics'" :class="['sl-type', current.type]">{{ TYPE_LABELS[current.type] || current.type }}</span>
                <span v-if="current.hidden" class="sl-type hidden">中间量</span>
                <span v-if="tab === 'models' && current.public" class="sl-type public">公开</span>
              </div>
              <div class="sl-form-actions">
                <button v-if="tab === 'metrics' && !current.hidden" class="btn-g" type="button" :disabled="trialBusy || currentIssues.length > 0" :title="currentIssues.length ? '先解决上面的问题再试算' : '跳到试算并立即运行；有未保存修改时用编辑中的内容'" @click="trialThis(current)">试算这个指标</button>
                <button class="btn-text danger" type="button" @click="removeItem">删除</button>
              </div>
            </header>
            <div v-if="currentIssues.length" class="sl-issues" role="alert">
              <b>这个{{ tabMeta.label }}有 {{ currentIssues.length }} 个问题</b>
              <ul><li v-for="(issue, i) in currentIssues" :key="i"><template v-if="issue.dimension">按「{{ dimensionLabel(issue.dimension) }}」拆分时：</template>{{ issue.message }}</li></ul>
            </div>
            <div v-if="tab === 'metrics' && (liveFormula || derivedInfo)" class="sl-derived">
              <div v-if="liveFormula"><span class="muted">公式</span><code>{{ liveFormula }}</code></div>
              <div v-if="derivedInfo"><span class="muted">可拆维度</span><span>{{ derivedInfo.dimensions.length ? derivedInfo.dimensions.map(dimensionLabel).join('、') : '不可拆' }}<small class="muted">（按已发布版本）</small></span></div>
            </div>
            <div v-if="deps.uses.length || deps.usedBy.length" class="sl-deps">
              <div v-if="deps.uses.length"><span class="muted">用到</span>
                <button v-for="r in deps.uses" :key="r.kind + r.id" type="button" :class="['sl-ref', { missing: r.missing }]" :title="r.missing ? '不存在' : '点击打开'" @click="openRef(r)">{{ KIND_NAMES[r.kind] }} · {{ r.label }}</button>
              </div>
              <div v-if="deps.usedBy.length"><span class="muted">被引用</span>
                <button v-for="r in deps.usedBy" :key="r.kind + r.id" type="button" class="sl-ref" @click="openRef(r)">{{ KIND_NAMES[r.kind] }} · {{ r.label }}</button>
              </div>
            </div>
          </template>

          <!-- 指标 -->
          <form v-if="current && tab === 'metrics'" class="sl-form" @submit.prevent>
            <fieldset class="sl-group"><legend>基本信息</legend>
              <label class="field"><span>名称</span><input v-model="current.label" /></label>
              <label class="field"><span>别名 <em>问答里这些说法都能识别，逗号或顿号分隔</em></span><input :value="joinAliases(current.aliases)" @change="setList(current, 'aliases', $event.target.value)" /></label>
              <label class="field"><span>口径说明 <em>展示给用户和模型</em></span><textarea v-model="current.description" rows="2"></textarea></label>
            </fieldset>
            <fieldset class="sl-group"><legend>计算方式</legend>
              <template v-if="current.type === 'simple'">
                <div class="sl-grid-2">
                  <label class="field"><span>取自哪张表</span><select v-model="current.model"><option value="">选择模型</option><option v-for="m in content.models" :key="m.id" :value="m.id">{{ m.label || m.id }}</option></select></label>
                  <label class="field"><span>用哪个度量 <em>度量的公式在「语义模型」里改</em></span><select v-model="current.measure" :disabled="!modelOf(current.model)"><option value="">选择度量</option><option v-for="ms in modelOf(current.model)?.measures || []" :key="ms.id" :value="ms.id">{{ ms.id }} · {{ ms.agg }}</option></select></label>
                </div>
              </template>
              <template v-else-if="current.type === 'derived'">
                <label class="field"><span>公式 <em>用 {指标id} 引用其他指标，如 {act} / NULLIF({bp}, 0)</em></span><textarea v-model="current.expr" class="mono" rows="3" spellcheck="false"></textarea></label>
                <label class="field sl-narrow"><span>插入引用</span><select @change="insertRef(current, $event)"><option value="">选择指标…</option><option v-for="m in content.metrics.filter(m => m !== current)" :key="m.id" :value="m.id">{{ m.label || m.id }}（{{ m.id }}）</option></select></label>
              </template>
              <template v-else-if="current.type === 'template'">
                <label class="field sl-narrow"><span>模型</span><select v-model="current.model"><option value="">选择模型</option><option v-for="m in content.models" :key="m.id" :value="m.id">{{ m.label || m.id }}</option></select></label>
                <label class="field"><span>SQL 模板</span><textarea v-model="current.sql" class="mono" rows="12" spellcheck="false"></textarea></label>
                <details class="sl-tip"><summary>可用占位符</summary><p class="sl-hint-box mono" v-pre>{{t}} {{joins}} {{filters}} {{time_start}} {{time_end}} {{ly_start}} {{ly_end}} {{period_start}} {{period_end}} {{ly_period_start}} {{ly_period_end}} {{dims_select}} {{dims_group}} {{dims_outer}} {{group_by}} {{group_by_outer}}</p></details>
                <div class="field"><span>支持的维度</span>
                  <div class="sl-chips"><button v-for="d in allDimensions" :key="d.id" type="button" class="sl-chip" :class="{ on: (current.dimensions || []).includes(d.id) }" @click="toggleField(current, 'dimensions', d.id)">{{ d.label }}</button></div>
                </div>
              </template>
            </fieldset>
            <details :key="formKey" class="sl-advanced" :open="isNewItem">
              <summary>高级设置 <small>id、类型、单位等，一般不用改</small></summary>
              <div class="sl-grid-3">
                <label class="field"><span>id <em>改名会同步更新所有引用</em></span><input :value="current.id" class="mono" @change="renameCurrent" /></label>
                <label class="field"><span>类型</span><select :value="current.type" @change="changeType(current, $event)"><option v-for="t in METRIC_TYPES" :key="t.value" :value="t.value">{{ t.label }}</option></select></label>
                <label class="field"><span>单位 <em>决定结果怎么显示</em></span><select :value="current.unit || ''" @change="setText(current, 'unit', $event.target.value)"><option v-for="u in UNIT_OPTIONS" :key="u.value" :value="u.value">{{ u.label }}</option></select></label>
              </div>
              <div class="sl-grid-3">
                <label v-if="current.type === 'simple'" class="field"><span>时间范围</span><select :value="current.time_scope || 'window'" @change="current.time_scope = $event.target.value"><option v-for="s in TIME_SCOPES" :key="s.value" :value="s.value">{{ s.label }}</option></select></label>
                <label class="sl-check"><input type="checkbox" :checked="!!current.hidden" @change="setFlag(current, 'hidden', $event.target.checked)" /><span>中间量<small>只给其他指标引用，不能直接查</small></span></label>
              </div>
            </details>
          </form>

          <!-- 维度 -->
          <form v-else-if="current && tab === 'dimensions'" class="sl-form" @submit.prevent>
            <fieldset class="sl-group"><legend>基本信息</legend>
              <label class="field"><span>名称</span><input v-model="current.label" /></label>
              <label class="field"><span>别名 <em>问答里这些说法都能识别，逗号或顿号分隔</em></span><input :value="joinAliases(current.aliases)" @change="setList(current, 'aliases', $event.target.value)" /></label>
              <label class="field"><span>说明</span><textarea v-model="current.description" rows="2"></textarea></label>
            </fieldset>
            <fieldset class="sl-group"><legend>取值列表 <em>业务枚举值；问答里写中文名或别名也能识别</em></legend>
              <table class="sl-table sl-edit">
                <thead><tr><th>库里的写法</th><th>显示名</th><th>别名</th><th></th></tr></thead>
                <tbody>
                  <tr v-for="(v, i) in current.values || []" :key="i">
                    <td><input v-model.trim="v.value" class="mono" aria-label="取值" /></td>
                    <td><input v-model="v.label" aria-label="取值名称" /></td>
                    <td><input :value="joinAliases(v.aliases)" aria-label="取值别名" @change="setList(v, 'aliases', $event.target.value)" /></td>
                    <td class="sl-row-action"><button class="sl-icon-btn" type="button" aria-label="删除取值" @click="current.values.splice(i, 1)">×</button></td>
                  </tr>
                  <tr v-if="!(current.values || []).length"><td colspan="4" class="muted">开放取值，未列举</td></tr>
                </tbody>
              </table>
              <button class="btn-text sl-add" type="button" @click="pushRow(current, 'values', { value: '', label: '' })">＋ 添加取值</button>
            </fieldset>
            <fieldset v-if="!(current.values || []).length" class="sl-group"><legend>值别名 <em>用户常用简称 → 规范名，问答时自动替换（如「华西院」→「四川大学华西医院」）</em></legend>
              <table class="sl-table sl-edit">
                <thead><tr><th>别名（用户说法）</th><th>规范名（库里写法）</th><th></th></tr></thead>
                <tbody>
                  <tr v-for="(canonical, alias) in current.value_aliases || {}" :key="alias">
                    <td><input :value="alias" class="mono" aria-label="别名" @change="setVaAlias(current, alias, $event.target.value)" /></td>
                    <td><input :value="canonical" aria-label="规范名" @change="setVaValue(current, alias, $event.target.value)" /></td>
                    <td class="sl-row-action"><button class="sl-icon-btn" type="button" aria-label="删除别名" @click="removeVaRow(current, alias)">×</button></td>
                  </tr>
                  <tr v-if="!Object.keys(current.value_aliases || {}).length"><td colspan="3" class="muted">暂无值别名</td></tr>
                </tbody>
              </table>
              <button class="btn-text sl-add" type="button" @click="addVaRow(current)">＋ 添加别名</button>
            </fieldset>
            <details :key="formKey" class="sl-advanced" :open="isNewItem">
              <summary>数据绑定 <small>已绑定 {{ bindingRows(current).filter(r => r.binding).length }} 个模型 · 技术配置，一般不用改</small></summary>
              <p class="muted sl-advanced-hint">每张表上这个维度对应哪一列。表达式留空 = 这张表不能按它拆；值映射每行「业务值=表上值」，用于不同表写法不一致的情况。</p>
              <table class="sl-table sl-edit">
                <thead><tr><th>模型</th><th>表达式 expr</th><th>值映射 value_map</th></tr></thead>
                <tbody>
                  <tr v-for="row in bindingRows(current).filter(r => r.binding || showUnbound).sort((a, b) => Number(!!b.binding) - Number(!!a.binding))" :key="row.id" :class="{ unbound: !row.binding }">
                    <td><b>{{ row.model?.label || row.id }}</b><small class="mono">{{ row.id }}</small><small v-if="!row.model" class="danger">模型不存在</small></td>
                    <td><input :value="row.binding?.expr || ''" class="mono" placeholder="不可用" :aria-label="row.id + ' 绑定表达式'" @change="setBinding(current, row.id, 'expr', $event.target.value)" /></td>
                    <td><textarea :value="formatValueMap(row.binding?.value_map)" class="mono sl-autosize" :rows="Math.max(1, formatValueMap(row.binding?.value_map).split('\n').length)" placeholder="—" :aria-label="row.id + ' 值映射'" @change="setBinding(current, row.id, 'value_map', $event.target.value)"></textarea></td>
                  </tr>
                  <tr v-if="!bindingRows(current).length"><td colspan="3" class="muted">还没有语义模型</td></tr>
                </tbody>
              </table>
              <button v-if="bindingRows(current).some(r => !r.binding)" class="btn-text sl-add" type="button" @click="showUnbound = !showUnbound">
                {{ showUnbound ? '收起未绑定的模型' : `展开未绑定的 ${bindingRows(current).filter(r => !r.binding).length} 个模型（在这里填表达式即可绑定）` }}
              </button>
              <label class="field sl-narrow"><span>id <em>改名会同步更新所有引用</em></span><input :value="current.id" class="mono" @change="renameCurrent" /></label>
            </details>
          </form>

          <!-- 语义模型 -->
          <form v-else-if="current" class="sl-form" @submit.prevent>
            <fieldset class="sl-group"><legend>基本信息</legend>
              <div class="sl-grid-2">
                <label class="field"><span>名称</span><input v-model="current.label" /></label>
                <label class="field"><span>事实表</span><input v-model.trim="current.table" class="mono" /></label>
              </div>
              <div class="sl-grid-3">
                <label class="field"><span>时间表达式 <em>留空 = 无时间列</em></span><input :value="current.time?.expr || ''" class="mono" placeholder="{t}.year_month" @change="setTime(current, 'expr', $event.target.value)" /></label>
                <label class="field"><span>时间粒度</span><select :value="current.time?.grain || 'month'" :disabled="!current.time" @change="setTime(current, 'grain', $event.target.value)"><option v-for="g in GRAINS" :key="g" :value="g">{{ g === 'month' ? '月' : '日' }}</option></select></label>
                <label class="field"><span>数据最新到</span><input :value="content.data_boundaries?.[current.id] || ''" placeholder="YYYY-MM" @change="setBoundary(current.id, $event.target.value)" /></label>
              </div>
            </fieldset>
            <fieldset class="sl-group"><legend>关联表 <em>表达式里用 {关联id}.列名 引用，{t} 是事实表</em></legend>
              <table class="sl-table sl-edit">
                <thead><tr><th>id</th><th>表</th><th>关联条件</th><th></th></tr></thead>
                <tbody>
                  <tr v-for="(j, i) in current.joins || []" :key="i">
                    <td><input v-model.trim="j.id" class="mono" aria-label="关联 id" /></td>
                    <td><input v-model.trim="j.table" class="mono" aria-label="关联表" /></td>
                    <td><input v-model="j.on" class="mono" placeholder="{product}.code = {t}.code" aria-label="关联条件" /></td>
                    <td class="sl-row-action"><button class="sl-icon-btn" type="button" aria-label="删除关联" @click="current.joins.splice(i, 1)">×</button></td>
                  </tr>
                  <tr v-if="!(current.joins || []).length"><td colspan="4" class="muted">无关联表</td></tr>
                </tbody>
              </table>
              <button class="btn-text sl-add" type="button" @click="pushRow(current, 'joins', { id: '', table: '', on: '' })">＋ 添加关联</button>
            </fieldset>
            <fieldset class="sl-group"><legend>度量 <em>filter 是该度量固定附带的条件</em></legend>
              <table class="sl-table sl-edit">
                <thead><tr><th>id</th><th>聚合</th><th>表达式</th><th>过滤</th><th></th></tr></thead>
                <tbody>
                  <tr v-for="(ms, i) in current.measures || []" :key="i">
                    <td><input v-model.trim="ms.id" class="mono" aria-label="度量 id" /></td>
                    <td><select v-model="ms.agg" aria-label="聚合方式"><option v-for="a in AGGREGATIONS" :key="a" :value="a">{{ a }}</option></select></td>
                    <td><input v-model="ms.expr" class="mono" placeholder="{t}.amount" aria-label="度量表达式" /></td>
                    <td><input :value="ms.filter || ''" class="mono" placeholder="—" aria-label="度量过滤" @change="setText(ms, 'filter', $event.target.value)" /></td>
                    <td class="sl-row-action"><button class="sl-icon-btn" type="button" aria-label="删除度量" @click="current.measures.splice(i, 1)">×</button></td>
                  </tr>
                  <tr v-if="!(current.measures || []).length"><td colspan="5" class="muted">还没有度量（模板指标可以不用）</td></tr>
                </tbody>
              </table>
              <button class="btn-text sl-add" type="button" @click="pushRow(current, 'measures', { id: '', agg: 'sum', expr: '' })">＋ 添加度量</button>
            </fieldset>
            <details :key="formKey" class="sl-advanced" :open="isNewItem">
              <summary>高级设置 <small>id、公开数据，一般不用改</small></summary>
              <label class="field sl-narrow"><span>id <em>改名会同步更新所有引用</em></span><input :value="current.id" class="mono" @change="renameCurrent" /></label>
              <label class="sl-check"><input type="checkbox" :checked="!!current.public" @change="setFlag(current, 'public', $event.target.checked)" /><span>公开数据<small>受限账号查不到组织维度时也放行（如只有全公司整体值的 LT）</small></span></label>
            </details>
          </form>
        </section>
      </div>

      <details class="sl-card sl-json" @toggle="toggleJson">
        <summary>高级：直接编辑 JSON</summary>
        <p class="muted">编辑整份语义层内容，点「应用」替换编辑区（仍需保存草稿才会落库）。</p>
        <textarea v-model="jsonText" class="mono" rows="22" spellcheck="false" aria-label="语义层 JSON"></textarea>
        <div class="sl-json-actions">
          <button class="btn-g" type="button" @click="applyJson">应用</button>
          <button class="btn-text" type="button" @click="refreshJson">从编辑区重新载入</button>
          <span v-if="jsonError" class="sl-error-text">{{ jsonError }}</span>
        </div>
      </details>
    </template>
  </main>
</template>

<style scoped>
.sl-page{flex:1;min-height:0;overflow:auto;padding:clamp(16px,2.6vw,32px);color:var(--ink);background:var(--bg,#f7f7f9)}
.muted{color:var(--ink-2);font-size:13px}.mono{font-family:var(--mono-font);font-size:12.5px}.nowrap{white-space:nowrap}.danger{color:var(--accent)}
/* 全局 .field input 会把复选框撑成整行宽，页面内统一改回原生大小 */
.sl-page input[type=checkbox]{width:16px;height:16px;flex:none;margin:0;padding:0;border-radius:4px;accent-color:var(--accent)}

/* 顶栏 */
.sl-top{display:flex;align-items:flex-end;justify-content:space-between;gap:16px;flex-wrap:wrap;margin-bottom:12px}
.sl-title h1{font-size:26px;margin:0}.sl-title p{margin:6px 0 0;color:var(--ink-2);font-size:13.5px}
.sl-toolbar{display:flex;gap:8px}
.sl-status-bar{background:var(--surface,#fff);border:1px solid var(--line);border-radius:12px;padding:10px 14px;margin-bottom:14px;display:grid;gap:8px}
.sl-status-line{display:flex;align-items:center;flex-wrap:wrap;gap:6px 10px;font-size:13px}
.sl-sep{width:1px;height:14px;background:var(--line-strong)}
.sl-status-actions{margin-left:auto;display:flex;gap:14px}
.sl-pill{display:inline-flex;align-items:center;padding:2px 9px;border-radius:999px;font-size:12px;font-weight:600;background:#f2f4f7;color:#445160;white-space:nowrap}
.sl-pill.pub{background:#e7f4ee;color:var(--success)}.sl-pill.draft{background:#fdf3e1;color:var(--warning)}.sl-pill.dirty{background:var(--accent-soft);color:var(--accent)}
.sl-note-row{display:flex}.sl-note{flex:1;min-width:0;border:1px solid var(--line);border-radius:8px;padding:6px 10px;font:inherit;font-size:13px;background:#fff}
.sl-diff{margin:0;font-size:12.5px;color:var(--ink-2);overflow-wrap:anywhere}.sl-diff span{margin-right:12px}
.sl-history{border-top:1px solid var(--line);padding-top:8px;overflow-x:auto}
.sl-error,.sl-error-text{color:var(--accent);font-size:13px}.sl-notice{color:var(--success);font-size:13px;margin:0 0 10px}.sl-error{margin:0 0 10px}

.sl-card{background:var(--surface,#fff);border:1px solid var(--line);border-radius:12px;padding:14px 16px;margin-bottom:14px}
.sl-report header{display:flex;align-items:baseline;gap:10px;margin-bottom:8px}.sl-report header .btn-text{margin-left:auto}
.sl-report:not(.ok){border-color:rgba(166,56,56,.35)}.sl-report.ok{border-color:rgba(34,114,87,.35)}.sl-ok-line{margin:0;font-size:13px}
.sl-probe{background:#fdf6e7;color:var(--warning);border-radius:8px;padding:7px 10px;font-size:13px;margin:0 0 8px}

/* 表格 */
.sl-table{width:100%;border-collapse:collapse;font-size:13px}
.sl-table th{background:#f6f7f9;color:#445160;font-weight:650;text-align:left;padding:7px 10px;white-space:nowrap;border-bottom:1px solid var(--line)}
.sl-table td{padding:6px 10px;border-top:1px solid var(--line);vertical-align:middle;overflow-wrap:anywhere}
.sl-table .num{text-align:right;font-variant-numeric:tabular-nums;white-space:nowrap}
.sl-table td small{display:block;color:var(--ink-2)}
.sl-edit td{padding:4px 6px}.sl-edit input,.sl-edit select,.sl-edit textarea{width:100%;border:1px solid transparent;border-radius:6px;padding:5px 7px;font:inherit;background:transparent}
.sl-edit input:hover,.sl-edit textarea:hover,.sl-edit select:hover{border-color:var(--line)}
.sl-edit input:focus,.sl-edit textarea:focus,.sl-edit select:focus{border-color:var(--accent);background:#fff;outline:0}
.sl-edit textarea{resize:vertical;min-height:30px}.sl-edit textarea.sl-autosize{resize:none;overflow:hidden;line-height:1.5}.sl-edit tr.unbound td{color:var(--ink-3)}
.sl-row-action{width:36px;text-align:center}
.sl-icon-btn{width:26px;height:26px;border:0;border-radius:6px;background:transparent;color:var(--ink-3);font-size:17px;line-height:1;cursor:pointer}
.sl-icon-btn:hover{background:var(--accent-soft);color:var(--accent)}
.sl-add{margin-top:6px}

/* 分区 tab */
.sl-tabs{display:flex;gap:4px;border-bottom:1px solid var(--line);margin-bottom:14px}
.sl-tabs button{border:0;border-bottom:2px solid transparent;background:none;padding:9px 14px;font:inherit;font-size:14px;cursor:pointer;color:var(--ink-2);display:inline-flex;align-items:center;gap:6px}
.sl-tabs button small{font-size:11.5px;background:#f2f4f7;color:var(--ink-2);border-radius:999px;padding:0 7px}
.sl-tabs button[aria-pressed=true]{color:var(--accent);border-color:var(--accent);font-weight:650}
.sl-tabs button[aria-pressed=true] small{background:var(--accent-soft);color:var(--accent)}

/* 通用小控件 */
.sl-input{width:100%;min-width:0;border:1px solid var(--line);border-radius:8px;padding:7px 10px;font:inherit;font-size:13px;background:#fff}
.sl-input:focus{border-color:var(--accent);outline:0;box-shadow:0 0 0 3px rgba(var(--accent-rgb),.10)}
.sl-input:disabled{background:#f6f7f9;color:var(--ink-3)}
.sl-chips{display:flex;flex-wrap:wrap;gap:6px}
.sl-chip{border:1px solid var(--line-strong);border-radius:999px;background:#fff;padding:4px 12px;font:inherit;font-size:13px;white-space:nowrap;cursor:pointer;color:var(--ink)}
.sl-chip:hover{border-color:var(--accent)}.sl-chip.on{border-color:var(--accent);background:var(--accent-soft);color:var(--accent);font-weight:600}
.sl-chip.small{padding:2px 9px;font-size:12px}
.sl-tag{display:inline-block;margin:2px 6px 2px 0;padding:1px 8px;border-radius:999px;background:#f2f4f7;font-size:12px}
.sl-empty-line{margin:6px 2px}

/* 试算 */
.sl-trial{display:grid;grid-template-columns:minmax(300px,360px) minmax(0,1fr);gap:16px;align-items:start}
.sl-graph{height:calc(100vh - 230px);min-height:460px}
.sl-builder{background:var(--surface,#fff);border:1px solid var(--line);border-radius:12px;display:grid}
.sl-block{padding:12px 14px;border-bottom:1px solid var(--line);display:grid;gap:8px}
.sl-block-head{display:flex;align-items:baseline;gap:8px}.sl-block-head h3{margin:0;font-size:14px}.sl-block-head small{color:var(--ink-2);font-size:12px}
.sl-block-head .btn-text{margin-left:auto;font-size:13px}
.sl-metric-list{max-height:280px;overflow:auto;border:1px solid var(--line);border-radius:8px;padding:4px}
.sl-metric{display:flex;align-items:flex-start;gap:9px;padding:6px 8px;border-radius:6px;cursor:pointer}
.sl-metric input{margin-top:2px}.sl-metric:hover{background:#f6f7f9}.sl-metric.on{background:var(--accent-soft)}
.sl-metric-text{display:grid;min-width:0}.sl-metric-text b{font-size:13px;font-weight:600}.sl-metric-text small{font-size:11.5px;color:var(--ink-2);overflow-wrap:anywhere}
.sl-filter{display:grid;grid-template-columns:minmax(0,1fr) 92px 26px;gap:6px;align-items:center;padding:8px;border:1px solid var(--line);border-radius:8px}
.sl-filter-values{grid-column:1/-1}.sl-value-picks{grid-column:1/-1;display:flex;flex-wrap:wrap;gap:5px}
.sl-segment{display:flex;background:#f2f4f7;border-radius:8px;padding:3px;gap:2px}
.sl-segment button{flex:1;border:0;background:transparent;border-radius:6px;padding:5px 6px;font:inherit;font-size:12.5px;cursor:pointer;color:var(--ink-2);white-space:nowrap}
.sl-segment button[aria-checked=true]{background:#fff;color:var(--ink);font-weight:600;box-shadow:0 1px 2px rgba(0,0,0,.08)}
.sl-pair{display:grid;grid-template-columns:1fr 1fr;gap:6px}
.sl-more-options summary{cursor:pointer;font-size:13.5px;font-weight:600}.sl-more-options summary small{font-weight:400;color:var(--ink-2);margin-left:6px}
.sl-more-options[open]{gap:8px}
.sl-run{padding:12px 14px;display:flex;align-items:center;gap:12px;border-bottom:1px solid var(--line);background:#fafbfc;border-radius:12px 12px 0 0}
.sl-run b{font-size:14px}.sl-run .btn-p{min-width:96px;margin-left:auto}

.sl-output{background:var(--surface,#fff);border:1px solid var(--line);border-radius:12px;padding:14px 16px;min-height:420px;display:grid;gap:10px;align-content:start;min-width:0}
.sl-placeholder{display:grid;place-content:center;text-align:center;min-height:380px;color:var(--ink-2);max-width:420px;margin:0 auto}
.sl-placeholder b{color:var(--ink);font-size:15px}.sl-placeholder p{font-size:13px;line-height:1.6}
.sl-result-error{border:1px solid rgba(166,56,56,.35);background:#fdf2f2;border-radius:10px;padding:10px 12px;font-size:13px}
.sl-result-error.soft{border-color:rgba(152,103,22,.35);background:#fdf6e7}.sl-result-error p{margin:4px 0 0}
.sl-result-tabs{display:flex;align-items:center;gap:4px;border-bottom:1px solid var(--line)}
.sl-result-tabs button{border:0;border-bottom:2px solid transparent;background:none;padding:7px 10px;font:inherit;font-size:13.5px;cursor:pointer;color:var(--ink-2)}
.sl-result-tabs button small{color:var(--ink-3);margin-left:3px}
.sl-result-tabs button[aria-selected=true]{color:var(--ink);border-color:var(--accent);font-weight:600}
.sl-result-meta{margin-left:auto;font-size:12px}
.sl-ranges{margin:0;display:flex;flex-wrap:wrap;align-items:center;gap:4px 6px;font-size:12px}
.sl-table-wrap{overflow:auto;max-height:520px;border:1px solid var(--line);border-radius:8px}
.sl-result-table th{position:sticky;top:0}
.sl-code{border:1px solid var(--line);border-radius:8px;background:#f8f9fb;overflow:hidden}
.sl-code-head{display:flex;justify-content:space-between;align-items:center;padding:6px 12px;border-bottom:1px solid var(--line);background:#f2f4f7}
.sl-code pre{margin:0;padding:12px 14px;max-height:520px;overflow:auto;white-space:pre-wrap;overflow-wrap:anywhere;line-height:1.55}

/* 编辑 */
.sl-layout{display:grid;grid-template-columns:minmax(240px,300px) minmax(0,1fr);gap:16px;margin-bottom:14px;align-items:start}
.sl-index{background:var(--surface,#fff);border:1px solid var(--line);border-radius:12px;padding:12px;display:grid;gap:8px;position:sticky;top:0;max-height:calc(100dvh - 140px);grid-template-rows:auto auto minmax(0,1fr)}
.sl-index-head{display:flex;gap:6px}.sl-add-btn{white-space:nowrap;padding-inline:12px}
.sl-type-filter{display:flex;flex-wrap:wrap;gap:4px}
.sl-type-filter button{border:1px solid var(--line);border-radius:999px;background:#fff;padding:2px 9px;font:inherit;font-size:12px;cursor:pointer;color:var(--ink-2)}
.sl-type-filter button[aria-checked=true]{border-color:var(--accent);color:var(--accent);background:var(--accent-soft)}
.sl-index-list{overflow:auto;min-height:0;margin:0 -4px;padding:0 4px}
.sl-item{display:flex;align-items:center;justify-content:space-between;gap:8px;width:100%;border:0;background:transparent;color:inherit;text-align:left;cursor:pointer;font:inherit;padding:7px 9px;border-radius:7px}
.sl-item:hover{background:#f6f7f9}.sl-item.chosen{background:var(--accent-soft)}.sl-item.chosen .sl-item-main b{color:var(--accent)}
.sl-item-main{display:grid;min-width:0}.sl-item-main b{font-size:13px;font-weight:600;overflow-wrap:anywhere}.sl-item-main small{font-size:11px;color:var(--ink-3);overflow-wrap:anywhere}
.sl-item-tags{display:flex;gap:4px;flex:none}.sl-item-tags small{font-size:11px;color:var(--ink-3)}
.sl-type{font-size:11px;padding:0 7px;border-radius:999px;background:#eef2f7;color:#4a5a6e;white-space:nowrap;line-height:18px}
.sl-type.derived{background:#eef4ff;color:#3559a8}.sl-type.template{background:#f5efff;color:#6a43b0}.sl-type.hidden{background:#f2f4f7;color:var(--ink-3)}
/* 公开数据：对受限账号放行的模型 */
.sl-type.public{background:#e7f4ee;color:var(--success)}

.sl-content{background:var(--surface,#fff);border:1px solid var(--line);border-radius:12px;padding:16px 18px;min-width:0;min-height:300px}
.sl-form{display:grid;gap:14px}
.sl-form-head{display:flex;align-items:flex-start;justify-content:space-between;gap:12px}
.sl-form-head h2{font-size:18px;margin:0}.sl-form-head small{color:var(--ink-3)}
.sl-group{border:0;border-top:1px solid var(--line);margin:0;padding:12px 0 0;display:grid;gap:10px;min-width:0}
.sl-group legend{font-size:13px;font-weight:650;padding:0 8px 0 0;color:var(--ink)}.sl-group legend em{font-style:normal;font-weight:400;color:var(--ink-2);font-size:12px;margin-left:6px}
.sl-grid-2,.sl-grid-3{display:grid;gap:10px;align-items:end}.sl-grid-2{grid-template-columns:repeat(2,minmax(0,1fr))}.sl-grid-3{grid-template-columns:repeat(3,minmax(0,1fr))}
.sl-form .field input,.sl-form .field select,.sl-form .field textarea{border-radius:8px;padding:7px 10px}
.sl-check{display:flex;align-items:flex-start;gap:8px;padding:8px 0;cursor:pointer;font-size:13px}.sl-check input{margin-top:2px}
.sl-check small{display:block;color:var(--ink-2);font-size:11.5px}
.sl-narrow{max-width:360px}
.sl-hint-box{margin:0;background:#f6f7f9;border-radius:8px;padding:8px 10px;color:var(--ink-2);font-size:11.5px;line-height:1.7;overflow-wrap:anywhere}
.sl-derived{display:grid;gap:4px;background:#f6f8fa;border-radius:10px;padding:10px 12px;font-size:13px}
.sl-derived div{display:grid;grid-template-columns:56px minmax(0,1fr);gap:10px;align-items:baseline}.sl-derived div small{margin-left:6px}.sl-derived code{overflow-wrap:anywhere}
.sl-foot{margin:0;font-size:12px}
.sl-json summary{cursor:pointer;font-weight:600;font-size:13.5px}.sl-json textarea{width:100%;border:1px solid var(--line);border-radius:8px;padding:10px;resize:vertical;margin-top:6px}
.sl-json-actions{display:flex;align-items:center;gap:10px;margin-top:8px}

/* 实时检查、依赖、问题定位 */
.sl-live{border:0;background:none;font:inherit;font-size:12.5px;padding:0;white-space:nowrap}.sl-live.ok{color:var(--success)}
.sl-live.bad{color:var(--accent);cursor:pointer;font-weight:600}.sl-live.bad:hover{text-decoration:underline}
.sl-clickable{cursor:pointer}.sl-clickable:hover td{background:var(--accent-soft)}
.sl-flag{display:inline-block;width:7px;height:7px;border-radius:50%;margin-right:6px;vertical-align:middle;transform:translateY(-1px)}
.sl-flag.error{background:var(--accent)}.sl-flag.changed{background:var(--warning)}
.sl-form-head > div:first-child{display:flex;flex-wrap:wrap;align-items:baseline;gap:4px 10px}.sl-form-head > div:first-child small{flex-basis:100%;order:3}
.sl-form-actions{display:flex;align-items:center;gap:12px;flex:none}
.sl-issues{border:1px solid rgba(166,56,56,.35);background:#fdf2f2;border-radius:10px;padding:10px 12px;font-size:13px;margin:12px 0 0}
.sl-issues ul{margin:6px 0 0;padding-left:18px}.sl-issues li{margin:2px 0;overflow-wrap:anywhere}
.sl-content > .sl-derived{margin-top:12px}
.sl-deps{display:grid;gap:6px;margin:10px 0 14px;font-size:13px}.sl-deps > div{display:flex;flex-wrap:wrap;align-items:center;gap:6px}
.sl-deps > div > .muted{width:56px;flex:none}
.sl-ref{border:1px solid var(--line);border-radius:999px;background:#fff;padding:2px 10px;font:inherit;font-size:12px;cursor:pointer;color:var(--ink)}
.sl-ref:hover{border-color:var(--accent);color:var(--accent)}.sl-ref.missing{border-style:dashed;color:var(--accent)}

/* 高级设置：技术性、很少改的字段收起来 */
.sl-advanced{border-top:1px solid var(--line);padding-top:10px}
.sl-advanced > summary{cursor:pointer;font-size:13px;font-weight:650;color:var(--ink);list-style-position:inside}
.sl-advanced > summary small{font-weight:400;color:var(--ink-2);margin-left:8px}
.sl-advanced[open]{display:grid;gap:10px}.sl-advanced[open] > summary{margin-bottom:2px}
.sl-advanced-hint{margin:0;font-size:12.5px}
.sl-tip > summary{cursor:pointer;font-size:12.5px;color:var(--ink-2)}.sl-tip .sl-hint-box{margin-top:6px}

/* 新建表单 */
.sl-create{display:grid;gap:8px;border:1px solid var(--accent);border-radius:10px;padding:10px 12px;background:#fffafa}
.sl-create > b{font-size:13.5px}.sl-create .field input{padding:7px 10px;border-radius:8px}
.sl-create-types{display:grid;gap:6px}
.sl-create-types button{display:grid;gap:1px;text-align:left;border:1px solid var(--line);border-radius:8px;background:#fff;padding:6px 10px;font:inherit;cursor:pointer}
.sl-create-types button b{font-size:13px}.sl-create-types button small{font-size:11.5px;color:var(--ink-2)}
.sl-create-types button[aria-checked=true]{border-color:var(--accent);background:var(--accent-soft)}.sl-create-types button[aria-checked=true] b{color:var(--accent)}
.sl-create-actions{display:flex;align-items:center;gap:10px}

@media(max-width:1100px){.sl-trial{grid-template-columns:1fr}.sl-grid-3{grid-template-columns:repeat(2,minmax(0,1fr))}}
@media(max-width:850px){.sl-page{padding:12px}.sl-layout{grid-template-columns:1fr}.sl-index{position:static;max-height:300px}.sl-grid-2,.sl-grid-3{grid-template-columns:1fr}.sl-status-actions{margin-left:0}}
</style>
