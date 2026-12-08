<script setup>
import { computed, onUnmounted, reactive, ref, watch } from 'vue'
import { api } from '../../api/backend.js'
import { showToast } from '../../store.js'
import { cleanParameters, defaultParameters, REGISTER_SOURCE_LABELS } from '../../utils/toolRegistry.js'
import ToolParameterEditor from './ToolParameterEditor.vue'

const props = defineProps({ editTool: { type: Object, default: null } })
const emit = defineEmits(['close', 'saved'])
const isEdit = computed(() => Boolean(props.editTool))
const step = ref(props.editTool ? 'detail' : 'channel')
const sourceType = ref(props.editTool?.source_type || '')
const search = ref('')
const options = ref([])
const loading = ref(false)
const saving = ref(false)
const selected = ref(editSource(props.editTool))
let searchTimer = null

const form = reactive(emptyForm())

function emptyForm() {
  return {
    name: '', description: '', parameters: [],
    url: '', method: 'POST', headers: [], timeout_seconds: 60,
  }
}

function editSource(tool) {
  if (!tool || !['workflow', 'lab'].includes(tool.source_type)) return null
  return {
    id: tool.call_id,
    name: tool.source_name || '',
    description: tool.source_description || '',
  }
}

function fillEditTool() {
  if (!props.editTool) return
  Object.assign(form, {
    ...emptyForm(),
    name: props.editTool.name || '',
    description: props.editTool.description || '',
    parameters: JSON.parse(JSON.stringify(props.editTool.parameterTree || [])),
    ...(props.editTool.request_config || {}),
  })
}

fillEditTool()

function resetForm() {
  Object.assign(form, emptyForm())
}

function choose(source) {
  sourceType.value = source
  selected.value = null
  search.value = ''
  options.value = []
  if (source === 'third_party') {
    resetForm()
    step.value = 'detail'
    return
  }
  step.value = 'pick'
  loadOptions()
}

async function loadOptions() {
  if (!['workflow', 'lab'].includes(sourceType.value)) return
  loading.value = true
  try {
    const result = await api.registeredToolOptions(sourceType.value, search.value.trim())
    options.value = result.items || []
  } catch (error) {
    showToast('读取可选列表失败：' + error.message)
  } finally {
    loading.value = false
  }
}

watch(search, () => {
  if (step.value !== 'pick') return
  clearTimeout(searchTimer)
  searchTimer = setTimeout(loadOptions, 280)
})

onUnmounted(() => clearTimeout(searchTimer))

function pick(item) {
  selected.value = item
  resetForm()
  form.parameters = defaultParameters(sourceType.value)
  step.value = 'detail'
}

function back() {
  if (isEdit.value) {
    emit('close')
    return
  }
  if (step.value === 'detail' && ['workflow', 'lab'].includes(sourceType.value)) {
    step.value = 'pick'
    return
  }
  step.value = 'channel'
  sourceType.value = ''
  selected.value = null
}

function addHeader() {
  form.headers.push({ name: '', value: '' })
}

function removeHeader(index) {
  form.headers.splice(index, 1)
}

function validateParameters(items, path = '') {
  const seen = new Set()
  for (const item of items) {
    const name = String(item.name || '').trim()
    if (!/^[A-Za-z_][A-Za-z0-9_-]{0,63}$/.test(name)) return `参数名「${name || path + '未命名'}」无效`
    if (seen.has(name)) return `参数名「${name}」重复`
    seen.add(name)
    if (['OBJECT', 'LIST<Object>'].includes(item.type) && item.children?.length) {
      const error = validateParameters(item.children, `${path}${name}.`)
      if (error) return error
    }
  }
  return ''
}

