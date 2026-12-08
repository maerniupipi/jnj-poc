<script setup>
import { computed, nextTick, reactive, ref, watch } from 'vue'
import { api } from '../api/backend.js'
import { formatDate } from '../store.js'
import { ratings, repairs, runStates, transcript, verdicts } from '../utils/historyReview.js'
import { renderMarkdown } from '../utils/markdown.js'
import TraceView from '../views/TraceView.vue'

const props = defineProps({ questionKey: String, tab: String, listTitle: String, botName: Function })
const emit = defineEmits(['back', 'open', 'saved'])
const entry = ref(null), conversation = ref(null), busy = ref(true), error = ref('')
const saving = ref(false), saveError = ref(''), saved = ref(false), pane = ref(null)
const form = reactive({ verdict: 'unreviewed', repair_status: 'not_applicable', note: '' })
let revision = 0
const turns = computed(() => new Map((conversation.value?.turns || []).map(t => [t.key, t])))
const messages = computed(() => transcript(conversation.value))
const dirty = computed(() => entry.value && Object.keys(form).some(k => form[k] !== entry.value[k]))
const traceTab = computed(() => props.tab === 'trace' && entry.value?.run_id)
const missingAnswer = computed(() => conversation.value && !messages.value.some(m => m.role === 'assistant' && m.key === props.questionKey))
function editFrom(row) {
  Object.assign(form, { verdict: row.verdict, repair_status: row.repair_status, note: row.note })
}
async function focusQuestion() {
  await nextTick()
  const chosen = pane.value?.querySelector('[data-current="true"]')
  if (chosen && pane.value.scrollHeight > pane.value.clientHeight) {
    pane.value.scrollTop += chosen.getBoundingClientRect().top - pane.value.getBoundingClientRect().top
  }
}
async function reload(refresh = false) {
  const seq = ++revision
  busy.value = true
  error.value = ''; saveError.value = ''; saved.value = false
  try {
    const row = await api.historyQuestion(props.questionKey)
    if (seq !== revision) return
    let chat = conversation.value
    if (!row.session_id) chat = null
    else if (refresh || chat?.id !== row.session_id) chat = await api.historySession(row.session_id)
    if (seq !== revision) return
    conversation.value = chat
    entry.value = row
    editFrom(row)
  } catch (e) { if (seq === revision) { entry.value = null; error.value = e.message } }
  finally { if (seq === revision) { busy.value = false; focusQuestion() } }
}
watch(() => props.questionKey, () => reload(), { immediate: true })
watch(() => props.tab, focusQuestion)
function changeVerdict() {
  if (form.verdict !== 'incorrect') form.repair_status = 'not_applicable'
  else if (form.repair_status === 'not_applicable') form.repair_status = 'pending'
}
async function save() {
  const key = entry.value.key
  saving.value = true; saveError.value = ''; saved.value = false
  try {
    const result = await api.reviewQuestion(key, { ...form, version: entry.value.version })
    const turn = turns.value.get(key)
    if (turn) Object.assign(turn, result)
    if (entry.value?.key === key) {
      Object.assign(entry.value, result)
      editFrom(entry.value); saved.value = true
    }
    emit('saved')
  } catch (e) { if (entry.value?.key === key) saveError.value = e.message }
  finally { saving.value = false }
}
function selectTurn(key, tab) { const t = turns.value.get(key); if (t) emit('open', t, tab) }
</script>

