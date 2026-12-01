<template>
  <div class="plugin-view">
    <h2 class="view-title">插件广场</h2>

    <div class="plugin-layout">
      <!-- 左侧：已安装 -->
      <aside class="installed-panel">
        <div class="panel-title">
          已安装
          <span class="count">{{ store.installedPlugins.length }}</span>
        </div>
        <div v-if="store.installedPlugins.length === 0" class="empty">
          暂无已安装的插件
        </div>
        <div
          v-for="p in store.installedPlugins"
          :key="p.id"
          class="plugin-item"
          @click="goDetail(p.id)"
        >
          <div class="plugin-info">
            <div class="plugin-name">{{ p.name }}</div>
            <div class="plugin-desc">{{ p.description }}</div>
          </div>
          <el-switch
            :model-value="p.enabled"
            @click.stop
            @change="store.toggleEnabled(p.id)"
          />
        </div>
      </aside>

      <!-- 右侧：全部插件 -->
      <main class="all-panel">
        <div class="panel-title">
          全部插件
          <span class="count">{{ store.plugins.length }}</span>
        </div>
        <div class="plugin-grid">
          <div
            v-for="p in store.plugins"
            :key="p.id"
            class="plugin-card"
            @click="goDetail(p.id)"
          >
            <div class="card-header">
              <span class="plugin-name">{{ p.name }}</span>
              <el-tag v-if="p.installed" size="small" type="success">已安装</el-tag>
            </div>
            <div class="plugin-desc">{{ p.description }}</div>
            <div class="card-footer">
              <span class="plugin-version">v{{ p.version }}</span>
              <el-switch
                v-if="p.installed"
                :model-value="p.enabled"
                @click.stop
                @change="store.toggleEnabled(p.id)"
              />
              <el-button
                v-else
                size="small"
                type="primary"
                plain
                @click.stop="store.install(p.id)"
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

import { usePluginStore } from '@/stores/plugin'

const store = usePluginStore()
const router = useRouter()

onMounted(() => store.loadPlugins())

function goDetail(id: number) {
  router.push(`/plugins/${id}`)
}
</script>

<style scoped>
.plugin-view {
  display: flex;
  flex-direction: column;
  height: 100%;
}
.view-title {
  margin: 0 0 16px;
}

.plugin-layout {
  display: flex;
  gap: 16px;
  flex: 1;
  min-height: 0;
}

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

.plugin-item {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 10px 8px;
  border-radius: 6px;
  cursor: pointer;
  border-bottom: 1px solid var(--el-border-color-lighter);
}
.plugin-item:hover {
  background: var(--el-fill-color-light);
}
.plugin-info {
  flex: 1;
  min-width: 0;
}
.plugin-name {
  font-size: 14px;
  font-weight: 500;
  margin-bottom: 2px;
}
.plugin-desc {
  font-size: 12px;
  color: var(--el-text-color-secondary);
  overflow: hidden;
  white-space: nowrap;
  text-overflow: ellipsis;
}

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

.plugin-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(240px, 1fr));
  gap: 12px;
}

.plugin-card {
  border: 1px solid var(--el-border-color-light);
  border-radius: 8px;
  padding: 12px;
  cursor: pointer;
  display: flex;
  flex-direction: column;
  gap: 8px;
  transition: border-color 0.2s, box-shadow 0.2s;
}
.plugin-card:hover {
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
.plugin-version {
  font-size: 12px;
  color: var(--el-text-color-placeholder);
}
</style>
