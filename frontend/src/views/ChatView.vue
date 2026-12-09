<script setup>
import { computed, nextTick, onBeforeUnmount, onMounted, reactive, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import { commandParts, DDI_REPORT_SKILL, ddiReportQuestion, skillMatches, wantsSessionSkill } from '../utils/skillCommands.js'
import AnswerSkillDialog from '../components/chat/AnswerSkillDialog.vue'
import { api } from '../api/backend.js'
import {
  cancelActiveRun,
  currentChatbot,
  hasStoppableRun,
  openLogin,
  openSession,
  showToast,
  store,
  syncComposerModeFromMessages,
} from '../store.js'
import { resumeLiveRun, sendQuestion } from '../chat.js'
import { conversationContext, tokenNumber } from '../context.js'
import ContextMeter from '../components/chat/ContextMeter.vue'
import AgentTrace from '../components/chat/AgentTrace.vue'
import NavIcon from '../components/NavIcon.vue'
import ChatbotPicker from '../components/chat/ChatbotPicker.vue'
import ChatHome from '../components/chat/ChatHome.vue'
import ClarifyCard from '../components/chat/ClarifyCard.vue'
import AnswerCard from '../components/chat/AnswerCard.vue'
import DeferredContent from '../components/chat/DeferredContent.vue'
import WorkbookPanel from '../components/chat/WorkbookPanel.vue'
import { buildPreviewConversation } from '../data/agentCatalog.js'

const router = useRouter()
const previewMode = computed(() => false)
const previewMessages = reactive(buildPreviewConversation())
const displayMessages = computed(() => (previewMode.value ? previewMessages : store.messages))
const activeQuestionIndex = computed(() => {
  if (!store.busy) return -1
  return displayMessages.value.map(message => message.role).lastIndexOf('u')
})

const contextReading = computed(() => conversationContext(displayMessages.value))
const input = ref('')
const chatEl = ref(null)
const chatViewportHeight = ref(0)
let viewportObserver = null
const chatbot = computed(currentChatbot)
const xlsxMode = computed(() => Boolean(chatbot.value?.personal_uploads))
const workbookCount = computed(() => chatbot.value?.workbooks?.length || 0)
const filesOpen = ref(false)
const workbookUploading = ref(false)
const needsFiles = computed(() => xlsxMode.value && !chatbot.value?.lab_ids?.length && !workbookCount.value)
const appliedSkill = store.insightSkill
const mountablePacks = ref([])
const ddiReport = computed(() => mountablePacks.value.find(pack => pack.id === DDI_REPORT_SKILL))
const composerInput = ref(null), commandIndex = ref(0), dismissSlash = ref(false)
const sessionDraftOpen = ref(false), packError = ref(''), packsLoading = ref(false)
let packRequest = 0
const command = computed(() => commandParts(input.value))
const showCommands = computed(() => Boolean(command.value && !dismissSlash.value))
const commandActions = [
  {id:'save-session', name:'保存为 Skill', aliases:['保存为技能','总结本次分析'], blurb:'勾选历史问答，生成可编辑的技能草稿'},
  {id:'my-skills', name:'我的 Skill', aliases:['我的技能'], blurb:'维护个人分析方法'},
]
const options = computed(() => [...mountablePacks.value, ...commandActions].filter(item => skillMatches(item, command.value?.name || '')))
async function loadPacks() {
  const seq = ++packRequest, bot = store.chatbotId
  packError.value = ''; packsLoading.value = true
  try {
    if (!bot || !store.token) return
    const result = await api.mountableInsightSkillPacks(bot)
    if (seq !== packRequest || bot !== store.chatbotId) return
    mountablePacks.value = result.items || []
    if (appliedSkill.skillPackId && !mountablePacks.value.some(pack => pack.id === appliedSkill.skillPackId)) {
      appliedSkill.skillPackId = ''
      appliedSkill.skillName = ''
    }
  } catch (error) { if (seq === packRequest) packError.value = error.message || 'Skill 加载失败' }
  finally { if (seq === packRequest) packsLoading.value = false }
}
watch(() => Boolean(command.value), on => { if (on) loadPacks() })
watch(input, () => { commandIndex.value = 0; dismissSlash.value = false })
watch(() => [store.user?.id, store.chatbotId], () => {
  sessionDraftOpen.value = false
  mountablePacks.value = []
  void loadPacks()
}, { immediate: true })
watch(() => store.sessionId, () => { sessionDraftOpen.value = false })
function beginDraft() {
  if (!store.sessionId || store.busy || !store.messages.some(m => m.role === 'a' && (m.answer?.md || m.answer?.done))) {
    showToast('请先完成一轮问答'); return
  }
  sessionDraftOpen.value = true
}
function chooseCommand(item) {
  if (!item) return
  const question = command.value?.question || ''
  input.value = ''
  if (item.id === 'save-session') { beginDraft(); return }
  if (item.id === 'my-skills') { router.push('/my-skills'); return }
  Object.assign(appliedSkill, { skillPackId: item.id, skillName: item.name })
  input.value = question
  nextTick(() => composerInput.value?.focus())
}
function commandKey(event) {
  if (event.isComposing || event.keyCode === 229 || !showCommands.value) return
  if (event.key === 'Escape') { dismissSlash.value = true; event.preventDefault(); return }
  if (['ArrowDown','ArrowUp'].includes(event.key) && options.value.length) {
    event.preventDefault()
    commandIndex.value = (commandIndex.value + (event.key === 'ArrowDown' ? 1 : -1) + options.value.length) % options.value.length
    nextTick(() => document.getElementById('skill-option-' + commandIndex.value)?.scrollIntoView({block:'nearest'}))
  }
}
const waitingForClarification = computed(() => store.messages.some(message => message.role === 'a' && message.status === 'waiting_clarification' && !message.clarify?.confirmed))
const historyBlocked = computed(() => {
  const latest = [...store.messages].reverse().find(message => message.role === 'a')
  return store.historyLoading || Boolean(store.historyError)
    || Boolean(latest?.historyLoading && !latest.answer?.md)
})
const modeLocked = computed(() => (
  store.busy
  || historyBlocked.value
  || waitingForClarification.value
  || hasStoppableRun()
  || workbookUploading.value
))
const canStop = computed(() => store.busy || hasStoppableRun())
const characterName = computed(() => xlsxMode.value ? chatbot.value.name : store.branding?.character_name || 'J&J Chat BI')
const logoUrl = computed(() => store.branding?.logo_url || '/brand/jj-medtech-logo.png')

const composerPlaceholder = computed(() => {
  if (previewMode.value) return '样式预览中，不能发送'
  if (historyBlocked.value) return '正在恢复历史对话…'
  if (workbookUploading.value) return '正在读取工作簿…'
  if (needsFiles.value) return '先上传 XLSX 文件，就可以开始问数'
  if (waitingForClarification.value) return '请先完成上方口径确认'
  if (store.busy) return '正在分析数据…'
  return xlsxMode.value ? '基于工作簿提问，或输入 / 选择 Skill' : '输入业务问题，或输入 / 选择 Skill'
})

function focusQuestion() {
  if (previewMode.value) return
  const container = chatEl.value
  if (!container) return
  const id = store.focusMessageId || [...displayMessages.value].reverse().find(message => message.role === 'u')?.persistedId
  const questions = [...container.querySelectorAll('.turn-q')]
  const target = id
    ? questions.find(element => element.dataset.messageId === id)
    : questions.at(-1)
  if (!target) return
  container.scrollTop += target.getBoundingClientRect().top - container.getBoundingClientRect().top
}

onMounted(() => {
  chatViewportHeight.value = chatEl.value?.clientHeight || 0
  viewportObserver = new ResizeObserver(() => {
    chatViewportHeight.value = chatEl.value?.clientHeight || 0
  })
  viewportObserver.observe(chatEl.value)
  // Route remounts ChatView; re-attach mode + live SSE so stop/mode lock work.
  syncComposerModeFromMessages()
  const live = [...store.messages].reverse().find(message => (
    message.role === 'a'
    && !message.historyLoading
    && message.runId
    && ['starting', 'accepted', 'received', 'running', 'resuming'].includes(message.status)
  ))
  if (live && !store.activeController && !previewMode.value) {
    resumeLiveRun(live)
  }
  nextTick(focusQuestion)
})
onBeforeUnmount(() => { packRequest++; viewportObserver?.disconnect() })

function send(text, reportContext = null, templateId = '') {
  if (previewMode.value) return
  const question = (text ?? input.value).trim()
  if (!question || store.busy || historyBlocked.value || waitingForClarification.value || workbookUploading.value) return
  if (!store.token) { openLogin(); return }
  if (!store.chatbotId) { store.chatbotChooserOpen = true; showToast('请先在右上角选择业务助手'); return }
  if (!templateId && wantsSessionSkill(question)) { input.value = ''; beginDraft(); return }
  if (!text && command.value) {
    if (packsLoading.value) return
    chooseCommand(options.value[commandIndex.value]); return
  }
  if (needsFiles.value) { filesOpen.value = true; showToast('请先上传 XLSX 文件'); return }
  input.value = ''
  const insightOptions = {
    mode: 'normal',
    skillPackId: templateId || appliedSkill.skillPackId || '',
  }
  const latestReport = [...store.messages].reverse().find(message => message.report)
  sendQuestion(question, insightOptions, reportContext || latestReport?.reportState || null)
  nextTick(() => requestAnimationFrame(focusQuestion))
}

function fillQuestion(question) {
  input.value = question
  composerInput.value?.focus()
  nextTick(() => composerInput.value?.setSelectionRange(question.length, question.length))
}

function startDdiInsight() {
  if (!ddiReport.value) return
  send(ddiReportQuestion(command.value?.question ?? input.value), null, DDI_REPORT_SKILL)
}

function clearAppliedSkill() {
  Object.assign(appliedSkill, { skillPackId: '', skillName: '' })
  nextTick(() => composerInput.value?.focus())
}

function onEnter(event) {
  if (event.isComposing || event.keyCode === 229) return
  event.preventDefault()
  send()
}

watch(
  () => [store.sessionId, store.focusMessageId, store.historyLoading, store.focusRequest],
  async ([, id, loading]) => {
    if (!id || loading) return
    await nextTick()
    focusQuestion()
  },
)

async function retryHistory() {
  try { await openSession(store.sessionId) }
  catch (error) { showToast(error.message || '会话加载失败') }
}
</script>

<template>
  <div class="chat-shell">
  <div class="conversation-toolbar">
    <button v-if="xlsxMode" class="open-workbook" type="button" :disabled="workbookUploading || !store.token" @click="filesOpen = true">
      <NavIcon name="source" />工作簿<span>{{ workbookCount }}</span>
    </button>
    <button class="open-memory" type="button" :disabled="!store.token" title="查看 / 编辑我的记忆" @click="store.memoryOpen = true">
      <NavIcon name="memory" />我的记忆
    </button>
    <ChatbotPicker :disabled="workbookUploading" />
  </div>
  <main ref="chatEl" class="chat" :style="{ '--chat-viewport-height': `${chatViewportHeight}px` }">
    <section v-if="store.historyLoading && !previewMode" class="history-status" role="status"><i aria-hidden="true"></i><h2>正在打开历史对话…</h2><p>消息加载后会显示用户问题，图表与正文随后呈现。</p></section>
    <section v-else-if="store.historyError && !previewMode" class="history-status" role="alert"><h2>历史对话未能加载</h2><p>{{ store.historyError }}</p><button type="button" class="btn-p" @click="retryHistory">重新加载</button></section>
    <WorkbookPanel v-if="!store.historyLoading && !store.historyError && needsFiles && !displayMessages.length && !filesOpen" :disabled="store.busy || waitingForClarification" @busy="workbookUploading = $event" />
    <ChatHome
      v-if="!store.historyLoading && !store.historyError && !displayMessages.length && !previewMode && !needsFiles"
      :insight-mode="false"
      :ddi-report-available="Boolean(ddiReport)"
      :disabled="modeLocked || store.busy || needsFiles"
      @ask="send"
      @fill-question="fillQuestion"
      @ddi-report="startDdiInsight"
    />
    <section v-else-if="!displayMessages.length && previewMode" class="hero">
      <div class="hero-face">
        <img class="hero-avatar" :src="logoUrl" :alt="characterName" />
        <span class="think-bubble" aria-hidden="true"><i></i><i></i><i></i></span>
      </div>
      <p class="hero-hi">嗨，我是{{ characterName }}</p>
      <h1>有问题先交给我，<br>我自己想一想。</h1>
      <p class="hero-sub">查数、对口径、核证据，都交给我。你只要问。</p>
    </section>
    <section v-else-if="displayMessages.length" class="cwrap">
      <template v-for="(message, index) in displayMessages" :key="message.persistedId || index">
        <article
          v-if="message.role === 'u'"
          class="turn-q"
          :class="{
            focused: Boolean(message.persistedId) && store.focusMessageId === message.persistedId,
            active: index === activeQuestionIndex,
          }"
          :data-message-id="message.persistedId || undefined"
          aria-label="你问"
        >
          <p class="turn-question">{{ message.text }}</p>
        </article>
        <article v-else class="turn-a">
          <p v-if="message.historyError" class="history-reply-error">{{ message.historyError }}</p>
          <DeferredContent :defer="Boolean(message.historical)" :pending="Boolean(message.historyLoading)" :min-height="340">
          <AgentTrace :msg="message" :agent-name="characterName" />
          <div v-for="notice in message.compactions" :key="notice.key" class="context-notice" role="status">
            <svg viewBox="0 0 20 20" width="15" height="15" fill="none" stroke="currentColor" stroke-width="1.5" aria-hidden="true">
              <path d="M4 7V3h4M16 13v4h-4M4 3l5 5m7 9-5-5M4 11v4a2 2 0 0 0 2 2h2m8-8V5a2 2 0 0 0-2-2h-2" />
            </svg>
            <span>上下文已自动压缩</span>
            <small>第 {{ notice.step }} 步 · {{ tokenNumber(notice.before) }} → {{ tokenNumber(notice.used) }} Token</small>
          </div>
          <ClarifyCard
            v-for="card in (message.clarifyHistory || [])"
            :key="`history-${card.caseId}`"
            :clarify="card"
            :msg="message"
          />
          <ClarifyCard
            v-if="message.clarify"
            :key="message.clarify.caseId || 'current'"
            :clarify="message.clarify"
            :msg="message"
          />
          <AnswerCard :msg="message" @ask="send" />
          </DeferredContent>
        </article>
      </template>
    </section>
  </main>
  <footer class="composer">
    <div v-if="showCommands" class="slash-menu" aria-label="加载 Skill">
      <p v-if="packsLoading" role="status">正在加载 Skill…</p><p v-if="packError" role="alert">{{ packError }} <button @click="loadPacks">重试</button></p>
      <div id="skill-options" role="listbox" aria-label="Skill 与对话命令">
        <button v-for="(item, index) in options" :id="'skill-option-' + index" :key="item.id" type="button" role="option" :aria-selected="index === commandIndex" @mousedown.prevent @click="chooseCommand(item)"><strong>{{ item.name }}</strong><small>{{item.visibility === 'personal' ? '个人 Skill' : item.visibility === 'system' ? '系统 Skill' : '对话操作'}}</small><span>{{item.blurb}}</span></button>
      </div><p v-if="!options.length && !packsLoading && !packError">没有匹配的 Skill</p>
    </div>
    <div class="cbox">
      <textarea
        ref="composerInput" v-model="input" aria-label="问数输入框" :aria-controls="showCommands ? 'skill-options' : undefined" :aria-activedescendant="showCommands && options.length ? 'skill-option-' + commandIndex : undefined" @keydown="commandKey"
        rows="1"
        :placeholder="composerPlaceholder"
        :disabled="previewMode || historyBlocked || store.busy || waitingForClarification || workbookUploading"
        @keydown.enter.exact="onEnter"
      ></textarea>
      <button v-if="canStop" class="stop" type="button" aria-label="停止接收" title="停止接收" @click="cancelActiveRun">■</button>
      <button v-else class="send" type="button" aria-label="发送" title="发送" :disabled="previewMode || historyBlocked || !input.trim() || waitingForClarification || workbookUploading" @click="send()">↑</button>
    </div>
    <div v-if="appliedSkill.skillPackId" class="skill-chip-row">
      <span class="skill-chip">
        已加载{{ appliedSkill.skillName ? `「${appliedSkill.skillName}」` : ' Skill' }}
        <button type="button" class="chip-x" aria-label="清除已加载的 Skill" title="清除已加载的 Skill" @click="clearAppliedSkill">×</button>
      </span>
    </div>
    <div class="composer-meta">
      <ContextMeter :reading="contextReading" />
      <div class="composer-note"><span>{{ characterName }}</span> · {{ xlsxMode ? (chatbot?.source_mode === 'combined' ? '可结合工作簿与实验室数据回答' : '基于当前工作簿回答') : '回答以运行事实为依据，重要决策请核验来源' }}</div>
    </div>
  </footer>
  <AnswerSkillDialog v-if="sessionDraftOpen" :session-id="store.sessionId" @close="sessionDraftOpen = false" />
  <Teleport to="body"><WorkbookPanel v-if="xlsxMode && filesOpen" modal :disabled="store.busy || waitingForClarification" @close="filesOpen = false" @busy="workbookUploading = $event" /></Teleport>

  </div>
