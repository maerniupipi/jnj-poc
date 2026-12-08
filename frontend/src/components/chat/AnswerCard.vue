<script setup>
import { computed, defineAsyncComponent, nextTick, ref, useId, watch } from 'vue'
import { api } from '../../api/backend.js'
import { showToast, store } from '../../store.js'
import { splitAnswerTables } from '../../utils/answerTables.js'
import { renderMarkdown } from '../../utils/markdown.js'
import { downloadRunExport, exportIdsFromHref } from '../../utils/xlsxDownload.js'
import ReportFrame from './ReportFrame.vue'
import DeferredContent from './DeferredContent.vue'
import ExportMenu from '../ExportMenu.vue'
const AnswerResults = defineAsyncComponent(() => import('./AnswerResults.vue'))
const AnswerSkillDialog = defineAsyncComponent(() => import('./AnswerSkillDialog.vue'))

const props = defineProps({ msg: { type: Object, required: true } })
const emit = defineEmits(['ask'])

// The reasoning path is reference material, not the answer: folded until
// the user asks for it.
const pathOpen = ref(false)
const feedbackFormId = useId()
const feedbackRating = ref('')
const feedbackComment = ref('')
const feedbackDraft = ref('')
const feedbackError = ref('')
const feedbackOpen = ref(false)
const feedbackBusy = ref(false)
const feedbackLoading = ref(false)
const feedbackInput = ref(null)
const downButton = ref(null)
let feedbackVersion = 0
const skillOpen = ref(false)
const exportViews = ref({})
const answerExportSource = computed(() => ({
  kind: 'answer', run_id: props.msg.runId, report_state: props.msg.reportState || {}, views: exportViews.value,
}))
function rememberExportView(id, value) { exportViews.value[id] = value }
const complete = computed(() => props.msg.answer.done && !props.msg.historyLoading &&
  ['done', 'completed', 'partial'].includes(props.msg.status) &&
  (!props.msg.streamConnected || props.msg.status === 'completed'))
const canExport = computed(() => complete.value && props.msg.runId && Boolean(props.msg.answer.md))
const canSaveSkill = computed(() => canExport.value && Boolean(props.msg.sessionId || store.sessionId))

const DONE_STATUSES = new Set([
  'completed', 'done', 'partial', 'failed', 'client_cancelled', 'cancelled',
])
const feedbackReady = computed(() => {
  if (!props.msg.runId) return false
  if (props.msg.status === 'waiting_clarification') return false
  if (props.msg.answer?.done) return true
  return DONE_STATUSES.has(props.msg.status)
})

const liveText = computed(() => props.msg.answer.md || props.msg.answer.draft)
const proseText = computed(() => liveText.value || '')
const html = computed(() => renderMarkdown(proseText.value))
const content = computed(() => splitAnswerTables(html.value))
const report = computed(() => props.msg.report || null)
const suggestions = computed(() => props.msg.suggestions?.questions || [])
const chartBundle = computed(() => props.msg.charts || null)
const chartCards = computed(() => props.msg.chartCards?.length ? props.msg.chartCards : chartBundle.value ? [chartBundle.value] : [])
const hasResults = computed(() => chartCards.value.length || content.value.tables.length ||
  props.msg.steps?.some(step => step.tools?.some(tool => tool.name === 'query_db' && tool.ok)))
const keepInlineTables = computed(() => report.value || props.msg.reportLoading ||
  ['failed', 'cancelled', 'client_cancelled'].includes(props.msg.status))
const show = computed(() => Boolean(liveText.value || report.value || props.msg.reportLoading || props.msg.reportError || props.msg.failure || chartCards.value.length || suggestions.value.length || feedbackReady.value))
function reportState(state) { props.msg.reportState = state }
function reportAsk(text, context) { emit('ask', text, context) }

function askSuggestion(text) {
  const question = String(text || '').trim()
  if (question) emit('ask', question)
}

const path = computed(() => {
  const items = []
  for (const step of props.msg.steps || []) {
    for (const tool of step.tools || []) {
      if (tool.name === 'ask_user') continue
      items.push({
        index: items.length + 1,
        label: tool.label,
        summary: tool.summary,
        ok: tool.ok,
        done: tool.state === 'done',
      })
    }
  }
  return items
})

