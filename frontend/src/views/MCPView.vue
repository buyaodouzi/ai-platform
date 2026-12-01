<template>
  <div class="mcp-view">
    <h2 class="view-title">MCP 广场</h2>

    <div class="mcp-layout">
      <!-- 左侧：已安装 -->
      <aside class="installed-panel">
        <div class="panel-title">
          已安装
          <span class="count">{{ store.installedMcps.length }}</span>
        </div>
        <div v-if="store.installedMcps.length === 0" class="empty">
          暂无已安装的 MCP
        </div>
        <div
          v-for="m in store.installedMcps"
          :key="m.id"
          class="mcp-item"
          @click="goDetail(m.id)"
        >
          <div class="mcp-info">
            <div class="mcp-name">{{ m.name }}</div>
            <div class="mcp-desc">{{ m.description }}</div>
          </div>
          <el-switch
            :model-value="m.enabled"
            @click.stop
            @change="store.toggleEnabled(m.id)"
          />
        </div>
      </aside>

      <!-- 右侧：全部 MCP -->
      <main class="all-panel">
        <div class="panel-title">
          全部 MCP
          <span class="count">{{ store.mcps.length }}</span>
        </div>
        <div class="mcp-grid">
          <div
            v-for="m in store.mcps"
            :key="m.id"
            class="mcp-card"
            @click="goDetail(m.id)"
          >
            <div class="card-header">
              <span class="mcp-name">{{ m.name }}</span>
              <el-tag v-if="m.installed" size="small" type="success">已安装</el-tag>
            </div>
            <div class="mcp-desc">{{ m.description }}</div>
            <div class="card-footer">
              <span class="mcp-version">v{{ m.version }}</span>
              <el-switch
                v-if="m.installed"
                :model-value="m.enabled"
                @click.stop
                @change="store.toggleEnabled(m.id)"
              />
              <el-button
                v-else
                size="small"
                type="primary"
                plain
                @click.stop="store.install(m.id)"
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

import { useMcpStore } from '@/stores/mcp'

const store = useMcpStore()
const router = useRouter()

onMounted(() => store.loadMcps())

function goDetail(id: number) {
  router.push(`/mcp/${id}`)
}
</script>

<style scoped>
.mcp-view {
  display: flex;
  flex-direction: column;
  height: 100%;
}
.view-title {
  margin: 0 0 16px;
}

.mcp-layout {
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

.mcp-item {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 10px 8px;
  border-radius: 6px;
  cursor: pointer;
  border-bottom: 1px solid var(--el-border-color-lighter);
}
.mcp-item:hover {
  background: var(--el-fill-color-light);
}
.mcp-info {
  flex: 1;
  min-width: 0;
}
.mcp-name {
  font-size: 14px;
  font-weight: 500;
  margin-bottom: 2px;
}
.mcp-desc {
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

.mcp-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(240px, 1fr));
  gap: 12px;
}

.mcp-card {
  border: 1px solid var(--el-border-color-light);
  border-radius: 8px;
  padding: 12px;
  cursor: pointer;
  display: flex;
  flex-direction: column;
  gap: 8px;
  transition: border-color 0.2s, box-shadow 0.2s;
}
.mcp-card:hover {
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
.mcp-version {
  font-size: 12px;
  color: var(--el-text-color-placeholder);
}
</style>
