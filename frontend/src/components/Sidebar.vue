<script setup>
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { parseInstant } from '../utils/dateTime.js'
import { useRoute } from 'vue-router'
import { loadSessions, newChat, openSession, showToast, store } from '../store.js'
import NavIcon from './NavIcon.vue'
import RecentSessions from './RecentSessions.vue'
import QuestionHistoryModal from './QuestionHistoryModal.vue'

const props = defineProps({ management: Boolean })
const route = useRoute()
const historyMode = ref('')
const adminLinks = computed(() => {
  const links = []
  if (store.user?.role === 'admin') {
    links.push({ to: '/chatbots', name: 'chatbots', icon: 'chat', label: 'Chatbot 管理' })
    links.push({ to: '/admin/history', name: 'admin-history', icon: 'history', label: '历史对话' })
    links.push({ to: '/admin/trajectory', name: 'admin-trajectory', icon: 'trace', label: '运行轨迹' })
    links.push({ to: '/admin/eval-batches', name: 'admin-eval-batches', icon: 'eval', label: '问答跑批测评' })
    links.push({ to: '/branding', name: 'branding', icon: 'brand', label: '品牌配置' })
    links.push({ to: '/users', name: 'users', icon: 'users', label: '账号管理' })
    links.push({ to: '/admin/data-permissions', name: 'admin-data-permissions', icon: 'admin', label: '数据权限' })
  }
  if (['admin', 'knowledge_reviewer'].includes(store.user?.role)) {
    links.push({ to: '/admin/knowledge', name: 'admin-knowledge', icon: 'knowledge', label: '知识库' })
    links.push({ to: '/admin/semantic', name: 'admin-semantic', icon: 'grid', label: '语义层' })
    links.push({ to: '/review', name: 'review', icon: 'review', label: '知识审核' })
  }
  if (['admin', 'data_source_admin'].includes(store.user?.role)) links.push({ to: '/data-sources', name: 'data-sources', icon: 'source', label: '数据源' })
  if (store.user?.role === 'admin') {
    links.push({ to: '/agents', name: 'agents', icon: 'agent', label: '问数助手' })
    links.push({ to: '/tools', name: 'tools', icon: 'tool', label: '工具目录' })
    links.push({ to: '/lab-connection', name: 'lab-connection', icon: 'lab', label: '子智能体配置' })
    links.push({ to: '/skill-packs', name: 'skill-packs', icon: 'pack', label: 'Skill 管理' })
    links.push({ to: '/models', name: 'models', icon: 'model', label: '模型管理' })
    links.push({ to: '/usage', name: 'usage', icon: 'usage', label: 'Token 消耗' })
    links.push({ to: '/audit', name: 'audit', icon: 'ops', label: '审计日志' })
    links.push({ to: '/ops', name: 'ops', icon: 'ops', label: '运维看板' })
  }
  return links
})

const groups = computed(() => [
  { title: '业务管理', items: ['chatbots', 'users', 'admin-data-permissions', 'branding'] },
  { title: '运行管理', items: ['admin-history', 'admin-trajectory', 'admin-eval-batches', 'audit', 'ops', 'usage'] },
  { title: '知识与数据', items: ['admin-knowledge', 'admin-semantic', 'review', 'data-sources'] },
  { title: '问数配置', items: ['agents', 'tools', 'lab-connection', 'skill-packs', 'models'] },
].map(group => ({ title: group.title, links: group.items.map(name => adminLinks.value.find(link => link.name === name)).filter(Boolean) })).filter(group => group.links.length))

watch(() => [store.token, store.chatbotId, route.name], () => { historyMode.value = '' })

let dayTimer
let mounted = false
function scheduleDayRefresh() {
  clearTimeout(dayTimer)
  if (!mounted || props.management || !store.token || !store.chatbotId || document.hidden) return
  const next = parseInstant(store.sidebarRefreshAt).getTime()
  if (Number.isFinite(next)) dayTimer = setTimeout(refreshDay, Math.max(0, next - Date.now()) + 100)
}
async function refreshDay() {
  if (props.management || !store.token || document.hidden) return
  try { await loadSessions() }
  catch { if (mounted) dayTimer = setTimeout(scheduleDayRefresh, 60_000) }
}
watch(() => [store.sidebarRefreshAt, store.chatbotId, store.token, props.management], scheduleDayRefresh)
onMounted(() => {
  mounted = true
  scheduleDayRefresh()
  document.addEventListener('visibilitychange', scheduleDayRefresh)
})
onBeforeUnmount(() => {
  mounted = false
  clearTimeout(dayTimer)
  document.removeEventListener('visibilitychange', scheduleDayRefresh)
})

async function selectSession(id) {
  try { await openSession(id) }
  catch (error) { showToast('会话加载失败：' + error.message) }
}
</script>

