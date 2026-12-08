<script setup>
import { computed, nextTick, ref, watch } from 'vue'
import { chooseChatbot, loadChatbots, showToast, store } from '../../store.js'
import { chatbotSourceLabels } from '../../utils/workbooks.js'
import labAvatar from '../../assets/chatbot-avatars/lab.webp'
import xlsxAvatar from '../../assets/chatbot-avatars/xlsx.webp'
import combinedAvatar from '../../assets/chatbot-avatars/combined.webp'
import NavIcon from '../NavIcon.vue'

const props = defineProps({ disabled: Boolean })
const avatars = { lab: labAvatar, xlsx: xlsxAvatar, combined: combinedAvatar }
const picker = ref(null)
const trigger = ref(null)
const list = ref(null)
const open = ref(false)
const switching = ref(false)

const bots = computed(() => store.chatbots.map(bot => ({
  id: bot.id,
  name: bot.name,
  avatar: avatars[bot.source_mode] || labAvatar,
  description: bot.description?.trim() || chatbotSourceLabels[bot.source_mode] || '',
})))
const current = computed(() => bots.value.find(bot => bot.id === (store.chatbotId || store.pendingChatbotId)))
const unavailable = computed(() => props.disabled || switching.value || store.chatbotLoading || !bots.value.length)
const triggerLabel = computed(() => current.value?.name || (store.chatbotLoading ? '正在加载助手…' : bots.value.length ? '选择业务助手' : '暂无可用助手'))

function focusOption(index) {
  const options = list.value?.children
  if (options?.length) options[(index + options.length) % options.length].focus()
}

async function openMenu(fromEnd = false) {
  if (unavailable.value) return
  open.value = true
  await nextTick()
  const index = bots.value.findIndex(bot => bot.id === current.value?.id)
  focusOption(index >= 0 ? index : fromEnd ? -1 : 0)
}

function closeMenu() {
  open.value = false
  trigger.value?.focus({ preventScroll: true })
}

async function select(bot) {
  if (unavailable.value) return
  closeMenu()
  if (store.token && bot.id === store.chatbotId) return
  switching.value = true
  try {
    const loading = chooseChatbot(bot.id)
    // Switching assistants remounts the chat view, including its trigger.
    nextTick(() => {
      if (store.token && store.chatbotId === bot.id && document.activeElement === document.body) {
        document.getElementById('chatbot-switcher')?.focus({ preventScroll: true })
      }
    })
    await loading
  } catch (error) {
    showToast(error.message)
  } finally {
    switching.value = false
  }
}

watch(open, (visible, _, onCleanup) => {
  if (!visible) return
  function dismissOutside(event) {
    if (!picker.value?.contains(event.target)) open.value = false
  }
  document.addEventListener('pointerdown', dismissOutside, true)
  document.addEventListener('focusin', dismissOutside)
  onCleanup(() => {
    document.removeEventListener('pointerdown', dismissOutside, true)
    document.removeEventListener('focusin', dismissOutside)
  })
})
watch(unavailable, blocked => { if (blocked) open.value = false })
watch(() => store.chatbotChooserOpen, requested => {
  if (requested && store.token) nextTick(() => trigger.value?.focus())
})
</script>

