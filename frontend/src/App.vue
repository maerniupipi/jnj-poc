<script setup>
import { computed } from 'vue'
import { useRoute } from 'vue-router'
import AccountBar from './components/AccountBar.vue'
import MemoryPanel from './components/MemoryPanel.vue'
import Sidebar from './components/Sidebar.vue'
import { store } from './store.js'

const route = useRoute()
const canRenderRoute = computed(() => !route.meta.roles?.length || route.meta.roles.includes(store.user?.role))
const routeKey = computed(() => {
  const view = ['knowledge', 'admin-knowledge', 'admin-history', 'admin-trajectory'].includes(route.name) ? route.path : route.fullPath
  return `${store.user?.id || 'guest'}:${store.chatbotId}:${view}`
})
const showSidebar = computed(() => ['chat', 'insights'].includes(route.name) || Boolean(route.meta.roles?.length && canRenderRoute.value))

const watermarkStyle = computed(() => {
  const username = store.user?.username
  if (!username) return {}

  const text = username
  const svg = `<svg xmlns="http://www.w3.org/2000/svg" width="360" height="200" viewBox="0 0 360 200"><text x="18" y="76" fill="#17344b" fill-opacity="0.13" font-family="Arial, PingFang SC, sans-serif" font-size="14" transform="rotate(-28 140 80)">${text}</text><text x="190" y="172" fill="#17344b" fill-opacity="0.13" font-family="Arial, PingFang SC, sans-serif" font-size="14" transform="rotate(-28 260 150)">${text}</text></svg>`

  return { backgroundImage: `url("data:image/svg+xml,${encodeURIComponent(svg)}")` }
})
</script>

<template>
  <router-view v-if="route.name === 'login'" />
  <div v-else-if="store.token" class="app jj-shell">
    <AccountBar />
    <div class="shell-body" :class="{ management: route.meta.roles?.length && canRenderRoute }">
      <Sidebar v-if="showSidebar" :management="Boolean(route.meta.roles?.length)" />
      <div class="main">
        <router-view v-if="canRenderRoute" :key="routeKey" />
      </div>
    </div>
  </div>
  <div v-if="store.user?.username" class="global-watermark" :style="watermarkStyle" aria-hidden="true" />
  <MemoryPanel v-if="store.token" />
  <div v-if="store.toast" class="toast">{{ store.toast }}</div>
</template>

<style scoped>
.jj-shell { display: flex; flex-direction: column; height: 100%; background: var(--paper); }
.shell-body { display: flex; flex: 1; min-height: 0; min-width: 0; }
.shell-body > .main { flex: 1; padding: 0; background: #f7f7f8; }
.global-watermark {
  background-repeat: repeat;
  inset: 0;
  pointer-events: none;
  position: fixed;
  z-index: 50;
}
</style>
