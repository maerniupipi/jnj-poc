<script setup>
defineProps({
  items: { type: Array, default: () => [] },
  depth: { type: Number, default: 0 },
})
</script>

<template>
  <ul class="parameter-tree" :class="{ nested: depth > 0 }">
    <li v-for="item in items" :key="item.name">
      <div class="parameter-line">
        <code>{{ item.name }}</code>
        <span class="parameter-type">{{ item.type }}</span>
        <em>{{ item.required ? '必填' : '可选' }}</em>
        <span>{{ item.description }}</span>
      </div>
      <ToolParameterTree v-if="item.children?.length" :items="item.children" :depth="depth + 1" />
    </li>
  </ul>
</template>

<style scoped>
.parameter-tree { display: grid; gap: 0; list-style: none; }
.parameter-tree.nested { border-left: 2px solid var(--accent-soft); margin: 4px 0 4px 8px; padding-left: 11px; }
.parameter-tree li { padding: 7px 0; }
.parameter-tree > li + li { border-top: 1px dashed var(--line); }
.parameter-line { align-items: baseline; display: flex; flex-wrap: wrap; gap: 7px; }
.parameter-line code { color: var(--accent); font-size: 12px; }
.parameter-line span { color: var(--ink-2); font-size: 12px; }
.parameter-type { background: var(--accent-soft); border-radius: 999px; color: var(--accent-dark) !important; font-size: 10px !important; font-weight: 650; padding: 1px 6px; }
.parameter-line em { color: var(--ink-3); font-size: 10px; font-style: normal; }
</style>
