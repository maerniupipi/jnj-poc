<script setup>
import { computed, onBeforeUnmount, onMounted, reactive, ref, watch } from 'vue'
import { api } from '../api/backend.js'
import { formatDate, showToast } from '../store.js'

const MAX_CONCURRENCY = 8
const MAX_FAILURE_RETRY_LIMIT = 3
const fileInput = ref(null)
const selectedFile = ref(null)
const batches = ref([])
const batch = ref(null)
const items = ref([])
const chatbots = ref([])
const loading = ref(false)
const importing = ref(false)
const actionLoading = ref(false)
const error = ref('')
const openItem = ref('')
const options = reactive({ chatbot_id: '', concurrency: 1, failure_retry_limit: 0 })
let pollTimer

const stats = computed(() => items.value.reduce((result, item) => {
  result.total += 1
  if (item.status === 'pending') result.pending += 1
  if (item.status === 'running') result.running += 1
  if (item.status === 'done') result.done += 1
  if (item.status === 'failed') result.failed += 1
  return result
}, { total: 0, pending: 0, running: 0, done: 0, failed: 0 }))
const canStart = computed(() => ['draft', 'stopped', 'completed'].includes(batch.value?.status))
const canPause = computed(() => batch.value?.status === 'running')
const canResume = computed(() => batch.value?.status === 'paused')
const canStop = computed(() => ['running', 'paused'].includes(batch.value?.status))
const canRerunFailed = computed(() => stats.value.failed > 0)

function statusLabel(status) {
  return ({ draft: '待启动', pending: '待运行', running: '运行中', paused: '已暂停', stopped: '已停止', completed: '已完成', done: '已完成', failed: '失败' })[status] || status || '—'
}

function errorMessage(prefix, caught) {
  error.value = `${prefix}：${caught?.message || '请稍后重试'}`
  showToast(error.value)
}

function clearPolling() {
  clearInterval(pollTimer)
  pollTimer = undefined
}

function updatePolling() {
  clearPolling()
  if (batch.value && ['running', 'paused'].includes(batch.value.status)) pollTimer = setInterval(() => { void refreshSelected() }, 3000)
}

async function loadBatches() {
  const result = await api.adminEvalBatches({ limit: 100 })
  batches.value = result.items || []
}

async function refreshSelected() {
  if (!batch.value?.id) return
  try {
    const result = await api.adminEvalBatchItems(batch.value.id)
    batch.value = result.batch
    items.value = result.items || []
    const index = batches.value.findIndex(item => item.id === batch.value.id)
    if (index >= 0) batches.value.splice(index, 1, batch.value)
    updatePolling()
  } catch (caught) {
    clearPolling()
    errorMessage('批次状态加载失败', caught)
  }
}

async function selectBatch(nextBatch) {
  batch.value = nextBatch
  items.value = []
  openItem.value = ''
  await refreshSelected()
}

async function loadPage() {
  loading.value = true
  error.value = ''
  try {
    const [list, bots] = await Promise.all([api.adminEvalBatches({ limit: 100 }), api.adminChatbots()])
    batches.value = list.items || []
    chatbots.value = Array.isArray(bots) ? bots : (bots.items || [])
    if (!options.chatbot_id && chatbots.value.length) options.chatbot_id = chatbots.value[0].id
    if (batches.value.length) await selectBatch(batches.value[0])
  } catch (caught) {
    errorMessage('管理员跑批页面加载失败', caught)
  } finally {
    loading.value = false
  }
}

function chooseFile() { fileInput.value?.click() }
function onFile(event) {
  selectedFile.value = event.target.files?.[0] || null
  if (fileInput.value) fileInput.value.value = ''
}

async function importBatch() {
  if (!selectedFile.value || !options.chatbot_id || importing.value) return
  importing.value = true
  error.value = ''
  try {
    const created = await api.importAdminEvalBatch(selectedFile.value, {
      chatbot_id: options.chatbot_id,
      concurrency: Number(options.concurrency),
      failure_retry_limit: Number(options.failure_retry_limit),
    })
    selectedFile.value = null
    await loadBatches()
    await selectBatch(created)
    showToast('评测批次已导入，可在确认后启动')
  } catch (caught) {
    errorMessage('导入评测工作簿失败', caught)
  } finally {
    importing.value = false
  }
}

async function runAction(name, action, success) {
  if (!batch.value || actionLoading.value) return
  actionLoading.value = true
  error.value = ''
  try {
    const result = await action(batch.value.id)
    batch.value = result
    const index = batches.value.findIndex(item => item.id === result.id)
    if (index >= 0) batches.value.splice(index, 1, result)
    else batches.value.unshift(result)
    await refreshSelected()
    showToast(success)
  } catch (caught) {
    errorMessage(`${name}失败`, caught)
  } finally {
    actionLoading.value = false
  }
}

