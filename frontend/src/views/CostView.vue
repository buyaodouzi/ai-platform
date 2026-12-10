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

      <el-card class="trend-card">
        <div class="trend-title">成本趋势（近 14 天）</div>
        <div v-if="trend.length" class="bar-chart">
          <div v-for="t in trend" :key="t.date" class="bar-col">
            <div class="bar-value">¥{{ t.cost_yuan.toFixed(4) }}</div>
            <div class="bar" :style="{ height: barHeight(t) }" :title="`${t.date} · ${t.calls} 次调用`"></div>
            <div class="bar-date">{{ t.date.slice(5) }}</div>
          </div>
        </div>
        <el-empty v-else description="暂无成本记录" :image-size="60" />
      </el-card>
    </template>
  </div>
</template>

<script setup lang="ts">
import { onMounted, ref } from 'vue'

import { getCostSummary, getCostTrend, type CostSummary, type CostTrendItem } from '@/api/cost'

const loading = ref(false)
const summary = ref<CostSummary | null>(null)
const trend = ref<CostTrendItem[]>([])

async function load() {
  loading.value = true
  try {
    summary.value = await getCostSummary()
    trend.value = await getCostTrend(14)
  } finally {
    loading.value = false
  }
}

function barHeight(t: CostTrendItem) {
  const max = Math.max(...trend.value.map((x) => x.cost_yuan), 1e-6)
  return `${Math.max(2, Math.round((t.cost_yuan / max) * 120))}px`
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
.trend-card {
  margin-top: 16px;
}
.trend-title {
  font-size: 14px;
  font-weight: 600;
  margin-bottom: 16px;
}
.bar-chart {
  display: flex;
  align-items: flex-end;
  gap: 6px;
  height: 180px;
  padding: 0 4px;
}
.bar-col {
  flex: 1;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: flex-end;
  height: 100%;
  min-width: 0;
}
.bar {
  width: 100%;
  max-width: 28px;
  background: linear-gradient(180deg, var(--el-color-primary), var(--el-color-primary-light-5));
  border-radius: 3px 3px 0 0;
  transition: height 0.2s;
}
.bar-value {
  font-size: 10px;
  color: var(--el-text-color-secondary);
  white-space: nowrap;
  transform: rotate(-40deg);
  margin-bottom: 4px;
  transform-origin: center;
}
.bar-date {
  font-size: 10px;
  color: var(--el-text-color-secondary);
  margin-top: 6px;
  white-space: nowrap;
}
</style>
