<script setup>
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { api } from '../../api/backend.js'
import { WINDOW_OPTIONS, buLabel, kpiCards, monthLabel, pct, periodLabel, scopeText, signedPct, trend, wan } from '../../utils/imsBoard.js'

const props = defineProps({ board: { type: Object, required: true } })

const window_ = ref('ytd')
const anchor = ref('')
const data = ref(null)
const loading = ref(true)
const error = ref('')
// 连续切换时只认最后一次请求，晚到的旧结果不能覆盖
let requestSeq = 0

const cards = computed(() => (data.value ? kpiCards(data.value) : []))
const months = computed(() => data.value?.months || [])
const hasNumbers = computed(() => data.value && !data.value.unavailable && !data.value.denied)
const sectionError = name => data.value?.errors?.[name] || ''
const maxHospital = computed(() => Math.max(...(data.value?.hospitals || []).map(h => h.ims_act || 0), 1))

async function load() {
  const seq = ++requestSeq
  loading.value = true
  error.value = ''
  try {
    const result = await api.imsOverview({ window: window_.value, anchor: anchor.value || undefined })
    if (seq !== requestSeq) return
    data.value = result
    if (result.anchor && !anchor.value) anchor.value = result.anchor
  } catch (err) {
    if (seq === requestSeq) error.value = err.message
  } finally {
    if (seq === requestSeq) loading.value = false
  }
  await nextTick()
  draw()
}

// ---------------------------------------------------------------- 月度走势图
const surface = ref(null)
let chart = null
let observer = null
let alive = false

function trendOption() {
  const rows = data.value?.trend || []
  const toWan = v => (typeof v === 'number' ? Math.round(v / 100) / 100 : null)
  return {
    animation: false,
    color: ['#eb1700', '#c9c6cc', '#4b4d58'],
    grid: { left: 48, right: 44, top: 28, bottom: 24 },
    legend: { top: 0, right: 0, itemWidth: 12, itemHeight: 8, textStyle: { fontSize: 11, color: '#686a75' } },
    tooltip: {
      trigger: 'axis', renderMode: 'richText', confine: true,
      valueFormatter: value => (value == null ? '—' : String(value)),
    },
    xAxis: { type: 'category', data: rows.map(r => `${Number(String(r.month).slice(5))}月`), axisTick: { show: false },
      axisLine: { lineStyle: { color: '#dedde1' } }, axisLabel: { fontSize: 11, color: '#767783' } },
    yAxis: [
      { type: 'value', name: '万元', nameTextStyle: { fontSize: 10, color: '#9a9aa5' }, splitNumber: 4,
        axisLabel: { fontSize: 10, color: '#767783' }, splitLine: { lineStyle: { color: '#eeecef' } } },
      { type: 'value', min: 0, axisLabel: { fontSize: 10, color: '#767783', formatter: v => `${Math.round(v * 100)}%` }, splitLine: { show: false } },
    ],
    series: [
      { name: '实际', type: 'bar', barMaxWidth: 16, barGap: '20%', itemStyle: { borderRadius: [3, 3, 0, 0] }, data: rows.map(r => toWan(r.ims_act)) },
      { name: '计划', type: 'bar', barMaxWidth: 16, itemStyle: { borderRadius: [3, 3, 0, 0] }, data: rows.map(r => toWan(r.ims_bp)) },
      { name: '达成率', type: 'line', yAxisIndex: 1, symbol: 'circle', symbolSize: 5, lineStyle: { width: 2 },
        tooltip: { valueFormatter: v => (v == null ? '—' : pct(v)) }, data: rows.map(r => r.ims_achi ?? null) },
    ],
  }
}

async function draw() {
  if (!alive || !surface.value || !hasNumbers.value) return
  if (!chart) {
    const { echarts } = await import('../../utils/chartEngine.js')
    if (!alive || !surface.value) return
    chart = echarts.init(surface.value)
    observer = new ResizeObserver(() => chart?.resize())
    observer.observe(surface.value)
  }
  chart.setOption(trendOption(), true)
}

function disposeChart() {
  observer?.disconnect()
  chart?.dispose()
  chart = null
  observer = null
}

watch(window_, load)
watch(anchor, (value, old) => { if (old && value !== old) load() })
// 从「无数据」切到有数据时图表容器是新渲染的，旧实例要丢掉重建
watch(hasNumbers, value => { if (!value) disposeChart() })
onMounted(() => { alive = true; load() })
onBeforeUnmount(() => { alive = false; disposeChart() })
</script>