const usage = computed(() => props.msg.answer.usage || null)
const STATUS_LABEL = {
  completed: '完成',
  done: '完成',
  partial: '部分完成',
  running: '生成中',
  starting: '启动中',
  waiting_clarification: '待确认',
  failed: '失败',
  client_cancelled: '已停止',
  resuming: '继续分析',
}
const statusLabel = computed(() => STATUS_LABEL[props.msg.status] || props.msg.status)
const tokenLabel = computed(() => {
  const total = usage.value?.total_tokens
  if (total == null || total === '') return ''
  return `${Number(total).toLocaleString('zh-CN')} tokens`
})

async function onAnswerClick(event) {
  const anchor = event.target.closest('a')
  if (!anchor) return
  const ids = exportIdsFromHref(anchor.getAttribute('href'))
  if (!ids) return
  event.preventDefault()
  try {
    await downloadRunExport(ids.runId, ids.exportId)
  } catch (error) {
    showToast(error.message || '下载失败')
  }
}

function openFeedback() {
  if (!feedbackOpen.value) {
    feedbackDraft.value = feedbackRating.value === 'down' ? feedbackComment.value : ''
    feedbackError.value = ''
    feedbackOpen.value = true
  }
  nextTick(() => feedbackInput.value?.focus())
}

function closeFeedback(restoreFocus = false) {
  feedbackOpen.value = false
  feedbackError.value = ''
  if (restoreFocus) nextTick(() => downButton.value?.focus())
}

async function submitFeedback(rating) {
  if (!feedbackReady.value || feedbackBusy.value || feedbackLoading.value) return
  const comment = rating === 'down' ? feedbackDraft.value.trim() : ''
  if (feedbackRating.value === rating && feedbackComment.value === comment) {
    closeFeedback(rating === 'down')
    return
  }
  const version = feedbackVersion
  feedbackBusy.value = true
  feedbackError.value = ''
  try {
    const row = await api.submitFeedback({
      run_id: props.msg.runId,
      rating,
      comment: comment || null,
      question: props.msg.question || '',
      session_id: props.msg.sessionId || undefined,
    })
    if (version !== feedbackVersion) return
    feedbackRating.value = row.rating
    feedbackComment.value = row.comment || ''
    closeFeedback(rating === 'down')
    showToast(rating === 'up' ? '已记录点赞' : '已提交反馈')
  } catch (error) {
    if (version !== feedbackVersion) return
    const message = '反馈提交失败：' + (error.message || '请稍后重试')
    if (rating === 'down') feedbackError.value = message
    else showToast(message)
  } finally {
    if (version === feedbackVersion) feedbackBusy.value = false
  }
}

watch([feedbackReady, () => props.msg.runId], async ([ready, runId], _, onCleanup) => {
  const controller = new AbortController()
  onCleanup(() => { feedbackVersion++; controller.abort() })
  closeFeedback()
  feedbackRating.value = ''
  feedbackComment.value = ''
  feedbackDraft.value = ''
  feedbackBusy.value = false
  feedbackLoading.value = ready
  if (!ready) return
  try {
    const row = await api.getFeedback(runId, { signal: controller.signal })
    if (controller.signal.aborted) return
    feedbackRating.value = row?.rating || ''
    feedbackComment.value = row?.comment || ''
  } catch {
    // Feedback can still be entered when the previous rating could not load.
  } finally {
    if (!controller.signal.aborted) feedbackLoading.value = false
  }
}, { immediate: true })
</script>

