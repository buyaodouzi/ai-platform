<template>
  <div class="plugin-detail">
    <div class="detail-top">
      <el-button text @click="goBack">
        <el-icon><ArrowLeft /></el-icon>
        <span>返回</span>
      </el-button>
    </div>

    <template v-if="plugin">
      <h2 class="view-title">{{ plugin.name }}</h2>

      <el-descriptions :column="2" border class="detail-desc">
        <el-descriptions-item label="版本">v{{ plugin.version }}</el-descriptions-item>
        <el-descriptions-item label="作者">{{ plugin.author }}</el-descriptions-item>
        <el-descriptions-item label="分类">{{ plugin.category }}</el-descriptions-item>
        <el-descriptions-item label="状态">
          <el-tag
            v-if="plugin.installed"
            :type="plugin.enabled ? 'success' : 'info'"
            size="small"
          >
            {{ plugin.enabled ? '已启用' : '已禁用' }}
          </el-tag>
          <el-tag v-else type="warning" size="small">未安装</el-tag>
        </el-descriptions-item>
        <el-descriptions-item label="标签" :span="2">
          <el-tag v-for="t in plugin.tags" :key="t" size="small" class="tag">
            {{ t }}
          </el-tag>
        </el-descriptions-item>
        <el-descriptions-item label="简介" :span="2">
          {{ plugin.description }}
        </el-descriptions-item>
      </el-descriptions>

      <div class="detail-actions">
        <template v-if="plugin.installed">
          <span class="action-label">启用</span>
          <el-switch
            :model-value="plugin.enabled"
            @change="store.toggleEnabled(plugin.id)"
          />
        </template>
        <el-button v-else type="primary" @click="store.install(plugin.id)">
          安装并启用
        </el-button>
      </div>
    </template>

    <div v-else class="empty">插件不存在</div>
  </div>
</template>

<script setup lang="ts">
import { computed } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ArrowLeft } from '@element-plus/icons-vue'

import { usePluginStore } from '@/stores/plugin'

const store = usePluginStore()
const route = useRoute()
const router = useRouter()

const plugin = computed(() => store.getById(Number(route.params.id)))

function goBack() {
  router.push('/plugins')
}
</script>

<style scoped>
.plugin-detail {
  display: flex;
  flex-direction: column;
}
.detail-top {
  margin-bottom: 8px;
}
.view-title {
  margin: 0 0 16px;
}
.detail-desc {
  max-width: 720px;
}
.tag {
  margin-right: 6px;
}
.detail-actions {
  margin-top: 20px;
  display: flex;
  align-items: center;
  gap: 10px;
}
.action-label {
  font-size: 14px;
  color: var(--el-text-color-regular);
}
.empty {
  color: var(--el-text-color-secondary);
  text-align: center;
  padding: 60px 0;
}
</style>
