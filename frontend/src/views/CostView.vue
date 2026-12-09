<template>
  <div class="cost-view">
    <div class="view-header">
      <h3>成本账单</h3>
      <el-button size="small" :loading="loading" @click="load">刷新</el-button>
    </div>

    <div v-if="loading && !summary" class="loading">加载中…</div>

    <template v-else-if="summary">
      <div class="stat-cards">
        <el-card class="stat-card">
          <div class="stat-label">累计成本</div>
          <div class="stat-value">¥{{ summary.total_cost_yuan.toFixed(4) }}</div>
        </el-card>
        <el-card class="stat-card">
          <div class="stat-label">调用次数</div>
          <div class="stat-value">{{ summary.total_calls }}</div>
        </el-card>
        <el-card class="stat-card">
          <div class="stat-label">模型数</div>
          <div class="stat-value">{{ summary.by_model.length }}</div>
        </el-card>
      </div>

      <el-card class="table-card">
        <el-table :data="summary.by_model" stripe>
          <el-table-column prop="model" label="模型" min-width="160" />
          <el-table-column prop="calls" label="调用次数" width="100" />
          <el-table-column prop="prompt_tokens" label="Prompt Tokens" min-width="130" />
          <el-table-column
            prop="completion_tokens"
            label="Completion Tokens"
            min-width="150"
          />
          <el-table-column label="成本" width="120">
            <template #default="{ row }">
              <span class="cost-yuan">¥{{ row.cost_yuan.toFixed(4) }}</span>
            </template>
          </el-table-column>
        </el-table>
      </el-card>
    </template>
  </div>
</template>

<script setup lang="ts">
import { onMounted, ref } from 'vue'

import { getCostSummary, type CostSummary } from '@/api/cost'

const loading = ref(false)
const summary = ref<CostSummary | null>(null)

async function load() {
  loading.value = true
  try {
    summary.value = await getCostSummary()
  } finally {
    loading.value = false
  }
}

onMounted(load)
</script>

<style scoped>
.cost-view {
  max-width: 960px;
}
.view-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-bottom: 16px;
}
.view-header h3 {
  margin: 0;
}
.loading {
  color: var(--el-text-color-secondary);
  text-align: center;
  padding: 40px 0;
}
.stat-cards {
  display: grid;
  grid-template-columns: repeat(3, 1fr);
  gap: 12px;
  margin-bottom: 16px;
}
.stat-label {
  font-size: 13px;
  color: var(--el-text-color-secondary);
  margin-bottom: 8px;
}
.stat-value {
  font-size: 24px;
  font-weight: 700;
}
.cost-yuan {
  color: var(--el-color-warning);
  font-weight: 600;
}
</style>
