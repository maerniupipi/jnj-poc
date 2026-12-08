<script setup>
import { computed, onMounted, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { api } from '../api/backend.js'
import { formatDate, openSession, showToast, store } from '../store.js'
import { BOARD_ROLE_LABELS, BOARD_THEMES, SYSTEM_BOARDS, boardLink, boardPath, canEditBoard, canManageBoard, scopeCaption } from '../workspace.js'
import { reportCover } from '../reports/covers.js'
import { reportNumber } from '../reports/model.js'
import NavIcon from '../components/NavIcon.vue'
import AnswerCharts from '../components/chat/AnswerCharts.vue'
import ResultTable from '../components/chat/ResultTable.vue'
import ReportFrame from '../components/chat/ReportFrame.vue'
import ExportMenu from '../components/ExportMenu.vue'
import WorkspaceBoardCard from '../components/workspace/WorkspaceBoardCard.vue'
import DdiOverview from '../components/workspace/DdiOverview.vue'
import BoardEditorDialog from '../components/workspace/BoardEditorDialog.vue'
import BoardAccessDialog from '../components/workspace/BoardAccessDialog.vue'
import '../styles/workspace.css'

const route = useRoute(), router = useRouter()
const boards = ref([]), board = ref(null), loading = ref(true), error = ref('')
const editorOpen = ref(false), editingBoard = ref(null), accessOpen = ref(false), layoutEditing = ref(false), layout = ref([]), saving = ref(false), dragging = ref('')
const isDetail = computed(() => Boolean(route.params.id))
const isSystemDetail = computed(() => Boolean(route.params.systemId))
const systemBoard = computed(() => SYSTEM_BOARDS.find(item => item.id === route.params.systemId))
const listedSystemBoards = SYSTEM_BOARDS.slice(0, 2)
const themeCovers = { commercial: 'comparison', behavior: 'heatmap', general: 'distribution' }
const shownItems = computed(() => layoutEditing.value ? layout.value : board.value?.items || [])
const editable = computed(() => canEditBoard(board.value))
const exportViews = ref({})
function exportSource(item = null) {
  return { kind: 'board', board_id: board.value.id, version: board.value.version,
    ...(item ? { item_id: item.id } : {}), views: exportViews.value }
}
function reportView(item, state) { exportViews.value[item.id] = { report_state: state } }
const manager = computed(() => canManageBoard(board.value))
const title = theme => BOARD_THEMES.find(item => item.id === theme)?.name || '业务专题'
const dateLabel = value => formatDate(value, false)
function boardCaption(item) {
  const role = item.my_role === 'owner' ? '我创建的' : `${item.owner_name} 共享 · ${BOARD_ROLE_LABELS[item.my_role]}`
  return `${item.card_count} 项内容 · ${role} · ${dateLabel(item.updated_at)} 更新`
}
let loadSeq = 0
async function load() {
  const seq = ++loadSeq; loading.value = true; error.value = ''
  try {
    if (isDetail.value) { const result = await api.workspaceBoard(route.params.id); if (seq === loadSeq) board.value = result }
    else { const result = await api.workspaceBoards(); if (seq === loadSeq) boards.value = result.items }
  } catch (cause) { if (seq === loadSeq) { error.value = cause.message; board.value = null } }
  finally { if (seq === loadSeq) loading.value = false }
}
function edit(value = null) { editingBoard.value = value; editorOpen.value = true }
async function saved(value) {
  editorOpen.value = false
  if (isDetail.value) board.value = value
  else await router.push(boardPath(value.id))
  showToast('看板已保存')
}
function accessSaved(value) { board.value = value; accessOpen.value = false }
function startLayout() { layout.value = JSON.parse(JSON.stringify(board.value.items)); layoutEditing.value = true; error.value = '' }
function move(id, offset) {
  const index = layout.value.findIndex(item => item.id === id), target = index + offset
  if (target < 0 || target >= layout.value.length) return
  const [item] = layout.value.splice(index, 1); layout.value.splice(target, 0, item)
}
function drop(id) {
  const from = layout.value.findIndex(item => item.id === dragging.value), to = layout.value.findIndex(item => item.id === id)
  if (from < 0 || to < 0 || from === to) return
  const [item] = layout.value.splice(from, 1); layout.value.splice(to, 0, item); dragging.value = ''
}
async function saveLayout() {
  saving.value = true; error.value = ''
  try { board.value = await api.saveWorkspaceLayout(board.value.id, { version: board.value.version, items: layout.value.map(({ id, title, width }) => ({ id, title, width })) }); layoutEditing.value = false; showToast('看板布局已保存') }
  catch (cause) { error.value = cause.message }
  finally { saving.value = false }
}
async function removeBoard() {
  if (!window.confirm(`删除「${board.value.name}」及其中保存的图表？原问答仍会保留。`)) return
  saving.value = true
  try { await api.deleteWorkspaceBoard(board.value.id); await router.push('/workspace'); showToast('看板已删除') }
  catch (cause) { error.value = cause.message }
  finally { saving.value = false }
}
async function copyLink() { try { await navigator.clipboard.writeText(boardLink(board.value.id)); showToast('链接已复制，只有获授权的账号可访问') } catch { showToast('复制失败，请从浏览器地址栏复制此看板链接') } }
async function source(item) {
  try { await Promise.all([openSession(item.source.session_id), router.push('/chat')]) }
  catch (cause) { showToast(cause.message) }
}
onMounted(() => { if (!isSystemDetail.value) load() })
</script>

<template>
  <main class="ws-page" :class="{ 'board-gallery': !isDetail && !isSystemDetail }">
    <template v-if="isSystemDetail">
      <router-link class="ws-back system-board-back" to="/workspace">← 返回看板</router-link>
      <DdiOverview v-if="systemBoard" :board="systemBoard" />
      <div v-else class="ws-empty-state"><h1>此系统看板不存在</h1></div>
    </template>
    <template v-else-if="!isDetail">
      <section class="board-section" aria-labelledby="system-boards">
        <h1 id="system-boards">系统默认看板</h1>
        <div class="board-grid">
          <WorkspaceBoardCard
            v-for="item in listedSystemBoards"
            :key="item.id"
            :to="{ name: 'workspace-system-board', params: { systemId: item.id } }"
            :name="item.name"
            :description="item.description"
            :artwork="reportCover(item.view).url"
            system
          />
        </div>
      </section>
      <section class="board-section personal-boards" aria-labelledby="personal-boards">
        <h2 id="personal-boards">我的看板</h2>
        <p v-if="loading" class="board-loading" role="status">正在加载我的看板…</p>
        <div class="board-grid">
          <template v-if="!loading && !error">
            <WorkspaceBoardCard
              v-for="item in boards"
              :key="item.id"
              :to="boardPath(item.id)"
              :name="item.name"
              :description="item.description"
              :caption="boardCaption(item)"
              :artwork="reportCover(themeCovers[item.theme] || 'distribution').url"
            />
          </template>
          <button type="button" class="create-board" @click="edit()">
            <img :src="reportCover('indicators').url" class="create-board-art" alt="" decoding="async" />
            <span class="create-board-icon"><NavIcon name="plus" /></span>
            <span>创建看板</span>
          </button>
        </div>
      </section>
    </template>
    <template v-else>
      <header class="ws-detail-head"><div><router-link class="ws-back" to="/workspace">← 看板</router-link><div class="ws-detail-title"><h1>{{ board?.name || '主题看板' }}</h1><span v-if="board" class="ws-role" :class="board.my_role">{{ BOARD_ROLE_LABELS[board.my_role] }}</span></div><p>{{ board?.description || '将图表、数据表与指标汇集在同一份业务主题中' }}</p></div><div v-if="board" class="ws-detail-actions"><ExportMenu v-if="!layoutEditing" :source="exportSource()" label="导出看板" /><button class="ws-button" @click="copyLink">复制链接 ↗</button><button v-if="manager && !layoutEditing" class="ws-button" @click="accessOpen=true"><NavIcon name="users" />分享与权限<span v-if="board.member_count" class="ws-count">{{ board.member_count }}</span></button><button v-if="editable && !layoutEditing" class="ws-button primary" @click="startLayout">编辑看板</button><template v-if="layoutEditing"><button class="ws-button" :disabled="saving" @click="layoutEditing=false">取消</button><button class="ws-button primary" :disabled="saving" @click="saveLayout">{{ saving ? '保存中…' : '保存布局' }}</button></template></div></header>
      <div v-if="board" class="ws-detail-meta"><span class="ws-status-dot"></span><span>{{ title(board.theme) }}</span><span>{{ board.card_count }} 项内容</span><span>{{ board.owner_name }} 创建</span><span>更新于 {{ dateLabel(board.updated_at) }}</span><span class="ws-snapshot-note">数据快照 · 保留各图表的原统计范围</span><button v-if="editable && !layoutEditing" @click="edit(board)">编辑名称</button><button v-if="manager && !layoutEditing" class="ws-danger" :disabled="saving" @click="removeBoard">删除看板</button></div>
      <div v-if="layoutEditing" class="ws-layout-hint"><span>✦</span>拖动卡片调整顺序，也可以用上移 / 下移按钮。标题、宽度与移除操作将在保存后生效。</div>
      <p v-if="loading" class="ws-empty">正在加载看板…</p>
      <div v-if="board && shownItems.length" class="ws-tile-grid"><article v-for="(item,index) in shownItems" :key="item.id" class="ws-tile" :class="[item.width,item.kind,{ editing:layoutEditing, dragging:dragging===item.id }]" @dragover.prevent @drop.prevent="drop(item.id)"><div v-if="layoutEditing" class="ws-tile-tools"><button type="button" class="ws-drag-handle" draggable="true" aria-label="拖动内容排序" @dragstart="dragging=item.id; $event.dataTransfer.setData('text/plain',item.id)" @dragend="dragging=''">⠿</button><input v-model="item.title" maxlength="120" required aria-label="内容标题" /><select v-model="item.width" aria-label="内容宽度"><option value="half">半宽</option><option value="full">整行</option></select><button :disabled="index===0" :aria-label="`上移${item.title}`" @click="move(item.id,-1)">↑</button><button :disabled="index===shownItems.length-1" :aria-label="`下移${item.title}`" @click="move(item.id,1)">↓</button><button class="ws-danger" :aria-label="`移除${item.title}`" @click="layout=layout.filter(tile=>tile.id!==item.id)">移除</button></div><header class="ws-tile-head"><div><span class="ws-tile-kicker">{{ item.source.chatbot_name }}</span><h2>{{ item.title }}</h2></div><span class="ws-tile-kind">{{ item.kind==='analysis' ? '完整分析' : item.kind==='report' ? '交互报告' : item.kind==='kpi' ? '指标卡' : item.kind==='table' ? '数据表' : '业务图表' }}</span></header><p class="ws-tile-scope">{{ scopeCaption(item.source) }}<span v-if="item.source.sample"> · 样例数据</span></p><div v-if="item.kind==='kpi'" class="ws-kpi-grid"><div v-for="(metric,i) in item.snapshot.metrics" :key="i" :class="{ primary:i===0 }"><span>{{ metric.label }}</span><b :class="{ negative: Number(metric.value)<0 }">{{ metric.value == null ? '—' : reportNumber(metric.value, metric.unit==='%'?'percent':'compact') }}<small v-if="metric.value!=null && metric.unit!=='%'">{{ metric.unit }}</small></b><p>{{ metric.value == null ? '当前数据未提供可比基数' : '按收藏范围汇总' }}</p></div></div><ReportFrame v-else-if="item.kind==='report'" :report="item.snapshot" :read-only="true" :storage-key="`gilead.workspace.item.${item.id}`" @state="state => reportView(item, state)" /><ResultTable v-else-if="item.kind==='table'" :data="item.snapshot.data" title="数据表" :filename="item.title" :export-source="exportSource(item)" /><AnswerCharts v-else :charts="item.snapshot" :hide-title="true" :export-source="exportSource(item)" @view-change="value => exportViews[item.id] = value" /><footer class="ws-tile-footer"><ExportMenu :source="exportSource(item)" label="导出此项" /><span>保存于 {{ dateLabel(item.created_at) }}</span><button v-if="item.source.owner_id===store.user?.id && item.source.session_id && store.chatbotId===item.source.chatbot_id" @click="source(item)">查看原对话 ↗</button></footer></article></div>
      <div v-else-if="board && !loading" class="ws-empty-state"><NavIcon name="chat" /><h2>此看板暂无内容</h2></div>
    </template>
    <div v-if="error" class="ws-error" role="alert">{{ error }}<button class="ws-button" @click="layoutEditing=false;load()">刷新</button></div>
    <BoardEditorDialog v-if="editorOpen" :board="editingBoard" @close="editorOpen=false" @saved="saved" /><BoardAccessDialog v-if="accessOpen && board" :board="board" @close="accessOpen=false" @saved="accessSaved" />
  </main>
</template>

<style scoped>
.ws-page { max-width: 1440px; padding: clamp(18px, 2.3vw, 36px) clamp(16px, 4.5vw, 72px) 48px; }
.board-gallery { max-width: 1480px; padding: clamp(18px, 2.3vw, 30px) clamp(16px, 3vw, 44px) 32px; }
.board-section > h1, .board-section > h2 {
  margin: 0 0 12px;
  color: var(--ink);
  font-size: clamp(19px, 1.5vw, 23px);
  line-height: 1.4;
  letter-spacing: -.02em;
  font-weight: 680;
}
.personal-boards { margin-top: 24px; }
.board-grid { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 14px; }
.board-loading { margin: 0 0 10px; color: var(--ink-2); font-size: 13px; }
.create-board {
  position: relative;
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 10px;
  min-height: 120px;
  padding: 16px;
  overflow: hidden;
  border: 1px dashed #b7bdc5;
  border-radius: 14px;
  background: #fbfbfc;
  color: var(--ink);
  font-size: 14px;
  font-weight: 600;
  transition: background .18s ease, border-color .18s ease, color .18s ease;
}
.create-board:only-child { grid-column: 1 / -1; }
.create-board-art {
  position: absolute;
  inset: 0 0 0 auto;
  width: 63%;
  height: 100%;
  opacity: .33;
  object-fit: cover;
  object-position: 76% center;
  mask-image: linear-gradient(90deg, transparent, #000 50%);
  pointer-events: none;
}
.create-board:only-child .create-board-art { width: min(61%, 500px); }
.create-board > span { position: relative; }
.create-board-icon {
  display: grid;
  place-items: center;
  width: 31px;
  height: 31px;
  border-radius: 8px;
  background: var(--surface);
  border: 1px solid var(--line);
  color: var(--accent-dark);
}
.create-board-icon .nav-icon { width: 18px; height: 18px; }
.create-board:is(:hover, :focus-visible) {
  border-color: var(--accent);
  background: var(--surface);
  color: var(--accent-dark);
}
.board-gallery .create-board:focus-visible { outline: 2px solid var(--accent); outline-offset: 3px; }
.system-board-back { color: var(--accent-dark); font-size: 13px; font-weight: 600; margin-bottom: 14px; }
.system-board-back:hover { text-decoration: underline; }
@media (max-width: 760px) {
  .board-grid { grid-template-columns: minmax(0, 1fr); gap: 10px; }
  .personal-boards { margin-top: 20px; }
  .create-board { min-height: 104px; }
}
@media (prefers-reduced-motion: reduce) { .create-board { transition: none; } }
</style>