<template>
  <section v-if="show" class="ans" aria-label="回答">
    <header class="answer-head">
      <div class="answer-meta">
        <span :class="['run-state', msg.status]">{{ statusLabel }}</span>
        <span v-if="tokenLabel" class="usage">{{ tokenLabel }}</span>
      </div>
    </header>

    <div v-if="proseText" class="answer-body" v-html="keepInlineTables ? html : content.html" @click="onAnswerClick"></div>
    <span v-if="msg.answer.streaming && !msg.answer.done" class="caret"></span>
    <p v-if="msg.reportLoading && !report" class="report-loading">正在加载交互报告…</p>
    <p v-if="msg.reportError" class="fail-note">{{ msg.reportError }}</p>
    <DeferredContent v-if="report" label="HTML 报告正在渲染…" :min-height="1300">
      <ReportFrame :report="report" :initial-state="msg.reportState || {}" :export-source="msg.runId ? { kind: 'report', run_id: msg.runId, report_id: report.id, report_revision: report.revision, section: 'report' } : null" @state="reportState" @ask="reportAsk" />
    </DeferredContent>
    <DeferredContent v-if="complete && hasResults && !keepInlineTables" :key="msg.runId" :defer="Boolean(msg.historical)"
      label="正在整理图表和数据表…" :min-height="80">
      <div @click="onAnswerClick">
        <AnswerResults :run-id="msg.runId" :recorded="chartCards" :tables="content.tables" :views="exportViews"
          @view-change="rememberExportView" />
      </div>
    </DeferredContent>
    <div v-if="msg.failure" class="fail-note">执行失败：{{ msg.failure }}</div>
    <div v-if="path.length" class="path-list">
      <button class="path-head" type="button" @click="pathOpen = !pathOpen">
        <strong>推理路径</strong>
        <span class="path-meta">{{ path.length }} 次工具调用</span>
        <span class="path-chev">{{ pathOpen ? '收起 −' : '展开 +' }}</span>
      </button>
      <ol v-show="pathOpen">
        <li v-for="item in path" :key="item.index">
          <span class="path-state" :class="{ bad: item.done && item.ok === false }">{{ item.done ? (item.ok ? '✓' : '✕') : '…' }}</span>
          <span class="path-label">{{ item.label }}</span>
          <span class="path-summary">{{ item.summary }}</span>
        </li>
      </ol>
    </div>
    <div v-if="suggestions.length === 3" class="suggest-block" aria-label="推荐问题">
      <span class="suggest-title">或许你还想问</span>
      <div class="suggest-list">
        <button
          v-for="(text, index) in suggestions"
          :key="`${index}-${text}`"
          type="button"
          class="suggest-item"
          @click="askSuggestion(text)"
        >
          <span>{{ text }}</span>
          <i aria-hidden="true">↗</i>
        </button>
      </div>
    </div>


    <div v-if="feedbackReady" class="feedback-bar" aria-label="回答评价">
      <div class="feedback-votes">
      <span class="feedback-label">这个回答有帮助吗？</span>
      <button
        type="button"
        class="feedback-btn"
        :class="{ on: feedbackRating === 'up' }"
        :disabled="feedbackBusy || feedbackLoading"
        title="点赞"
        aria-label="点赞"
        :aria-pressed="feedbackRating === 'up'"
        @click="submitFeedback('up')"
      >
        <svg viewBox="0 0 24 24" width="16" height="16" fill="none" aria-hidden="true">
          <path d="M7.5 21H5.2A1.2 1.2 0 0 1 4 19.8v-7.6A1.2 1.2 0 0 1 5.2 11h2.3" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" />
          <path d="M7.5 11.2 10.2 4.6A1.8 1.8 0 0 1 12 3.5h.3c1.1 0 1.9 1 1.7 2.1L13.4 9h4.8a2 2 0 0 1 1.9 2.5l-1.5 6.2A2.2 2.2 0 0 1 16.5 19.5H7.5V11.2Z" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" />
        </svg>
      </button>
      <button
        ref="downButton"
        type="button"
        class="feedback-btn"
        :class="{ on: feedbackRating === 'down', down: true }"
        :disabled="feedbackBusy || feedbackLoading"
        title="点踩"
        aria-label="点踩"
        :aria-pressed="feedbackRating === 'down'"
        :aria-expanded="feedbackOpen"
        :aria-controls="feedbackOpen ? feedbackFormId : undefined"
        @click="openFeedback"
      >
        <svg viewBox="0 0 24 24" width="16" height="16" fill="none" aria-hidden="true">
          <path d="M16.5 3H18.8A1.2 1.2 0 0 1 20 4.2v7.6A1.2 1.2 0 0 1 18.8 13h-2.3" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" />
          <path d="M16.5 12.8 13.8 19.4A1.8 1.8 0 0 1 12 20.5h-.3c-1.1 0-1.9-1-1.7-2.1L10.6 15H5.8a2 2 0 0 1-1.9-2.5l1.5-6.2A2.2 2.2 0 0 1 7.5 4.5H16.5v8.3Z" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" />
        </svg>
      </button>
      <template v-if="feedbackRating && !feedbackOpen">
        <span class="feedback-thanks">已记录，谢谢反馈</span>
        <button v-if="feedbackRating === 'down'" type="button" class="feedback-note-link" :disabled="feedbackBusy" @click="openFeedback">{{ feedbackComment ? '编辑备注' : '补充备注' }}</button>
      </template>
      </div>
      <div v-if="canExport || canSaveSkill" class="answer-actions">
        <ExportMenu v-if="canExport" :source="answerExportSource" label="导出" />
        <button v-if="canSaveSkill" type="button" class="answer-skill-button" @click="skillOpen = true">沉淀为技能</button>
      </div>
    </div>
    <form v-if="feedbackReady && feedbackOpen" :id="feedbackFormId" class="feedback-form" aria-label="提交回答反馈"
      @submit.prevent="submitFeedback('down')">
      <label>
        <span>反馈备注 <small>选填</small></span>
        <textarea ref="feedbackInput" v-model="feedbackDraft" rows="3" maxlength="2000" :disabled="feedbackBusy"
          placeholder="例如，统计口径不对、数据范围缺失，或回答没有解决问题" />
      </label>
      <p v-if="feedbackError" class="feedback-error" role="alert">{{ feedbackError }}</p>
      <div class="feedback-form-actions">
        <button type="button" :disabled="feedbackBusy" @click="closeFeedback(true)">取消</button>
        <button type="submit" :disabled="feedbackBusy">{{ feedbackBusy ? '提交中…' : '提交反馈' }}</button>
      </div>
    </form>
    <AnswerSkillDialog v-if="skillOpen" :session-id="msg.sessionId || store.sessionId" :through-run-id="msg.runId" @close="skillOpen = false" />
  </section>
