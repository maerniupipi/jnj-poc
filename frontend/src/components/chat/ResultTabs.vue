<script setup>
import { ref } from 'vue'

const props = defineProps({
  items: { type: Array, required: true },
  active: { type: String, required: true },
  panelId: { type: String, required: true },
  label: { type: String, required: true },
  datasets: Boolean,
})
const emit = defineEmits(['pick'])
const list = ref(null)

function navigate(event, index) {
  const count = props.items.length
  let next
  switch (event.key) {
    case 'ArrowLeft': next = (index + count - 1) % count; break
    case 'ArrowRight': next = (index + 1) % count; break
    case 'Home': next = 0; break
    case 'End': next = count - 1; break
    default: return
  }
  event.preventDefault()
  const button = list.value.children[next]
  button.focus({ preventScroll: true })
  button.scrollIntoView({ block: 'nearest', inline: 'nearest' })
  emit('pick', props.items[next].id)
}
</script>

<template>
  <div ref="list" class="result-tabs" :class="{ datasets }" role="tablist" :aria-label="label">
    <button v-for="(item, index) in items" :id="`${panelId}-${item.id}`" :key="item.id"
      type="button" role="tab" :aria-selected="item.id === active" :aria-controls="panelId"
      :tabindex="item.id === active ? 0 : -1" :title="item.label"
      @click="emit('pick', item.id)" @keydown="navigate($event, index)">
      {{ item.label }}
    </button>
  </div>
</template>

<style scoped>
.result-tabs { display: flex; flex-wrap: wrap; gap: 0 3px; padding: 0 12px; border-bottom: 1px solid var(--line); }
.result-tabs.datasets { flex-wrap: nowrap; overflow-x: auto; scrollbar-width: thin; border-radius: 12px 12px 0 0; background: var(--bg); }
.result-tabs button { flex: 0 0 auto; max-width: 22ch; min-height: 39px; padding: 0 12px; overflow: hidden; border: 1px solid transparent; border-bottom: 2px solid transparent; border-radius: 6px 6px 0 0; background: transparent; color: var(--ink-2); font: 500 12px var(--body-font); text-overflow: ellipsis; white-space: nowrap; }
.result-tabs button:hover { color: var(--accent-dark); background: var(--accent-soft); }
.result-tabs button[aria-selected="true"] { border-bottom-color: var(--accent); color: var(--accent-dark); font-weight: 650; background: color-mix(in srgb, var(--accent-soft) 55%, var(--paper)); }
.result-tabs button:focus-visible { outline: 2px solid var(--accent); outline-offset: -3px; }
.datasets button { max-width: clamp(115px, 27vw, 245px); min-height: 43px; }
@media (max-width: 500px) { .result-tabs { padding-inline: 6px; gap: 0 2px; } .result-tabs button { padding-inline: 8px; } }
</style>
