<script setup>
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'

const props = defineProps({ board: { type: Object, required: true } })

// Illustrative month-to-date snapshots for the system boards. All amounts are CNY 万元.
const months = [
  { month: '2025-08', days: 31, goal: 8200, sales: [810, 1760, 2600, 3700, 4940], split: [63, 26, 11] },
  { month: '2025-09', days: 30, goal: 8500, sales: [1080, 2110, 3040, 4360, 5520], split: [59, 29, 12] },
  { month: '2025-10', days: 31, goal: 8900, sales: [1090, 2130, 3280, 4610, 6140], split: [62, 27, 11] },
]
const checkpoints = [4, 8, 12, 16, 20]
const channels = ['医院', '零售药店', '其他终端']
const channelColors = ['#aa2142', '#d66781', '#908591']
const chartTitles = { trend: '月内纯销趋势', target: '完成率与日历进度', channels: '终端纯销占比' }
const chartKind = computed(() => props.board.view === 'overview' ? 'trend' : props.board.view)
const month = ref(months.at(-1).month)
const data = computed(() => months.find(item => item.month === month.value))
const sales = computed(() => data.value.sales.at(-1))
const rate = computed(() => sales.value / data.value.goal * 100)
const reference = computed(() => checkpoints.at(-1) / data.value.days * 100)
const difference = computed(() => rate.value - reference.value)
const number = value => value.toLocaleString('zh-CN', { maximumFractionDigits: 1 })
const monthLabel = value => value.slice(0, 4) + ' 年 ' + Number(value.slice(5)) + ' 月'
const percent = value => value.toFixed(1) + '%'
const chartLabel = computed(() => {
  const period = monthLabel(month.value)
  if (chartKind.value === 'target') return `${period}目标完成率 ${percent(rate.value)}，日历进度 ${percent(reference.value)}`
  if (chartKind.value === 'channels') return period + '终端纯销占比，' + channels.map((channel, i) => `${channel} ${data.value.split[i]}%`).join('，')
  return period + '累计纯销，单位万元。' + checkpoints.map((day, i) => `${day}日 ${number(data.value.sales[i])}`).join('，')
})
const surface = ref(null)
let chart, observer, mounted = false

function trendOption() {
  const { days, goal, sales } = data.value
  const dates = [0, ...checkpoints, days]
  return {
    animation: false,
    color: ['#c6093b', '#858793'],
    grid: { left: 44, right: 18, top: 10, bottom: 24 },
    tooltip: { trigger: 'axis', renderMode: 'richText', confine: true, valueFormatter: value => value == null ? '—' : number(Array.isArray(value) ? value.at(-1) : value) + ' 万元' },
    xAxis: { type: 'value', min: 0, max: days, interval: 5, axisLabel: { fontSize: 10, color: '#767783', formatter: day => day === 0 ? '月初' : day % 5 === 0 ? day + '日' : '', hideOverlap: true }, axisLine: { lineStyle: { color: '#dedde1' } }, axisTick: { show: false }, splitLine: { show: false } },
    yAxis: { type: 'value', min: 0, splitNumber: 3, axisLabel: { fontSize: 10, color: '#767783' }, splitLine: { lineStyle: { color: '#eae8eb' } } },
    series: [
      { name: '累计纯销', type: 'line', symbol: 'circle', symbolSize: 6, lineStyle: { width: 3 }, areaStyle: { color: 'rgba(198,9,59,.07)' }, data: [0, ...sales].map((amount, i) => [dates[i], amount]) },
      { name: '目标按日均摊', type: 'line', symbol: 'none', lineStyle: { type: 'dashed', width: 1.5 }, data: dates.map(day => [day, Math.round(goal * day / days)]) },
    ],
  }
}

