<script setup>
import { computed, onMounted, reactive, ref } from 'vue'
import { api } from '../api/backend.js'
import { formatDate, showToast } from '../store.js'

const loading = ref(true)
const events = ref([])
const selectedEvent = ref(null)
const filters = reactive({
  actor_id: '',
  action: '',
  resource_id: '',
  since: '',
  until: '',
})
const page = reactive({ limit: 50, offset: 0 })

function dayBoundaryIso(ymd, endOfDay = false) {
  const text = String(ymd || '').trim()
  if (!/^\d{4}-\d{2}-\d{2}$/.test(text)) return ''
  const stamp = endOfDay ? `${text}T23:59:59.999Z` : `${text}T00:00:00Z`
  const date = new Date(stamp)
  return Number.isNaN(date.getTime()) ? '' : date.toISOString()
}

function openDatePicker(event) {
  const input = event.currentTarget?.parentElement?.querySelector('input[type="date"]')
  if (!input) return
  try {
    if (typeof input.showPicker === 'function') input.showPicker()
    else input.focus()
  } catch {
    input.focus()
  }
}

const filterParams = computed(() => {
  const params = { limit: page.limit, offset: page.offset }
  if (filters.actor_id.trim()) params.actor_id = filters.actor_id.trim()
  if (filters.action.trim()) params.action = filters.action.trim()
  if (filters.resource_id.trim()) params.resource_id = filters.resource_id.trim()
  const since = dayBoundaryIso(filters.since)
  const until = dayBoundaryIso(filters.until, true)
  if (since) params.since = since
  if (until) params.until = until
  return params
})

async function reload() {
  loading.value = true
  try {
    events.value = await api.auditEvents(filterParams.value)
  } catch (error) {
    showToast('审计日志加载失败：' + error.message)
  } finally {
    loading.value = false
  }
}

function search() {
  page.offset = 0
  selectedEvent.value = null
  void reload()
}

function prevPage() {
  page.offset = Math.max(0, page.offset - page.limit)
  selectedEvent.value = null
  void reload()
}

function nextPage() {
  if (events.value.length < page.limit) return
  page.offset += page.limit
  selectedEvent.value = null
  void reload()
}

function operationLabel(action) {
  const labels = {
    'auth.login_succeeded': '登录成功',
    'auth.login_failed': '登录失败',
    'security.access_denied': '访问拒绝',
    'http.operation': '功能操作',
  }
  return labels[action] || action
}

function statusCode(row) {
  return row.metadata?.status_code ?? '—'
}

function actorLabel(row) {
  return row.actor_display_name || row.actor_username || row.actor_id
}

function toggleMetadata(row) {
  selectedEvent.value = selectedEvent.value?.id === row.id ? null : row
}

function metadataText(row) {
  return JSON.stringify(row.metadata || {}, null, 2)
}

onMounted(() => {
  void reload()
})
</script>

<template>
  <div class="page-shell">
    <header class="page-head">
      <div>
        <h1>审计日志</h1>
        <p>记录登录、访问拒绝和后台功能操作。问答执行详情请在运行轨迹中查看。</p>
      </div>
    </header>

    <section class="panel filters">
      <label class="f-actor"><span>操作者 ID</span><input v-model="filters.actor_id" placeholder="精确匹配 ID" @keyup.enter="search" /></label>
      <label class="f-action"><span>动作类型</span><input v-model="filters.action" placeholder="如 auth.login_succeeded" @keyup.enter="search" /></label>
      <label class="f-resource"><span>资源</span><input v-model="filters.resource_id" placeholder="精确匹配路径" @keyup.enter="search" /></label>
      <label class="f-date">
        <span>起始日期（UTC）</span>
        <span class="date-wrap">
          <button type="button" class="date-face" @click="openDatePicker"><span v-if="filters.since" class="date-value">{{ filters.since }}</span><span v-else class="date-ph">选择日期</span></button>
          <input v-model="filters.since" type="date" class="date-ghost" tabindex="-1" aria-hidden="true" />
        </span>
      </label>
      <label class="f-date">
        <span>截止日期（UTC）</span>
        <span class="date-wrap">
          <button type="button" class="date-face" @click="openDatePicker"><span v-if="filters.until" class="date-value">{{ filters.until }}</span><span v-else class="date-ph">选择日期</span></button>
          <input v-model="filters.until" type="date" class="date-ghost" tabindex="-1" aria-hidden="true" />
        </span>
      </label>
      <button class="btn-p filter-go" type="button" @click="search">查询</button>
    </section>

    <section class="panel table-card">
      <div class="meta-row">
        <span>本页 {{ events.length }} 条记录 · 每页 {{ page.limit }} 条</span>
        <div class="pager">
          <button type="button" class="btn-g" :disabled="page.offset <= 0" @click="prevPage">上一页</button>
          <button type="button" class="btn-g" :disabled="events.length < page.limit" @click="nextPage">下一页</button>
        </div>
      </div>
      <div v-if="loading" class="loading-state">加载中…</div>
      <div v-else class="table-wrap">
        <table>
          <thead><tr><th>时间（UTC）</th><th>操作者</th><th>事件</th><th>资源</th><th>状态</th><th>请求 ID</th><th>详情</th></tr></thead>
          <tbody>
            <tr v-if="!events.length"><td colspan="7" class="empty">暂无匹配的审计记录。</td></tr>
            <template v-for="row in events" :key="row.id">
              <tr>
                <td>{{ formatDate(row.created_at) }}</td>
                <td><strong>{{ actorLabel(row) }}</strong><code v-if="actorLabel(row) !== row.actor_id">{{ row.actor_id }}</code></td>
                <td><span class="pill" :class="row.action">{{ operationLabel(row.action) }}</span><small>{{ row.action }}</small></td>
                <td><code>{{ row.resource_id }}</code></td>
                <td>{{ statusCode(row) }}</td>
                <td><code>{{ row.metadata?.request_id || '—' }}</code></td>
                <td><button type="button" class="detail-button" @click="toggleMetadata(row)">{{ selectedEvent?.id === row.id ? '收起' : '查看' }}</button></td>
              </tr>
              <tr v-if="selectedEvent?.id === row.id" class="detail-row"><td colspan="7"><pre>{{ metadataText(row) }}</pre></td></tr>
            </template>
          </tbody>
        </table>
      </div>
    </section>
  </div>
