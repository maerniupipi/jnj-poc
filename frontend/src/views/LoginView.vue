<script setup>
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { api } from '../api/backend.js'
import NavIcon from '../components/NavIcon.vue'
import { login, loginWithSso, store } from '../store.js'

const SSO_MESSAGES = {
  unconfigured: '当前环境尚未启用企业 SSO。',
  unavailable: '企业 SSO 暂不可用，请稍后重试。',
  denied: '此企业账号尚未开通平台访问权限。',
  failed: '企业登录未完成，请重试。',
}

const route = useRoute()
const router = useRouter()
const ssoReturnParams = new URLSearchParams(window.location.search)
const originalTitle = document.title
const official = computed(() => store.branding?.logo_kind !== 'upload' &&
  (!store.branding?.logo_preset_id || store.branding.logo_preset_id === 'jj-medtech'))
const productName = computed(() => store.branding?.company_intro || 'Intelligent AskBI')
const chatbotId = computed(() => (
  typeof route.query.chatbot === 'string' ? route.query.chatbot : ssoReturnParams.get('chatbot') || ''
))
const botName = computed(() => store.chatbots.find(bot => bot.id === chatbotId.value)?.name)
const username = ref('')
const password = ref('')
const passwordVisible = ref(false)
const pending = ref('')
const accountError = ref('')
const ssoStatus = ref('checking')
const ssoError = ref('')
const ssoMessage = computed(() => ssoError.value || SSO_MESSAGES[ssoStatus.value] || '')

onMounted(async () => {
  document.title = `登录 · ${productName.value}`
  if (ssoReturnParams.get('nameid')) {
    pending.value = 'sso'
    try {
      await loginWithSso(chatbotId.value)
      const next = ssoReturnParams.get('next')
      if (next?.startsWith('/') && !next.startsWith('//')) await router.replace(next)
      return
    } catch {
      ssoError.value = SSO_MESSAGES.failed
    } finally {
      pending.value = ''
    }
  }
  const { sso, ...query } = route.query

  if (sso === 'complete') {
    pending.value = 'sso'
    try {
      await loginWithSso(chatbotId.value)
      return
    } catch {
      ssoError.value = SSO_MESSAGES.failed
    } finally {
      pending.value = ''
    }
  } else if (typeof sso === 'string' && Object.hasOwn(SSO_MESSAGES, sso)) {
    ssoError.value = SSO_MESSAGES[sso]
  }

  if (sso !== undefined) await router.replace({ name: 'login', query })

  try {
    const status = await api.ssoStatus()
    const startOrigin = new URL(api.ssoStartUrl(), window.location.href).origin
    if (status?.enabled === false) ssoStatus.value = 'unconfigured'
    else if (status?.enabled === true && status.origin === window.location.origin && startOrigin === status.origin) {
      ssoStatus.value = 'ready'
    } else ssoStatus.value = 'unavailable'
  } catch {
    ssoStatus.value = 'unavailable'
  }
})

onBeforeUnmount(() => { document.title = originalTitle })

function startSso() {
  const next = typeof route.query.next === 'string' ? route.query.next : ''
  window.location.assign(api.ssoStartUrl({ next, chatbot: chatbotId.value }))
}

async function submitPassword() {
  if (pending.value || !username.value.trim() || !password.value) return
  pending.value = 'password'
  accountError.value = ''
  try {
    await login(username.value, password.value, chatbotId.value)
  } catch (error) {
    accountError.value = error.status === 401 ? '账号或密码不正确。' : '登录暂时失败，请稍后重试。'
  } finally {
    password.value = ''
    passwordVisible.value = false
    pending.value = ''
  }
}
</script>

