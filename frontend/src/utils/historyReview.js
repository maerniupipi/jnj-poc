import { parseInstant } from './dateTime.js'

export const ratings = { none: '未评价', up: '点赞', down: '点踩' }
export const verdicts = { unreviewed: '待判定', correct: '正确', incorrect: '错误' }
export const repairs = { not_applicable: '不适用', pending: '待修复', in_progress: '修复中', fixed: '已修复' }
export const runStates = {
  received: '已接收', running: '运行中', waiting_clarification: '待澄清', completed: '已完成',
  partial: '部分完成', failed: '失败', cancelled: '已取消', no_run: '无运行记录',
}

export function dateBoundary(value, nextDay = false) {
  if (!value) return undefined
  const d = new Date(value + 'T00:00:00')
  if (Number.isNaN(d.getTime())) return undefined
  if (nextDay) d.setDate(d.getDate() + 1)
  return d.toISOString()
}

export function transcript(detail) {
  if (!detail) return []
  const questionKeys = new Map(detail.turns.map(t => [t.message_id, t.key]))
  const messages = detail.messages.map(m => ({
    ...m, key: questionKeys.get(m.id) || (m.run_id ? 'r:' + m.run_id : m.role === 'user' ? 'm:' + m.id : ''),
  }))
  const questions = new Set(messages.filter(m => m.role === 'user').map(m => m.key))
  for (const turn of detail.turns) {
    if (!questions.has(turn.key)) {
      messages.push({ id: turn.key, key: turn.key, role: 'user', content: turn.question, created_at: turn.asked_at })
    }
  }
  return messages.sort((a, b) => parseInstant(a.created_at) - parseInstant(b.created_at)
    || (a.role === 'user' ? 0 : 1) - (b.role === 'user' ? 0 : 1) || a.id.localeCompare(b.id))
}