</template>

<style scoped>
.page-head { margin-bottom: 14px; }
.page-head h1 { font-size: 20px; margin: 0 0 4px; }
.page-head p { color: var(--ink-3); font-size: 13px; margin: 0; }
.filters { align-items: end; display: flex; flex-wrap: wrap; gap: 12px 14px; margin-bottom: 12px; padding: 14px 16px; }
.filters label { color: var(--ink-3); display: grid; font-size: 12px; gap: 4px; }
.filters .f-actor { width: 150px; }
.filters .f-action { width: 182px; }
.filters .f-resource { width: 190px; }
.filters .f-date { width: 142px; }
.filters input { border: 1px solid var(--line); border-radius: 8px; font: 13px var(--body-font); min-height: 34px; padding: 6px 8px; width: 100%; }
.date-wrap { display: block; position: relative; }
.date-face { align-items: center; background: #fff; border: 1px solid var(--line); border-radius: 8px; color: var(--ink); cursor: pointer; display: flex; font: 13px var(--body-font); min-height: 34px; padding: 6px 8px; text-align: left; width: 100%; }
.date-face:hover { border-color: var(--accent); }
.date-ph { color: var(--ink-3); }
.date-value { color: var(--ink); font-variant-numeric: tabular-nums; }
.date-ghost { height: 0; left: 0; opacity: 0; pointer-events: none; position: absolute; top: 0; width: 0; }
.filter-go { flex: 0 0 auto; min-height: 34px; padding: 0 16px; }
.table-card { margin-bottom: 12px; padding: 16px 18px 18px; }
.meta-row { align-items: center; color: var(--ink-2); display: flex; font-size: 13px; justify-content: space-between; margin: 0 0 14px; padding: 2px 2px 0; }
.pager { display: flex; gap: 8px; }
.table-wrap { overflow-x: auto; }
table { border-collapse: collapse; min-width: 980px; width: 100%; }
th, td { border-bottom: 1px solid var(--line); font-size: 12.5px; padding: 8px 10px; text-align: left; vertical-align: top; }
th { color: var(--ink-3); font-weight: 700; }
code { font: 11px/1.4 var(--mono-font); }
td strong { display: block; font-size: 12px; font-weight: 650; }
td strong + code { color: var(--ink-3); display: block; font-size: 10px; margin-top: 3px; }
td small { color: var(--ink-3); display: block; font-size: 10px; margin-top: 3px; }
.pill { border-radius: 999px; display: inline-block; font: 650 11px var(--body-font); padding: 3px 8px; }
.pill.auth\.login_succeeded { background: color-mix(in srgb, var(--success) 14%, #fff); color: var(--success); }
.pill.auth\.login_failed, .pill.security\.access_denied { background: #f8ece9; color: var(--danger); }
.pill.http\.operation { background: var(--accent-soft); color: var(--accent-dark); }
.detail-button { background: #fff; border: 1px solid var(--line); border-radius: 6px; color: var(--ink-2); cursor: pointer; font: 12px var(--body-font); padding: 4px 8px; }
.detail-button:hover { border-color: var(--accent); color: var(--accent-dark); }
.detail-row td { background: #faf9fa; padding: 0; }
pre { margin: 0; max-height: 280px; overflow: auto; padding: 12px 14px; white-space: pre-wrap; word-break: break-word; }
.empty { color: var(--ink-3); text-align: center !important; }
</style>