<template>
  <header class="mgr-heading detail-heading"><div><button type="button" class="mgr-link back-link" @click="emit('back')">‹ 返回{{ listTitle }}</button><h1>{{ conversation?.title || (busy ? '加载记录…' : '问题详情') }}</h1></div></header>
  <p v-if="error" role="alert" class="mgr-error">{{ error }} <button class="mgr-button" @click="reload(true)">重试</button></p>
  <p v-else-if="busy" role="status">正在读取问题记录…</p>
  <div v-else-if="entry" class="audit-detail">
    <div class="audit-main">
      <nav class="audit-tabs" aria-label="问题详情">
        <button v-if="entry.session_id" :aria-pressed="!traceTab" @click="emit('open', entry, 'talk')">完整对话</button>
        <button v-if="entry.run_id" :aria-pressed="Boolean(traceTab)" @click="emit('open', entry, 'trace')">当前问题执行轨迹</button>
      </nav>
      <TraceView v-if="traceTab || !entry.session_id" :run-id="entry.run_id" />
      <section v-else ref="pane" class="audit-transcript" aria-label="完整会话消息">
        <article v-for="m in messages" :key="m.id" :class="{ selected: m.key === questionKey, question: m.role === 'user' }" :data-current="m.role === 'user' && m.key === questionKey">
          <header><b>{{ m.role === 'user' ? '用户' : m.role === 'assistant' ? '助手' : m.role }}</b><time>{{ formatDate(m.created_at) }}</time>
            <template v-if="m.role === 'user' && turns.has(m.key)"><span>{{ ratings[turns.get(m.key).rating] }} · {{ verdicts[turns.get(m.key).verdict] }}<template v-if="turns.get(m.key).verdict === 'incorrect'"> · {{ repairs[turns.get(m.key).repair_status] }}</template></span>
              <button v-if="m.key !== questionKey" class="mgr-link" @click="selectTurn(m.key, 'talk')">复核此问</button>
              <button v-if="m.run_id" class="mgr-link" @click="selectTurn(m.key, 'trace')">查看轨迹</button>
            </template>
          </header>
          <div v-if="m.role === 'assistant'" class="md-body history-answer" v-html="renderMarkdown(m.content)" />
          <p v-else class="plain-message">{{ m.content }}</p>
          <small v-if="m.role === 'user' && m.key === questionKey && missingAnswer">此问题未保存助手回复</small>
        </article>
      </section>
    </div>
    <aside class="audit-review" aria-label="当前问题复核">
      <h2>当前问题</h2><p class="review-question">{{ entry.question }}</p>
      <dl><dt>用户</dt><dd>{{ entry.display_name || entry.username }}（{{ entry.username }}）</dd>
        <dt>Chatbot</dt><dd>{{ botName(entry.chatbot_id) }}</dd>
        <dt>提问时间</dt><dd>{{ formatDate(entry.asked_at) }}</dd>
        <dt>运行状态</dt><dd>{{ runStates[entry.status] || entry.status }}</dd></dl>
      <h2>用户反馈</h2><p :class="'tone-' + entry.rating">{{ ratings[entry.rating] }}</p><p v-if="entry.feedback_note" class="plain-message">{{ entry.feedback_note }}</p>
      <form @submit.prevent="save"><h2>管理员复核</h2>
        <label>答案判定<select v-model="form.verdict" @change="changeVerdict"><option v-for="(label, id) in verdicts" :key="id" :value="id">{{ label }}</option></select></label>
        <label v-if="form.verdict === 'incorrect'">修复进度<select v-model="form.repair_status"><option value="pending">待修复</option><option value="in_progress">修复中</option><option value="fixed">已修复</option></select></label>
        <label>复核 / 修复备注<textarea v-model="form.note" rows="3" maxlength="4000" placeholder="记录错误原因、修复措施或验证结果" /></label>
        <small v-if="entry.reviewer">最近复核 {{ entry.reviewer }} · {{ formatDate(entry.reviewed_at) }}</small>
        <p v-if="saveError" role="alert" class="mgr-error">{{ saveError }} <button type="button" class="mgr-link" @click="reload(true)">载入最新复核</button></p>
        <button class="mgr-primary" :disabled="!dirty || saving">{{ saving ? '保存中…' : '保存复核' }}</button>
        <span v-if="saved && !dirty" role="status">已保存</span>
      </form>
    </aside>
  </div>
</template>
