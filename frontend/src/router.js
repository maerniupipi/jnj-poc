import { createRouter, createWebHashHistory } from 'vue-router'
import ChatView from './views/ChatView.vue'
import KnowledgeView from './views/KnowledgeView.vue'
import SemanticLayerView from './views/SemanticLayerView.vue'
import ReviewView from './views/ReviewView.vue'
import TraceView from './views/TraceView.vue'
import AdminHistoryView from './views/AdminHistoryView.vue'
import DataSourcesView from './views/DataSourcesView.vue'
import ModelsView from './views/ModelsView.vue'
import ToolsView from './views/ToolsView.vue'
import LabConnectionView from './views/LabConnectionView.vue'
import AgentsView from './views/AgentsView.vue'
import SkillPacksView from './views/SkillPacksView.vue'
import BrandingView from './views/BrandingView.vue'
import UsersView from './views/UsersView.vue'
import DataPermissionView from './views/DataPermissionView.vue'
import UsageView from './views/UsageView.vue'
import AuditView from './views/AuditView.vue'
import OpsBoardView from './views/OpsBoardView.vue'
import ChatbotsView from './views/ChatbotsView.vue'
import WorkspaceView from './views/WorkspaceView.vue'
import AdminEvalView from './views/AdminEvalView.vue'
import InsightsView from './views/InsightsView.vue'
import { setAuthNavigationHandler, showToast, store } from './store.js'

export const router = createRouter({
  history: createWebHashHistory(),
  routes: [
    { path: '/login', name: 'login', component: () => import('./views/LoginView.vue') },
    { path: '/workspace', name: 'workspace', component: WorkspaceView, meta: { requiresAuth: true, standalone: true } },
    { path: '/workspace/system/:systemId', name: 'workspace-system-board', component: WorkspaceView, meta: { requiresAuth: true, standalone: true } },
    { path: '/workspace/:id', name: 'workspace-board', component: WorkspaceView, meta: { requiresAuth: true, standalone: true } },
    { path: '/chatbots', name: 'chatbots', component: ChatbotsView, meta: { requiresAuth: true, roles: ['admin'] } },
    { path: '/', redirect: '/workspace' },
    { path: '/chat', name: 'chat', component: ChatView, meta: { requiresAuth: true } },
    { path: '/insights', name: 'insights', component: InsightsView, meta: { requiresAuth: true } },
    { path: '/knowledge', name: 'knowledge', component: KnowledgeView, meta: { requiresAuth: true, standalone: true } },
    { path: '/admin/knowledge', name: 'admin-knowledge', component: KnowledgeView, meta: { requiresAuth: true, standalone: true, roles: ['admin', 'knowledge_reviewer'] } },
    { path: '/admin/semantic', name: 'admin-semantic', component: SemanticLayerView, meta: { requiresAuth: true, standalone: true, roles: ['admin', 'knowledge_reviewer'] } },
    { path: '/admin/history', name: 'admin-history', component: AdminHistoryView, meta: { requiresAuth: true, standalone: true, roles: ['admin'] } },
    { path: '/admin/trajectory', name: 'admin-trajectory', component: AdminHistoryView, meta: { requiresAuth: true, standalone: true, roles: ['admin'] } },
    { path: '/admin/eval-batches', name: 'admin-eval-batches', component: AdminEvalView, meta: { requiresAuth: true, standalone: true, roles: ['admin'] } },
    { path: '/trace', name: 'trace', component: TraceView, meta: { requiresAuth: true } },
    { path: '/review', name: 'review', component: ReviewView, meta: { requiresAuth: true, roles: ['admin', 'knowledge_reviewer'] } },
    { path: '/data-sources', name: 'data-sources', component: DataSourcesView, meta: { requiresAuth: true, roles: ['admin', 'data_source_admin'] } },
    { path: '/models', name: 'models', component: ModelsView, meta: { requiresAuth: true, roles: ['admin'] } },
    { path: '/tools', name: 'tools', component: ToolsView, meta: { requiresAuth: true, roles: ['admin'] } },
    { path: '/lab-connection', name: 'lab-connection', component: LabConnectionView, meta: { requiresAuth: true, roles: ['admin'] } },
    { path: '/agents', name: 'agents', component: AgentsView, meta: { requiresAuth: true, roles: ['admin'] } },
    { path: '/my-skills', name: 'my-skills', component: SkillPacksView, meta: { requiresAuth: true, standalone: true } },
    { path: '/memory', name: 'memory', component: () => import('./views/MemoryView.vue'), meta: { requiresAuth: true, standalone: true } },
    { path: '/skill-packs', name: 'skill-packs', component: SkillPacksView, meta: { requiresAuth: true, roles: ['admin'] } },
    { path: '/branding', name: 'branding', component: BrandingView, meta: { requiresAuth: true, roles: ['admin'] } },
    { path: '/users', name: 'users', component: UsersView, meta: { requiresAuth: true, roles: ['admin'] } },
    { path: '/admin/data-permissions', name: 'admin-data-permissions', component: DataPermissionView, meta: { requiresAuth: true, roles: ['admin'] } },
    { path: '/usage', name: 'usage', component: UsageView, meta: { requiresAuth: true, roles: ['admin'] } },
    { path: '/audit', name: 'audit', component: AuditView, meta: { requiresAuth: true, roles: ['admin'] } },
    { path: '/ops', name: 'ops', component: OpsBoardView, meta: { requiresAuth: true, roles: ['admin'] } },
    { path: '/:pathMatch(.*)*', redirect: '/' },
  ],
})

function afterLogin(next) {
  if (typeof next === 'string' && next.startsWith('/') && !next.startsWith('//') && !next.includes('\\')) {
    const target = router.resolve(next)
    if (target.meta.requiresAuth) return next
  }
  return { name: 'workspace' }
}

router.beforeEach((to) => {
  if (to.name === 'login') return store.token ? afterLogin(to.query.next) : true
  if (to.meta.requiresAuth && !store.token) {
    return {
      name: 'login',
      query: {
        next: to.name === 'chat' ? to.query.next : to.fullPath,
        chatbot: store.pendingChatbotId || undefined,
      },
      replace: true,
    }
  }
  if (to.meta.roles?.length && !to.meta.roles.includes(store.user?.role)) {
    showToast('当前账号没有访问该页面的权限')
    return { name: 'chat' }
  }
  if (to.meta.standalone && store.token) store.chatbotChooserOpen = false
  return true
})

setAuthNavigationHandler((event) => {
  const current = router.currentRoute.value
  if (event === 'authenticated') {
    return router.replace(afterLogin(current.query.next))
  }
  if (current.name === 'login') return
  return router.replace({
    name: 'login',
    query: {
      next: event === 'login' && current.meta.requiresAuth && current.name !== 'chat' ? current.fullPath : undefined,
      chatbot: store.pendingChatbotId || undefined,
    },
  })
})
