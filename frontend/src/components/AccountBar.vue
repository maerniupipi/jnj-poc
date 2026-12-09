<script setup>
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useRoute } from 'vue-router'
import { api } from '../api/backend.js'
import { logout, openLogin, store } from '../store.js'
import NavIcon from './NavIcon.vue'

const route = useRoute()
const quota = ref(null), error = ref(''), menu = ref(false), area = ref(null), trigger = ref(null)
let epoch = 0, timer
const name = computed(() => store.user?.display_name || store.user?.username || '登录')
const official = computed(() => store.branding?.logo_kind !== 'upload' && (!store.branding?.logo_preset_id || store.branding.logo_preset_id === 'jj-medtech'))
const percent = computed(() => quota.value?.limit ? Math.min(100, 100 * quota.value.used / quota.value.limit) : 0)
const number = n => Number(n).toLocaleString('zh-CN')
const quotaLabel = computed(() => quota.value ? '本月 Token 已用 ' + number(quota.value.used) + ' / ' + number(quota.value.limit) : error.value)

async function refresh() {
  const seq = ++epoch
  if (!store.token) { quota.value = null; error.value = ''; return }
  try {
    const result = await api.myQuota()
    if (seq === epoch) { quota.value = result; error.value = '' }
  } catch {
    if (seq === epoch) error.value = '额度暂时不可用'
  }
}
function outside(event) { if (!area.value?.contains(event.target)) menu.value = false }
function escape(event) {
  if (event.key === 'Escape' && menu.value) { menu.value = false; trigger.value?.focus() }
}
watch(() => store.user?.id, () => { quota.value = null; menu.value = false; refresh() }, { immediate: true })
watch(() => store.busy, busy => { if (!busy) refresh() })
watch(() => route.fullPath, () => { menu.value = false })
onMounted(() => {
  timer = setInterval(refresh, 30000)
  document.addEventListener('pointerdown', outside)
  document.addEventListener('keydown', escape)
  window.addEventListener('quota-updated', refresh)
})
onBeforeUnmount(() => {
  clearInterval(timer)
  document.removeEventListener('pointerdown', outside)
  document.removeEventListener('keydown', escape)
  window.removeEventListener('quota-updated', refresh)
})
</script>

<template>
  <header class="product-header">
    <div class="masthead">
      <router-link to="/workspace" class="identity" aria-label="看板首页">
        <span class="lockup" :class="{ official }">
          <img :src="official ? '/brand/jj-medtech-logo.png' : store.branding.logo_url" :alt="official ? 'J&J' : store.branding.character_name" />
          <span v-if="official" lang="en" class="signature">Creating Possible</span>
        </span>
        <span class="product-name">{{ store.branding?.company_intro || 'Intelligent AskBI' }}</span>
      </router-link>
      <div class="account-area">
        <router-link v-if="store.user?.role === 'admin'" to="/chatbots" class="gear" :class="{ selected: route.meta.roles?.length }" aria-label="管理" title="管理"><NavIcon name="admin" /></router-link>
        <div ref="area" class="account-wrap">
          <button ref="trigger" class="account-trigger" type="button" :aria-expanded="menu" :title="quotaLabel || name" @click="store.token ? menu = !menu : openLogin()">
            <span class="ring" :style="{ '--usage': percent + '%' }"><span>{{ name.slice(0, 1) }}</span></span>
            <span class="account-name">{{ name }}</span><NavIcon name="chevron" class="account-caret" />
          </button>
          <div v-if="menu" class="profile-menu">
            <b>{{ store.user?.username }}</b>
            <span>{{ quotaLabel || '正在读取额度' }}</span>
            <button type="button" @click="menu = false; store.memoryOpen = true"><NavIcon name="memory" />我的记忆</button>
            <button type="button" @click="menu = false; $router.push('/my-skills')"><NavIcon name="pack" />我的 Skill</button>
            <button type="button" @click="menu = false; logout()"><NavIcon name="logout" />退出登录</button>
          </div>
        </div>
      </div>
    </div>
    <nav class="product-nav" aria-label="首页导航">
      <router-link to="/workspace" :class="{ active: route.path.startsWith('/workspace') }"><NavIcon name="grid" />看板</router-link>
      <router-link to="/chat" :class="{ active: route.name === 'chat' }"><NavIcon name="chat" />智能问数</router-link>
    </nav>
  </header>
