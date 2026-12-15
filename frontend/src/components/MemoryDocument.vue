<script setup>
import { computed, onMounted, ref } from 'vue'
import { api } from '../api/backend.js'
import { renderMarkdown } from '../utils/markdown.js'
import { TEMPLATE, compose, parse, reconcile, sectionLabel, sortEntries } from '../utils/memoryDoc.js'
import { formatDate, showToast, store } from '../store.js'

// The asker's memory as one document: read it, edit it, or go back to an
// earlier version. Rows are loaded on mount; the panel remounts it on every
// open so what the assistant just wrote in chat shows up here.
const props = defineProps({ closable: { type: Boolean, default: false } })
const emit = defineEmits(['close', 'changed'])

const entries = ref([])
const loading = ref(true)
const saving = ref(false)
const editing = ref(false)
const draft = ref('')
const view = ref('document')
const revisions = ref([])
const revisionsLoading = ref(false)
const busyId = ref('')

const activeEntries = computed(() => sortEntries(entries.value.filter((entry) => entry.state !== 'revoked')))
const isEmpty = computed(() => !activeEntries.value.length)
const documentText = computed(() => (isEmpty.value ? TEMPLATE : compose(activeEntries.value)))
const pageText = computed(() => (
  isEmpty.value ? TEMPLATE : compose(activeEntries.value, { placeholders: true })
))
const rendered = computed(() => renderMarkdown(pageText.value))
const assistantName = computed(() => store.branding?.character_name || '助手')
const lastUpdated = computed(() => {
  const latest = activeEntries.value[activeEntries.value.length - 1]
  return latest ? formatDate(latest.created_at) : ''
})

async function reload() {
  try { entries.value = await api.memory() }
  catch (error) { showToast('记忆加载失败：' + error.message) }
  finally { loading.value = false }
}

async function loadRevisions() {
  revisionsLoading.value = true
  try { revisions.value = await api.memoryRevisions() }
  catch (error) { showToast('历史版本加载失败：' + error.message) }
  finally { revisionsLoading.value = false }
}

function startEdit() {
  draft.value = documentText.value
  editing.value = true
}

async function save() {
  if (saving.value) return
  const wanted = parse(draft.value)
  if (wanted.length > 200) { showToast('条目过多，请精简到 200 条以内'); return }
  const plan = reconcile(wanted, activeEntries.value)
  if (!plan.create.length && !plan.update.length && !plan.revoke.length) {
    editing.value = false
    return
  }
  saving.value = true
  try {
    for (const { entry, content } of plan.update) await api.updateMemory(entry.id, { category: entry.category, content })
    for (const item of plan.create) await api.addMemory(item)
    for (const entry of plan.revoke) await api.revokeMemory(entry.id)
    editing.value = false
    showToast(`已保存：新增 ${plan.create.length} · 更新 ${plan.update.length} · 移除 ${plan.revoke.length}`)
    emit('changed')
    await reload()
  } catch (error) { showToast('保存失败：' + error.message) }
  finally { saving.value = false }
}

async function openHistory() {
  editing.value = false
  view.value = 'history'
  await loadRevisions()
}

async function restore(change) {
  if (busyId.value) return
  busyId.value = change.id
  try {
    await api.restoreMemory(change.memory_id, change.id)
    showToast(`已恢复第 ${change.version} 版`)
    emit('changed')
    await Promise.all([reload(), loadRevisions()])
    view.value = 'document'
  } catch (error) { showToast('恢复失败：' + error.message) }
  finally { busyId.value = '' }
}

function sourceLabel(change) {
  return change.source_run_id ? '来自对话' : '手动编辑'
}

onMounted(reload)
defineExpose({ reload })
</script>

<template>
  <section class="memory-document" :aria-busy="loading">
    <header class="memory-head">
      <div>
        <h2>我的记忆</h2>
        <small v-if="!isEmpty && lastUpdated">最近更新 {{ lastUpdated }} · {{ activeEntries.length }} 条</small>
      </div>
      <div class="memory-head-actions">
        <template v-if="view === 'document'">
          <button v-if="!editing" type="button" class="memory-action" @click="startEdit">✎ 编辑</button>
          <button type="button" class="memory-action" @click="openHistory">↺ 历史版本</button>
        </template>
        <button v-else type="button" class="memory-action" @click="view = 'document'">← 返回文档</button>
        <button v-if="closable" type="button" class="memory-action memory-close" aria-label="关闭" @click="emit('close')">✕</button>
      </div>
    </header>

    <p class="memory-hint">{{ assistantName }} 每次回答前都会读这份文档。直接改文字就行；聊天时说「记住…」「以后都…」「叫我…」，也会自动写进来。</p>

    <div v-if="loading" class="loading-state">正在装载个人上下文…</div>

    <div v-else-if="view === 'history'" class="memory-scroll">
      <p class="form-hint">每次改动都会留一个版本。恢复某个版本会把它写回文档，之后的记录仍然保留。</p>
      <p v-if="revisionsLoading" class="form-hint">正在加载…</p>
      <p v-else-if="!revisions.length" class="form-hint">还没有改动记录。</p>
      <ol v-else class="memory-changes">
        <li v-for="change in revisions" :key="change.id" class="memory-change">
          <div class="memory-change-head">
            <b>{{ sectionLabel(change.category) }}</b>
            <span>v{{ change.version }} · {{ formatDate(change.created_at) }} · {{ sourceLabel(change) }}</span>
            <em v-if="change.state === 'revoked'" class="memory-tag removed">已移除</em>
            <em v-else-if="change.current" class="memory-tag current">当前版本</em>
          </div>
          <p>{{ change.content }}</p>
          <button
            v-if="change.state === 'revoked' || !change.current"
            type="button"
            class="btn-text"
            :disabled="Boolean(busyId)"
            @click="restore(change)"
          >{{ busyId === change.id ? '恢复中…' : '恢复此版本' }}</button>
        </li>
      </ol>
    </div>

    <div v-else class="memory-scroll">
      <template v-if="!editing">
        <div :class="['md-body', { placeholder: isEmpty }]" v-html="rendered"></div>
        <p v-if="isEmpty" class="form-hint">这是默认模板，还没有写入任何记忆。点「编辑」按自己的情况改写后保存，或直接在聊天里告诉助手。</p>
      </template>
      <template v-else>
        <p class="form-hint">一行一条；<code>##</code> 是栏目，<code>-</code> 开头是一条记忆。</p>
        <textarea v-model="draft" class="memory-editor" rows="18" spellcheck="false" aria-label="编辑记忆文档"></textarea>
        <footer class="memory-edit-actions">
          <button type="button" class="btn-g" :disabled="saving" @click="editing = false">取消</button>
          <button type="button" class="btn-p" :disabled="saving" @click="save">{{ saving ? '保存中…' : '保存' }}</button>
        </footer>
      </template>
    </div>
  </section>
</template>