</template>

<style scoped>
.composer { position: relative; }
.slash-menu { position: absolute; z-index: 25; bottom: calc(100% - 4px); left: 1rem; width: min(480px, calc(100% - 2rem)); max-height: min(45vh, 350px); overflow: auto; background: var(--paper); border: 1px solid var(--line-strong); border-radius: 12px; box-shadow: 0 10px 32px #35101d20; padding: 6px; }
.slash-menu button[role=option] { width: 100%; border: 0; background: transparent; text-align: left; border-radius: 8px; padding: 8px 11px; color: var(--ink); }
.slash-menu button[aria-selected=true], .slash-menu button:hover { background: var(--accent-soft); }
.slash-menu small { margin-left: 9px; color: var(--accent-dark); }
.slash-menu span { display: block; color: var(--ink-2); font-size: 12px; margin-top: 2px; }
.slash-menu p { margin: 8px; }

.chat-shell { border: 0; border-radius: 0; box-shadow: none; background: #fff; }
.conversation-toolbar { display: flex; align-items: center; justify-content: flex-end; flex: none; gap: 10px; min-height: 51px; padding: 9px clamp(12px, 2.8vw, 44px) 6px; background: #fff; }
.open-workbook { display: inline-flex; align-items: center; gap: 6px; background: #fff; border: 1px solid #ddd8dc; border-radius: 8px; padding: 6px 10px; min-height: 35px; font-size: 12px; }
.open-workbook .nav-icon { width: 14px; height: 14px; }
.open-workbook span { color: var(--accent); }
.open-memory { display: inline-flex; align-items: center; gap: 6px; background: #fff; border: 1px solid #ddd8dc; border-radius: 8px; padding: 6px 10px; min-height: 35px; font-size: 12px; color: var(--ink-2); cursor: pointer; }
.open-memory .nav-icon { width: 14px; height: 14px; }
.open-memory:hover { border-color: var(--accent); color: var(--accent); }
.open-memory:disabled { opacity: .5; cursor: default; }
.chat { background: #fff; }
.turn-q.active { position: sticky; top: 0; z-index: 4; background: #fff; box-shadow: 0 8px 12px -12px #35101d66; }
.composer { margin: 6px clamp(6px, 1.2vw, 22px) 10px; border-radius: 15px; }
@media (max-width: 650px) { .conversation-toolbar { min-height: 46px; gap: 6px; padding-inline: 9px; } .composer { margin: 0 4px 5px; } }
.files-toggle{display:flex;align-items:center;gap:7px;border:1px solid var(--line);background:var(--paper);color:var(--ink-2);border-radius:9px;cursor:pointer;padding:8px 11px;font-size:11px;margin-left:auto;margin-right:16px;white-space:nowrap}.files-toggle svg{height:17px;width:17px}.files-toggle b{font:10px var(--mono-font);color:var(--accent);margin-left:4px}.files-toggle:hover{border-color:var(--accent);color:var(--accent)}.files-toggle:focus-visible{outline:2px solid var(--accent);outline-offset:3px}.files-toggle:disabled{opacity:.5;cursor:default}@media(max-width:700px){.files-toggle{font-size:10px;padding:7px 8px;margin-right:0}.chat-topbar>div>span{display:none}.connection-state{display:none}}
.preview-banner {
  background: #f7edda;
  border-bottom: 1px solid color-mix(in srgb, var(--warning) 35%, var(--line));
  color: var(--ink-2);
  font-size: 12px;
  padding: 8px 18px;
}
.skill-chip-row { margin-top: 6px; padding: 0 2px; }
.skill-chip {
  align-items: center; background: var(--accent-soft); border-radius: 999px; color: var(--accent-dark);
  display: inline-flex; font-size: 11.5px; font-weight: 650; gap: 6px; padding: 3px 8px 3px 10px;
}
.chip-x {
  background: transparent; border: 0; color: inherit; cursor: pointer; font-size: 14px; line-height: 1; padding: 0 2px;
}
</style>
