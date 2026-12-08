<script setup>
const simulation = defineModel({ type: Object, required: true })
</script>

<template>
  <div class="field span-2">
    <span>模拟身份</span>
    <label class="sim-check">
      <input v-model="simulation.enabled" type="checkbox" />
      <em>勾选后，该账号的对话将以指定销售/非销身份运行</em>
    </label>
  </div>
  <template v-if="simulation.enabled">
    <label class="field">
      <span>身份类型</span>
      <select v-model="simulation.type">
        <option value="sales">销售</option>
        <option value="non-sales">非销</option>
      </select>
    </label>
    <template v-if="simulation.type === 'sales'">
      <label class="field">
        <span>级别</span>
        <select v-model="simulation.level">
          <option value="TS">TS</option>
          <option value="SAM">SAM</option>
          <option value="RD">RD</option>
        </select>
      </label>
      <label class="field">
        <span>ID</span>
        <input v-model="simulation.salesId" maxlength="128" placeholder="销售员工 ID" />
      </label>
    </template>
    <template v-else>
      <label class="field span-2">
        <span>辖区代码</span>
        <textarea v-model="simulation.teriCode" rows="2" placeholder="每行一个值，也可用逗号分隔" />
      </label>
      <label class="field span-2">
        <span>TA 代码</span>
        <textarea v-model="simulation.ta" rows="2" placeholder="每行一个值，也可用逗号分隔" />
      </label>
      <label class="field span-2">
        <span>省份代码</span>
        <textarea v-model="simulation.prov" rows="2" placeholder="每行一个值，也可用逗号分隔" />
      </label>
    </template>
  </template>
</template>

<style scoped>
.sim-check { align-items: center; cursor: pointer; display: flex; gap: 8px; padding: 2px 0; }
.sim-check input { accent-color: var(--accent); height: 16px; width: 16px; }
</style>