function targetOption() {
  return {
    animation: false,
    grid: { left: 84, right: 40, top: 8, bottom: 30 },
    tooltip: { trigger: 'axis', axisPointer: { type: 'shadow' }, renderMode: 'richText', confine: true, valueFormatter: percent },
    xAxis: { type: 'value', max: 100, interval: 25, axisLabel: { formatter: '{value}%', color: '#686a75' }, splitLine: { lineStyle: { color: '#eae8eb' } } },
    yAxis: { type: 'category', inverse: true, data: ['目标完成率', '日历进度'], axisLabel: { color: '#686a75' }, axisLine: { show: false }, axisTick: { show: false } },
    series: [{
      type: 'bar',
      barMaxWidth: 24,
      showBackground: true,
      backgroundStyle: { color: '#f4eff2', borderRadius: 6 },
      itemStyle: { borderRadius: [0, 6, 6, 0] },
      label: { show: true, position: 'right', formatter: ({ value }) => percent(value) },
      data: [
        { value: rate.value, itemStyle: { color: '#c6093b' } },
        { value: reference.value, itemStyle: { color: '#858793' } },
      ],
    }],
  }
}

function channelsOption() {
  return {
    animation: false,
    color: channelColors,
    tooltip: { trigger: 'item', renderMode: 'richText', confine: true, formatter: '{b} {c}%' },
    series: [{
      type: 'pie',
      radius: ['49%', '78%'],
      label: { show: false },
      itemStyle: { borderColor: '#fff', borderWidth: 3, borderRadius: 5 },
      data: channels.map((name, i) => ({ name, value: data.value.split[i] })),
    }],
  }
}

const chartOptions = { trend: trendOption, target: targetOption, channels: channelsOption }
function draw() {
  if (chart) chart.setOption(chartOptions[chartKind.value](), true)
}
onMounted(async () => {
  mounted = true
  const { echarts } = await import('../../utils/chartEngine.js')
  if (!mounted || !surface.value) return
  chart = echarts.init(surface.value)
  draw()
  observer = new ResizeObserver(() => chart?.resize())
  observer.observe(surface.value)
})
watch([month, chartKind], draw)
onBeforeUnmount(() => { mounted = false; observer?.disconnect(); chart?.dispose(); chart = null })
</script>

<template>
  <article class="ddi-overview" :class="board.view" aria-labelledby="ddi-board-title">
    <header class="ddi-head">
      <div class="board-title"><h1 id="ddi-board-title">{{ board.name }}</h1><span class="sample-label">模拟数据</span></div>
      <select v-model="month" aria-label="看板月份"><option v-for="period in months" :key="period.month" :value="period.month">{{ monthLabel(period.month) }}</option></select>
    </header>
    <dl v-if="board.view === 'overview' || board.view === 'target'" class="ddi-kpis">
      <div><dt>累计纯销额</dt><dd>{{ number(sales) }}<small>万元</small></dd><p>截至 {{ Number(month.slice(5)) }} 月 {{ checkpoints.at(-1) }} 日</p></div>
      <div><dt>整月目标</dt><dd>{{ number(data.goal) }}<small>万元</small></dd><p>人民币</p></div>
      <div><dt>目标完成率</dt><dd>{{ rate.toFixed(1) }}<small>%</small></dd><p>日历进度 {{ reference.toFixed(1) }}%</p></div>
      <div><dt>进度差</dt><dd class="delta">{{ difference > 0 ? '+' : '' }}{{ difference.toFixed(1) }}<small>个百分点</small></dd><p>{{ difference >= 0 ? '领先' : '落后' }}日历进度</p></div>
    </dl>
    <div class="ddi-charts">
      <section>
        <header>
          <h2>{{ chartTitles[chartKind] }} <small v-if="chartKind === 'trend'">万元</small></h2>
          <div v-if="chartKind === 'trend'" class="legend"><span>累计纯销</span><span>目标按日均摊</span></div>
        </header>
        <div ref="surface" class="chart-surface" role="img" :aria-label="chartLabel" />
      </section>
      <section v-if="board.view === 'overview' || board.view === 'channels'" class="channel" aria-label="各终端纯销占比">
        <header v-if="board.view === 'overview'"><h2>终端纯销占比</h2></header>
        <ul>
          <li v-for="(name, i) in channels" :key="name">
            <div><span>{{ name }}</span><b>{{ data.split[i] }}%</b></div>
            <div class="bar" aria-hidden="true"><i :style="{ width: data.split[i] + '%', backgroundColor: channelColors[i] }" /></div>
          </li>
        </ul>
      </section>
    </div>
  </article>
</template>