<template>
  <aside class="side product-sidebar" :aria-label="management ? '管理导航' : '历史对话'">
    <template v-if="management">
      <h2 class="rail-heading">管理</h2>
      <nav class="rail-items" aria-label="管理菜单">
        <section v-for="group in groups" :key="group.title" class="management-nav-group"><h3>{{ group.title }}</h3>
        <router-link v-for="item in group.links" :key="item.name" :to="item.to" :title="item.label" :aria-label="item.label" :class="{ on: route.name === item.name }">
          <NavIcon :name="item.icon" /><span>{{ item.label }}</span>
          <small v-if="item.name === 'review' && store.reviewPending">{{ store.reviewPending }}</small>
        </router-link>
        </section>
      </nav>
    </template>
    <template v-else>
      <nav class="product-links" aria-label="业务功能">
        <router-link to="/chat" :class="{ on: route.name === 'chat' }"><NavIcon name="chat" /><span>智能问数</span></router-link>
        <router-link to="/insights" :class="{ on: route.name === 'insights' }"><NavIcon name="grid" /><span>IMS 数据洞察</span></router-link>
      </nav>
      <template v-if="route.name === 'chat'">
        <button class="start-chat" type="button" title="新对话" aria-label="新对话" :disabled="!store.token || !store.chatbotId" @click="newChat"><NavIcon name="plus" /><span>新对话</span></button>
        <div class="history-heading"><h2>历史对话</h2><div class="history-actions">
        <button type="button" :disabled="!store.token || !store.chatbotId" aria-label="查看收藏的会话" title="收藏的会话" @click="historyMode = 'favorites'"><NavIcon name="star" /><span>收藏</span></button>
        <button type="button" class="all-questions" :disabled="!store.token || !store.chatbotId" aria-label="查看全部历史对话" @click="historyMode = 'questions'">全部</button>
        <button type="button" class="mobile-history" :disabled="!store.token || !store.chatbotId" aria-label="查看历史对话" title="历史对话" @click="historyMode = 'recent'"><NavIcon name="history" /></button>
      </div></div>
        <RecentSessions class="desktop-history" @open="selectSession" />
      </template>
    </template>
  </aside>
  <Teleport to="body"><QuestionHistoryModal v-if="historyMode" :initial-mode="historyMode" @close="historyMode = ''" /></Teleport>
</template>

<style scoped>
.product-sidebar { flex: 0 0 clamp(202px, 17vw, 265px); padding: 22px 14px; border-right: 1px solid #e8e5e7; background: #faf9fa; min-width: 0; backdrop-filter: none; }
.product-links { display: grid; gap: 3px; margin-bottom: 18px; }
.product-links a { display: flex; align-items: center; gap: 10px; min-height: 38px; padding: 8px 10px; border-radius: 7px; color: var(--ink-2); text-decoration: none; font-size: 13px; }
.product-links a:hover { background: #f1edef; color: var(--ink); }
.product-links a.on { background: var(--accent-soft); color: var(--accent-dark); }
.product-links svg { width: 17px; height: 17px; }
.start-chat { display: flex; gap: 9px; width: 100%; min-height: 40px; align-items: center; justify-content: center; background: var(--accent); color: #fff; border: 0; border-radius: 9px; font-weight: 600; font-size: 13px; }
.start-chat:hover { background: var(--accent-dark); }
.start-chat svg, .rail-items svg { width: 17px; height: 17px; flex: none; }
.rail-heading, .history-heading h2 { font-size: 13px; font-weight: 650; letter-spacing: .02em; }
.rail-heading { margin: 0 10px 12px; }
.history-heading { display: flex; align-items: center; justify-content: space-between; margin: 23px 6px 8px 10px; }
.history-heading button { border: 0; background: transparent; color: var(--ink-2); font-size: 11px; padding: 5px; border-radius: 5px; }
.history-heading button:hover { color: var(--accent); }
.history-actions { display:flex; align-items:center; gap:3px; }
.history-actions button { display:inline-flex; align-items:center; justify-content:center; gap:3px; }
.history-actions button svg { width:14px; height:14px; }
.history-actions .mobile-history { display:none; }
.rail-items { display: flex; flex-direction: column; gap: 3px; overflow: auto; min-height: 0; scrollbar-width: thin; }
.rail-items a, .rail-items button { display: flex; gap: 10px; align-items: center; width: 100%; min-height: 38px; padding: 8px 10px; background: transparent; border: none; border-radius: 7px; color: var(--ink-2); text-align: left; text-decoration: none; font-size: 13px; }
.rail-items a:hover, .rail-items button:hover { background: #f1edef; color: var(--ink); }
.rail-items .on { background: var(--accent-soft); color: var(--accent-dark); }
.rail-items span { min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.rail-items i { width: 6px; height: 6px; flex: none; border-radius: 50%; background: var(--accent); margin-left: auto; }
.rail-items small { margin-left: auto; color: var(--accent); }
.rail-empty { margin: 4px 10px; color: var(--ink-3); font-size: 12px; }
@media (max-width: 760px) {
  .product-sidebar { flex-basis: 47px; padding: 12px 4px; }
  .product-sidebar .start-chat { min-height: 35px; }
  .start-chat span, .rail-heading, .history-heading h2, .history-heading span, .rail-items span, .rail-items small, .rail-empty, .history-list { display: none; }
  .history-heading { margin: 10px 0; justify-content: center; }
  .history-actions { flex-direction:column; }
  .desktop-history,.history-actions .all-questions { display:none; }
  .history-actions .mobile-history { display:grid; }
  .history-heading button { display: grid; place-items: center; width: 37px; height: 37px; }
  .history-heading button svg { display: block; width: 19px; height: 19px; }
  .rail-items a { justify-content: center; padding-inline: 0; }
}
</style>
