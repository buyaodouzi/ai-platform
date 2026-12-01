<template>
  <div class="skill-view">
    <h2 class="view-title">Skill 广场</h2>

    <div class="skill-layout">
      <!-- 左侧：已安装 -->
      <aside class="installed-panel">
        <div class="panel-title">
          已安装
          <span class="count">{{ store.installedSkills.length }}</span>
        </div>
        <div v-if="store.installedSkills.length === 0" class="empty">
          暂无已安装的 Skill
        </div>
        <div
          v-for="s in store.installedSkills"
          :key="s.id"
          class="skill-item"
          @click="goDetail(s.id)"
        >
          <div class="skill-info">
            <div class="skill-name">{{ s.name }}</div>
            <div class="skill-desc">{{ s.description }}</div>
          </div>
          <el-switch
            :model-value="s.enabled"
            @click.stop
            @change="store.toggleEnabled(s.id)"
          />
        </div>
      </aside>

      <!-- 右侧：全部 skill -->
      <main class="all-panel">
        <div class="panel-title">
          全部 Skill
          <span class="count">{{ store.skills.length }}</span>
        </div>
        <div class="skill-grid">
          <div
            v-for="s in store.skills"
            :key="s.id"
            class="skill-card"
            @click="goDetail(s.id)"
          >
            <div class="card-header">
              <span class="skill-name">{{ s.name }}</span>
              <el-tag v-if="s.installed" size="small" type="success">已安装</el-tag>
            </div>
            <div class="skill-desc">{{ s.description }}</div>
            <div class="card-footer">
              <span class="skill-version">v{{ s.version }}</span>
              <el-switch
                v-if="s.installed"
                :model-value="s.enabled"
                @click.stop
                @change="store.toggleEnabled(s.id)"
              />
              <el-button
                v-else
                size="small"
                type="primary"
                plain
                @click.stop="store.install(s.id)"
              >
                安装
              </el-button>
            </div>
          </div>
        </div>
      </main>
    </div>
  </div>
</template>

<script setup lang="ts">
import { onMounted } from 'vue'
import { useRouter } from 'vue-router'

import { useSkillStore } from '@/stores/skill'

const store = useSkillStore()
const router = useRouter()

onMounted(() => store.loadSkills())

function goDetail(id: number) {
  router.push(`/skill/${id}`)
}
</script>

<style scoped>
.skill-view {
  display: flex;
  flex-direction: column;
  height: 100%;
}
.view-title {
  margin: 0 0 16px;
}

.skill-layout {
  display: flex;
  gap: 16px;
  flex: 1;
  min-height: 0;
}

/* 左侧：已安装 */
.installed-panel {
  width: 280px;
  flex-shrink: 0;
  background: var(--el-bg-color);
  border: 1px solid var(--el-border-color-light);
  border-radius: 8px;
  padding: 12px;
  overflow-y: auto;
  box-sizing: border-box;
}

.panel-title {
  font-weight: 600;
  font-size: 14px;
  margin-bottom: 12px;
  display: flex;
  align-items: center;
  gap: 6px;
}
.count {
  font-size: 12px;
  color: var(--el-text-color-secondary);
  font-weight: 400;
}

.empty {
  color: var(--el-text-color-secondary);
  text-align: center;
  padding: 32px 0;
  font-size: 13px;
}

.skill-item {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 10px 8px;
  border-radius: 6px;
  cursor: pointer;
  border-bottom: 1px solid var(--el-border-color-lighter);
}
.skill-item:hover {
  background: var(--el-fill-color-light);
}
.skill-info {
  flex: 1;
  min-width: 0;
}
.skill-name {
  font-size: 14px;
  font-weight: 500;
  margin-bottom: 2px;
}
.skill-desc {
  font-size: 12px;
  color: var(--el-text-color-secondary);
  overflow: hidden;
  white-space: nowrap;
  text-overflow: ellipsis;
}

/* 右侧：全部 skill 卡片 */
.all-panel {
  flex: 1;
  min-width: 0;
  background: var(--el-bg-color);
  border: 1px solid var(--el-border-color-light);
  border-radius: 8px;
  padding: 12px;
  overflow-y: auto;
  box-sizing: border-box;
}

.skill-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(240px, 1fr));
  gap: 12px;
}

.skill-card {
  border: 1px solid var(--el-border-color-light);
  border-radius: 8px;
  padding: 12px;
  cursor: pointer;
  display: flex;
  flex-direction: column;
  gap: 8px;
  transition: border-color 0.2s, box-shadow 0.2s;
}
.skill-card:hover {
  border-color: var(--el-color-primary-light-5);
  box-shadow: 0 2px 8px rgba(0, 0, 0, 0.06);
}
.card-header {
  display: flex;
  align-items: center;
  gap: 8px;
}
.card-footer {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-top: auto;
}
.skill-version {
  font-size: 12px;
  color: var(--el-text-color-placeholder);
}
</style>