<style scoped>
.ddi-overview { background: #fff; border: 1px solid #e4dfe2; border-radius: 14px; overflow: hidden; }
.ddi-head, .board-title, .ddi-charts header, .legend, .channel li > div:first-child { display: flex; align-items: center; }
.ddi-head { justify-content: space-between; gap: 12px; padding: 19px clamp(16px, 2.4vw, 36px); border-bottom: 1px solid #eee9eb; }
.board-title { flex-wrap: wrap; gap: 11px; }
.board-title h1 { margin: 0; font-size: 19px; line-height: 1.4; font-weight: 650; letter-spacing: -.02em; }
.sample-label { padding: 2px 7px; border: 1px solid #d9d4d6; color: #66606a; font-size: 10px; border-radius: 4px; }
.ddi-head select { flex-shrink: 0; background: #fff; border: 1px solid #ddd8dc; color: var(--ink); border-radius: 6px; padding: 5px 7px; font-size: 12px; }
.ddi-kpis { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); padding: 21px 0; margin: 0 clamp(16px, 2.4vw, 36px); border-bottom: 1px solid #eee9eb; }
.ddi-kpis > div { border-left: 1px solid #eae4e7; padding-left: clamp(12px, 2.5vw, 40px); }
.ddi-kpis > div:first-child { padding-left: 0; border: 0; }
.ddi-kpis dt, .ddi-kpis p { font-size: 12px; color: var(--ink-2); }
.ddi-kpis p { font-size: 11px; }
.ddi-kpis dd { font-size: clamp(24px, 2.4vw, 38px); line-height: 1.35; letter-spacing: -.035em; font-variant-numeric: tabular-nums; font-weight: 600; }
.ddi-kpis dd small { font-size: 12px; font-weight: 500; margin-left: 5px; letter-spacing: 0; }
.ddi-kpis .delta { color: var(--accent-dark); }
.ddi-charts { padding: 19px clamp(16px, 2.4vw, 36px) 17px; display: grid; grid-template-columns: minmax(0, 1fr); }
.overview .ddi-charts, .channels .ddi-charts { grid-template-columns: minmax(0, 1.75fr) minmax(190px, 1fr); gap: clamp(20px, 3.5vw, 55px); }
.channels .channel { align-self: center; }
.ddi-charts section { min-width: 0; }
.ddi-charts header { justify-content: space-between; gap: 6px 12px; flex-wrap: wrap; margin-bottom: 8px; }
.ddi-charts h2 { font-size: 13px; font-weight: 650; }
.ddi-charts h2 small { color: var(--ink-2); font-size: 10px; font-weight: 400; margin-left: 5px; }
.legend { gap: 12px; font-size: 10px; color: var(--ink-2); }
.legend span::before { content: ''; display: inline-block; width: 13px; border-top: 2px solid var(--accent); margin-right: 4px; vertical-align: middle; }
.legend span:last-child::before { border-color: #858793; border-top-style: dashed; }
.chart-surface { height: 285px; width: 100%; }
.overview .chart-surface { height: 130px; }
.target .chart-surface { height: 160px; }
.channel ul { list-style: none; display: grid; gap: 12px; padding-top: 5px; }
.channel li > div:first-child { justify-content: space-between; font-size: 12px; margin-bottom: 4px; }
.channel b { font-weight: 600; font-variant-numeric: tabular-nums; }
.bar { height: 5px; background: #f1edef; border-radius: 4px; overflow: hidden; }
.bar i { display: block; height: 100%; border-radius: inherit; }
@media (max-width: 700px) {
  .ddi-head { padding: 14px; } .board-title { gap: 6px; } .board-title h1 { font-size: 16px; }
  .ddi-kpis { grid-template-columns: repeat(2, minmax(0,1fr)); row-gap: 16px; padding: 15px 0; }
  .ddi-kpis > div:nth-child(3) { border-left: 0; padding-left: 0; }
  .ddi-charts { padding: 14px; }
  .overview .ddi-charts, .channels .ddi-charts { grid-template-columns: minmax(0, 1fr); gap: 13px; }
  .chart-surface { height: 220px; } .overview .chart-surface { height: 112px; } .channel ul { gap: 7px; }
}
</style>
