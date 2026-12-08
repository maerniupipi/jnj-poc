<script setup>
import { nextTick, onBeforeUnmount, onMounted, ref } from 'vue'
import '../../styles/workspace.css'
const props = defineProps({
  title: { type: String, required: true },
  subtitle: { type: String, default: '' },
  busy: Boolean,
  editor: Boolean,
})
const emit = defineEmits(['close'])
const panel = ref(null)
const titleId = `workspace-dialog-${Math.random().toString(36).slice(2)}`
let previousFocus
function close() { if (!props.busy) emit('close') }
function keydown(event) {
  if (event.key === 'Escape') { event.preventDefault(); close() }
  if (event.key !== 'Tab') return
  const focusable = [...panel.value.querySelectorAll('button:not(:disabled),input:not(:disabled),select,textarea,a[href],[tabindex="0"]')].filter(el => el.offsetParent !== null)
  const first = focusable[0], last = focusable.at(-1)
  if (event.shiftKey && document.activeElement === first) { event.preventDefault(); last?.focus() }
  else if (!event.shiftKey && document.activeElement === last) { event.preventDefault(); first?.focus() }
}
onMounted(async () => {
  previousFocus = document.activeElement
  document.addEventListener('keydown', keydown)
  await nextTick()
  const firstField = props.editor && panel.value?.querySelector('input:not([readonly]):not(:disabled)')
  const target = firstField || panel.value?.querySelector('button')
  target?.focus()
})
onBeforeUnmount(() => { document.removeEventListener('keydown', keydown); previousFocus?.focus?.() })
</script>
<template>
  <Teleport to="body">
    <div class="ws-veil" :class="{ 'ws-editor-veil': editor }" @click.self="close">
      <section ref="panel" class="ws-dialog" :class="{ 'ws-editor-dialog': editor }" role="dialog" aria-modal="true" :aria-labelledby="titleId">
        <header class="ws-dialog-head">
          <div>
            <span v-if="!editor">GILEAD · WORKSPACE</span>
            <h2 :id="titleId">{{ title }}</h2>
            <p v-if="subtitle">{{ subtitle }}</p>
          </div>
          <button type="button" class="ws-close" aria-label="关闭弹窗" :disabled="busy" @click="close">×</button>
        </header>
        <slot />
      </section>
    </div>
  </Teleport>
</template>

<style scoped>
.ws-editor-veil { padding: clamp(12px, 3vw, 30px); background: #24263060; backdrop-filter: none; }
.ws-editor-dialog {
  width: min(960px, 100%);
  max-height: min(860px, calc(100dvh - 24px));
  overflow: hidden;
  border: 1px solid var(--line-strong);
  border-radius: 16px;
  background: var(--paper);
  color: var(--ink);
  box-shadow: var(--shadow-lg);
}
.ws-editor-dialog .ws-dialog-head {
  flex: 0 0 auto;
  gap: 16px;
  padding: 19px clamp(16px, 3vw, 26px);
  border-bottom: 1px solid var(--line);
}
.ws-editor-dialog .ws-dialog-head h2 { margin: 0; color: var(--ink); font-size: clamp(17px, 2vw, 22px); overflow-wrap: anywhere; }
.ws-editor-dialog .ws-dialog-head p { margin-top: 3px; color: var(--ink-2); font-size: 13px; }
.ws-editor-dialog .ws-close {
  flex: 0 0 34px;
  width: 34px;
  height: 34px;
  border: 1px solid var(--line);
  border-radius: 8px;
  background: var(--bg);
  color: var(--ink-2);
  font-size: 20px;
}
</style>