async function save() {
  if (saving.value) return
  if (!form.name.trim()) return showToast('请填写工具名称')
  if (form.name.trim().length > 64) return showToast('工具名称不能超过 64 个字符')
  if (!form.description.trim()) return showToast('请填写工具描述')
  if (!isEdit.value && sourceType.value !== 'third_party' && !selected.value?.id) return showToast('请选择来源')
  const parameterError = validateParameters(form.parameters)
  if (parameterError) return showToast(parameterError)
  if (!isEdit.value && sourceType.value === 'third_party') {
    if (!/^https?:\/\//i.test(form.url.trim())) return showToast('请填写完整的 HTTP(S) 请求 URL')
    if (form.headers.some(item => !item.name.trim())) return showToast('Header 名称不能为空')
  }
  saving.value = true
  try {
    if (isEdit.value) {
      const body = {
        name: form.name.trim(),
        description: form.description.trim(),
        parameters: cleanParameters(form.parameters),
      }
      const result = await api.updateRegisteredTool(props.editTool.name, body)
      showToast('工具已修改')
      emit('saved', result.item?.name || body.name)
    } else {
      const body = {
        name: form.name.trim(),
        description: form.description.trim(),
        source_type: sourceType.value,
        source_id: sourceType.value === 'third_party' ? null : String(selected.value.id),
        source_name: selected.value?.name || '',
        source_description: selected.value?.description || '',
        parameters: cleanParameters(form.parameters),
        request_config: sourceType.value === 'third_party' ? {
          url: form.url.trim(),
          method: form.method,
          headers: form.headers.map(item => ({ name: item.name.trim(), value: item.value })).filter(item => item.name),
          timeout_seconds: Number(form.timeout_seconds) || 60,
        } : null,
      }
      await api.createRegisteredTool(body)
      showToast('工具已注册')
      emit('saved')
    }
  } catch (error) {
    showToast((isEdit.value ? '修改失败：' : '注册失败：') + error.message)
  } finally {
    saving.value = false
  }
}
</script>

<template>
  <div class="veil" @click.self="emit('close')">
    <div class="register-modal" role="dialog" aria-modal="true">
      <header class="detail-head">
        <div class="tool-icon">{{ isEdit ? '改' : '＋' }}</div>
        <div>
          <div><h2>{{ isEdit ? '修改工具' : '注册工具' }}</h2><span class="status-badge">{{ isEdit ? REGISTER_SOURCE_LABELS[sourceType] : step === 'channel' ? '选择渠道' : REGISTER_SOURCE_LABELS[sourceType] }}</span></div>
          <code>{{ isEdit ? (editTool.call_id || sourceType) : step === 'channel' ? 'new-tool' : sourceType }}</code>
        </div>
        <button class="btn-text register-close" type="button" @click="emit('close')">关闭</button>
      </header>

      <section v-if="step === 'channel'" class="channel-step">
        <p class="detail-copy">选择工具来源。工作流和实验室会从能力中台读取可配置列表；第三方接口直接填写请求信息。</p>
        <div class="channel-grid">
          <button v-for="item in [
            { id: 'workflow', title: '工作流', icon: '流', copy: '从中台 agent_app 列表选择已发布工作流' },
            { id: 'lab', title: '实验室', icon: '验', copy: '从中台 autobi_projects 列表选择实验室' },
            { id: 'third_party', title: '第三方接口', icon: '接', copy: '配置 URL、请求方式、Header 和参数' },
          ]" :key="item.id" class="panel channel-card" type="button" @click="choose(item.id)">
            <span class="tool-icon">{{ item.icon }}</span>
            <strong>{{ item.title }}</strong>
            <small>{{ item.copy }}</small>
          </button>
        </div>
      </section>

      <section v-else-if="step === 'pick'" class="pick-step">
        <p class="detail-copy">选择要注册的{{ REGISTER_SOURCE_LABELS[sourceType] }}。可按名称模糊搜索。</p>
        <form class="pick-search" @submit.prevent="loadOptions">
          <input v-model="search" :placeholder="`搜索${REGISTER_SOURCE_LABELS[sourceType]}名称`" autofocus />
          <button class="btn-g" type="button" :disabled="loading" @click="loadOptions">{{ loading ? '查询中…' : '搜索' }}</button>
        </form>
        <div class="option-list">
          <button v-for="item in options" :key="item.id" class="option-row" type="button" @click="pick(item)">
            <span><b>{{ item.name }}</b><small v-if="item.version_name">{{ item.version_name }}</small><small v-else>{{ item.id }}</small></span>
            <span class="option-description">{{ item.description || '暂无描述' }}</span>
          </button>
          <p v-if="!loading && !options.length" class="empty-inline">没有匹配的{{ REGISTER_SOURCE_LABELS[sourceType] }}。</p>
        </div>
        <footer class="detail-actions">
          <button class="btn-g" type="button" @click="back">返回</button>
        </footer>
      </section>

      <section v-else class="detail-step">
        <div v-if="selected" class="selected-source">
          <b>{{ selected.name }}</b>
          <span>{{ isEdit ? '来源不可修改' : selected.version_name || selected.id }}</span>
          <p>{{ selected.description || '暂无描述' }}</p>
        </div>
        <div v-else-if="isEdit && sourceType === 'third_party'" class="selected-source">
          <b>第三方接口</b>
          <span>来源不可修改</span>
          <p>{{ form.method }} {{ form.url }}</p>
        </div>
        <p class="detail-copy tool-definition-tip">工具名称和工具描述是智能体实际调用时使用的定义，与所选来源的名称、描述无关；来源信息仅用于展示和定位依赖关系。</p>
        <div class="form-grid">
          <label class="field"><span>工具名称</span><input v-model="form.name" maxlength="64" required placeholder="请定义一个简练准确的名字" /></label>
          <label class="field tool-description-field"><span>工具描述</span><textarea v-model="form.description" maxlength="2000" rows="4" required placeholder="请尽量详细地说明工具何时调用，如何调用，返回内容"></textarea></label>
        </div>

        <section v-if="!isEdit && sourceType === 'third_party'" class="detail-block request-block">
          <h3>请求配置</h3>
          <div class="form-grid">
            <label class="field span-2"><span>请求 URL</span><input v-model="form.url" required placeholder="https://example.com/api/tool" /></label>
            <label class="field"><span>请求方式</span>
              <select v-model="form.method"><option v-for="method in ['GET','POST','PUT','PATCH','DELETE']" :key="method" :value="method">{{ method }}</option></select>
            </label>
            <label class="field"><span>超时（秒）</span><input v-model.number="form.timeout_seconds" type="number" min="1" max="300" /></label>
          </div>
          <div class="headers-head"><h3>Header</h3><button class="btn-text" type="button" @click="addHeader">＋ 添加 Header</button></div>
          <div v-if="form.headers.length" class="header-list">
            <div v-for="(header, index) in form.headers" :key="index" class="header-row">
              <input v-model.trim="header.name" placeholder="Header 名称" />
              <input v-model="header.value" placeholder="Header 值" />
              <button class="btn-text" type="button" @click="removeHeader(index)">删除</button>
            </div>
          </div>
        </section>

        <section class="detail-block parameter-block">
          <h3>请求参数</h3>
          <p class="parameter-tip">
            <template v-if="sourceType === 'workflow'">默认 input 名称不可修改、不可删除，类型和描述可调整，其余参数可自由增加。</template>
            <template v-else-if="sourceType === 'lab'">content 和 features 为固定顶层字段；自定义参数请展开 features 后添加。</template>
            <template v-else>GET 请求会作为查询参数，其他请求方式会作为 JSON 请求体。</template>
          </p>
          <ToolParameterEditor
            v-model="form.parameters"
            :locked-names="sourceType === 'workflow' ? ['input'] : sourceType === 'lab' ? ['content', 'features'] : []"
            :type-editable-names="sourceType === 'workflow' ? ['input'] : []"
            :allow-add="sourceType !== 'lab'"
            :add-label="sourceType === 'workflow' ? '添加工作流参数' : '添加参数'"
          />
        </section>

        <footer class="detail-actions">
          <button class="btn-g" type="button" @click="back">{{ isEdit ? '取消' : '返回' }}</button>
          <button class="btn-p" type="button" :disabled="saving" @click="save">{{ saving ? '保存中…' : isEdit ? '保存修改' : '完成并保存' }}</button>
        </footer>
      </section>
    </div>
  </div>
