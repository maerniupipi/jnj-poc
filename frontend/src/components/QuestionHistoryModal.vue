<script setup>
import { computed, nextTick, onBeforeUnmount, onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import { api } from '../api/backend.js'
import { formatDate, openSession, showToast, store } from '../store.js'
import RecentSessions from './RecentSessions.vue'
import SessionStar from './SessionStar.vue'

const props = defineProps({ initialMode: { type: String, default: 'questions' } })
const emit = defineEmits(['close'])
const router = useRouter()
const PAGE_SIZE = 20
const tabs = { recent: '最近会话', favorites: '我的收藏', questions: '全部提问' }
const mode = ref(props.initialMode)
const items = ref([]), total = ref(0), page = ref(1), loading = ref(false), error = ref('')
const panel = ref(null), list = ref(null)
const pageCount = computed(() => Math.max(1, Math.ceil(total.value / PAGE_SIZE)))
let requestSeq = 0

async function load(target = 1) {
  const seq = ++requestSeq
  if (mode.value === 'recent') { loading.value = false; return }
  loading.value = true
  error.value = ''
  const params = { chatbot_id: store.chatbotId, limit: PAGE_SIZE, offset: (target - 1) * PAGE_SIZE }
  try {
    const result = mode.value === 'favorites' ? await api.favoriteSessions(params) : await api.chatQuestions(params)
    if (seq !== requestSeq) return
    total.value = result.total
    if (target > pageCount.value) return load(pageCount.value)
    items.value = result.items
    page.value = target
    await nextTick()
    if (seq === requestSeq && list.value) list.value.scrollTop = 0
  } catch (e) {
    if (seq === requestSeq) error.value = e.message || '记录加载失败'
  } finally {
    if (seq === requestSeq) loading.value = false
  }
}
function selectTab(value) {
  if (value === mode.value) return
  mode.value = value
  items.value = []; total.value = 0; page.value = 1; error.value = ''
  load()
}
function updateStar(sessionId, active) {
  if (mode.value === 'favorites') { load(page.value); return }
  for (const item of items.value) if (item.session_id === sessionId) item.is_favorite = active
}
function sessionHint(item) {
  const title = (item.session_title || '').trim()
  const content = (item.content || '').trim()
  if (!title || content.startsWith(title) || title.startsWith(content)) return ''
  return title
}
async function open(id, messageId = '') {
  emit('close')
  try {
    if (messageId && store.sessionId === id && store.messages.some(m => m.persistedId === messageId)) {
      store.focusMessageId = messageId
      store.focusRequest++
    } else {
      await openSession(id, { focusMessageId: messageId })
    }
    await router.push('/chat')
  } catch (e) { showToast('会话加载失败：' + e.message) }
}
function clickBackdrop(event) {
  if (event.target !== panel.value) return
  const box = panel.value.getBoundingClientRect()
  if (event.clientX < box.left || event.clientX > box.right || event.clientY < box.top || event.clientY > box.bottom) emit('close')
}
onMounted(() => { panel.value.showModal(); load() })
onBeforeUnmount(() => { requestSeq++; panel.value?.close() })
</script>

<template>
  <dialog ref="panel" class="history-modal" aria-labelledby="history-title" @cancel.prevent="emit('close')" @click="clickBackdrop">
    <header><h2 id="history-title">历史对话</h2><button type="button" class="history-close" aria-label="关闭历史对话" @click="emit('close')">关闭</button></header>
    <nav class="history-tabs" aria-label="历史对话视图">
      <button v-for="(label, id) in tabs" :key="id" type="button" :aria-pressed="id === mode" @click="selectTab(id)">{{ label }}</button>
    </nav>
    <RecentSessions v-if="mode === 'recent'" @open="open" />
    <template v-else>
      <p v-if="error" class="history-note" role="alert">{{ error }} <button type="button" @click="load(page)">重试</button></p>
      <p v-else-if="loading && !items.length" class="history-note" role="status">正在加载…</p>
      <p v-else-if="!items.length" class="history-note">{{ mode === 'favorites' ? '暂无收藏。点击会话旁的星标即可收藏。' : '还没有提问记录' }}</p>
      <div v-else ref="list" class="dialog-history-list" :aria-busy="loading">
        <div v-for="item in items" :key="item.id" class="dialog-history-row">
          <button type="button" class="history-item" @click="mode === 'favorites' ? open(item.id) : open(item.session_id, item.id)">
            <strong>{{ mode === 'favorites' ? item.title || '未命名会话' : item.content }}</strong>
            <small><span v-if="mode === 'questions' && sessionHint(item)">{{ sessionHint(item) }} · </span>{{ formatDate(mode === 'favorites' ? item.updated_at : item.created_at) }}</small>
          </button>
          <SessionStar :session-id="mode === 'favorites' ? item.id : item.session_id" :title="mode === 'favorites' ? item.title : item.session_title" :active="item.is_favorite" @changed="updateStar" />
        </div>
      </div>
      <footer v-if="total"><span>共 {{ total }} {{ mode === 'favorites' ? '个会话' : '个问题' }}</span>
        <template v-if="pageCount > 1"><button type="button" :disabled="loading || page === 1" @click="load(page - 1)">上一页</button><span>{{ page }} / {{ pageCount }}</span><button type="button" :disabled="loading || page === pageCount" @click="load(page + 1)">下一页</button></template>
      </footer>
    </template>
  </dialog>
</template>

<style scoped>
.history-modal { position:fixed; inset:0; box-sizing:border-box; width:min(540px,calc(100vw - 26px)); max-height:min(80dvh,720px); margin:auto; padding:16px 18px; border:1px solid var(--line); border-radius:12px; background:var(--paper); color:var(--ink); box-shadow:var(--shadow-lg); }
.history-modal[open] { display:flex; flex-direction:column; }
.history-modal::backdrop { background:#27232a60; }
.history-modal header,.history-modal footer { display:flex; align-items:center; gap:8px; }
.history-modal header { justify-content:space-between; }
.history-modal h2 { margin:0; font-size:19px; }
.history-modal button { font-family:inherit; cursor:pointer; }
.history-close,.history-modal footer button,.history-note button { padding:4px 9px; border:1px solid var(--line); border-radius:5px; background:white; color:var(--ink-2); }
.history-tabs { display:flex; gap:14px; flex:none; margin:8px 0; border-bottom:1px solid var(--line); }
.history-tabs button { padding:7px 0; border:0; border-bottom:2px solid transparent; background:transparent; color:var(--ink-2); font-size:13px; }
.history-tabs button[aria-pressed=true] { border-color:var(--accent); color:var(--accent-dark); font-weight:650; }
.dialog-history-list { min-height:0; overflow:auto; }
.dialog-history-row { display:flex; align-items:center; border-bottom:1px solid var(--line-soft,var(--line)); }
.history-item { flex:1; min-width:0; padding:8px 5px; text-align:left; border:0; border-radius:4px; background:none; color:inherit; }
.history-item:hover { background:var(--accent-soft); }
.history-item strong,.history-item small { display:block; overflow-wrap:anywhere; }
.history-item strong { font-size:13px; font-weight:550; }
.history-item small,.history-note,.history-modal footer { color:var(--ink-2); font-size:12px; }
.history-item small { margin-top:3px; }
.history-note { padding:12px 0; }
.history-modal footer { padding-top:10px; }
.history-modal footer span:first-child { margin-right:auto; }
.history-modal button:focus-visible { outline:2px solid var(--accent); outline-offset:-2px; }
.history-modal button:disabled { opacity:.55; cursor:default; }
</style>