<template>
  <div class="login-page">
    <header class="login-brand">
      <img
        class="brand-logo"
        :class="{ official }"
        :src="official ? '/brand/jj-medtech-logo.png' : store.branding.logo_url"
        :alt="official ? 'J&J' : store.branding.character_name"
      />
      <p class="brand-name">{{ productName }}</p>
    </header>

    <main class="login-panel" aria-labelledby="login-title">
      <div class="login-content">
        <header class="login-heading">
          <h1 id="login-title">登录平台</h1>
          <p v-if="botName">登录后进入「{{ botName }}」</p>
        </header>

        <button
          type="button" class="sso-submit" :disabled="ssoStatus !== 'ready' || Boolean(pending)"
          :aria-busy="pending === 'sso'" :aria-describedby="ssoMessage ? 'sso-message' : undefined"
          @click="startSso"
        >
          <NavIcon name="tool" />
          <span>{{ pending === 'sso' ? '正在完成企业登录…' : '企业 SSO 登录' }}</span>
          <NavIcon name="chevron" class="login-chevron" />
        </button>
        <p v-if="ssoMessage" id="sso-message" class="sso-message" role="status">{{ ssoMessage }}</p>

        <details class="account-login" :open="Boolean(ssoMessage)">
          <summary id="account-login-title">
            <NavIcon name="users" />
            <span>使用账号密码登录</span>
            <NavIcon name="chevron" class="login-chevron" />
          </summary>
          <form method="post" aria-labelledby="account-login-title" :aria-busy="pending === 'password'" @submit.prevent="submitPassword">
            <div class="login-field">
              <label for="login-username">账号</label>
              <input
                id="login-username" v-model="username" name="username" autocomplete="username"
                autocapitalize="none" spellcheck="false" placeholder="输入账号" required maxlength="64"
                :readonly="Boolean(pending)"
              />
            </div>
            <div class="login-field">
              <label for="login-password">密码</label>
              <div class="password-field">
                <input
                  id="login-password" v-model="password" name="password" autocomplete="current-password"
                  :type="passwordVisible ? 'text' : 'password'" placeholder="输入密码"
                  required minlength="8" maxlength="1024" :readonly="Boolean(pending)"
                />
                <button
                  class="password-toggle" type="button" :aria-label="passwordVisible ? '隐藏密码' : '显示密码'"
                  :disabled="Boolean(pending)" @click="passwordVisible = !passwordVisible"
                >{{ passwordVisible ? '隐藏' : '显示' }}</button>
              </div>
            </div>
            <p v-if="accountError" class="login-error" role="alert">{{ accountError }}</p>
            <button
              class="account-submit" :class="{ primary: ssoStatus === 'unconfigured' || ssoStatus === 'unavailable' }"
              type="submit" :disabled="Boolean(pending)"
            >
              {{ pending === 'password' ? '正在登录…' : '账号登录' }}
            </button>
          </form>
        </details>
      </div>
    </main>
  </div>
</template>