</template>

<style scoped>
.product-header { flex: none; position: relative; z-index: 30; background: #fff; }
.masthead { height: 76px; padding: 0 clamp(16px, 2.8vw, 52px); display: flex; align-items: center; justify-content: space-between; gap: 16px; color: #fff; background: linear-gradient(100deg, #f32a0c, #eb1700 54%, #c31300); }
.identity, .account-area, .account-trigger { display: flex; align-items: center; }
.identity { gap: 22px; text-decoration: none; color: inherit; min-width: 0; }
.lockup { display: flex; flex-direction: column; align-items: flex-end; flex: none; }
.lockup img { height: 39px; max-width: 150px; object-fit: contain; }
.lockup.official img { width: 119px; height: auto; filter: brightness(0) invert(1); }
.signature { margin-top: -2px; font-size: 9px; line-height: 1; font-weight: 700; letter-spacing: .025em; }
.product-name { border-left: 1px solid #ffffff55; padding-left: 21px; font-size: 15px; font-weight: 550; letter-spacing: .06em; overflow: hidden; white-space: nowrap; text-overflow: ellipsis; }
.account-area { gap: 16px; }
.gear, .account-trigger { color: white; border: 0; background: transparent; }
.gear { width: 37px; height: 37px; display: grid; place-items: center; border-radius: 8px; }
.gear:hover, .gear.selected, .account-trigger:hover { background: #ffffff1f; }
.gear svg { width: 20px; height: 20px; }
.account-wrap { position: relative; }
.account-trigger { gap: 9px; border-radius: 20px; padding: 4px 7px 4px 4px; font-size: 13px; font-weight: 600; }
.account-name { max-width: 16ch; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.account-caret { width: 12px; height: 12px; transform: rotate(90deg); }
.ring { height: 33px; width: 33px; display: grid; place-items: center; border-radius: 50%; background: conic-gradient(white var(--usage), #ffffff55 0); }
.ring > span { width: 27px; height: 27px; border: 2px solid #b31200; border-radius: 50%; display: grid; place-items: center; background: #fff8f7; color: var(--accent-dark); font-size: 12px; }
.profile-menu { position: absolute; z-index: 3; top: calc(100% + 9px); right: 0; width: max-content; max-width: 88vw; color: var(--ink); display: grid; gap: 7px; background: white; border: 1px solid var(--line); border-radius: 12px; padding: 15px 18px 10px; box-shadow: var(--shadow-lg); }
.profile-menu span { color: var(--ink-2); font-size: 12px; }
.profile-menu button { display: flex; align-items: center; gap: 8px; margin-top: 4px; padding: 9px 0 1px; border: none; border-top: 1px solid var(--line); background: white; text-align: left; font-size: 13px; }
.profile-menu svg { width: 15px; height: 15px; }
.product-nav { display: flex; justify-content: center; gap: 25px; height: 46px; border-bottom: 1px solid #e6e3e5; }
.product-nav a { display: flex; align-items: center; justify-content: center; gap: 8px; min-width: 85px; padding-inline: 10px; color: var(--ink-2); text-decoration: none; font-size: 14px; font-weight: 600; border-bottom: 3px solid transparent; }
.product-nav a.active { border-color: var(--accent); color: var(--accent); }
.product-nav a:hover { color: var(--accent-dark); }
.product-nav svg { width: 17px; height: 17px; }
.masthead :is(a, button):focus-visible { outline-color: white; }
.profile-menu button:focus-visible { outline-color: var(--accent); }
@media (max-width: 650px) {
  .masthead { height: 63px; padding-inline: 14px; }
  .product-name { display: none; }
  .lockup.official img { width: 101px; }
  .signature { font-size: 8px; }
  .account-area { gap: 5px; }
  .product-nav { height: 42px; gap: 16px; }
  .account-name { max-width: 8ch; }
}
</style>
