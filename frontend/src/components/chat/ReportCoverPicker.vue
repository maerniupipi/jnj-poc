<script setup>
import { computed, onBeforeUnmount, onMounted, ref, useId } from 'vue'
import { REPORT_COVERS, reportCover } from '../../reports/covers.js'

const props = defineProps({ selected: { type: String, default: '' } })
const emit = defineEmits(['apply', 'close'])
const dialog = ref(null)
const choice = ref(props.selected)
const chosen = computed(() => reportCover(choice.value))
const titleId = useId()

function dismissBackdrop(event) {
  if (event.target !== dialog.value) return
  const box = dialog.value.getBoundingClientRect()
  if (event.clientX < box.left || event.clientX > box.right || event.clientY < box.top || event.clientY > box.bottom) {
    emit('close')
  }
}

onMounted(() => dialog.value.showModal())
onBeforeUnmount(() => dialog.value.close())
</script>

<template>
  <Teleport to="body">
    <dialog ref="dialog" class="cover-picker" :aria-labelledby="titleId" @click="dismissBackdrop" @cancel.prevent="emit('close')">
      <header class="cover-heading">
        <h2 :id="titleId">报告封面</h2>
        <button type="button" class="cover-close" aria-label="关闭弹窗" @click="emit('close')">×</button>
      </header>
      <div class="cover-grid">
        <button v-for="cover in REPORT_COVERS" :key="cover.id" type="button" class="cover-option" :aria-pressed="choice === cover.id" @click="choice = cover.id">
          <img :src="cover.url" alt="" decoding="async" width="160" height="90" />
          <span>{{ cover.name }}</span>
        </button>
      </div>
      <footer class="cover-actions">
        <button type="button" class="cover-secondary" :aria-pressed="!choice" @click="choice = ''">默认封面</button>
        <a v-if="chosen" class="cover-secondary" :href="chosen.url" :download="`${chosen.name}.jpg`">下载图片</a>
        <button type="button" class="cover-primary" @click="emit('apply', choice)">应用封面</button>
      </footer>
    </dialog>
  </Teleport>
</template>

<style scoped>
.cover-picker {
  position: fixed;
  inset: 0;
  width: min(820px, calc(100% - 28px));
  max-height: calc(100dvh - 32px);
  margin: auto;
  padding: clamp(14px, 3vw, 24px);
  overflow: auto;
  border: 1px solid var(--line);
  border-radius: 16px;
  background: var(--paper);
  color: var(--ink);
  box-shadow: var(--shadow-lg);
}
.cover-picker::backdrop { background: #24263057; }
.cover-heading { display: flex; align-items: center; justify-content: space-between; gap: 12px; margin-bottom: 14px; }
.cover-heading h2 { font-size: 19px; font-weight: 650; }
.cover-close {
  width: 32px;
  height: 32px;
  border: 1px solid var(--line);
  border-radius: 9px;
  background: var(--bg);
  color: var(--ink-2);
  font-size: 21px;
  line-height: 1;
}
.cover-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(124px, 1fr)); gap: 10px; }
.cover-option {
  min-width: 0;
  padding: 0;
  overflow: hidden;
  border: 1px solid var(--line-strong);
  border-radius: 10px;
  background: var(--paper);
  text-align: left;
}
.cover-option img { width: 100%; height: auto; aspect-ratio: 16 / 9; object-fit: cover; background: var(--bg); }
.cover-option span { display: block; padding: 7px 10px; font-size: 12px; font-weight: 550; }
.cover-option:hover, .cover-option[aria-pressed="true"] { border-color: var(--accent); }
.cover-option[aria-pressed="true"] { background: var(--accent-soft); color: var(--accent-dark); }
.cover-actions { display: flex; align-items: center; flex-wrap: wrap; gap: 8px; margin-top: 16px; }
.cover-secondary, .cover-primary {
  padding: 7px 11px;
  border: 1px solid var(--line-strong);
  border-radius: 8px;
  background: var(--paper);
  color: var(--ink-2);
  font-size: 12px;
  text-decoration: none;
}
.cover-secondary:is(:hover, [aria-pressed="true"]) { border-color: var(--accent); color: var(--accent-dark); }
.cover-primary { margin-left: auto; border-color: var(--accent); background: var(--accent); color: white; }
.cover-picker :is(a, button):focus-visible { outline: 2px solid var(--accent); outline-offset: 2px; }
</style>