function start() { return runAction('启动批次', api.startAdminEvalBatch, '批次已启动，任务由服务端执行') }
function pause() { return runAction('暂停批次', api.pauseAdminEvalBatch, '批次已暂停，不会再启动新题') }
function resume() { return runAction('继续批次', api.resumeAdminEvalBatch, '批次已继续执行') }
function stop() { return runAction('停止批次', api.stopAdminEvalBatch, '批次已停止，不会再启动新题；已运行题目将自然收尾') }
function rerunFailed() { return runAction('重跑失败项', api.rerunFailedAdminEvalBatch, '失败项已重新加入服务端队列') }

async function downloadResult() {
  if (!batch.value) return
  try {
    const result = await api.exportAdminEvalBatch(batch.value.id)
    const url = URL.createObjectURL(result.blob)
    const link = document.createElement('a')
    link.href = url
    link.download = result.filename || '评测完整结果.xlsx'
    link.click()
    URL.revokeObjectURL(url)
  } catch (caught) {
    errorMessage('导出完整结果失败', caught)
  }
}

function downloadTemplate() {
  const csv = '\uFEFF问题,metadata\r\n请说明本月重点客户的用药趋势,"{\"姓名\":\"李明\",\"职位\":\"地区经理\",\"区域\":\"华东\"}"\r\n'
  const url = URL.createObjectURL(new Blob([csv], { type: 'text/csv;charset=utf-8' }))
  const link = document.createElement('a')
  link.href = url
  link.download = '管理员问答跑批模板.csv'
  link.click()
  URL.revokeObjectURL(url)
}

watch(() => batch.value?.id, updatePolling)
onMounted(() => { void loadPage() })
onBeforeUnmount(clearPolling)
</script>

