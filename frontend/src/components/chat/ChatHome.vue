<script setup>
import { computed } from 'vue'
import { currentChatbot } from '../../store.js'

const chatbot = computed(currentChatbot)
const heroTitle = computed(() => (
  chatbot.value?.category === 'behavior'
    ? '看清用户行为，让增长有迹可循'
    : '让每个业务问题，都有数据依据'
))
const modeHint = computed(() => (
  chatbot.value?.category === 'behavior'
    ? '围绕访问、活跃、转化与复访，理解用户路径，发现增长机会'
    : '输入您的业务问题，智能问数将基于可追溯的数据为您解答'
))
</script>

<template>
  <section class="chat-home" aria-label="智能问数首页">
    <header class="home-hero">
      <div class="enterprise-hero-title"><h1>{{ heroTitle }}</h1></div>
      <p class="hero-sub">{{ modeHint }}</p>
    </header>
  </section>
</template>

<style scoped>
.chat-home {
  box-sizing: border-box;
  display: flex;
  flex: 1;
  flex-direction: column;
  justify-content: center;
  margin: 0 auto;
  max-width: 1100px;
  padding: 26px 44px 32px;
  width: 100%;
}
.chat-home *,
.chat-home *::before,
.chat-home *::after { box-sizing: border-box; }
.home-hero {
  align-items: center;
  display: flex;
  flex-direction: column;
  padding: 28px 0 18px;
  text-align: center;
}
.enterprise-hero-title { display: flex; align-items: center; gap: 16px; }
.enterprise-hero-title h1 {
  color: var(--ink);
  font-family: var(--display-font);
  font-size: clamp(24px, 2.6vw, 34px);
  font-weight: 650;
  letter-spacing: -1.4px;
  line-height: 1.45;
  margin: 0;
}
.hero-sub {
  color: var(--ink-2);
  font-size: 13px;
  line-height: 1.8;
  margin: 14px 0 0;
  max-width: 620px;
}
@media (max-width: 1000px) { .chat-home { padding: 20px 28px; } }
@media (max-width: 700px) {
  .chat-home { padding: 14px 18px; }
  .home-hero { padding-top: 15px; }
  .enterprise-hero-title h1 { font-size: 24px; letter-spacing: -.7px; }
}
</style>
