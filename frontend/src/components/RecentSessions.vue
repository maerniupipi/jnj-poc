<script setup>
import { computed } from 'vue'
import { isSessionLive, loadSessions, store } from '../store.js'
import SessionStar from './SessionStar.vue'
import SessionDelete from './SessionDelete.vue'

defineEmits(['open'])
const periods = [['today', '今天'], ['yesterday', '昨天'], ['older', '历史']]
const groups = computed(() => periods.map(([period, label]) => ({
  period, label, sessions: store.sessions.filter(session => session.period === period),
})).filter(group => group.sessions.length))
</script>

<template>
  <nav class="recent-sessions" aria-label="最近会话">
    <p v-if="store.sidebarError" class="recent-notice" role="alert">{{ store.sidebarError }} <button type="button" @click="loadSessions().catch(() => {})">重试</button></p>
    <section v-for="group in groups" :key="group.period" :aria-label="group.label">
      <h3>{{ group.label }}</h3>
      <div v-for="session in group.sessions" :key="session.id" class="recent-row" :class="{ selected: store.sessionId === session.id }">
        <button type="button" class="open-session" :aria-current="store.sessionId === session.id ? 'true' : undefined"
          :title="session.title || '未命名会话'" @click="$emit('open', session.id)">
          <span>{{ session.title || '未命名会话' }}</span><i v-if="isSessionLive(session.id)" title="正在回答" aria-label="正在回答" />
        </button>
        <SessionStar :session-id="session.id" :title="session.title" :active="session.is_favorite" />
        <SessionDelete :session-id="session.id" :title="session.title" />
      </div>
    </section>
    <p v-if="!groups.length && !store.sidebarError" class="recent-notice">{{ store.token ? '暂无历史对话' : '登录后查看历史对话' }}</p>
  </nav>
</template>

<style scoped>
.recent-sessions { min-width:0; min-height:0; overflow-y:auto; scrollbar-width:thin; }
.recent-sessions section + section { margin-top:12px; }
.recent-sessions h3 { margin:0 8px 3px; color:var(--ink-2); font-size:12px; font-weight:600; }
.recent-row { display:flex; align-items:center; min-width:0; padding-right:2px; border-radius:5px; }
.recent-row:hover { background:#f2eff1; }
.recent-row.selected { background:var(--accent-soft); color:var(--accent-dark); }
.open-session { display:flex; align-items:center; flex:1; min-width:0; gap:6px; padding:8px; min-height:34px; border:0; border-radius:4px; background:transparent; color:inherit; cursor:pointer; text-align:left; font:inherit; font-size:13px; }
.open-session span { overflow:hidden; white-space:nowrap; text-overflow:ellipsis; }
.open-session i { width:6px; height:6px; flex:none; border-radius:50%; background:var(--accent); }
.open-session:focus-visible { outline:2px solid var(--accent); outline-offset:-2px; }
.recent-notice { margin:6px 8px; font-size:12px; color:var(--ink-2); }
</style>