<template>
  <button v-if="store.chatbotError" class="retry" type="button" :title="store.chatbotError" @click="loadChatbots">重新加载助手</button>
  <div v-else ref="picker" class="picker">
    <button
      id="chatbot-switcher" ref="trigger" type="button" class="trigger"
      :aria-label="`切换问数助手，${triggerLabel}`" aria-haspopup="listbox"
      :aria-expanded="open" :aria-controls="open ? 'chatbot-options' : undefined" :disabled="unavailable"
      @click="open ? closeMenu() : openMenu()" @keydown.down.prevent="openMenu()" @keydown.up.prevent="openMenu(true)"
    >
      <img v-if="current" class="portrait" :src="current.avatar" alt="" width="28" height="28" />
      <NavIcon v-else name="agent" class="placeholder" />
      <span>{{ triggerLabel }}</span>
      <NavIcon name="chevron" class="chevron" />
    </button>

    <div v-if="open" class="panel">
      <p id="chatbot-picker-title" class="panel-title">切换问数助手</p>
      <div
        id="chatbot-options" ref="list" class="options" role="listbox" aria-labelledby="chatbot-picker-title"
        @keydown.home.prevent="focusOption(0)" @keydown.end.prevent="focusOption(-1)"
        @keydown.esc.stop.prevent="closeMenu" @keydown.tab="closeMenu"
      >
        <button
          v-for="(bot, index) in bots" :key="bot.id" type="button" class="option" role="option" tabindex="-1"
          :aria-selected="bot.id === current?.id" :aria-label="bot.name"
          :aria-describedby="bot.description ? `chatbot-description-${index}` : undefined"
          @keydown.down.prevent="focusOption(index + 1)" @keydown.up.prevent="focusOption(index - 1)" @click="select(bot)"
        >
          <img class="portrait" :src="bot.avatar" alt="" width="40" height="40" />
          <span class="identity">
            <strong>{{ bot.name }}</strong>
            <small v-if="bot.description" :id="`chatbot-description-${index}`" :title="bot.description">{{ bot.description }}</small>
          </span>
          <NavIcon v-if="bot.id === current?.id" name="review" class="check" />
        </button>
      </div>
    </div>
  </div>
</template>

<style scoped>
.picker { position: relative; min-width: 0; }
.trigger, .retry {
  display: inline-flex; align-items: center; gap: 8px; max-width: min(270px, 57vw); min-height: 38px;
  border: 1px solid #ddd6d9; border-radius: 22px; padding: 4px 11px 4px 4px;
  background: #fff; color: var(--ink); font-size: 12px; font-weight: 600;
}
.trigger > span { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.trigger:not(:disabled):hover, .trigger[aria-expanded="true"] { border-color: var(--accent); }
.trigger:focus-visible, .retry:focus-visible { outline: 2px solid var(--accent); outline-offset: 2px; }
.portrait { display: block; flex: none; object-fit: cover; border-radius: 50%; background: #f3eff1; }
.placeholder { width: 28px; height: 28px; padding: 5px; color: var(--accent); }
.chevron { flex: none; width: 14px; height: 14px; color: var(--ink-2); transform: rotate(90deg); }
.trigger[aria-expanded="true"] .chevron { transform: rotate(-90deg); }
.retry { padding-inline: 12px; }

.panel {
  position: absolute; z-index: 35; inset-inline-end: 0; top: calc(100% + 6px);
  width: min(330px, calc(100vw - 24px)); padding: 6px;
  background: #fff; border: 1px solid #e5dfe2; border-radius: 15px;
  box-shadow: 0 10px 30px #38232d1a, 0 2px 6px #38232d0a;
}
.panel-title { margin: 4px 10px 6px; color: var(--ink-2); font-size: 11px; font-weight: 600; }
.options { max-height: min(360px, calc(100dvh - 180px)); overflow-y: auto; overscroll-behavior: contain; }
.option {
  display: grid; grid-template-columns: 40px minmax(0, 1fr) 18px; align-items: center; gap: 10px;
  width: 100%; min-height: 60px; padding: 9px 10px; border: 0; border-radius: 10px;
  background: transparent; color: var(--ink); text-align: start;
}
.option + .option { margin-top: 2px; }
.option:hover { background: #f5f4f5; }
.option[aria-selected="true"] { background: var(--accent-soft); }
.option:focus-visible { outline: 2px solid var(--accent); outline-offset: -2px; }
.identity { display: grid; min-width: 0; gap: 2px; }
.identity strong { font-size: 13px; font-weight: 650; line-height: 1.5; overflow-wrap: anywhere; }
.identity small {
  display: -webkit-box; -webkit-box-orient: vertical; -webkit-line-clamp: 2; overflow: hidden;
  color: var(--ink-2); font-size: 12px; line-height: 1.5; overflow-wrap: anywhere;
}
.check { width: 19px; height: 19px; color: var(--accent); }
</style>