<template>
  <article class="ims-board" aria-labelledby="ims-board-title">
    <header class="ims-head">
      <div class="ims-title">
        <h1 id="ims-board-title">{{ board.name }}</h1>
        <p>
          <span>{{ periodLabel(data?.window || window_, data?.anchor || anchor) }}</span>
          <span v-if="data?.scope" class="ims-scope" :class="data.scope.mode">{{ scopeText(data.scope) }}</span>
        </p>
      </div>
      <div class="ims-controls">
        <div class="ims-seg" role="radiogroup" aria-label="统计口径">
          <button v-for="o in WINDOW_OPTIONS" :key="o.value" type="button" role="radio" :aria-checked="window_ === o.value" @click="window_ = o.value">{{ o.label }}</button>
        </div>
        <select v-if="months.length" v-model="anchor" aria-label="截至月份">
          <option v-for="m in months" :key="m" :value="m">截至 {{ monthLabel(m) }}</option>
        </select>
      </div>
    </header>

    <p v-if="error" class="ims-message error" role="alert">看板加载失败：{{ error }}</p>
    <p v-else-if="data?.unavailable" class="ims-message">{{ data.unavailable }}</p>
    <p v-else-if="data?.denied" class="ims-message">{{ data.message }}</p>
    <p v-else-if="loading && !data" class="ims-message" role="status">正在读取…</p>

    <template v-if="hasNumbers">
      <div class="ims-body" :class="{ busy: loading }">
        <dl class="ims-kpis">
          <div v-for="c in cards" :key="c.key" :class="['ims-kpi', c.tone]">
            <dt>{{ c.label }}</dt>
            <dd>{{ c.value }}<small v-if="c.unit">{{ c.unit }}</small></dd>
            <p>{{ c.note }}</p>
          </div>
        </dl>
        <p v-if="sectionError('kpis')" class="ims-section-error">指标读取失败：{{ sectionError('kpis') }}</p>

        <div class="ims-grid">
          <section class="ims-card ims-trend">
            <header><h2>月度走势</h2><small>{{ (data.anchor || '').slice(0, 4) }} 年 1 月起 · 实际 vs 计划</small></header>
            <p v-if="sectionError('trend')" class="ims-section-error">{{ sectionError('trend') }}</p>
            <div v-else ref="surface" class="ims-chart" role="img"
                 :aria-label="'月度实际与计划：' + data.trend.map(r => `${r.month} 实际 ${wan(r.ims_act)} 万元，达成 ${pct(r.ims_achi)}`).join('；')" />
          </section>

          <section class="ims-card ims-bu">
            <header><h2>BU 构成</h2><small>{{ WINDOW_OPTIONS.find(o => o.value === data.window)?.label }}</small></header>
            <p v-if="sectionError('bu')" class="ims-section-error">{{ sectionError('bu') }}</p>
            <ul v-else>
              <li v-for="row in data.bu" :key="row.bu">
                <div class="ims-bu-head"><b>{{ buLabel(row.bu) }}</b><span>{{ wan(row.ims_act) }} 万元</span></div>
                <div class="ims-bar" aria-hidden="true"><i :style="{ width: ((row.share || 0) * 100) + '%' }" /></div>
                <div class="ims-bu-meta">
                  <span>占比 {{ pct(row.share) }}</span>
                  <span>达成 {{ pct(row.ims_achi) }}</span>
                  <span :class="trend(row.ims_yoy)">同比 {{ signedPct(row.ims_yoy) }}</span>
                </div>
              </li>
              <li v-if="!data.bu.length" class="ims-empty">暂无数据</li>
            </ul>
          </section>

          <section class="ims-card ims-hospitals">
            <header><h2>Top 10 医院</h2><small>按 IMS 实际销售额</small></header>
            <p v-if="sectionError('hospitals')" class="ims-section-error">{{ sectionError('hospitals') }}</p>
            <table v-else>
              <thead><tr><th>#</th><th>医院</th><th class="num">实际（万元）</th><th class="num">同比</th></tr></thead>
              <tbody>
                <tr v-for="(h, i) in data.hospitals" :key="h.hospital">
                  <td class="rank">{{ i + 1 }}</td>
                  <td>
                    <div class="ims-hospital"><span :title="h.hospital">{{ h.name }}</span>
                      <i aria-hidden="true" :style="{ width: ((h.ims_act || 0) / maxHospital * 100) + '%' }" /></div>
                  </td>
                  <td class="num">{{ wan(h.ims_act) }}</td>
                  <td class="num" :class="trend(h.ims_yoy)">{{ signedPct(h.ims_yoy) }}</td>
                </tr>
                <tr v-if="!data.hospitals.length"><td colspan="4" class="ims-empty">暂无数据</td></tr>
              </tbody>
            </table>
            <p class="ims-footnote">计划只分配到 BU，按医院不看达成率。</p>
          </section>
        </div>
      </div>
    </template>
  </article>
</template>

