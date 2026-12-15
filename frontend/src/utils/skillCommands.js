export const DDI_REPORT_SKILL = 'ddi_sales_report'

export function ddiReportQuestion(scope = '') {
  return '请按 IMS 业绩分析报告模板生成报告。' +
    (scope.trim() || '使用最近有 IMS 实际数据的月份、当前账号可见的全部业务范围，以人民币万元展示。')
}

export function wantsSessionSkill(text) {
  return /(?:保存|整理|提炼|沉淀|总结|生成|归纳|存)\s*(?:成|为|作为|一个|一份|我的|个人|新的|可复用的|分析|的|这段|这次|当前|整段|对话|分析方法|历史|窗口|聊天记录|\s){0,16}(?:skill|技能)/i.test(text)
    || /(?:创建|新建)(?:一个)?(?:个人)?(?:skill|技能).*(?:本次|这次|整段|当前|历史)(?:对话|分析)/i.test(text)
}
export function skillMatches(item, query) {
  const compact = value => String(value || '').toLowerCase().replace(/\s/g, '')
  return compact([item.name, item.blurb, item.id, ...(item.aliases || []),
    item.id === DDI_REPORT_SKILL ? 'IMS数据洞察 IMS报告 业绩报告 DDI数据洞察 DDI报告' : ''].join(' ')).includes(compact(query))
}
export function commandParts(text) {
  const match = text.trimStart().match(/^[／/]([^\s／/]*)\s*([\s\S]*)$/u)
  return match ? {name: match[1], question: match[2].trim()} : null
}
