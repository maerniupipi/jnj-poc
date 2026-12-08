<script setup>
import { computed, onMounted, reactive, ref } from 'vue'
import { api } from '../api/backend.js'
import SimulationFields from '../components/SimulationFields.vue'
import { formatDate, showToast } from '../store.js'

const ROLE_LABEL = {
  admin: '管理员',
  knowledge_reviewer: '知识审核员',
  data_source_admin: '数据源管理员',
  user: '业务用户',
}

const users = ref([])
const loading = ref(true)
const saving = ref(false)
const creating = ref(false)
const editingId = ref('')
const savingEdit = ref(false)
const deletingId = ref('')
const form = reactive(emptyForm())
const editSimulation = reactive(emptySimulation())

function emptySimulation() {
  return {
    enabled: false,
    type: 'sales',
    level: 'TS',
    salesId: '',
    teriCode: '',
    ta: '',
    prov: '',
  }
}

function emptyForm() {
  return {
    username: '',
    password: '',
    display_name: '',
    simulation: emptySimulation(),
  }
}

function simulationValid(simulation) {
  return (
    !simulation.enabled
    || simulation.type !== 'sales'
    || Boolean(simulation.salesId.trim())
  )
}

const canSubmit = computed(() => (
  form.username.trim()
  && form.password.length >= 8
  && simulationValid(form.simulation)
  && !saving.value
))

const editingUser = computed(() => users.value.find(user => user.id === editingId.value) || null)

async function reload() {
  loading.value = true
  try {
    const result = await api.users()
    users.value = result.items || []
  } catch (error) {
    showToast('账号列表加载失败：' + error.message)
  } finally {
    loading.value = false
  }
}

function startCreate() {
  editingId.value = ''
  Object.assign(form, emptyForm())
  creating.value = !creating.value
}

function startEdit(user) {
  creating.value = false
  editingId.value = user.id
  const info = user.auth_info || {}
  Object.assign(editSimulation, {
    enabled: user.auth_type !== 'admin',
    type: user.auth_type === 'non-sales' ? 'non-sales' : 'sales',
    level: info.lvl || 'TS',
    salesId: info.id || '',
    teriCode: (info.teri_code || []).join('\n'),
    ta: (info.ta || []).join('\n'),
    prov: (info.prov || []).join('\n'),
  })
}

function splitValues(value) {
  const seen = new Set()
  for (const item of String(value || '').split(/[,，\n]/)) {
    const clean = item.trim()
    if (clean) seen.add(clean)
  }
  return [...seen]
}

function simulationBody(simulation) {
  if (!simulation.enabled) return { auth_type: 'admin', auth_info: {} }
  if (simulation.type === 'sales') {
    return {
      auth_type: 'sales',
      auth_info: { lvl: simulation.level, id: simulation.salesId.trim() },
    }
  }
  return {
    auth_type: 'non-sales',
    auth_info: {
      teri_code: splitValues(simulation.teriCode),
      ta: splitValues(simulation.ta),
      prov: splitValues(simulation.prov),
    },
  }
}

async function save() {
  if (!canSubmit.value) return
  saving.value = true
  try {
    const body = {
      username: form.username.trim(),
      password: form.password,
      display_name: form.display_name.trim() || form.username.trim(),
      ...simulationBody(form.simulation),
    }
    await api.createUser(body)
    showToast(`已创建账号「${body.username}」`)
    creating.value = false
    Object.assign(form, emptyForm())
    await reload()
  } catch (error) {
    showToast('创建失败：' + error.message)
  } finally {
    saving.value = false
  }
}

async function saveEdit() {
  if (!editingId.value || savingEdit.value) return
  if (!simulationValid(editSimulation)) {
    showToast('请填写销售 ID')
    return
  }
  savingEdit.value = true
  try {
    await api.updateUserSimulation(editingId.value, simulationBody(editSimulation))
    showToast('模拟身份已更新')
    editingId.value = ''
    await reload()
  } catch (error) {
    showToast('更新失败：' + error.message)
  } finally {
    savingEdit.value = false
  }
}

async function removeUser(user) {
  if (deletingId.value) return
  if (!window.confirm(`确定删除账号「${user.username}」吗？账号将被停用。`)) return
  deletingId.value = user.id
  try {
    await api.deleteUser(user.id)
    if (editingId.value === user.id) editingId.value = ''
    showToast('账号已停用')
    await reload()
  } catch (error) {
    showToast('删除失败：' + error.message)
  } finally {
    deletingId.value = ''
  }
}

function identityLabel(user) {
  const info = user.auth_info || {}
  if (user.auth_type === 'sales') return `销售 · ${info.lvl || '-'} · ${info.id || '-'}`
  if (user.auth_type === 'non-sales') {
    const counts = ['teri_code', 'ta', 'prov'].map(key => (info[key] || []).length)
    if (counts.every(count => count === 0)) return '非销 · 未配置范围'
    return `非销 · 辖区 ${counts[0]} · TA ${counts[1]} · 省份 ${counts[2]}`
  }
  return '未模拟身份'
}

onMounted(reload)
</script>