</template>

<style scoped>
.answer-head { display: flex; align-items: center; justify-content: space-between; gap: 16px; }
.answer-actions, .feedback-votes { display: flex; align-items: center; flex-wrap: wrap; gap: 7px; }
.answer-actions { margin-inline-start: auto; }
.answer-actions :deep(summary), .answer-skill-button { display: inline-flex; align-items: center; justify-content: center; min-width: 65px; min-height: 32px; border: 1px solid var(--line-strong); border-radius: 8px; padding: 6px 12px; background: var(--paper); color: var(--ink-2); font: 500 12px var(--body-font); }
.answer-actions :deep(summary:hover), .answer-skill-button:hover { color: var(--accent); border-color: var(--accent); }
.feedback-note-link { padding: 3px 4px; border: 0; background: transparent; color: var(--accent-dark); font-size: 12px; }
.feedback-note-link:hover:enabled { text-decoration: underline; }
.feedback-form { display: grid; gap: 10px; max-width: 560px; margin-top: 9px; padding: 14px; border: 1px solid var(--line-strong); border-radius: 10px; background: var(--paper); }
.feedback-form label { display: grid; gap: 7px; color: var(--ink); font-size: 13px; font-weight: 650; }
.feedback-form small { margin-inline-start: 4px; color: var(--ink-2); font-size: 11px; font-weight: 400; }
.feedback-form textarea { width: 100%; min-height: 80px; padding: 8px 10px; border: 1px solid var(--line-strong); border-radius: 7px; background: var(--paper); color: var(--ink); font: 400 13px/1.55 var(--body-font); resize: vertical; }
.feedback-form-actions { display: flex; flex-wrap: wrap; justify-content: flex-end; gap: 8px; }
.feedback-form-actions button { min-height: 34px; padding: 5px 12px; border: 1px solid var(--line-strong); border-radius: 7px; background: var(--paper); color: var(--ink-2); font-size: 12px; }
.feedback-form-actions button[type="submit"] { border-color: var(--accent); background: var(--accent); color: white; }
.feedback-form-actions button[type="submit"]:hover:enabled { border-color: var(--accent-dark); background: var(--accent-dark); }
.feedback-error { margin: 0; color: var(--danger); font-size: 12px; overflow-wrap: anywhere; }
.suggest-block {
  align-items: flex-start;
  display: flex;
  flex-wrap: wrap;
  gap: 8px 10px;
  margin-top: 12px;
  padding-top: 2px;
}
.suggest-title {
  color: var(--ink-3);
  flex: 0 0 auto;
  font: 500 12px/28px var(--body-font);
  margin: 0;
  white-space: nowrap;
}
.suggest-list {
  display: flex;
  flex: 1 1 220px;
  flex-wrap: wrap;
  gap: 8px;
  min-width: 0;
}
.suggest-item {
  align-items: center;
  background: #fff;
  border: 1px solid var(--line-strong, rgba(20, 36, 30, .14));
  border-radius: 8px;
  color: var(--ink-2);
  cursor: pointer;
  display: inline-flex;
  font: 500 12px/1.3 var(--body-font);
  gap: 6px;
  max-width: 100%;
  padding: 5px 10px;
  text-align: left;
}
.suggest-item span {
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.suggest-item i {
  color: var(--ink-3);
  flex: 0 0 auto;
  font: 500 11px/1 var(--body-font);
  opacity: .75;
}
.suggest-item:hover {
  border-color: var(--accent, #1f6b52);
  color: var(--accent-dark, #144536);
}
.suggest-item:hover i { color: var(--accent, #1f6b52); opacity: 1; }
.path-list { border-top: 1px solid var(--line); margin-top: 14px; padding-top: 10px; }
.path-head { align-items: baseline; background: transparent; border: 0; cursor: pointer; display: flex; gap: 10px; padding: 0; text-align: left; width: 100%; }
.path-head > strong { color: var(--ink-3); font: 650 11px var(--body-font); letter-spacing: .14em; }
.path-meta { color: var(--ink-3); flex: 1 1 auto; font: 500 12px var(--body-font); }
.path-chev { color: var(--ink-3); flex: 0 0 auto; font: 600 12px var(--body-font); }
.path-list ol { list-style: none; margin: 10px 0 0; padding: 0; }
.path-list li { align-items: baseline; display: flex; gap: 10px; padding: 7px 0; }
.path-list li::before { color: var(--ink-3); content: counter(list-item) "."; flex: 0 0 22px; font: 600 12px var(--mono-font); }
.path-state { color: var(--success); flex: 0 0 14px; font: 700 12px var(--mono-font); }
.path-state.bad { color: var(--danger); }
.path-label { color: var(--navy); flex: 0 0 auto; font: 650 10px/1.6 var(--mono-font); letter-spacing: .08em; }
.path-summary { color: var(--ink-2); font-size: 13px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.fail-note { background: #f8ece9; border-left: 3px solid var(--danger); color: var(--danger); font-size: 13px; margin-top: 16px; padding: 12px 14px; }
.feedback-bar {
  align-items: center;
  border-top: 1px solid var(--line);
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  margin-top: 14px;
  padding-top: 12px;
}
.feedback-label {
  color: var(--ink-3);
  font-size: 12.5px;
  margin-right: 2px;
}
.feedback-btn {
  align-items: center;
  background: #fff;
  border: 1px solid var(--line);
  border-radius: 999px;
  color: var(--ink-2);
  cursor: pointer;
  display: inline-flex;
  height: 32px;
  justify-content: center;
  padding: 0;
  transition: border-color .15s, color .15s, background .15s;
  width: 32px;
}
.feedback-btn:hover:not(:disabled) {
  border-color: var(--accent);
  color: var(--accent);
}
.feedback-btn.on {
  background: var(--accent-soft);
  border-color: var(--accent);
  color: var(--accent-dark);
}
.feedback-btn.on.down {
  background: #f8ece9;
  border-color: var(--danger);
  color: var(--danger);
}
.feedback-btn:disabled { opacity: .55; }
.feedback-thanks {
  color: var(--ink-3);
  font-size: 12px;
}
</style>
