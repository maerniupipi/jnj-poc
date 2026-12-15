<script setup>
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { reportCover, reportCoverDataUrl } from '../../reports/covers.js'
import { buildReportHtml } from '../../reports/template.js'
import { deferRender } from '../../utils/rendering.js'
import ExportMenu from '../ExportMenu.vue'
import PinToBoard from '../workspace/PinToBoard.vue'
import { reportPinSource } from '../../utils/boardPin.js'
import ReportCoverPicker from './ReportCoverPicker.vue'

const props = defineProps({ report: { type: Object, required: true }, initialState: { type: Object, default: () => ({}) }, readOnly: { type: Boolean, default: false }, storageKey: { type: String, default: '' }, exportSource: { type: Object, default: null } })
const emit = defineEmits(['ask', 'state'])
const frame = ref(null)
const height = ref(1300)
const channel = `report-${Date.now()}-${Math.random().toString(36).slice(2)}`
const stateKey = () => props.storageKey || `jj.bi.report.${props.report.id}.${props.report.revision}`
const coverKey = () => `${stateKey()}.cover`
const coverId = ref('')
const coverImage = ref('')
const cover = computed(() => reportCover(coverId.value))
const coverPickerOpen = ref(false)
const coverLoading = ref(false)
const coverError = ref('')
let coverRequest

function storedCover() {
  if (props.readOnly) return ''
  try { return localStorage.getItem(coverKey()) || '' } catch { return '' }
}

function restoredState() {
  if (props.readOnly || Object.keys(props.initialState).length) return { ...props.initialState }
  try { return JSON.parse(localStorage.getItem(stateKey())) || {} } catch { return {} }
}
let currentState = restoredState()
const exportState = ref(currentState)
const pinPayload = computed(() => (props.readOnly ? null : reportPinSource(props.exportSource, exportState.value)))
const srcdoc = ref('')
const rendering = ref(true)
const renderError = ref('')
let cancelRender = () => {}

function renderReport() {
  cancelRender()
  rendering.value = true
  renderError.value = ''
  cancelRender = deferRender(() => {
    try {
      srcdoc.value = buildReportHtml({ ...props.report, read_only: props.readOnly || props.report.read_only }, {
        state: currentState, bridge: channel, coverImage: coverImage.value,
      })
    } catch {
      rendering.value = false
      renderError.value = '报告渲染失败，请重新渲染。'
    }
  })
}

async function applyCover(id, remember = true) {
  coverRequest?.abort()
  const request = new AbortController()
  coverRequest = request
  const selection = reportCover(id)
  coverLoading.value = Boolean(selection)
  coverError.value = ''
  try {
    const image = selection ? await reportCoverDataUrl(selection, request.signal) : ''
    request.signal.throwIfAborted()
    coverId.value = selection?.id || ''
    coverImage.value = image
    if (remember) {
      try { localStorage.setItem(coverKey(), coverId.value) } catch { /* private mode */ }
    }
    renderReport()
  } catch (error) {
    if (request.signal.aborted) return
    coverError.value = '封面加载失败，请重新选择。'
    if (!remember) renderReport()
  } finally {
    if (coverRequest === request) coverLoading.value = false
  }
}

function chooseCover(id) {
  coverPickerOpen.value = false
  if (id !== coverId.value || coverError.value) void applyCover(id)
}

