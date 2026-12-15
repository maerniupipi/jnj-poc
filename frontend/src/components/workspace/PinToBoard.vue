<script setup>
import { computed, ref } from 'vue'
import { useRouter } from 'vue-router'
import { api } from '../../api/backend.js'
import { showToast } from '../../store.js'
import { canEditBoard } from '../../workspace.js'
import { REPORT_SECTIONS } from '../../utils/boardPin.js'
import BoardFields from './BoardFields.vue'
import WorkspaceDialog from './WorkspaceDialog.vue'

const props = defineProps({
  source: { type: Object, required: true },
  label: { type: String, default: '加入看板' },
})

const router = useRouter()
const open = ref(false)
const boards = ref([])
const loading = ref(false)
const saving = ref(false)
const error = ref('')
const selectedId = ref('')
const creating = ref(false)
const form = ref({ name: '', description: '', theme: 'commercial' })
const section = ref(props.source.section || 'report')

const editable = computed(() => boards.value.filter(canEditBoard))
const isReport = computed(() => props.source.kind === 'report')
const payload = computed(() => (isReport.value ? { ...props.source, section: section.value } : props.source))

async function show() {
  open.value = true
  error.value = ''
  loading.value = true
  try {
    boards.value = (await api.workspaceBoards()).items || []
    selectedId.value = editable.value[0]?.id || ''
    creating.value = !editable.value.length
  } catch (cause) {
    error.value = cause.message || '看板列表加载失败'
  } finally {
    loading.value = false
  }
}

async function save() {
  if (saving.value || loading.value) return
  if (creating.value && !form.value.name.trim()) { error.value = '请填写看板名称'; return }
  if (!creating.value && !selectedId.value) { error.value = '请选择一个看板'; return }
  saving.value = true
  error.value = ''
  try {
    const board = creating.value
      ? await api.createWorkspaceBoard({ ...form.value, name: form.value.name.trim(), pin: payload.value })
      : (await api.addWorkspaceItem(selectedId.value, payload.value)).board
    open.value = false
    showToast(`已加入看板「${board.name}」`)
    router.push(`/workspace/${encodeURIComponent(board.id)}`)
  } catch (cause) {
    error.value = cause.message || '加入看板失败'
  } finally {
    saving.value = false
  }
}
</script>

<template>
  <div class="pin-to-board">
    <button type="button" class="pin-button" @click="show">＋ {{ label }}</button>
    <WorkspaceDialog v-if="open" title="加入看板" :subtitle="source.title || '把当前图表或报告存进看板'" :busy="saving" @close="open = false">
      <div class="ws-dialog-body">
        <p class="pin-note">保存的是<b>当前筛选范围的快照</b>，之后不会自动刷新。看板只能分享给数据范围相同或不受限的账号。</p>
        <label v-if="isReport" class="ws-field"><span>保存哪一部分</span>
          <select v-model="section" aria-label="报告切片">
            <option v-for="item in REPORT_SECTIONS" :key="item.id" :value="item.id">{{ item.label }}</option>
          </select>
        </label>
        <div v-if="loading" class="ws-empty">正在读取看板…</div>
        <template v-else>
          <div class="pin-mode" role="radiogroup" aria-label="目标看板">
            <button type="button" role="radio" :aria-checked="!creating" :disabled="!editable.length" @click="creating = false">已有看板</button>
            <button type="button" role="radio" :aria-checked="creating" @click="creating = true">新建看板</button>
          </div>
          <div v-if="!creating" class="pin-boards" role="radiogroup" aria-label="选择看板">
            <label v-for="board in editable" :key="board.id" class="pin-board" :class="{ chosen: board.id === selectedId }">
              <input v-model="selectedId" type="radio" :value="board.id" />
              <span><b>{{ board.name }}</b><small>{{ board.card_count || 0 }} 项内容 · {{ board.my_role === 'owner' ? '我创建的' : '可编辑' }}</small></span>
            </label>
            <p v-if="!editable.length" class="ws-empty">还没有可编辑的看板，切到「新建看板」。</p>
          </div>
          <BoardFields v-else v-model="form" />
        </template>
        <p v-if="error" class="ws-error" role="alert">{{ error }}</p>
      </div>
      <footer class="ws-dialog-footer">
        <span>仅创建者和可编辑成员能添加内容</span>
        <button type="button" class="ws-button" :disabled="saving" @click="open = false">取消</button>
        <button type="button" class="ws-button primary" :disabled="saving || loading" @click="save">{{ saving ? '正在保存…' : '加入看板' }}</button>
      </footer>
    </WorkspaceDialog>
  </div>
</template>

<style scoped>
.pin-to-board { display: inline-flex; align-items: center; }
.pin-button { padding: 7px 11px; border: 1px solid var(--line-strong); border-radius: 8px; background: var(--paper); color: var(--ink-2); font-size: 11px; cursor: pointer; white-space: nowrap; }
.pin-button:hover { border-color: var(--accent); color: var(--accent); }
.pin-button:focus-visible { outline: 2px solid var(--accent); outline-offset: 2px; }
.pin-note { margin: 0 0 12px; color: var(--ink-2); font-size: 12px; line-height: 1.7; }
.pin-note b { color: var(--ink); }
.pin-mode { display: flex; gap: 8px; margin-bottom: 12px; }
.pin-mode button { padding: 7px 13px; border: 1px solid var(--line-strong); border-radius: 8px; background: var(--paper); color: var(--ink-2); font-size: 12px; cursor: pointer; }
.pin-mode button[aria-checked="true"] { border-color: var(--accent); color: var(--accent); font-weight: 600; }
.pin-mode button:disabled { opacity: .5; cursor: default; }
.pin-boards { display: flex; flex-direction: column; gap: 6px; max-height: 260px; overflow-y: auto; }
.pin-board { display: flex; align-items: center; gap: 9px; padding: 9px 11px; border: 1px solid var(--line); border-radius: 9px; cursor: pointer; }
.pin-board.chosen { border-color: var(--accent); background: var(--bg); }
.pin-board span { display: flex; flex-direction: column; gap: 2px; min-width: 0; }
.pin-board b { font-size: 13px; overflow-wrap: anywhere; }
.pin-board small { color: var(--ink-3); font-size: 11px; }
</style>
