<script setup>
import { deleteSession, showToast, store } from '../store.js'
import NavIcon from './NavIcon.vue'

const props = defineProps({ sessionId: String, title: String })
async function remove() {
  if (!window.confirm(`删除对话「${props.title || '未命名会话'}」？删除后不可恢复。`)) return
  try {
    await deleteSession(props.sessionId)
  } catch (error) {
    showToast('删除失败：' + error.message)
  }
}
</script>

<template>
  <button type="button" class="session-delete" :aria-label="'删除会话 ' + (title || '未命名会话')" title="删除会话"
    :disabled="Boolean(store.deletePending[sessionId])" @click.stop="remove">
    <NavIcon name="trash" />
  </button>
</template>

<style scoped>
.session-delete { display:grid; place-items:center; flex:0 0 30px; align-self:center; height:30px; padding:0; border:0; border-radius:5px; background:transparent; color:#a9a2ad; cursor:pointer; }
.session-delete svg { width:16px; height:16px; }
.session-delete:hover, .session-delete:focus-visible { color:#b3261e; background:#fbeeec; }
.session-delete:focus-visible { outline:2px solid #b3261e; outline-offset:-2px; }
.session-delete:disabled { opacity:.65; cursor:progress; }
</style>