<style scoped>
.ims-board { background: #fff; border: 1px solid #e4dfe2; border-radius: 14px; overflow: hidden; }
.ims-head { display: flex; align-items: flex-start; justify-content: space-between; gap: 12px 20px; flex-wrap: wrap; padding: 18px clamp(16px, 2.4vw, 32px); border-bottom: 1px solid #eee9eb; }
.ims-title h1 { margin: 0; font-size: 19px; font-weight: 650; letter-spacing: -.02em; }
.ims-title p { display: flex; flex-wrap: wrap; align-items: center; gap: 6px 10px; margin: 4px 0 0; font-size: 12px; color: var(--ink-2); }
.ims-scope { padding: 1px 8px; border-radius: 999px; background: #e7f4ee; color: var(--success); font-weight: 600; font-size: 11.5px; }
.ims-scope.restricted { background: #fdf3e1; color: var(--warning); }
.ims-scope.deny { background: #f8e5e5; color: var(--danger); }
.ims-controls { display: flex; align-items: center; gap: 10px; flex-wrap: wrap; }
.ims-seg { display: inline-flex; border: 1px solid #ddd8dc; border-radius: 8px; padding: 2px; background: #f6f5f7; }
.ims-seg button { border: 0; background: transparent; padding: 4px 12px; font-size: 12px; border-radius: 6px; color: var(--ink-2); }
.ims-seg button[aria-checked=true] { background: #fff; color: var(--accent); font-weight: 650; box-shadow: 0 1px 2px rgba(0,0,0,.08); }
.ims-controls select { background: #fff; border: 1px solid #ddd8dc; border-radius: 6px; padding: 5px 7px; font-size: 12px; color: var(--ink); }

.ims-message { margin: 0; padding: 48px 24px; text-align: center; color: var(--ink-2); font-size: 13px; }
.ims-message.error { color: var(--danger); }
.ims-body { padding: 0 clamp(16px, 2.4vw, 32px) 20px; transition: opacity .15s ease; }
.ims-body.busy { opacity: .55; }

.ims-kpis { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); margin: 0; padding: 20px 0; border-bottom: 1px solid #eee9eb; }
.ims-kpi { padding-left: clamp(12px, 2vw, 32px); border-left: 1px solid #eae4e7; min-width: 0; }
.ims-kpi:first-child { padding-left: 0; border-left: 0; }
.ims-kpi dt { font-size: 12px; color: var(--ink-2); }
.ims-kpi dd { margin: 2px 0; font-size: clamp(22px, 2.3vw, 34px); line-height: 1.3; font-weight: 600; letter-spacing: -.03em; font-variant-numeric: tabular-nums; }
.ims-kpi dd small { font-size: 12px; font-weight: 500; margin-left: 4px; letter-spacing: 0; color: var(--ink-2); }
.ims-kpi p { margin: 0; font-size: 11.5px; color: var(--ink-2); }
.ims-kpi.up dd { color: #1f7a4d; }
.ims-kpi.down dd { color: var(--accent-dark); }

.ims-grid { display: grid; grid-template-columns: minmax(0, 1.7fr) minmax(240px, 1fr); gap: 16px; padding-top: 18px; }
.ims-card { min-width: 0; }
.ims-card header { display: flex; align-items: baseline; justify-content: space-between; gap: 8px; margin-bottom: 8px; }
.ims-card h2 { margin: 0; font-size: 13.5px; font-weight: 650; }
.ims-card header small { font-size: 11px; color: var(--ink-3); }
.ims-chart { height: 270px; width: 100%; }
.ims-hospitals { grid-column: 1 / -1; }

.ims-bu ul { list-style: none; margin: 0; padding: 4px 0 0; display: grid; gap: 16px; }
.ims-bu-head { display: flex; justify-content: space-between; gap: 8px; font-size: 13px; }
.ims-bu-head span { font-variant-numeric: tabular-nums; }
.ims-bar { height: 6px; background: #f1edef; border-radius: 4px; overflow: hidden; margin: 6px 0; }
.ims-bar i { display: block; height: 100%; background: var(--accent); border-radius: inherit; }
.ims-bu-meta { display: flex; gap: 12px; flex-wrap: wrap; font-size: 11.5px; color: var(--ink-2); }

.ims-hospitals table { width: 100%; border-collapse: collapse; font-size: 13px; }
.ims-hospitals th { text-align: left; font-weight: 600; font-size: 11.5px; color: var(--ink-3); padding: 6px 8px; border-bottom: 1px solid #eee9eb; }
.ims-hospitals td { padding: 7px 8px; border-bottom: 1px solid #f4f1f3; }
.ims-hospitals .num { text-align: right; font-variant-numeric: tabular-nums; white-space: nowrap; }
.ims-hospitals .rank { width: 28px; color: var(--ink-3); font-variant-numeric: tabular-nums; }
.ims-hospital { position: relative; display: flex; flex-direction: column; gap: 3px; }
.ims-hospital i { display: block; height: 3px; background: rgba(235, 23, 0, .28); border-radius: 2px; }
.ims-footnote { margin: 8px 0 0; font-size: 11px; color: var(--ink-3); }
.up { color: #1f7a4d; }
.down { color: var(--accent-dark); }
.ims-empty { color: var(--ink-3); font-size: 12px; text-align: center; }
.ims-section-error { margin: 8px 0; font-size: 12px; color: var(--danger); }

@media (max-width: 760px) {
  .ims-kpis { grid-template-columns: repeat(2, minmax(0, 1fr)); row-gap: 16px; }
  .ims-kpi:nth-child(3) { padding-left: 0; border-left: 0; }
  .ims-grid { grid-template-columns: minmax(0, 1fr); }
  .ims-chart { height: 220px; }
}
</style>
