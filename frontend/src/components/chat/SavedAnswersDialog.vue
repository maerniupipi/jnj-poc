<script setup>
import { computed, ref, watch } from 'vue'
import { api } from '../../api/backend.js'
import { renderMarkdown, sanitizeHtml } from '../../utils/markdown.js'
import { formatDate } from '../../store.js'
import WorkspaceDialog from '../workspace/WorkspaceDialog.vue'
import AnswerCharts from './AnswerCharts.vue'
import ReportFrame from './ReportFrame.vue'
const props = defineProps({chatbotId:{type:String,required:true}})
const emit = defineEmits(['close'])
const rows = ref([]), item = ref(null), busy = ref(false), error = ref('')
const html = computed(() => sanitizeHtml(renderMarkdown(item.value?.answer || '')))
const timestamp = date => formatDate(date)
async function load(id) {
  busy.value = true; error.value = ''
  try {
    if (id) item.value = (await api.answerSnapshot(id)).item
    else { item.value = null; rows.value = (await api.answerSnapshots(props.chatbotId)).items }
  } catch (e) { error.value = e.message }
  finally { busy.value = false }
}
async function remove() {
  if (!window.confirm('删除这份个人快照？')) return
  try { await api.deleteAnswerSnapshot(item.value.run_id); await load() }
  catch (e) { error.value = e.message }
}
watch(() => props.chatbotId, () => load(), {immediate:true})
</script>
<template><WorkspaceDialog title="已存结果" @close="emit('close')">
  <p v-if="error" role="alert">{{error}} <button @click="load()">重新加载</button></p><p v-else-if="busy" role="status">加载中…</p>
  <article v-else-if="item"><button class="btn-g" @click="load()">返回列表</button><h3>{{item.question}}</h3>
    <p class="time">回答于 {{timestamp(item.answered_at)}} · 保存于 {{timestamp(item.created_at)}}</p>
    <div class="answer-body" v-html="html"></div>
    <AnswerCharts v-for="(bundle,index) in item.charts" :key="index" :charts="bundle"/>
    <ReportFrame v-if="item.report" :report="item.report" :initial-state="item.report_state" read-only />
    <button class="btn-g" @click="remove">删除快照</button>
  </article>
  <ul v-else-if="rows.length"><li v-for="row in rows" :key="row.run_id"><button @click="load(row.run_id)">{{row.question}}<small>{{timestamp(row.created_at)}}</small></button></li></ul>
  <p v-else>此助手暂无已存结果。问答完成后可点击「保存当次结果」。</p>
</WorkspaceDialog></template>
<style scoped>ul{list-style:none;padding:0;margin:0}li+li{border-top:1px solid #e9e2e5}li button{width:100%;text-align:left;background:none;border:0;padding:12px 4px;color:inherit;cursor:pointer}small,.time{display:block;color:var(--ink-2);font-size:12px;margin-top:5px}article{min-width:0}.answer-body{overflow-wrap:anywhere;overflow:auto}</style>
