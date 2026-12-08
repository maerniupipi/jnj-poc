<script setup>
import { setSessionFavorite, showToast, store } from '../store.js'
import NavIcon from './NavIcon.vue'

const props = defineProps({ sessionId: String, title: String, active: Boolean })
const emit = defineEmits(['changed'])
async function toggle() {
  try {
    const value = await setSessionFavorite(props.sessionId, !props.active)
    if (typeof value === 'boolean') emit('changed', props.sessionId, value)
  } catch (error) {
    showToast('收藏状态保存失败：' + error.message)
  }
}
</script>

<template>
  <button type="button" class="session-star" :aria-pressed="active"
    :aria-label="'收藏会话 ' + (title || '未命名会话')" :title="active ? '取消收藏' : '收藏会话'"
    :disabled="Boolean(store.favoritePending[sessionId])" @click.stop="toggle">
    <NavIcon name="star" />
  </button>
</template>

<style scoped>
.session-star { display:grid; place-items:center; flex:0 0 30px; align-self:center; height:30px; padding:0; border:0; border-radius:5px; background:transparent; color:#77717a; cursor:pointer; }
.session-star svg { width:16px; height:16px; }
.session-star[aria-pressed=true] { color:var(--accent-dark); --star-fill:currentColor; }
.session-star:hover,.session-star:focus-visible { color:var(--accent-dark); background:var(--accent-soft); }
.session-star:focus-visible { outline:2px solid var(--accent); outline-offset:-2px; }
.session-star:disabled { opacity:.65; cursor:progress; }
</style>
