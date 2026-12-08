<script setup>
import NavIcon from '../NavIcon.vue'

defineProps({
  to: { type: [String, Object], required: true },
  name: { type: String, required: true },
  description: { type: String, default: '' },
  caption: { type: String, default: '' },
  artwork: { type: String, required: true },
  system: Boolean,
})
</script>

<template>
  <router-link class="board-card" :class="{ 'board-card-system': system }" :to="to">
    <img class="board-card-art" :src="artwork" alt="" decoding="async" :loading="system ? 'eager' : 'lazy'" />
    <div class="board-card-copy">
      <strong>{{ name }}</strong>
      <p v-if="description" class="board-card-description">{{ description }}</p>
      <small v-if="caption">{{ caption }}</small>
    </div>
    <span class="board-card-arrow" aria-hidden="true"><NavIcon name="chevron" /></span>
  </router-link>
</template>

<style scoped>
.board-card {
  position: relative;
  display: grid;
  grid-template-columns: minmax(0, 1fr) auto;
  align-items: center;
  gap: 12px;
  min-width: 0;
  min-height: 120px;
  padding: 16px clamp(16px, 2.1vw, 26px);
  overflow: hidden;
  border: 1px solid var(--line-strong);
  border-radius: 14px;
  background: #fcfcfd;
  color: var(--ink);
  text-decoration: none;
  box-shadow: 0 2px 6px #24263008;
  transition: border-color .18s ease, box-shadow .18s ease;
}
.board-card-system { min-height: 172px; }
.board-card:hover {
  border-color: rgba(var(--accent-rgb), .32);
  box-shadow: 0 7px 21px #24263014;
}
.board-card:focus-visible {
  outline: 2px solid var(--accent);
  outline-offset: 3px;
}
.board-card-art {
  position: absolute;
  inset: 0 0 0 auto;
  width: 72%;
  height: 100%;
  object-fit: cover;
  object-position: 74% 58%;
  mask-image: linear-gradient(90deg, transparent, #000 44%);
  pointer-events: none;
  transition: transform .22s ease;
}
.board-card:hover .board-card-art { transform: scale(1.024); }
.board-card-copy, .board-card-arrow { position: relative; }
.board-card-copy {
  width: 61%;
  min-width: 0;
  overflow-wrap: anywhere;
}
.board-card-copy strong {
  display: block;
  font-size: 17px;
  font-weight: 650;
  line-height: 1.4;
}
.board-card-system .board-card-copy strong { font-size: clamp(19px, 1.6vw, 23px); }
.board-card-description, .board-card-copy small {
  display: block;
  margin-top: 5px;
  color: var(--ink-2);
  font-size: 13px;
  line-height: 1.5;
}
.board-card-description {
  display: -webkit-box;
  overflow: hidden;
  -webkit-box-orient: vertical;
  -webkit-line-clamp: 2;
}
.board-card-copy small { font-size: 11px; }
.board-card-arrow {
  display: grid;
  place-items: center;
  width: 30px;
  height: 30px;
  border: 1px solid var(--line);
  border-radius: 50%;
  background: #ffffffec;
  color: var(--ink-2);
  transition: background .18s ease, color .18s ease;
}
.board-card-arrow .nav-icon { width: 16px; height: 16px; }
.board-card:is(:hover, :focus-visible) .board-card-arrow { background: var(--accent-soft); color: var(--accent-dark); }
@media (max-width: 540px) {
  .board-card { gap: 8px; min-height: 104px; padding: 13px; }
  .board-card-system { min-height: 130px; }
  .board-card-art { mask-image: linear-gradient(90deg, transparent, #000 53%); }
  .board-card-copy { width: 72%; }
  .board-card-description { font-size: 12px; }
  .board-card-arrow { width: 27px; height: 27px; }
}
@media (prefers-reduced-motion: reduce) {
  .board-card, .board-card-art, .board-card-arrow { transition: none; }
  .board-card:hover .board-card-art { transform: none; }
}
</style>
