<script setup>
import { computed, nextTick, onBeforeUnmount, onMounted, reactive, ref, watch } from 'vue'
import * as echarts from 'echarts/core'
import { GraphChart } from 'echarts/charts'
import { LegendComponent, TooltipComponent } from 'echarts/components'
import { CanvasRenderer } from 'echarts/renderers'
import { buildSemanticGraph, formulaText } from '../utils/semanticLayer.js'

echarts.use([GraphChart, LegendComponent, TooltipComponent, CanvasRenderer])

const props = defineProps({ content: { type: Object, required: true } })

const COLORS = ['#c5203f', '#2f6fb0', '#3a9d6e', '#b07a2f', '#8a7fb0']
const SIZES = [46, 34, 30, 20, 26]
const opts = reactive({ showMeasures: false, showTables: false, includeHidden: true })
const focus = ref(null)
const search = ref('')
const chartHost = ref(null)
let chart = null
let observer = null

const graph = computed(() => buildSemanticGraph(props.content, { ...opts, focus: focus.value }))
const focusNode = computed(() => graph.value.nodes.find(n => n.id === focus.value) || null)
const searchMatches = computed(() => {
  const needle = search.value.trim().toLowerCase()
  if (!needle) return []
  return buildSemanticGraph(props.content, { ...opts })
    .nodes.filter(n => `${n.displayName || n.name} ${n.id}`.toLowerCase().includes(needle))
    .slice(0, 12)
})

function nodeDetail(data) {
  const lines = [`<b>${data.displayName || data.name}</b>`, `<span style="color:#999">${data.id}</span>`]
  if (data.kind === 'models' && data.table) lines.push(`物理表：${data.table}`)
  if (data.kind === 'metrics') {
    lines.push(`类型：${data.metricType}${data.hidden ? '（中间量）' : ''}`)
    const metric = (props.content.metrics || []).find(m => m.id === data.refId)
    const formula = formulaText(props.content, metric)
    if (formula) lines.push(`口径：${formula}`)
  }
  return lines.join('<br/>')
}

function renderChart() {
  if (!chartHost.value) return
  if (!chart) chart = echarts.init(chartHost.value)
  const g = graph.value
  const nodes = g.nodes.map(n => ({
    id: n.id,
    name: n.id,
    displayName: n.name,
    category: n.category,
    kind: n.kind,
    refId: n.refId,
    metricType: n.metricType,
    hidden: n.hidden,
    table: n.table,
    symbolSize: n.hidden ? 22 : SIZES[n.category] || 30,
    itemStyle: n.hidden ? { opacity: 0.55, borderType: 'dashed', borderWidth: 1, borderColor: COLORS[n.category] } : undefined,
  }))
  chart.setOption({
    color: COLORS,
    tooltip: { confine: true, formatter: p => (p.dataType === 'node' ? nodeDetail(p.data) : `${p.data.label || ''}`) },
    legend: [{ data: g.categories.map(c => c.name), top: 4, textStyle: { color: '#6a5d64', fontSize: 11 } }],
    series: [{
      type: 'graph',
      layout: 'force',
      roam: true,
      draggable: true,
      categories: g.categories,
      data: nodes,
      links: g.links.map(l => ({ source: l.source, target: l.target, label: l.label })),
      label: { show: true, position: 'right', formatter: p => p.data.displayName, fontSize: 11, color: '#3a3340' },
      edgeLabel: { show: true, formatter: p => p.data.label || '', fontSize: 9, color: '#9a93a0' },
      lineStyle: { color: '#c9c2cc', width: 1.2, curveness: 0.12 },
      emphasis: { focus: 'adjacency', lineStyle: { width: 3 }, label: { fontWeight: 'bold' } },
      force: { repulsion: 240, edgeLength: [70, 130], gravity: 0.08, layoutAnimation: true },
    }],
  }, true)
  chart.resize()
}

function setFocus(id) {
  focus.value = focus.value === id ? null : id
  search.value = ''
}
function onResize() { chart?.resize() }

watch(graph, () => nextTick(renderChart))
watch(chartHost, () => nextTick(renderChart))
onMounted(() => {
  nextTick(renderChart)
  window.addEventListener('resize', onResize)
  if (typeof ResizeObserver !== 'undefined' && chartHost.value) {
    observer = new ResizeObserver(() => chart?.resize())
    observer.observe(chartHost.value)
  }
  chart?.on('click', p => { if (p.dataType === 'node') setFocus(p.data.id) })
})
onBeforeUnmount(() => {
  window.removeEventListener('resize', onResize)
  observer?.disconnect()
  chart?.dispose()
  chart = null
})
</script>

<template>
  <div class="sg">
    <div class="sg-bar">
      <label class="sg-toggle"><input v-model="opts.showMeasures" type="checkbox" /> 度量</label>
      <label class="sg-toggle"><input v-model="opts.showTables" type="checkbox" /> 物理表</label>
      <label class="sg-toggle"><input v-model="opts.includeHidden" type="checkbox" /> 中间量</label>
      <input v-model="search" class="sg-search" type="search" placeholder="搜索节点定位…" aria-label="搜索图谱节点" />
      <span class="sg-count">{{ graph.nodes.length }} 节点 · {{ graph.links.length }} 关系</span>
      <button v-if="focus" class="sg-reset" type="button" @click="focus = null">返回全景</button>
    </div>
    <div v-if="searchMatches.length" class="sg-matches">
      <button v-for="n in searchMatches" :key="n.id" type="button" class="sg-match" @click="setFocus(n.id)">{{ n.name }} <small>{{ n.id }}</small></button>
    </div>
    <p v-if="focusNode" class="sg-focus">聚焦：<b>{{ focusNode.name }}</b>（及其直接关系）· 点其他节点切换，点「返回全景」复原</p>
    <p v-else class="sg-hint">点节点看它的直接关系；拖拽/滚轮缩放平移。模型=红，指标=蓝，维度=绿。</p>
    <div ref="chartHost" class="sg-host"></div>
  </div>
</template>

<style scoped>
.sg { display: flex; flex-direction: column; height: 100%; min-height: 0; }
.sg-bar { display: flex; align-items: center; gap: 14px; flex-wrap: wrap; padding: 8px 4px; }
.sg-toggle { display: inline-flex; align-items: center; gap: 5px; font-size: 12px; color: #6a5d64; cursor: pointer; }
.sg-search { font: inherit; font-size: 12px; padding: 6px 10px; border: 1px solid #e4e4e9; border-radius: 9px; min-width: 180px; outline: 0; }
.sg-search:focus { border-color: #c5203f66; }
.sg-count { font-size: 11px; color: #9a93a0; margin-left: auto; }
.sg-reset { font: inherit; font-size: 12px; border: 1px solid #e4e4e9; background: #fff; border-radius: 9px; padding: 6px 12px; cursor: pointer; color: #c5203f; }
.sg-matches { display: flex; flex-wrap: wrap; gap: 6px; padding: 0 4px 6px; }
.sg-match { font: inherit; font-size: 11px; border: 1px solid #ece4ff; background: #faf7ff; border-radius: 8px; padding: 4px 9px; cursor: pointer; color: #4a3d55; }
.sg-match small { color: #a99fb5; margin-left: 4px; }
.sg-focus, .sg-hint { font-size: 11px; color: #8a8290; padding: 0 4px 6px; margin: 0; }
.sg-host { flex: 1; min-height: 420px; width: 100%; }
</style>