<script setup>
import { computed, nextTick, onBeforeUnmount, onMounted, ref, useId } from 'vue'
import { api } from '../../api/backend.js'
import { formatDate, showToast, store } from '../../store.js'
import NavIcon from '../NavIcon.vue'

const props = defineProps({ sessionId: { type: String, required: true }, throughRunId: String })
const emit = defineEmits(['close'])
const titleId = useId()
const selectionTitleId = useId()
const panel = ref(null)
const body = ref(null)
const nameInput = ref(null)
const controller = new AbortController()
const questions = ref([])
const selectedIds = ref([])
const loadState = ref('loading')
const generating = ref(false)
const editing = ref(false)
const saving = ref(false)
const error = ref('')
const draft = ref(null)
const draftIds = ref([])
const scope = ref(store.chatbotId || '')

const checked = computed(() => new Set(selectedIds.value))
const selectedRunIds = computed(() => questions.value.filter(row => checked.value.has(row.run_id)).map(row => row.run_id))
const allSelected = computed(() => questions.value.length > 0 && selectedRunIds.value.length === questions.value.length)
const hasMatchingDraft = computed(() => draft.value && selectedRunIds.value.length === draftIds.value.length &&
  draftIds.value.every(id => checked.value.has(id)))
const canSave = computed(() => draft.value?.name.trim() && draft.value.prompt.trim().length >= 80 && !saving.value)

async function loadQuestions() {
  loadState.value = 'loading'
  error.value = ''
  try {
    const result = await api.sessionSkillQuestions(props.sessionId, props.throughRunId, { signal: controller.signal })
    if (controller.signal.aborted) return
    questions.value = [...result.items].reverse()
    selectedIds.value = questions.value.some(row => row.run_id === props.throughRunId) ? [props.throughRunId] : []
    loadState.value = 'ready'
  } catch (reason) {
    if (controller.signal.aborted) return
    loadState.value = 'error'
    error.value = reason.message || '历史问答加载失败'
  }
}

function toggleAll() {
  selectedIds.value = allSelected.value ? [] : questions.value.map(row => row.run_id)
  error.value = ''
}

async function openEditor() {
  editing.value = true
  await nextTick()
  nameInput.value?.focus({ preventScroll: true })
  if (body.value) body.value.scrollTop = 0
}

function selectAgain() {
  editing.value = false
  error.value = ''
  nextTick(() => body.value?.focus({ preventScroll: true }))
}

async function generate() {
  if (!selectedRunIds.value.length || generating.value) return
  error.value = ''
  if (hasMatchingDraft.value) return openEditor()
  const runIds = selectedRunIds.value
  generating.value = true
  try {
    const result = await api.draftSessionSkill(props.sessionId, props.throughRunId, runIds, { signal: controller.signal })
    if (controller.signal.aborted) return
    draft.value = result.draft
    draftIds.value = runIds
    await openEditor()
  } catch (reason) {
    if (!controller.signal.aborted) error.value = reason.message || '草稿生成失败，请重试'
  } finally {
    if (!controller.signal.aborted) generating.value = false
  }
}

async function save() {
  if (!canSave.value) return
  saving.value = true
  error.value = ''
  try {
    const { item } = await api.createMySkill({ ...draft.value, chatbot_id: scope.value || null, type: 'data_insight' })
    if (controller.signal.aborted) return
    Object.assign(store.insightSkill, { skillPackId: item.id, skillName: item.name })
    showToast(`已保存并加载「${item.name}」`)
    emit('close')
  } catch (reason) {
    if (!controller.signal.aborted) error.value = reason.message || '保存失败'
  } finally {
    if (!controller.signal.aborted) saving.value = false
  }
}

onMounted(() => {
  panel.value.showModal()
  void loadQuestions()
})
onBeforeUnmount(() => {
  controller.abort()
  panel.value?.close()
})
</script>