<style scoped>
.login-page {
  --login-red: #a61936;
  --login-red-hover: #82132a;
  --login-red-soft: #fcf3f5;
  --login-muted: #6d6268;
  --login-border: #d8cdd1;

  display: grid;
  grid-template-columns: minmax(0, 47fr) minmax(0, 53fr);
  min-height: 100vh;
  min-height: 100svh;
  padding: clamp(12px, 1.65vw, 28px);
  color: #242025;
  background: #fdfcfa;
}
.login-brand {
  position: relative;
  isolation: isolate;
  overflow: hidden;
  display: flex;
  flex-direction: column;
  align-items: flex-start;
  justify-content: space-between;
  gap: 46px;
  padding: clamp(28px, 4.2vw, 76px);
  border-radius: 16px;
  color: #fff;
  background: var(--login-red);
}
.login-brand::before,
.login-brand::after {
  position: absolute;
  inset: 0;
  content: '';
}
.login-brand::before {
  z-index: -2;
  background: url('/brand/pharma-lab.webp') center / cover no-repeat;
  filter: grayscale(1);
}
.login-brand::after {
  z-index: -1;
  background: linear-gradient(
    180deg,
    color-mix(in srgb, var(--login-red-hover) 56%, transparent),
    transparent 32% 53%,
    var(--login-red)
  );
}
.brand-logo {
  width: clamp(112px, 13vw, 150px);
  max-height: 56px;
  object-fit: contain;
  object-position: left center;
}
.brand-logo.official { filter: brightness(0) invert(1); }
.brand-name {
  max-width: 7em;
  font-size: clamp(36px, 4.25vw, 64px);
  font-weight: 640;
  line-height: 1.2;
  letter-spacing: -.04em;
  text-wrap: balance;
  overflow-wrap: anywhere;
}
.login-panel {
  display: flex;
  justify-content: center;
  align-items: flex-start;
  padding: clamp(56px, 26svh, 244px) clamp(26px, 5.25vw, 80px) 52px;
}
.login-content { width: min(100%, 408px); }
.login-heading { margin-bottom: 28px; }
.login-heading h1 {
  font-size: clamp(32px, 3.4vw, 46px);
  font-weight: 680;
  line-height: 1.16;
  letter-spacing: -.05em;
}
.login-heading p { margin-top: 9px; color: var(--login-muted); overflow-wrap: anywhere; }
.sso-submit, .account-login summary {
  display: flex;
  align-items: center;
  gap: 12px;
  min-height: 54px;
  width: 100%;
  padding: 12px 16px;
  text-align: left;
  font-weight: 600;
}
.sso-submit {
  border: 1px solid transparent;
  border-radius: 10px;
  color: #fff;
  background: var(--login-red);
  box-shadow: 0 8px 18px color-mix(in srgb, var(--login-red-hover) 14%, transparent);
  font-size: 15px;
}
.sso-submit:hover:not(:disabled) { background: var(--login-red-hover); }
.sso-submit:disabled {
  border-color: var(--login-border);
  color: var(--login-muted);
  background: var(--login-red-soft);
  box-shadow: none;
  opacity: 1;
}
.sso-submit[aria-busy="true"] { cursor: progress; }
.login-chevron { margin-left: auto; width: 16px; height: 16px; flex-basis: 16px; }
.sso-message { margin: 9px 2px 0; color: var(--login-muted); font-size: 13px; }
.account-login {
  margin-top: 20px;
  border: 1px solid var(--login-border);
  border-radius: 10px;
  background: #fff;
}
.account-login summary {
  min-height: 52px;
  margin: 0;
  list-style: none;
  cursor: pointer;
  border-radius: 9px;
  color: var(--login-muted);
  font-size: 14px;
}
.account-login summary::-webkit-details-marker { display: none; }
.account-login summary:hover { color: var(--login-red); background: var(--login-red-soft); }
.account-login[open] summary .login-chevron { transform: rotate(90deg); }
.account-login form { display: grid; gap: 14px; padding: 6px 16px 16px; }
.login-field { display: grid; gap: 6px; min-width: 0; }
.login-field label { font-weight: 600; }
.login-field input {
  width: 100%;
  min-height: 44px;
  padding: 8px 12px;
  border: 1px solid var(--login-border);
  border-radius: 7px;
  background: #fff;
  font-size: 16px;
}
.login-field input::placeholder { color: #796d73; }
.login-field input:focus { border-color: var(--login-red); }
.login-page :is(input, button, summary):focus-visible { outline: 2px solid var(--login-red); outline-offset: 2px; }
.password-field { position: relative; }
.password-field input { padding-right: 65px; }
.password-toggle {
  position: absolute;
  inset: 4px 4px 4px auto;
  padding: 0 10px;
  border: 0;
  border-radius: 5px;
  color: var(--login-muted);
  background: transparent;
  font-size: 13px;
}
.password-toggle:hover:not(:disabled) { color: var(--login-red); background: var(--login-red-soft); }
.account-submit {
  min-height: 44px;
  border: 1px solid var(--login-border);
  border-radius: 7px;
  padding: 9px 16px;
  color: var(--login-red-hover);
  background: var(--login-red-soft);
  font-weight: 650;
}
.account-submit:hover:not(:disabled) { border-color: var(--login-red); }
.account-submit.primary { border-color: transparent; color: #fff; background: var(--login-red); }
.account-submit.primary:hover:not(:disabled) { background: var(--login-red-hover); }
.login-error { color: var(--login-red); font-size: 13px; }

@media (max-width: 760px) {
  .login-page { grid-template-columns: minmax(0, 1fr); grid-template-rows: auto 1fr; }
  .login-brand {
    min-height: 170px;
    gap: 22px;
    padding: 19px 22px;
    border-radius: 12px;
  }
  .login-brand::before { background-position: center 43%; }
  .login-brand::after {
    background: linear-gradient(
      90deg,
      var(--login-red),
      color-mix(in srgb, var(--login-red-hover) 72%, transparent) 46%,
      transparent 88%
    );
  }
  .brand-logo { width: 106px; max-height: 40px; }
  .brand-name { font-size: 25px; }
  .login-panel { padding: 35px 10px 36px; }
  .login-heading { margin-bottom: 22px; }
}
</style>