<template>
  <div class="page-shell admin-eval-page">
    <header class="page-head">
      <div>
        <h1>问答跑批测评</h1>
        <p>管理员在服务端创建、调度和轮询评测批次；浏览器不会直接执行题目或维护本地并发池。</p>
      </div>
      <button class="btn-g" type="button" :disabled="loading" @click="loadPage">刷新列表</button>
    </header>

    <p v-if="error" class="error-banner" role="alert">{{ error }}</p>

    <section class="panel instructions">
      <div>
        <h2>Excel 导入说明</h2>
        <p>Excel 必填列为“问题”和“metadata”；metadata 不可为空，且为提问人身份/职位信息的 JSON 对象。</p>
        <p>示例：<code>{"姓名":"李明","职位":"地区经理","区域":"华东"}</code>。仅上传 <code>.xlsx</code> 文件，单个工作簿不超过 12MB。</p>
      </div>
      <button class="btn-g" type="button" @click="downloadTemplate">下载模板（CSV，可用 Excel 打开）</button>
    </section>

    <section class="panel import-panel">
      <h2>新建服务端批次</h2>
      <div class="form-grid">
        <label class="field file-field"><span>Excel 工作簿</span><button class="btn-g" type="button" @click="chooseFile">选择 .xlsx</button><b>{{ selectedFile?.name || '尚未选择文件' }}</b><input ref="fileInput" type="file" accept=".xlsx" @change="onFile" /></label>
        <label class="field"><span>目标 chatbot</span><select v-model="options.chatbot_id"><option value="" disabled>请选择</option><option v-for="bot in chatbots" :key="bot.id" :value="bot.id">{{ bot.name || bot.id }}（{{ bot.id }}）</option></select></label>
        <label class="field compact"><span>并发量</span><input v-model.number="options.concurrency" type="number" min="1" :max="MAX_CONCURRENCY" /></label>
        <label class="field compact"><span>失败自动重跑次数</span><input v-model.number="options.failure_retry_limit" type="number" min="0" :max="MAX_FAILURE_RETRY_LIMIT" /></label>
        <button class="btn-p import-button" type="button" :disabled="!selectedFile || !options.chatbot_id || importing" @click="importBatch">{{ importing ? '正在导入…' : '导入批次' }}</button>
      </div>
      <p class="hint">服务端当前约束：并发量 1–{{ MAX_CONCURRENCY }}，失败自动重跑次数 0–{{ MAX_FAILURE_RETRY_LIMIT }}；即使前端校验通过，后端仍会限制上限。</p>
    </section>

    <section class="content-grid">
      <aside class="panel batch-list">
        <div class="section-head"><h2>服务端批次</h2><span>{{ batches.length }} 个</span></div>
        <button v-for="item in batches" :key="item.id" type="button" class="batch-row" :class="{ selected: item.id === batch?.id }" @click="selectBatch(item)">
          <b :title="item.filename">{{ item.filename }}</b><span>{{ statusLabel(item.status) }} · {{ item.item_count }} 题</span><small>{{ formatDate(item.created_at) }}</small>
        </button>
        <p v-if="!batches.length && !loading" class="empty">暂无服务端批次。</p>
      </aside>

      <section class="batch-content">
        <section v-if="batch" class="panel batch-summary">
          <div class="section-head"><div><h2>当前批次</h2><p>{{ batch.filename }} · chatbot：{{ batch.chatbot_id }}</p></div><span class="status" :class="batch.status">{{ statusLabel(batch.status) }}</span></div>
          <div class="summary-grid"><div><span>题目数</span><b>{{ batch.item_count }}</b></div><div><span>并发量</span><b>{{ batch.concurrency }}</b></div><div><span>自动重跑</span><b>{{ batch.failure_retry_limit }} 次</b></div><div><span>创建时间</span><b>{{ formatDate(batch.created_at) }}</b></div></div>
          <div class="actions"><button class="btn-p" type="button" :disabled="!canStart || actionLoading" @click="start">启动</button><button class="btn-g" type="button" :disabled="!canPause || actionLoading" @click="pause">暂停</button><button class="btn-g" type="button" :disabled="!canResume || actionLoading" @click="resume">继续</button><button class="btn-g danger" type="button" :disabled="!canStop || actionLoading" @click="stop">停止</button><button class="btn-g" type="button" :disabled="!canRerunFailed || actionLoading" @click="rerunFailed">失败项重跑（{{ stats.failed }}）</button><button class="btn-g" type="button" @click="downloadResult">导出完整结果</button></div>
          <p class="stop-note">停止后不再启动新题，已运行题目将自然收尾。</p>
        </section>

        <section v-if="batch" class="panel results-panel">
          <div class="section-head"><h2>统计与题目</h2><span>{{ stats.done + stats.failed }}/{{ stats.total }} 已结束</span></div>
          <div class="stats"><div><span>待运行</span><b>{{ stats.pending }}</b></div><div><span>运行中</span><b>{{ stats.running }}</b></div><div><span>已完成</span><b>{{ stats.done }}</b></div><div><span>失败</span><b>{{ stats.failed }}</b></div></div>
          <div class="table-wrap"><table><thead><tr><th>问题</th><th>metadata</th><th>状态</th><th>尝试次数</th><th>回答</th><th>耗时</th><th>失败原因</th><th>run id</th></tr></thead><tbody>
            <template v-for="item in items" :key="`${item.sheet}-${item.row}`"><tr><td class="question">{{ item.question }}</td><td><button class="text-button" type="button" @click="openItem = openItem === `${item.sheet}-${item.row}` ? '' : `${item.sheet}-${item.row}`">{{ openItem === `${item.sheet}-${item.row}` ? '收起' : '查看' }}</button></td><td><span class="status" :class="item.status">{{ statusLabel(item.status) }}</span></td><td>{{ item.attempt_count }}</td><td class="answer">{{ item.answer || '—' }}</td><td>{{ item.duration || '—' }}</td><td class="failure">{{ item.error || '—' }}</td><td class="run-id">{{ item.run_id || '—' }}</td></tr><tr v-if="openItem === `${item.sheet}-${item.row}`" class="metadata-row"><td colspan="8"><b>metadata</b><pre>{{ JSON.stringify(item.metadata, null, 2) }}</pre></td></tr></template>
            <tr v-if="!items.length"><td colspan="8" class="empty">{{ loading ? '正在加载…' : '该批次暂无题目。' }}</td></tr>
          </tbody></table></div>
        </section>
        <section v-else class="panel empty-state">选择左侧批次查看统计和题目明细，或先导入 Excel。</section>
      </section>
    </section>
  </div>
</template>

