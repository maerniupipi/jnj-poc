import assert from 'node:assert/strict'
import test from 'node:test'
import {commandParts, skillMatches, wantsSessionSkill} from '../src/utils/skillCommands.js'

test('input supports fullwidth slash, the DDI report alias and a question after the name', () => {
  assert.deepEqual(commandParts('／DDI报告 复盘上月销售'), {name:'DDI报告', question:'复盘上月销售'})
  assert.ok(skillMatches({name:'IMS 业绩分析报告', id:'ddi_sales_report'}, 'ims报告'))
  // 旧叫法照样能搜到
  assert.ok(skillMatches({name:'IMS 业绩分析报告', id:'ddi_sales_report'}, 'ddi报告'))
  assert.equal(commandParts('同比/环比'), null)
})
test('natural skill commands preserve ordinary business questions', () => {
  for (const text of ['把这次分析保存为 Skill','把当前窗口历史所有对话总结成一个skill','/保存为技能']) assert.ok(wantsSessionSkill(text))
  for (const text of ['总结销售表现','请按这个 Skill 分析目标缺口']) assert.equal(wantsSessionSkill(text), false)
})