<template>
  <div class="page-shell wide-page">
    <div class="users-page">
      <header class="page-head">
        <div>
          <div class="eyebrow">权限</div>
          <h1>账号管理</h1>
          <p>管理员可以在这里添加新的管理员账号</p>
        </div>
        <button class="btn-p" type="button" @click="startCreate">{{ creating ? '关闭表单' : '＋ 添加' }}</button>
      </header>

      <form v-if="creating" class="panel user-editor" @submit.prevent="save">
        <div class="editor-head">
          <div><span>新建</span><h2>添加用户</h2></div>
        </div>
        <div class="form-grid">
          <label class="field">
            <span>用户名</span>
            <input v-model="form.username" autocomplete="off" maxlength="64" placeholder="登录账号" />
          </label>
          <label class="field">
            <span>显示名</span>
            <input v-model="form.display_name" maxlength="128" placeholder="可选，默认与用户名相同" />
          </label>
          <label class="field">
            <span>密码</span>
            <input v-model="form.password" type="password" autocomplete="new-password" placeholder="至少 8 位" />
          </label>
          <SimulationFields v-model="form.simulation" />
        </div>
        <div class="form-actions">
          <button class="btn-p" type="submit" :disabled="!canSubmit">{{ saving ? '正在创建…' : '创建账号' }}</button>
          <button class="btn-g" type="button" @click="creating = false">取消</button>
          <span>创建后即可用该账号登录。</span>
        </div>
      </form>

      <form v-if="editingUser" class="panel user-editor" @submit.prevent="saveEdit">
        <div class="editor-head">
          <div><span>编辑</span><h2>模拟身份 · {{ editingUser.username }}</h2></div>
          <p>仅允许修改模拟身份，账号信息与来源不可修改。</p>
        </div>
        <div class="form-grid">
          <SimulationFields v-model="editSimulation" />
        </div>
        <div class="form-actions">
          <button class="btn-p" type="submit" :disabled="savingEdit">{{ savingEdit ? '正在保存…' : '保存修改' }}</button>
          <button class="btn-g" type="button" @click="editingId = ''">取消</button>
        </div>
      </form>

      <div v-if="loading" class="loading-state compact">正在读取账号…</div>
      <div v-else-if="!users.length" class="empty-state">
        <b>还没有账号</b>
        <span>先添加一个业务用户，再把登录信息交给对应的人。</span>
      </div>
      <section v-else class="user-list">
        <article v-for="user in users" :key="user.id" class="panel user-row">
          <div class="user-avatar">{{ (user.display_name || user.username).slice(0, 1) }}</div>
          <div class="user-copy">
            <strong>{{ user.display_name || user.username }}</strong>
            <code>{{ user.username }}</code>
          </div>
          <span class="identity-chip">{{ identityLabel(user) }}</span>
          <span class="status-badge" :class="user.is_active ? 'active' : ''">{{ user.is_active ? '启用' : '停用' }}</span>
          <span class="user-meta">{{ ROLE_LABEL[user.role] || user.role }} · {{ formatDate(user.created_at) }}</span>
          <div class="row-actions">
            <button class="text-action" type="button" @click="startEdit(user)">编辑</button>
            <button class="text-action danger" type="button" :disabled="deletingId === user.id || !user.is_active" @click="removeUser(user)">
              {{ deletingId === user.id ? '删除中…' : '删除' }}
            </button>
          </div>
        </article>
      </section>
    </div>
  </div>
</template>

<style scoped>
.users-page { margin: 0 auto; max-width: 1120px; }
.user-editor { margin-bottom: 18px; padding: 18px 20px 16px; }
.editor-head { margin-bottom: 16px; }
.editor-head span { color: var(--ink-3); font-size: 12px; font-weight: 600; }
.editor-head h2 { font-size: 17px; font-weight: 650; letter-spacing: -.02em; margin-top: 2px; }
.editor-head p { color: var(--ink-3); font-size: 12px; margin-top: 6px; }
.user-list { display: grid; gap: 10px; }
.user-row {
  align-items: center;
  display: grid;
  gap: 12px;
  grid-template-columns: 40px minmax(0, 1.1fr) minmax(0, 1.2fr) auto minmax(120px, .8fr) auto;
  padding: 12px 16px;
}
.user-avatar {
  align-items: center;
  background: var(--accent-soft);
  border-radius: 50%;
  color: var(--accent-dark);
  display: flex;
  font-size: 14px;
  font-weight: 700;
  height: 40px;
  justify-content: center;
  width: 40px;
}
.user-copy { min-width: 0; }
.user-copy strong { display: block; font-size: 14px; }
.user-copy code { color: var(--ink-3); font-size: 12px; }
.identity-chip { color: var(--ink-2); font-size: 12px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.user-meta { color: var(--ink-3); font-size: 12px; text-align: right; }
.row-actions { display: flex; gap: 10px; justify-content: flex-end; }
.text-action { background: none; border: 0; color: var(--accent-dark); cursor: pointer; font-size: 12px; padding: 2px; }
.text-action.danger { color: #b3403c; }
.text-action:disabled { color: var(--ink-3); cursor: default; }
@media (max-width: 860px) {
  .user-row { grid-template-columns: 40px 1fr auto; }
  .user-row .identity-chip, .user-row .status-badge, .user-row .user-meta { grid-column: 2; text-align: left; }
  .row-actions { grid-column: 2; justify-content: flex-start; }
}
</style>