<template>
  <Teleport to="body">
    <dialog ref="panel" class="skill-draft" :class="{ 'is-editor': editing }" :aria-labelledby="titleId"
      closedby="none" @cancel.prevent @keydown.esc.stop.prevent>
      <header class="draft-header">
        <span class="draft-icon"><NavIcon name="pack" /></span>
        <div class="draft-heading">
          <h2 :id="titleId">{{ editing ? '编辑技能草稿' : '沉淀为技能' }}</h2>
          <p v-if="editing">已从 {{ draftIds.length }} 轮问答提炼分析方法。保存后可在「我的 Skill」中查看。</p>
          <p v-else>{{ throughRunId ? '可勾选当前回答及此前已完成的问答，再提炼分析方法。' : '勾选本次对话中要沉淀的历史问答，再提炼分析方法。' }}</p>
        </div>
        <button type="button" class="btn-g draft-close" aria-label="关闭技能草稿" :disabled="saving" @click="emit('close')">关闭<span aria-hidden="true">×</span></button>
      </header>

      <form class="draft-form" @submit.prevent="editing ? save() : generate()">
        <div ref="body" class="draft-body" tabindex="-1" :aria-busy="loadState === 'loading' || generating || saving">
          <div v-if="editing" class="draft-editor">
            <div class="draft-fields">
              <label>技能名称<input ref="nameInput" v-model="draft.name" maxlength="160" :readonly="saving" /></label>
              <label>适用场景<textarea v-model="draft.blurb" rows="4" maxlength="2000" :readonly="saving" /></label>
              <label>适用助手
                <select v-model="scope" :disabled="saving">
                  <option value="">所有可用助手</option>
                  <option v-for="bot in store.chatbots" :key="bot.id" :value="bot.id">{{ bot.name }}</option>
                </select>
              </label>
            </div>
            <label class="draft-method">
              <span>分析方法 <small>可编辑 Markdown</small></span>
              <textarea v-model="draft.prompt" rows="18" maxlength="50000" spellcheck="false" :readonly="saving" />
            </label>
          </div>
          <p v-else-if="loadState === 'loading'" class="draft-state" role="status"><span class="draft-spinner"></span>正在读取历史问答…</p>
          <p v-else-if="loadState === 'ready' && !questions.length" class="draft-state">本次对话暂无可用于沉淀的问答。</p>
          <section v-else-if="questions.length" :aria-labelledby="selectionTitleId">
            <div class="draft-list-head">
              <h3 :id="selectionTitleId">历史问答</h3>
              <button class="draft-select-all" type="button" :disabled="generating" @click="toggleAll">{{ allSelected ? '取消全选' : '全选' }}</button>
            </div>
            <ul class="draft-questions">
              <li v-for="row in questions" :key="row.run_id">
                <label class="draft-question" :class="{ 'is-selected': checked.has(row.run_id) }">
                  <input v-model="selectedIds" type="checkbox" :value="row.run_id" :disabled="generating" @change="error = ''" />
                  <span class="draft-question-text">{{ row.question }}</span>
                  <span class="draft-question-meta">
                    <span v-if="row.run_id === throughRunId" class="draft-current">当前回答</span>
                    <time :datetime="row.created_at">{{ formatDate(row.created_at) }}</time>
                  </span>
                </label>
              </li>
            </ul>
          </section>
        </div>
        <p v-if="error" class="draft-error" role="alert">{{ error }}</p>

        <footer class="draft-footer">
          <template v-if="editing">
            <span class="draft-status">仅本人可见</span>
            <button class="btn-g" type="button" :disabled="saving" @click="selectAgain">返回选题</button>
            <button class="btn-p" type="submit" :disabled="!canSave">{{ saving ? '正在保存…' : '确认保存并加载' }}</button>
          </template>
          <template v-else>
            <span v-if="generating" class="draft-status" role="status"><span class="draft-spinner"></span>正在提炼所选问答…</span>
            <span v-else-if="questions.length" class="draft-status" aria-live="polite">已选 {{ selectedRunIds.length }} / {{ questions.length }} 轮</span>
            <button v-if="loadState === 'error'" class="btn-g" type="button" @click="loadQuestions">重新加载</button>
            <button v-else class="btn-p" type="submit" :disabled="!selectedRunIds.length || generating">
              {{ generating ? '生成中…' : hasMatchingDraft ? '继续编辑' : '生成技能草稿' }}
            </button>
          </template>
        </footer>
      </form>
    </dialog>
  </Teleport>
</template>

