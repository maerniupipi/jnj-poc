<script setup>
import { onMounted, ref } from 'vue'
import { api } from '../api/backend.js'
import { showToast } from '../store.js'
const endpoint = ref(''), token = ref(''), pairs = ref([]), configured = ref(false), busy = ref(false), error = ref('')
function apply(data) { endpoint.value = data.endpoint_url; pairs.value = data.pairs; configured.value = data.configured; token.value = '' }
onMounted(async () => { try { apply(await api.labPairs()) } catch (e) { error.value = e.message } })
function add() { pairs.value.push({ id:'', name:'', recall:'', sql:'' }) }
async function save() {
  busy.value=true; error.value=''
  try { apply(await api.saveLabPairs({ endpoint_url:endpoint.value, authorization:token.value || null, pairs:pairs.value })); showToast('子智能体配置已保存') }
  catch(e) { error.value=e.message } finally { busy.value=false }
}
</script>
<template><main class="pair-page"><header><div><h1>子智能体配置</h1><p>强生中国 AI 平台</p></div></header>
<form @submit.prevent="save">
  <section><h2>平台连接</h2><label>服务地址<input v-model.trim="endpoint" required type="url" /></label>
  <label>服务密钥<input v-model.trim="token" autocomplete="new-password" type="password" :placeholder="configured ? '已配置，留空可继续使用' : '输入服务密钥'" /></label></section>
  <section><div class="row"><h2>子智能体组合</h2><button type="button" @click="add">添加组合</button></div>
  <fieldset v-for="(pair,i) in pairs" :key="i"><legend>{{ pair.name || '新组合' }}</legend><div class="fields">
  <label>组合编号<input v-model.trim="pair.id" pattern="[a-zA-Z0-9_\-]{1,48}" required /></label><label>名称<input v-model.trim="pair.name" required /></label>
  <label>召回子智能体调用 ID<input v-model.trim="pair.recall" pattern="[a-zA-Z0-9]{10}" required /></label>
  <label>SQL 子智能体调用 ID<input v-model.trim="pair.sql" pattern="[a-zA-Z0-9]{10}" required /></label></div>
  <button type="button" v-if="pairs.length>1" @click="pairs.splice(i,1)">移除此组合</button></fieldset></section>
  <p v-if="error" role="alert">{{ error }}</p>
  <footer><button class="save" :disabled="busy || !pairs.length">{{ busy ? '正在验证连接…' : '保存配置' }}</button></footer>
</form></main></template>
<style scoped>
.pair-page { width: 100%; overflow: auto; color: var(--ink); }
.pair-page form { max-width: 1180px; }
header p { color: var(--ink-2); font-size: 13px; }
section { padding: 16px; border: 1px solid var(--line); border-radius: 11px; background: var(--paper); }
h2 { font-size: 15px; margin: 0 0 8px; }
.row { display: flex; align-items: center; justify-content: space-between; gap: 10px; }
.row h2 { margin: 0; }
.fields { display: grid; grid-template-columns: repeat(auto-fit, minmax(min(170px, 100%), 1fr)); gap: 4px 14px; }
label { display: grid; gap: 6px; min-width: 0; margin: 8px 0; color: var(--ink-2); font-size: 13px; }
input, button { min-width: 0; min-height: 36px; padding: 6px 10px; border: 1px solid var(--line-strong); border-radius: 7px; background: var(--paper); font: inherit; font-size: 13px; }
button:hover:not(:disabled) { border-color: var(--accent); }
fieldset { min-width: 0; margin-top: 11px; padding: 3px 12px 12px; border: 1px solid var(--line); border-radius: 9px; }
legend { padding: 0 5px; font-size: 13px; font-weight: 650; }
footer { display: flex; justify-content: flex-end; margin-top: 13px; }
.save { border-color: var(--accent); background: var(--accent); color: white; font-weight: 650; }
p[role="alert"] { color: var(--danger); }
</style>