<style scoped>
.admin-eval-page { margin: 0 auto; max-width: 1500px; width: 100%; }
.page-head, .section-head, .actions { align-items: center; display: flex; gap: 10px; justify-content: space-between; }
.page-head { margin-bottom: 14px; }.page-head h1, h2 { margin: 0; }.page-head h1 { font-size: 21px; }.page-head p, .section-head p, .hint, .stop-note { color: var(--ink-3); font-size: 13px; margin: 4px 0 0; }
h2 { font-size: 15px; }.panel { margin-bottom: 14px; padding: 16px 18px; }.instructions { align-items: center; display: flex; gap: 18px; justify-content: space-between; }.instructions p { font-size: 13px; line-height: 1.6; margin: 4px 0; }.instructions code { font: 12px var(--mono-font); }
.error-banner { background: #fde8e8; border: 1px solid #f3c4c4; border-radius: 8px; color: var(--danger); margin: 0 0 14px; padding: 10px 12px; }.form-grid { align-items: end; display: grid; gap: 12px; grid-template-columns: minmax(220px, 2fr) minmax(180px, 1.4fr) 110px 150px auto; }.field { display: grid; gap: 5px; min-width: 0; }.field > span { color: var(--ink-3); font-size: 12px; }.field select, .field input { border: 1px solid var(--line); border-radius: 8px; font: 13px var(--body-font); min-height: 35px; padding: 6px 8px; }.file-field { grid-template-columns: auto 1fr; align-items: center; }.file-field > span { grid-column: 1 / -1; }.file-field b { color: var(--ink-2); font-size: 12px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }.file-field input { height: 0; opacity: 0; padding: 0; position: absolute; width: 0; }.import-button { min-height: 35px; }.hint { margin-bottom: 0; }
.content-grid { display: grid; gap: 14px; grid-template-columns: 260px minmax(0, 1fr); }.batch-list { align-self: start; max-height: calc(100vh - 130px); overflow: auto; }.section-head { margin-bottom: 12px; }.section-head > span { color: var(--ink-3); font-size: 12px; }.batch-row { background: transparent; border: 1px solid transparent; border-bottom-color: var(--line); display: grid; gap: 4px; padding: 10px 8px; text-align: left; width: 100%; }.batch-row:hover, .batch-row.selected { background: var(--accent-soft); border-color: color-mix(in srgb, var(--accent) 30%, var(--line)); border-radius: 8px; }.batch-row b { font-size: 13px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }.batch-row span, .batch-row small { color: var(--ink-3); font-size: 11px; }.batch-content { min-width: 0; }.summary-grid, .stats { display: grid; gap: 10px; grid-template-columns: repeat(4, minmax(0, 1fr)); }.summary-grid > div, .stats > div { background: #fbf8f9; border-radius: 9px; padding: 10px; }.summary-grid span, .stats span { color: var(--ink-3); display: block; font-size: 12px; }.summary-grid b { display: block; font-size: 13px; margin-top: 4px; overflow-wrap: anywhere; }.stats b { display: block; font-size: 21px; margin-top: 3px; }.actions { flex-wrap: wrap; justify-content: flex-start; margin-top: 14px; }.stop-note { margin-top: 10px; }.status { border-radius: 999px; display: inline-block; font-size: 12px; font-weight: 650; padding: 3px 8px; white-space: nowrap; }.draft, .pending, .paused, .stopped { background: #f1eef0; color: var(--ink-2); }.running { background: #e8f1ff; color: #1d4f91; }.completed, .done { background: #e5f4ec; color: var(--success); }.failed { background: #fde8e8; color: var(--danger); }.table-wrap { overflow: auto; }.table-wrap table { border-collapse: collapse; min-width: 1220px; width: 100%; }th, td { border-bottom: 1px solid var(--line); font-size: 12px; padding: 9px 10px; text-align: left; vertical-align: top; }th { background: #fbf8f9; color: var(--ink-3); position: sticky; top: 0; z-index: 1; }.question { max-width: 240px; }.answer { max-width: 300px; white-space: pre-wrap; word-break: break-word; }.failure { color: var(--danger); max-width: 180px; word-break: break-word; }.run-id { color: var(--ink-3); font: 11px var(--mono-font); }.text-button { background: transparent; border: 0; color: var(--accent-dark); font-size: 12px; padding: 0; text-decoration: underline; }.metadata-row td { background: #fbf8f9; }.metadata-row pre { background: #fff; border: 1px solid var(--line); border-radius: 7px; font: 12px/1.5 var(--mono-font); margin: 6px 0 0; max-height: 180px; overflow: auto; padding: 8px; }.empty, .empty-state { color: var(--ink-3); text-align: center; }.empty-state { padding: 36px; }
@media (max-width: 1080px) { .form-grid { grid-template-columns: 1fr 1fr 110px 150px; }.file-field { grid-column: 1 / -1; }.import-button { grid-column: span 2; }.content-grid { grid-template-columns: 220px minmax(0, 1fr); } }.danger { color: var(--danger); }@media (max-width: 720px) { .page-head, .instructions { align-items: flex-start; flex-direction: column; }.form-grid, .content-grid { grid-template-columns: 1fr; }.import-button { grid-column: auto; }.batch-list { max-height: 260px; }.summary-grid, .stats { grid-template-columns: repeat(2, minmax(0, 1fr)); }.panel { padding: 14px; } }
</style>
