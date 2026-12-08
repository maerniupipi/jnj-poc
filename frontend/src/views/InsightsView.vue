<script setup>
import { computed, onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import { api } from '../api/backend.js'
import { sendQuestion } from '../chat.js'
import { chooseChatbot, loadChatbots, showToast, store } from '../store.js'
import { DDI_REPORT_SKILL, ddiReportQuestion } from '../utils/skillCommands.js'
import NavIcon from '../components/NavIcon.vue'

const router = useRouter()
const report = ref(null)
const loading = ref(true)
const error = ref('')
const generating = ref(false)

const description = computed(() => report.value?.blurb || '按强生中国销售业绩分析模板，自动核验核心指标并生成图文交互报告。')

async function loadReport() {
  loading.value = true
  error.value = ''
  try {
    const result = await api.mountableInsightSkillPacks('ddi')
    report.value = result.items?.find(item => item.id === DDI_REPORT_SKILL && item.visibility === 'system') || null
    if (!report.value) error.value = 'DDI 数据洞察暂未启用，请联系管理员。'
  } catch (e) {
    error.value = e.message || 'DDI 数据洞察加载失败'
  } finally {
    loading.value = false
  }
}

async function generateReport() {
  if (!report.value || generating.value) return
  generating.value = true
  try {
    if (!store.chatbots.some(bot => bot.id === 'ddi')) await loadChatbots()
    if (!await chooseChatbot('ddi')) return
    Object.assign(store.insightSkill, { skillPackId: DDI_REPORT_SKILL, skillName: report.value.name })
    await router.push({ name: 'chat' })
    void sendQuestion(ddiReportQuestion(), { mode: 'normal', skillPackId: DDI_REPORT_SKILL })
  } catch (e) {
    showToast(e.message || '无法生成 DDI 报告')
  } finally {
    generating.value = false
  }
}

onMounted(loadReport)
</script>

<template>
  <main class="insights-page">
    <header class="insights-head">
      <p>DDI 数据洞察</p>
      <h1>DDI 销售业绩分析报告</h1>
      <span>基于当前账号可见范围和最近已结算月份，自动完成指标核验、异常下钻与图文报告生成。</span>
    </header>

    <section class="report-card" aria-label="DDI 销售报告">
      <div class="report-mark" aria-hidden="true"><NavIcon name="chart" /></div>
      <div class="report-copy">
        <strong>{{ report?.name || 'DDI 销售报告' }}</strong>
        <p>{{ description }}</p>
        <ul>
          <li>核验累计纯销、目标达成和终端构成等核心指标</li>
          <li>对异常指标按区域、品牌、渠道等维度逐步下钻</li>
          <li>生成可交互图表、结论、证据和待验证事项</li>
        </ul>
      </div>
      <div class="report-action">
        <button v-if="!loading && report" type="button" class="btn-p" :disabled="generating" @click="generateReport">
          {{ generating ? '正在打开问数…' : '生成 DDI 报告' }}
        </button>
        <button v-else-if="error" type="button" class="btn-g" @click="loadReport">重新加载</button>
        <span v-else>正在加载…</span>
      </div>
    </section>
    <p v-if="error" class="insights-error" role="alert">{{ error }}</p>
  </main>
</template>

<style scoped>
.insights-page { max-width: 1040px; padding: clamp(22px, 3.5vw, 48px) clamp(18px, 5vw, 72px); }
.insights-head { margin-bottom: 24px; }
.insights-head p { margin: 0 0 7px; color: var(--accent); font-size: 13px; font-weight: 650; }
.insights-head h1 { margin: 0; color: var(--ink); font-size: clamp(24px, 2.4vw, 32px); letter-spacing: -.03em; }
.insights-head span { display: block; max-width: 680px; margin-top: 9px; color: var(--ink-2); font-size: 13px; line-height: 1.7; }
.report-card { display: grid; grid-template-columns: auto minmax(0, 1fr) auto; gap: 20px; align-items: start; padding: clamp(20px, 3vw, 30px); border: 1px solid var(--line-strong); border-radius: 14px; background: var(--paper); }
.report-mark { display: grid; place-items: center; width: 46px; height: 46px; border-radius: 12px; background: var(--accent-soft); color: var(--accent-dark); }
.report-mark .nav-icon { width: 23px; height: 23px; }
.report-copy strong { font-size: 17px; font-weight: 680; }
.report-copy p { margin: 7px 0 12px; color: var(--ink-2); font-size: 13px; line-height: 1.7; }
.report-copy ul { display: grid; gap: 6px; margin: 0; padding-left: 18px; color: var(--ink-2); font-size: 12px; line-height: 1.6; }
.report-action { align-self: center; white-space: nowrap; }
.insights-error { margin-top: 12px; color: var(--danger); font-size: 13px; }
@media (max-width: 650px) { .insights-page { padding: 22px 16px; } .report-card { grid-template-columns: auto minmax(0, 1fr); gap: 14px; } .report-action { grid-column: 1 / -1; } }
</style>
