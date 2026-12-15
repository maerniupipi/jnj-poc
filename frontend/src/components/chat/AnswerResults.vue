<script setup>
import { computed, ref, useId, watch } from 'vue'
import { api } from '../../api/backend.js'
import { chartDataFor } from '../../utils/analysisCharts.js'
import { sameAnswerTable } from '../../utils/answerTables.js'
import AnswerCharts from './AnswerCharts.vue'
import ResultTable from './ResultTable.vue'
import ResultTabs from './ResultTabs.vue'

const props = defineProps({
  runId: String, recorded: { type: Array, required: true },
  tables: { type: Array, required: true }, views: { type: Object, required: true },
})
const emit = defineEmits(['view-change'])
const panelId = useId()
const bundles = ref([])
const selected = ref('')
const pending = ref(false)
const error = ref('')
const attempt = ref(0)

watch([() => props.runId, attempt], async ([id], _, onCleanup) => {
  const controller = new AbortController()
  onCleanup(() => controller.abort())
  selected.value = ''
  error.value = ''
  bundles.value = []
  pending.value = Boolean(id)
  if (!id) return
  try {
    const response = await api.answerVisuals(id, {signal: controller.signal})
    if (!controller.signal.aborted) bundles.value = response.items
  } catch (cause) {
    if (!controller.signal.aborted) error.value = cause.message || '图表与数据表加载失败'
  } finally {
    if (!controller.signal.aborted) pending.value = false
  }
}, { immediate: true })

const entries = computed(() => {
  const plots = props.runId && !error.value ? bundles.value : props.recorded
  const baseTables = plots.flatMap(bundle => [bundle.data, chartDataFor(bundle, bundle.charts?.[0])])
  const result = plots.map((bundle, i) => ({
    id: String(bundle.event_cursor ?? i), label: bundle.title || `查询结果 ${i + 1}`, bundle,
  }))
  props.tables.forEach((table, i) => {
    if (!baseTables.some(data => sameAnswerTable(table, data))) {
      result.push({id: 'table-' + i, label: table.data.columns.slice(0, 3).join(' · ') || `数据表 ${i + 1}`, table})
    }
  })
  return result
})
const entry = computed(() => entries.value.find(row => row.id === selected.value) || entries.value[0])
const datasetTabs = computed(() => {
  const counts = new Map()
  for (const { label } of entries.value) counts.set(label, (counts.get(label) || 0) + 1)
  return entries.value.map(({ id, label }, index) => ({
    id, label: counts.get(label) > 1 ? `${index + 1} · ${label}` : label,
  }))
})
const multipleDatasets = computed(() => datasetTabs.value.length > 1)
</script>

<template>
  <div v-if="pending" class="results-status" role="status">正在整理图表和数据表…</div>
  <section v-else-if="entry || error" class="results" aria-label="图表和数据表">
    <div v-if="error" class="results-status" role="status">{{ error }} <button type="button" @click="attempt++">重新加载</button></div>
    <ResultTabs v-if="multipleDatasets" :items="datasetTabs" :active="entry.id" :panel-id="panelId"
      label="数据集" datasets @pick="selected = $event" />
    <div v-if="entry" :id="multipleDatasets ? panelId : undefined" :role="multipleDatasets ? 'tabpanel' : undefined"
      :aria-labelledby="multipleDatasets ? `${panelId}-${entry.id}` : undefined" :tabindex="multipleDatasets ? 0 : undefined">
      <AnswerCharts v-if="entry.bundle" :key="entry.id" :charts="entry.bundle" in-answer :answer-tables="tables"
        :initial-type="views[entry.id]?.chart_type"
        :pin-source="runId ? { run_id: runId, chart_cursor: entry.bundle.event_cursor ?? null } : null"
        @view-change="value => emit('view-change', entry.id, value)" />
      <div v-else-if="entry.table.hasLinks" class="answer-body rich-table" v-html="entry.table.html"></div>
      <ResultTable v-else :key="entry.id" :data="entry.table.data" embedded />
    </div>
  </section>
</template>

<style scoped>
.results { margin: 12px 0; min-width: 0; border: 1px solid var(--line-strong); border-radius: 12px; background: var(--paper); }
.results :deep(.chart-data:last-child) { border-radius: 0 0 12px 12px; }
.results-status { margin: 8px 12px; font-size: 12px; color: var(--ink-2); }
.results-status button { margin-inline-start: 6px; border: 0; background: transparent; color: var(--accent-dark); }
.results [role="tabpanel"]:focus-visible { outline: 2px solid var(--accent); outline-offset: -2px; }
.rich-table { padding: 7px 12px; overflow-x: auto; }
</style>
