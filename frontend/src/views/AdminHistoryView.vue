<script setup>
import { computed, onMounted, reactive, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { api } from '../api/backend.js'
import HistoryQuestionDetail from '../components/HistoryQuestionDetail.vue'
import { formatDate } from '../store.js'
import { dateBoundary, ratings, repairs, runStates, verdicts } from '../utils/historyReview.js'

const route = useRoute(), router = useRouter()
const isTrace = computed(() => route.name === 'admin-trajectory')
const title = computed(() => isTrace.value ? '运行轨迹' : '历史对话')
const keys = ['q', 'chatbot', 'rating', 'verdict', 'repair', 'status', 'since', 'until']
const form = reactive(Object.fromEntries(keys.map(k => [k, ''])))
const rows = ref([]), total = ref(0), loading = ref(true), error = ref(''), bots = ref([])
const key = computed(() => typeof route.query.item === 'string' ? route.query.item : '')
const size = computed(() => [25, 50, 100].includes(+route.query.size) ? +route.query.size : 25)
const page = computed(() => Math.max(1, parseInt(route.query.page, 10) || 1))
const pages = computed(() => Math.max(1, Math.ceil(total.value / size.value)))
const savedFilters = computed(() => Object.fromEntries(keys.map(k => [k, String(route.query[k] || '')])))
const listState = computed(() => JSON.stringify([savedFilters.value, page.value, size.value, isTrace.value]))
const expandedFilters = ref(false)
const filterCount = computed(() => keys.filter(k => k !== 'q' && savedFilters.value[k]).length)
let request = 0

async function load() {
  const seq = ++request
  const f = savedFilters.value
  loading.value = true
  error.value = ''
  try {
    const data = await api.historyQuestions({ ...f, scope: isTrace.value ? 'trajectory' : 'history',
      since: dateBoundary(f.since), until: dateBoundary(f.until, true),
      offset: (page.value - 1) * size.value, limit: size.value })
    if (seq !== request) return
    rows.value = data.items
    total.value = data.total
    if (page.value > pages.value) router.replace({ query: { ...route.query, page: pages.value } })
  } catch (e) { if (seq === request) { error.value = e.message; rows.value = []; total.value = 0 } }
  finally { if (seq === request) loading.value = false }
}
watch(listState, () => { Object.assign(form, savedFilters.value); load() }, { immediate: true })
onMounted(async () => {
  try { bots.value = await api.adminChatbots() } catch { /* Stored bot IDs are also valid labels. */ }
})
function botName(id) { return bots.value.find(b => b.id === id)?.name || id }
function apply(clear = false) {
  if (clear) for (const k of keys) form[k] = ''
  const filters = Object.fromEntries(keys.filter(k => form[k].trim()).map(k => [k, form[k].trim()]))
  router.push({ query: { ...filters, size: size.value === 25 ? undefined : size.value } })
}
function goPage(n) { router.push({ query: { ...route.query, page: n === 1 ? undefined : n } }) }
function open(row, tab, replace = false) {
  router[replace ? 'replace' : 'push']({ query: { ...route.query, item: row.key, tab } })
}
function back() {
  const { item, tab, ...query } = route.query
  router.push({ name: route.name, query })
}
</script>

<template>
  <main class="history-admin">
    <HistoryQuestionDetail v-if="key" :question-key="key" :tab="String(route.query.tab || (isTrace ? 'trace' : 'talk'))"
      :list-title="title" :bot-name="botName" @back="back" @open="(r, t) => open(r, t, true)" @saved="load" />
    <template v-else>
      <header class="mgr-heading"><h1>{{ title }}</h1><button class="mgr-button" :disabled="loading" @click="load">刷新</button></header>
      <form class="audit-filters" :class="{ expanded: expandedFilters }" @submit.prevent="apply()">
        <label class="audit-query">搜索<input v-model="form.q" type="search" maxlength="250" placeholder="问题、会话、用户或 ID" /></label>
        <label>Chatbot<select v-model="form.chatbot"><option value="">全部助手</option><option v-for="b in bots" :key="b.id" :value="b.id">{{ b.name }}</option><option v-if="form.chatbot && !bots.some(b => b.id === form.chatbot)" :value="form.chatbot">{{ form.chatbot }}</option></select></label>
        <label>用户反馈<select v-model="form.rating"><option value="">全部反馈</option><option v-for="(label, id) in ratings" :key="id" :value="id">{{ label }}</option></select></label>
        <label>答案判定<select v-model="form.verdict"><option value="">全部判定</option><option v-for="(label, id) in verdicts" :key="id" :value="id">{{ label }}</option></select></label>
        <label>修复进度<select v-model="form.repair"><option value="">全部进度</option><option v-for="(label, id) in repairs" :key="id" :value="id">{{ label }}</option></select></label>
        <label>运行状态<select v-model="form.status"><option value="">全部状态</option><option v-for="(label, id) in runStates" :key="id" :value="id">{{ label }}</option></select></label>
        <label>提问起日<input v-model="form.since" type="date" :max="form.until || undefined" /></label>
        <label>提问止日<input v-model="form.until" type="date" :min="form.since || undefined" /></label>
        <div class="filter-actions"><button type="button" class="mgr-button filter-switch" :aria-expanded="expandedFilters" @click="expandedFilters = !expandedFilters">筛选条件{{ filterCount ? '（' + filterCount + '）' : '' }}</button><button class="mgr-primary" type="submit">查询</button><button type="button" class="mgr-button" @click="apply(true)">重置</button></div>
      </form>
      <p v-if="error" class="mgr-error" role="alert">{{ error }} <button @click="load">重试</button></p>
      <div class="mgr-table-wrap" :aria-busy="loading">
        <table class="mgr-table question-table">
          <caption class="sr-only">{{ title }}</caption>
          <thead><tr><th>提问时间</th><th>问题 / 会话</th><th>用户 / Chatbot</th><th>运行状态</th><th>用户反馈</th><th>答案判定</th><th>修复进度</th><th>操作</th></tr></thead>
          <tbody><tr v-for="r in rows" :key="r.key">
            <td class="nowrap">{{ formatDate(r.asked_at) }}</td>
            <td class="question-cell"><button class="cell-title" :title="r.question" @click="open(r, isTrace ? 'trace' : 'talk')">{{ r.question }}</button><small>{{ r.title || '独立运行' }}</small></td>
            <td><span>{{ r.display_name || r.username }}</span><small>{{ r.username }} · {{ botName(r.chatbot_id) }}</small></td>
            <td>{{ runStates[r.status] || r.status }}</td><td :class="'tone-' + r.rating">{{ ratings[r.rating] }}</td>
            <td :class="'tone-' + r.verdict">{{ verdicts[r.verdict] }}</td><td :class="'tone-' + r.repair_status">{{ repairs[r.repair_status] }}</td>
            <td class="row-actions"><button v-if="r.session_id" class="mgr-link" @click="open(r, 'talk')">对话</button><button v-if="r.run_id" class="mgr-link" @click="open(r, 'trace')">轨迹</button></td>
          </tr><tr v-if="!rows.length"><td colspan="8" class="mgr-empty">{{ loading ? '正在加载…' : error ? '加载失败' : '没有符合条件的记录' }}</td></tr></tbody>
        </table>
      </div>
      <footer class="mgr-pager">
        <span>共 {{ total }} {{ isTrace ? '次运行' : '个问题' }}</span>
        <label>每页 <select :value="size" @change="router.push({ query: { ...route.query, size: $event.target.value, page: undefined } })"><option v-for="n in [25,50,100]" :key="n">{{ n }}</option></select> 条</label>
        <button class="mgr-button" :disabled="page <= 1 || loading" @click="goPage(page - 1)">上一页</button>
        <span>{{ page }} / {{ pages }}</span>
        <button class="mgr-button" :disabled="page >= pages || loading" @click="goPage(page + 1)">下一页</button>
      </footer>
    </template>
  </main>
</template>