</template>

<style scoped>
.register-modal { background: var(--paper); border: 1px solid var(--line-strong); border-radius: 14px; box-shadow: var(--shadow-lg); max-height: min(92vh, 900px); overflow: auto; padding: clamp(16px, 3vw, 26px); text-align: left; width: min(860px, 100%); }
.register-close { margin-left: auto; }
.channel-grid { display: grid; gap: 13px; grid-template-columns: repeat(3, minmax(0, 1fr)); }
.channel-card { align-items: start; cursor: pointer; display: grid; gap: 9px; padding: 18px; text-align: left; }
.channel-card:hover { border-color: var(--accent); }
.channel-card strong { font-size: 15px; }
.channel-card small { color: var(--ink-2); font-size: 12px; line-height: 1.6; }
.pick-search { display: flex; gap: 8px; margin: 12px 0; }
.pick-search input { background: var(--surface); border: 1px solid var(--line); border-radius: 12px; flex: 1; min-width: 0; padding: 10px 12px; }
.option-list { border: 1px solid var(--line); border-radius: 12px; display: grid; max-height: 360px; overflow: auto; }
.option-row { align-items: center; background: transparent; border: 0; cursor: pointer; display: grid; gap: 16px; grid-template-columns: minmax(180px, .8fr) 1.2fr; padding: 12px 14px; text-align: left; }
.option-row + .option-row { border-top: 1px dashed var(--line); }
.option-row:hover { background: var(--accent-soft); }
.option-row b { display: block; font-size: 13px; }
.option-row small { color: var(--ink-3); display: block; font-size: 11px; margin-top: 3px; }
.option-description { color: var(--ink-2); font-size: 12px; line-height: 1.55; }
.selected-source { background: var(--accent-soft); border-radius: 12px; margin-bottom: 16px; padding: 12px 14px; }
.selected-source b { font-size: 14px; }
.selected-source span { color: var(--ink-3); font-size: 11px; margin-left: 8px; }
.selected-source p { color: var(--ink-2); font-size: 12px; line-height: 1.55; margin-top: 5px; }
.tool-definition-tip { margin: 2px 0 12px; }
.tool-description-field { grid-column: 1 / -1; }
.tool-description-field textarea { background: var(--surface); border: 1px solid var(--line); border-radius: 12px; font: inherit; line-height: 1.6; min-height: 96px; padding: 10px 12px; resize: vertical; width: 100%; }
.request-block { border-top: 1px solid var(--line); padding-top: 16px; }
.headers-head { align-items: center; display: flex; justify-content: space-between; margin: 14px 0 8px; }
.header-list { display: grid; gap: 7px; }
.header-row { display: grid; gap: 7px; grid-template-columns: 1fr 1.4fr auto; }
.header-row input { background: var(--surface); border: 1px solid var(--line); border-radius: 10px; min-width: 0; padding: 8px 10px; }
.parameter-block { border-top: 1px solid var(--line); padding-top: 16px; }
.parameter-tip { color: var(--ink-3); font-size: 11px; line-height: 1.6; margin-bottom: 10px; }
@media (max-width: 760px) {
  .channel-grid { grid-template-columns: 1fr; }
  .option-row { grid-template-columns: 1fr; gap: 5px; }
  .header-row { grid-template-columns: 1fr; }
}
</style>