function download(state = currentState) {
  const html = buildReportHtml(props.report, { state, coverImage: coverImage.value })
  const url = URL.createObjectURL(new Blob([html], { type: 'text/html;charset=utf-8' }))
  const anchor = document.createElement('a')
  anchor.href = url
  anchor.download = `${props.report.title.replace(/[\\/:*?"<>|]/g, '_')}_v${props.report.revision}.html`
  anchor.click()
  setTimeout(() => URL.revokeObjectURL(url), 1000)
}
function onMessage(event) {
  if (event.source !== frame.value?.contentWindow || event.data?.channel !== channel || event.data?.reportId !== props.report.id) return
  const data = event.data
  if (data.type === 'bi-report:resize') {
    height.value = Math.min(20000, Math.max(500, Number(data.height) || 1300))
    rendering.value = false
  }
  if (data.type === 'bi-report:state') {
    currentState = data.state || {}
    exportState.value = currentState
    try { localStorage.setItem(stateKey(), JSON.stringify(currentState)) } catch { /* private mode */ }
    emit('state', currentState)
  }
  if (data.type === 'bi-report:ask' && !props.readOnly && typeof data.text === 'string') emit('ask', data.text, { ...currentState, ...data.state, report_id: props.report.id, revision: props.report.revision, intent: 'revise_report' })
  if (data.type === 'bi-report:download') download(data.state)
  if (data.type === 'bi-report:print') {
    // A standalone tab can use its own print dialog while keeping the report sandboxed.
    const blob = new Blob([buildReportHtml(props.report, { state: currentState, coverImage: coverImage.value })], { type: 'text/html' })
    const url = URL.createObjectURL(blob)
    window.open(url, '_blank', 'noopener,noreferrer')
    setTimeout(() => URL.revokeObjectURL(url), 60000)
  }
}
watch(() => [props.report, props.readOnly], () => {
  currentState = restoredState()
  exportState.value = currentState
  coverPickerOpen.value = false
  coverId.value = ''
  coverImage.value = ''
  void applyCover(storedCover(), false)
}, { immediate: true })
onMounted(() => { window.addEventListener('message', onMessage); emit('state', currentState) })
onBeforeUnmount(() => { coverRequest?.abort(); cancelRender(); window.removeEventListener('message', onMessage) })
defineExpose({ download })
</script>

<template>
  <div class="report-frame-wrap">
    <div v-if="!readOnly || exportSource" class="report-export-toolbar">
      <p v-if="coverError" class="report-cover-error" role="alert">{{ coverError }}</p>
      <button v-if="!readOnly" type="button" class="report-cover-button" :disabled="coverLoading" aria-haspopup="dialog" @click="coverPickerOpen = true">
        {{ coverLoading ? '正在加载封面…' : cover ? `封面 · ${cover.name}` : '报告封面' }}
      </button>
      <PinToBoard v-if="pinPayload" :source="pinPayload" />
      <ExportMenu v-if="exportSource" :source="exportSource.kind === 'report' ? { ...exportSource, state: exportState } : exportSource" :view="{ report_state: exportState }" :cover-id="coverId" :disabled="coverLoading" label="导出报告" />
    </div>
    <ReportCoverPicker v-if="coverPickerOpen" :selected="coverId" @close="coverPickerOpen = false" @apply="chooseCover" />
    <div v-if="rendering || renderError" class="report-rendering" role="status"><p>{{ renderError || 'HTML 报告正在渲染…' }}</p><span v-if="!renderError">图表和数据表正在准备，可以继续浏览对话。</span><button v-else type="button" @click="renderReport">重新渲染</button></div>
    <iframe ref="frame" :srcdoc="srcdoc" :title="report.title" :data-report-id="report.id" :data-report-revision="report.revision" :style="{ height: `${height}px` }" sandbox="allow-scripts allow-downloads allow-modals" class="report-frame" :class="{ loading: rendering || renderError }" />
  </div>
</template>

<style scoped>
.report-frame-wrap { position:relative; border: 1px solid var(--line); border-radius: 22px; overflow: hidden; background: #f7f7f9; margin: 18px 0; width: 100%; }
.report-export-toolbar { display:flex; align-items:center; justify-content:flex-end; flex-wrap:wrap; gap:8px; padding:10px 14px; border-bottom:1px solid var(--line); background:var(--paper); }
.report-cover-button { padding:7px 11px; border:1px solid var(--line-strong); border-radius:8px; background:var(--paper); color:var(--ink-2); font-size:11px; }
.report-cover-button:hover { border-color:var(--accent); color:var(--accent); }
.report-cover-button:focus-visible { outline:2px solid var(--accent); outline-offset:2px; }
.report-cover-error { margin-right:auto; color:var(--danger); font-size:11px; }
.report-frame { border: 0; display: block; width: 100%; }
.report-frame.loading { position:absolute; top:0; left:0; visibility:hidden; }
.report-rendering { min-height:600px; padding:30px; box-sizing:border-box; color:var(--ink-2); }
.report-rendering p { margin:0 0 12px; font-size:14px; }
.report-rendering span { font-size:12px; }
.report-rendering button { border:1px solid var(--line); border-radius:8px; padding:8px 13px; background:var(--paper); color:var(--accent); cursor:pointer; }
</style>
