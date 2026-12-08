<script setup>
import { TOOL_PARAMETER_TYPES, newToolParameter } from '../../utils/toolRegistry.js'

const props = defineProps({
  modelValue: { type: Array, default: () => [] },
  level: { type: Number, default: 0 },
  lockedNames: { type: Array, default: () => [] },
  typeEditableNames: { type: Array, default: () => [] },
  allowAdd: { type: Boolean, default: true },
  addLabel: { type: String, default: '添加参数' },
})
const emit = defineEmits(['update:modelValue'])

function locked(name) {
  return props.level === 0 && props.lockedNames.includes(name)
}

function typeLocked(name) {
  return locked(name) && !props.typeEditableNames.includes(name)
}

function setField(index, key, value) {
  const next = [...props.modelValue]
  next[index] = { ...next[index], [key]: value }
  if (key === 'type' && !['OBJECT', 'LIST<Object>'].includes(value)) next[index].children = []
  emit('update:modelValue', next)
}

function updateChildren(index, children) {
  setField(index, 'children', children)
}

function remove(index) {
  const next = [...props.modelValue]
  next.splice(index, 1)
  emit('update:modelValue', next)
}

function add() {
  emit('update:modelValue', [...props.modelValue, newToolParameter()])
}
</script>

<template>
  <div class="parameter-editor" :class="{ nested: level > 0 }">
    <div v-for="(item, index) in modelValue" :key="`${level}-${index}`" class="parameter-row">
      <div class="parameter-fields">
        <label class="field"><span>字段名</span><input v-model.trim="item.name" :disabled="locked(item.name)" maxlength="64" placeholder="field_name" /></label>
        <label class="field"><span>类型</span>
          <select :value="item.type" :disabled="typeLocked(item.name)" @change="setField(index, 'type', $event.target.value)">
            <option v-for="type in TOOL_PARAMETER_TYPES" :key="type" :value="type">{{ type }}</option>
          </select>
        </label>
        <label class="field parameter-description"><span>字段描述</span><input v-model="item.description" maxlength="1000" placeholder="可选" /></label>
        <label class="check-field parameter-required"><input v-model="item.required" type="checkbox" /><span>必填</span></label>
        <button v-if="!locked(item.name)" class="btn-text parameter-remove" type="button" @click="remove(index)">删除</button>
      </div>
      <details v-if="['OBJECT', 'LIST<Object>'].includes(item.type)" class="object-fields">
        <summary>定义对象内部字段 <span>{{ item.children?.length || 0 }} 项</span></summary>
        <ToolParameterEditor
          :model-value="item.children || []"
          :level="level + 1"
          add-label="添加对象字段"
          @update:model-value="updateChildren(index, $event)"
        />
      </details>
    </div>
    <button v-if="allowAdd" class="btn-text parameter-add" type="button" @click="add">＋ {{ addLabel }}</button>
  </div>
</template>

<style scoped>
.parameter-editor { display: grid; gap: 10px; }
.parameter-editor.nested { border-left: 2px solid var(--accent-soft); padding-left: 12px; }
.parameter-row { border: 1px solid var(--line); border-radius: 12px; padding: 11px; }
.parameter-fields { align-items: end; display: grid; gap: 9px; grid-template-columns: minmax(120px, .9fr) 120px minmax(160px, 1.4fr) auto auto; }
.parameter-description { min-width: 0; }
.parameter-required { align-items: center; display: flex; gap: 5px; min-height: 38px; white-space: nowrap; }
.parameter-remove { color: var(--ink-3); font-size: 11px; }
.parameter-remove:hover { color: var(--danger); }
.object-fields { border-top: 1px dashed var(--line); margin-top: 10px; padding-top: 9px; }
.object-fields summary { color: var(--ink-2); cursor: pointer; font-size: 12px; font-weight: 600; }
.object-fields summary span { color: var(--ink-3); font-weight: 400; margin-left: 6px; }
.object-fields :deep(.parameter-editor) { margin-top: 10px; }
.parameter-add { justify-self: start; font-size: 12px; padding: 4px 0; }
@media (max-width: 760px) {
  .parameter-fields { grid-template-columns: 1fr 1fr; }
  .parameter-description, .parameter-required, .parameter-remove { grid-column: span 2; }
}
</style>
