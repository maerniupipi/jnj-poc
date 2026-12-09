<script setup>
import { ref, watch } from 'vue'
import { store } from '../store.js'
import MemoryDocument from './MemoryDocument.vue'

// 「我的记忆」as a modal over whatever page the user is on. It is opened from
// the account menu; Esc, the backdrop and ✕ all close it the same way.
const dialog = ref(null)

watch(
  () => store.memoryOpen,
  (open) => {
    const element = dialog.value
    if (!element) return
    if (open && !element.open) element.showModal()
    else if (!open && element.open) element.close()
  },
  { immediate: true },
)

function close() {
  store.memoryOpen = false
}
</script>

<template>
  <dialog ref="dialog" class="memory-modal" @close="close" @click.self="close">
    <MemoryDocument v-if="store.memoryOpen" closable @close="close" />
  </dialog>
</template>

<style scoped>
.memory-modal { position: fixed; inset: 0; box-sizing: border-box; width: min(760px, calc(100vw - 28px)); height: min(86dvh, 920px); margin: auto; padding: 22px 26px 24px; border: 1px solid var(--line); border-radius: 22px; background: var(--paper); color: var(--ink); box-shadow: var(--shadow-lg); }
.memory-modal[open] { display: flex; flex-direction: column; }
.memory-modal::backdrop { background: #27232a55; backdrop-filter: blur(4px); }
.memory-modal > :deep(.memory-document) { flex: 1; min-height: 0; }
@media (max-width: 650px) {
  .memory-modal { padding: 16px 15px 18px; border-radius: 16px; }
}
</style>
