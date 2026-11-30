<template>
  <div class="skill-detail">
    <div class="detail-top">
      <el-button text @click="goBack">
        <el-icon><ArrowLeft /></el-icon>
        <span>返回</span>
      </el-button>
    </div>

    <template v-if="skill">
      <h2 class="view-title">{{ skill.name }}</h2>

      <el-descriptions :column="2" border class="detail-desc">
        <el-descriptions-item label="版本">v{{ skill.version }}</el-descriptions-item>
        <el-descriptions-item label="作者">{{ skill.author }}</el-descriptions-item>
        <el-descriptions-item label="分类">{{ skill.category }}</el-descriptions-item>
        <el-descriptions-item label="状态">
          <el-tag
            v-if="skill.installed"
            :type="skill.enabled ? 'success' : 'info'"
            size="small"
          >
            {{ skill.enabled ? '已启用' : '已禁用' }}
          </el-tag>
          <el-tag v-else type="warning" size="small">未安装</el-tag>
        </el-descriptions-item>
        <el-descriptions-item label="标签" :span="2">
          <el-tag v-for="t in skill.tags" :key="t" size="small" class="tag">
            {{ t }}
          </el-tag>
        </el-descriptions-item>
        <el-descriptions-item label="简介" :span="2">
          {{ skill.description }}
        </el-descriptions-item>
      </el-descriptions>

      <div class="detail-actions">
        <template v-if="skill.installed">
          <span class="action-label">启用</span>
          <el-switch
            :model-value="skill.enabled"
            @change="store.toggleEnabled(skill.id)"
          />
        </template>
        <el-button v-else type="primary" @click="store.install(skill.id)">
          安装并启用
        </el-button>
      </div>
    </template>

    <div v-else class="empty">Skill 不存在</div>
  </div>
</template>

<script setup lang="ts">
import { computed } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ArrowLeft } from '@element-plus/icons-vue'

import { useSkillStore } from '@/stores/skill'

const store = useSkillStore()
const route = useRoute()
const router = useRouter()

const skill = computed(() => store.getById(Number(route.params.id)))

function goBack() {
  router.push('/skill')
}
</script>

<style scoped>
.skill-detail {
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