<style scoped>
.skill-draft {
  position: fixed;
  inset: 0;
  width: min(1040px, calc(100% - 32px));
  max-width: none;
  max-height: calc(100dvh - 32px);
  margin: auto;
  padding: 0;
  overflow: hidden;
  border: 1px solid var(--line-strong);
  border-radius: 16px;
  background: var(--paper);
  color: var(--ink);
  box-shadow: var(--shadow-lg);
}
.skill-draft[open] { display: flex; flex-direction: column; }
.skill-draft.is-editor { height: min(760px, calc(100dvh - 32px)); }
.skill-draft::backdrop { background: #24263068; }
.draft-header, .draft-footer { flex: 0 0 auto; padding-inline: clamp(14px, 3vw, 25px); }
.draft-header {
  display: flex;
  align-items: flex-start;
  gap: 13px;
  padding-block: 18px;
  border-bottom: 1px solid var(--line);
}
.draft-icon {
  display: grid;
  flex: 0 0 41px;
  place-items: center;
  height: 41px;
  border-radius: 10px;
  background: var(--accent-soft);
  color: var(--accent-dark);
}
.draft-icon svg { width: 22px; height: 22px; }
.draft-heading { flex: 1; min-width: 0; }
.draft-heading h2 { margin: 0; font: 650 clamp(18px, 2vw, 23px)/1.3 var(--display-font); }
.draft-heading p { margin: 5px 0 0; color: var(--ink-2); font-size: 13px; line-height: 1.55; }
.draft-close { display: flex; align-items: center; gap: 5px; white-space: nowrap; }
.draft-close span { font-size: 17px; line-height: 1; }
.draft-form { display: flex; flex: 1 1 auto; flex-direction: column; min-height: 0; }
.draft-body { flex: 1 1 auto; min-height: 0; padding: 19px clamp(14px, 3vw, 25px); overflow: auto; overscroll-behavior: contain; }
.draft-body:focus { outline: none; }
.draft-list-head { display: flex; align-items: center; justify-content: space-between; gap: 10px; margin-bottom: 8px; }
.draft-list-head h3 { margin: 0; font-size: 14px; font-weight: 650; }
.draft-select-all { min-height: 31px; padding: 4px 9px; border: 0; border-radius: 6px; background: transparent; color: var(--accent-dark); font-size: 12px; }
.draft-select-all:hover:enabled { background: var(--accent-soft); }
.draft-questions { display: grid; gap: 6px; margin: 0; padding: 0; list-style: none; }
.draft-question {
  display: grid;
  grid-template-columns: 18px minmax(0, 1fr) auto;
  align-items: start;
  gap: 10px;
  padding: 11px 13px;
  border: 1px solid var(--line);
  border-radius: 8px;
  cursor: pointer;
}
.draft-question:hover, .draft-question:focus-within { border-color: color-mix(in srgb, var(--accent) 55%, var(--line)); }
.draft-question.is-selected { border-color: color-mix(in srgb, var(--accent) 32%, var(--line)); background: var(--accent-soft); }
.draft-question input { width: 16px; height: 16px; margin: 2px 0 0; accent-color: var(--accent); }
.draft-question-text { white-space: pre-wrap; overflow-wrap: anywhere; font-size: 13px; line-height: 1.55; }
.draft-question-meta { display: flex; align-items: center; gap: 8px; color: var(--ink-2); font-size: 11px; line-height: 20px; white-space: nowrap; }
.draft-current { padding-inline: 6px; border-radius: 4px; background: var(--paper); color: var(--accent-dark); font-weight: 650; }
.draft-editor { display: grid; grid-template-columns: minmax(215px, 0.72fr) minmax(0, 1.6fr); align-items: start; gap: clamp(16px, 2.7vw, 28px); }
.draft-fields { display: grid; gap: 15px; min-width: 0; }
.draft-editor label { display: grid; gap: 7px; min-width: 0; font-size: 13px; font-weight: 650; }
.draft-editor :is(input, select, textarea) {
  box-sizing: border-box;
  width: 100%;
  min-width: 0;
  min-height: 39px;
  padding: 8px 11px;
  border: 1px solid var(--line-strong);
  border-radius: 8px;
  background: var(--paper);
  color: var(--ink);
  font: 400 13px/1.65 var(--body-font);
}
.draft-editor textarea { resize: vertical; }
.draft-method > span { display: flex; align-items: baseline; justify-content: space-between; gap: 6px; }
.draft-method small { color: var(--ink-2); font-size: 11px; font-weight: 400; }
.draft-method textarea { height: min(535px, 57dvh); min-height: 300px; padding: 13px 14px; background: var(--bg); font-size: 14px; }
.skill-draft :is(button, input, textarea, select):focus-visible { outline: 2px solid var(--accent); outline-offset: 2px; }
.draft-footer { display: flex; align-items: center; justify-content: flex-end; flex-wrap: wrap; gap: 9px; min-height: 62px; padding-block: 11px; border-top: 1px solid var(--line); }
.draft-footer button, .draft-close { min-height: 36px; padding: 6px 12px; border-radius: 8px; }
.draft-status { display: inline-flex; align-items: center; gap: 8px; margin-inline-end: auto; color: var(--ink-2); font-size: 12px; }
.draft-state { display: flex; align-items: center; justify-content: center; gap: 9px; min-height: 132px; margin: 0; color: var(--ink-2); font-size: 13px; }
.draft-error { flex: 0 0 auto; margin: 0 clamp(14px, 3vw, 25px) 10px; padding: 10px 12px; border-radius: 7px; background: var(--accent-soft); color: var(--danger); font-size: 13px; overflow-wrap: anywhere; }
.draft-spinner { width: 15px; height: 15px; border: 2px solid var(--line-strong); border-top-color: var(--accent); border-radius: 50%; animation: draft-spin .8s linear infinite; }
@keyframes draft-spin { to { transform: rotate(360deg); } }
@media (max-width: 660px) {
  .skill-draft { width: calc(100% - 20px); max-height: calc(100dvh - 20px); }
  .skill-draft.is-editor { height: calc(100dvh - 20px); }
  .draft-header { gap: 9px; padding-block: 13px; }
  .draft-icon { display: none; }
  .draft-editor { grid-template-columns: minmax(0, 1fr); }
  .draft-question { grid-template-columns: 16px minmax(0, 1fr); padding: 9px; gap: 3px 8px; }
  .draft-question-meta { grid-column: 2; }
  .draft-method textarea { height: 340px; }
}
@media (prefers-reduced-motion: reduce) { .draft-spinner { animation: none; } }
</style>
