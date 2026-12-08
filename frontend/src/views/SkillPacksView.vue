<script setup>
import { computed, reactive, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { api } from '../api/backend.js'
import { sendQuestion } from '../chat.js'
import { chooseChatbot, loadChatbots, store, showToast } from '../store.js'
import { DDI_REPORT_SKILL, ddiReportQuestion, skillMatches } from '../utils/skillCommands.js'
import NavIcon from '../components/NavIcon.vue'
import WorkspaceDialog from '../components/workspace/WorkspaceDialog.vue'

const route = useRoute()
const router = useRouter()
const management = computed(() => route.name === 'skill-packs' && store.user?.role === 'admin')
const tab = ref('mine')
const sections = [{id:'system', label:'系统 Skill'}, {id:'mine', label:'个人 Skill'}, {id:'review', label:'待发布'}]
const rows = ref([]), loading = ref(false), error = ref(''), dialog = ref(false), saving = ref(false)
const dialogError = ref('')
const systemReport = ref(null), systemError = ref('')
const selected = ref(null), filter = ref('')
const form = reactive({name:'', blurb:'', prompt:'', chatbot_id:'', status:'active'})
const visible = computed(() => rows.value.filter(row => skillMatches(row, filter.value)))
const visibleReport = computed(() => systemReport.value && skillMatches(systemReport.value, filter.value))
const review = computed(() => tab.value === 'review')
const previewingReport = computed(() => !management.value && selected.value?.id === DDI_REPORT_SKILL)
const editable = computed(() => !review.value && !previewingReport.value && (!selected.value || selected.value.editable))
const title = computed(() => sections.find(section => section.id === tab.value)?.label)
const sourceLabel = id => id ? (store.chatbots.find(b => b.id === id)?.name || '指定助手') : '所有可用助手'
const actionLabel = row => review.value ? '审核' : row.editable ? '编辑' : '查看'
let sequence = 0

async function reload() {
  const seq = ++sequence
  rows.value = []; systemReport.value = null; error.value = ''; systemError.value = ''; loading.value = true
  try {
    if (management.value) {
      const result = await ({system:api.skillPacks, mine:api.mySkills, review:api.skillSubmissions})[tab.value]()
      if (seq === sequence) rows.value = result.items
      return
    }
    const [mine, catalog] = await Promise.allSettled([api.mySkills(), api.mountableInsightSkillPacks('ddi')])
    if (seq !== sequence) return
    if (mine.status === 'rejected') throw mine.reason
    rows.value = mine.value.items
    if (catalog.status === 'fulfilled') {
      systemReport.value = catalog.value.items.find(row => row.id === DDI_REPORT_SKILL && row.visibility === 'system') || null
    } else if (![403, 404].includes(catalog.reason?.status)) {
      systemError.value = catalog.reason?.message || '系统 Skill 加载失败'
    }
  } catch (e) { if (seq === sequence) error.value = e.message }
  finally { if (seq === sequence) loading.value = false }
}
watch(management, value => { tab.value = value ? 'system' : 'mine'; dialog.value = false }, {immediate:true})
watch([tab, () => store.user?.id], () => { filter.value = ''; dialog.value = false; reload() }, {immediate:true})
function open(row = null) {
  selected.value = row
  dialogError.value = ''
  Object.assign(form, {name:row?.name || '', blurb:row?.blurb || '', prompt:row?.prompt || '',
    chatbot_id:row?.chatbot_id || '', status:row?.status || 'active'})
  dialog.value = true
}
async function change(action, message) {
  if (saving.value) return
  saving.value = true
  dialogError.value = ''
  try { await action(); dialog.value = false; showToast(message); await reload() }
  catch (e) { dialogError.value = e.message || '操作失败' }
  finally { saving.value = false }
}
function save() {
  if (!editable.value) return
  const data = {...form}
  const mine = tab.value === 'mine'
  if (selected.value) return change(() => (mine ? api.updateMySkill : api.updateSkillPack)(selected.value.id, data), '已保存修改')
  delete data.status
  return change(() => (mine ? api.createMySkill : api.createSkillPack)(data), '已创建 Skill')
}
function remove() {
  const row = selected.value
  if (window.confirm('确定删除「' + row.name + '」？')) change(() => (tab.value === 'mine' ? api.deleteMySkill : api.deleteSkillPack)(row.id), '已删除 Skill')
}
async function generateReport() {
  if (!previewingReport.value || saving.value) return
  const skillName = selected.value.name
  saving.value = true
  try {
    if (!store.chatbots.some(bot => bot.id === 'ddi')) await loadChatbots()
    if (!await chooseChatbot('ddi')) return
    Object.assign(store.insightSkill, { skillPackId: DDI_REPORT_SKILL, skillName })
    dialog.value = false
    await router.push({name:'chat'})
    void sendQuestion(ddiReportQuestion(), {mode:'normal', skillPackId:DDI_REPORT_SKILL})
  } catch (e) { showToast(e.message || '无法打开 DDI 报告') }
  finally { saving.value = false }
}
</script>

<template>
  <main class="skills-page">
    <header>
      <div>
        <h1>{{ management ? 'Skill 管理' : '我的 Skill' }}</h1>
        <p>{{ management ? '管理对话可用的分析方法与发布申请。' : '在对话框输入 /，即可加载已启用的分析方法。' }}</p>
      </div>
      <button v-if="!review" type="button" class="btn-p" @click="open()">
        <NavIcon name="plus" />新建{{ tab === 'mine' ? '个人' : '系统' }} Skill
      </button>
    </header>
    <div class="skill-toolbar">
      <nav v-if="management" aria-label="Skill 范围">
        <button v-for="section in sections" :key="section.id" type="button" :aria-pressed="tab === section.id" @click="tab = section.id">{{ section.label }}</button>
      </nav>
      <input v-model="filter" class="skill-search" type="search" aria-label="搜索 Skill" placeholder="搜索名称或用途" />
    </div>
    <p v-if="error" role="alert">{{error}} <button @click="reload">重试</button></p>
    <p v-else-if="loading" role="status">正在加载…</p>
    <template v-else>
      <section v-if="visibleReport || systemError" class="skill-section" aria-labelledby="system-skill-heading">
        <h2 id="system-skill-heading">系统 Skill</h2>
        <p v-if="systemError" role="alert">{{systemError}} <button @click="reload">重试</button></p>
        <ul v-else class="skill-list"><li><button type="button" class="skill-row" @click="open(systemReport)">
          <span class="skill-mark" aria-hidden="true"><NavIcon name="pack" /></span>
          <span class="skill-copy"><strong>{{ systemReport.name }}</strong><span>{{ systemReport.blurb }}</span></span>
          <span class="skill-open">查看<NavIcon name="chevron" /></span>
        </button></li></ul>
      </section>
      <section v-if="management || !filter.trim() || visible.length" class="skill-section">
        <h2 v-if="!management">个人 Skill</h2>
        <p v-if="!visible.length" class="empty">{{ filter.trim() ? '没有匹配的 Skill' : review ? '暂无待发布的 Skill' : management ? '暂无 Skill' : '暂无个人 Skill' }}</p>
        <ul v-else class="skill-list">
          <li v-for="row in visible" :key="row.id">
            <button type="button" class="skill-row" @click="open(row)">
              <span class="skill-mark" aria-hidden="true"><NavIcon name="pack" /></span>
              <span class="skill-copy"><strong>{{ row.name }}</strong><span v-if="row.blurb">{{ row.blurb }}</span></span>
              <span class="skill-meta">
                <small class="skill-scope">{{ sourceLabel(row.chatbot_id) }}</small>
                <small class="skill-state" :class="{ active: !row.submitted && row.status !== 'disabled' }">{{ row.submitted ? '待审核' : row.status === 'disabled' ? '已停用' : '已启用' }}</small>
              </span>
              <span class="skill-open">{{ actionLabel(row) }}<NavIcon name="chevron" /></span>
            </button>
          </li>
        </ul>
      </section>
      <p v-else-if="!visibleReport && !systemError" class="empty">没有匹配的 Skill</p>
    </template>
    <WorkspaceDialog v-if="dialog" :title="selected?.name || '新建' + title"
      :subtitle="review ? '审核并发布系统 Skill' : ''" :busy="saving" editor @close="dialog = false">
      <div v-if="previewingReport" class="skill-form">
        <div class="skill-editor-body preview">
          <p v-if="selected.blurb" class="report-purpose">{{ selected.blurb }}</p>
          <label class="skill-method">分析方法<textarea :value="selected.prompt" rows="14" readonly /></label>
        </div>
        <footer class="skill-editor-footer">
          <button class="btn-g" type="button" :disabled="saving" @click="dialog = false">关闭</button>
          <button type="button" class="btn-p" :disabled="saving" @click="generateReport">生成 DDI 报告</button>
        </footer>
      </div>
      <form v-else class="skill-form" @submit.prevent="save">
        <div class="skill-editor-body">
          <div class="skill-fields">
            <label>名称<input v-model.trim="form.name" :readonly="!editable" maxlength="160" required /></label>
            <label>用途<textarea v-model.trim="form.blurb" rows="3" :readonly="!editable" maxlength="2000" /></label>
            <label>适用助手<select v-model="form.chatbot_id" :disabled="!editable"><option value="">所有可用助手</option><option v-for="bot in store.chatbots" :key="bot.id" :value="bot.id">{{ bot.name }}</option></select></label>
            <label v-if="selected && editable">状态<select v-model="form.status"><option value="active">启用</option><option value="disabled">停用</option></select></label>
          </div>
          <label class="skill-method">分析方法<textarea v-model="form.prompt" rows="15" maxlength="50000" :readonly="!editable" required /></label>
        </div>
        <p v-if="dialogError" class="skill-form-error" role="alert">{{ dialogError }}</p>
        <footer class="skill-editor-footer">
          <button v-if="selected && editable" type="button" class="btn-g skill-delete" :disabled="saving" @click="remove">删除</button>
          <button v-if="selected && tab === 'mine' && !selected.submitted" type="button" class="btn-g" :disabled="saving || ['name','prompt','blurb','status','chatbot_id'].some(k => (form[k] || '') !== (selected[k] || ''))" @click="change(() => api.submitMySkill(selected.id), '已提交管理员审核')">申请发布到系统</button>
          <button type="button" class="btn-g" :disabled="saving" @click="dialog = false">取消</button>
          <button v-if="review" type="button" class="btn-p" :disabled="saving" @click="change(() => api.publishSkill(selected), '已发布为系统 Skill')">{{ saving ? '正在发布…' : '发布系统 Skill' }}</button>
          <button v-if="editable" class="btn-p" :disabled="saving || !form.name || !form.prompt.trim()">{{ saving ? '正在保存…' : '保存' }}</button>
        </footer>
      </form>
    </WorkspaceDialog>
  </main>
</template>

<style scoped>
.skills-page { flex: 1; min-width: 0; overflow: auto; padding: clamp(20px, 4vw, 48px); color: var(--ink); }
.skills-page > :is(header, .skill-toolbar, .skill-section, .empty) { max-width: 1180px; }
.skills-page > header { display: flex; align-items: center; justify-content: space-between; flex-wrap: wrap; gap: 12px; }
.skills-page > header h1 { margin: 0; font-size: 25px; line-height: 1.35; letter-spacing: -.02em; }
.skills-page > header p { margin-top: 4px; color: var(--ink-2); font-size: 13px; }
.skills-page > header .btn-p { display: inline-flex; align-items: center; gap: 6px; }
.skills-page > header .nav-icon { width: 15px; height: 15px; }
.skill-toolbar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 10px;
  margin: 20px 0 12px;
}
.skill-toolbar nav {
  display: flex;
  gap: 3px;
  padding: 3px;
  border: 1px solid var(--line);
  border-radius: 9px;
  background: var(--mgr-tint, var(--bg));
}
.skill-toolbar nav button {
  min-height: 33px;
  padding: 5px 12px;
  border: 1px solid transparent;
  border-radius: 6px;
  background: transparent;
  color: var(--ink-2);
  font-size: 13px;
  white-space: nowrap;
}
.skill-toolbar nav button[aria-pressed="true"] {
  border-color: var(--line);
  background: var(--paper);
  color: var(--accent-dark);
  font-weight: 650;
}
.skill-search, .skill-form :is(input, textarea, select) {
  min-width: 0;
  padding: 9px 11px;
  border: 1px solid var(--line-strong);
  border-radius: 8px;
  background: var(--paper);
  color: var(--ink);
  font: inherit;
  font-weight: 400;
}
.skill-search { width: min(100%, 270px); min-height: 38px; font-size: 13px; }
.skill-section + .skill-section { margin-top: 24px; }
.skill-section h2 { margin-bottom: 9px; font-size: 15px; }
.skill-list { list-style: none; border: 1px solid var(--line-strong); border-radius: 11px; background: var(--paper); overflow: hidden; }
.skill-list li + li { border-top: 1px solid var(--line); }
.skill-row {
  display: grid;
  grid-template-columns: auto minmax(0, 1fr) auto auto;
  align-items: center;
  gap: 14px;
  width: 100%;
  min-height: 74px;
  padding: 13px 17px;
  border: 0;
  background: transparent;
  color: var(--ink);
  text-align: left;
}
.skill-row:hover { background: var(--bg); }
.skill-row:focus-visible { outline-offset: -3px; }
.skill-mark {
  display: grid;
  place-items: center;
  width: 38px;
  height: 38px;
  border-radius: 9px;
  background: var(--accent-soft);
  color: var(--accent-dark);
}
.skill-mark .nav-icon { width: 19px; height: 19px; }
.skill-copy { display: grid; gap: 3px; overflow-wrap: anywhere; }
.skill-copy strong { font-size: 14px; font-weight: 660; }
.skill-copy > span { color: var(--ink-2); font-size: 13px; }
.skill-meta, .skill-open { display: inline-flex; align-items: center; gap: 7px; font-size: 12px; }
.skill-meta { flex-wrap: wrap; color: var(--ink-2); }
.skill-meta small { font-size: inherit; }
.skill-state { padding: 3px 7px; border-radius: 5px; background: var(--bg); white-space: nowrap; }
.skill-state.active { background: #eaf4ed; color: #275c43; }
.skill-open { grid-column: 4; color: var(--accent-dark); font-weight: 650; white-space: nowrap; }
.skill-open .nav-icon { width: 14px; height: 14px; }
.empty { padding: 26px 16px; border: 1px dashed var(--line-strong); border-radius: 10px; color: var(--ink-2); }

.skill-form { display: flex; flex: 1; flex-direction: column; min-height: 0; }
.skill-editor-body {
  display: grid;
  grid-template-columns: minmax(210px, .72fr) minmax(0, 1.45fr);
  align-content: start;
  gap: 22px;
  min-height: 0;
  padding: 20px clamp(16px, 3vw, 26px);
  overflow: auto;
}
.skill-editor-body.preview { grid-template-columns: minmax(0, 1fr); gap: 12px; }
.skill-fields { display: grid; align-content: start; gap: 14px; }
.skill-form label { display: grid; align-content: start; gap: 6px; min-width: 0; font-size: 13px; font-weight: 650; }
.skill-form :is(input, select) { min-height: 38px; }
.skill-form textarea { resize: vertical; line-height: 1.65; }
.skill-form .skill-method textarea {
  min-height: 235px;
  height: min(400px, 49dvh);
  padding: 13px;
  background: var(--bg);
  font-family: var(--mono-font);
  font-size: 13px;
}
.skill-form :is(input, textarea, select):focus-visible { outline: 2px solid var(--accent); outline-offset: 1px; }
.report-purpose { color: var(--ink-2); font-size: 13px; }
.skill-form-error { padding: 0 clamp(16px, 3vw, 26px) 10px; color: var(--danger); font-size: 13px; }
.skill-editor-footer {
  display: flex;
  flex: 0 0 auto;
  flex-wrap: wrap;
  justify-content: flex-end;
  gap: 8px;
  padding: 12px clamp(16px, 3vw, 26px);
  border-top: 1px solid var(--line);
  background: var(--paper);
}
.skill-editor-footer :is(.btn-p, .btn-g) { min-height: 36px; padding: 7px 13px; border-radius: 8px; }
.skill-editor-footer .skill-delete { margin-right: auto; color: var(--danger); }
@media (max-width: 650px) {
  .skills-page { padding: 18px; }
  .skill-row { grid-template-columns: auto minmax(0, 1fr) auto; gap: 5px 10px; padding: 11px 12px; }
  .skill-mark { grid-row: span 2; width: 32px; height: 32px; }
  .skill-meta { grid-column: 2; }
  .skill-open { grid-area: 1 / 3 / span 2 / 4; }
  .skill-editor-body { grid-template-columns: minmax(0, 1fr); gap: 16px; }
  .skill-form .skill-method textarea { height: 255px; }
}
</style>
