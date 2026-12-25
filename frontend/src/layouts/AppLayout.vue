<template>
  <div class="app-layout">
    <!-- ============ 左侧功能栏 ============ -->
    <aside
      class="sidebar"
      :class="{ 'is-collapsed': collapsed }"
      :style="{ width: collapsed ? '64px' : '220px' }"
    >
      <!-- 上部：文案 + 收起/展开按钮 -->
      <div class="sidebar-top">
        <span class="logo-text">{{ collapsed ? 'AI' : 'AI Platform' }}</span>
        <el-tooltip :content="collapsed ? '展开' : '收起'" placement="right">
          <el-icon class="collapse-btn" @click="toggleCollapse">
            <Expand v-if="collapsed" />
            <Fold v-else />
          </el-icon>
        </el-tooltip>
      </div>

      <!-- 中部：功能区 -->
      <nav class="sidebar-middle">
        <div class="nav-item new-session" @click="conversationStore.openCreateDialog()">
          <el-icon class="nav-icon"><Plus /></el-icon>
          <span v-if="!collapsed" class="nav-text">新会话</span>
        </div>

        <div
          v-for="item in menuItems"
          :key="item.path"
          class="nav-item"
          :class="{ active: isActive(item.path) }"
          @click="navigate(item.path)"
        >
          <el-icon class="nav-icon">
            <component :is="item.icon" />
          </el-icon>
          <span v-if="!collapsed" class="nav-text">{{ item.label }}</span>
        </div>
      </nav>

      <!-- 下部：用户信息 + 退出 -->
      <div class="sidebar-bottom">
        <div class="user-info" @click="navigate('/settings')">
          <el-icon class="nav-icon"><UserFilled /></el-icon>
          <span v-if="!collapsed" class="nav-text">{{ auth.username || '未登录' }}</span>
        </div>
        <el-tooltip v-if="!collapsed" content="退出登录" placement="top">
          <el-icon class="logout-btn" @click="onLogout"><SwitchButton /></el-icon>
        </el-tooltip>
      </div>
    </aside>

    <!-- ============ 中间内容区（自适应） ============ -->
    <main class="content">
      <router-view />
    </main>

    <!-- ============ 右侧会话窗口（可拖拽调宽） ============ -->
    <div class="resizer" @mousedown.prevent="startResize" />
    <aside class="conversation-panel" :style="{ width: panelWidth + 'px' }">
      <ConversationPanel />
    </aside>

    <!-- 全局：新增会话弹窗 -->
    <NewConversationDialog />
  </div>
</template>

<script setup lang="ts">
import { type Component, onBeforeUnmount, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import {
  Coin,
  Collection,
  Connection,
  Expand,
  Fold,
  MagicStick,
  Monitor,
  Notebook,
  Plus,
  Setting,
  SwitchButton,
  Timer,
  UserFilled,
} from '@element-plus/icons-vue'

import ConversationPanel from '@/components/ConversationPanel.vue'
import NewConversationDialog from '@/components/NewConversationDialog.vue'
import { useAuthStore } from '@/stores/auth'
import { useConversationStore } from '@/stores/conversation'

const route = useRoute()
const router = useRouter()
const auth = useAuthStore()
const conversationStore = useConversationStore()

// ---- 折叠状态 ----
const collapsed = ref(localStorage.getItem('sidebar_collapsed') === '1')

interface MenuItem {
  label: string
  path: string
  icon: Component
}

const menuItems: MenuItem[] = [
  { label: '工作区', path: '/workspace', icon: Monitor },
  { label: 'Skill', path: '/skill', icon: MagicStick },
  { label: 'MCP', path: '/mcp', icon: Connection },
  { label: 'RAG', path: '/rag', icon: Collection },
  { label: '自动化任务', path: '/automation', icon: Timer },
  { label: '成本账单', path: '/cost', icon: Coin },
  { label: '我的小说', path: '/novels', icon: Notebook },
  { label: '设置', path: '/settings', icon: Setting },
]

function isActive(path: string): boolean {
  return route.path === path || route.path.startsWith(path + '/')
}

function navigate(path: string) {
  if (route.path !== path) router.push(path)
}

function toggleCollapse() {
  collapsed.value = !collapsed.value
  localStorage.setItem('sidebar_collapsed', collapsed.value ? '1' : '0')
}

function onLogout() {
  auth.logout()
  router.push({ name: 'login' })
}

// ---- 右侧面板拖拽调宽 ----
const MIN_WIDTH = 450
const panelWidth = ref(
  Math.max(Number(localStorage.getItem('panel_width')) || 450, MIN_WIDTH),
)
let resizing = false

function startResize() {
  resizing = true
  document.body.style.cursor = 'col-resize'
  document.body.style.userSelect = 'none'
  window.addEventListener('mousemove', onResize)
  window.addEventListener('mouseup', stopResize)
}

function onResize(e: MouseEvent) {
  if (!resizing) return
  const maxWidth = Math.max(Math.floor(window.innerWidth * 0.6), MIN_WIDTH)
  const w = window.innerWidth - e.clientX
  panelWidth.value = Math.min(Math.max(w, MIN_WIDTH), maxWidth)
}

function stopResize() {
  if (!resizing) return
  resizing = false
  document.body.style.cursor = ''
  document.body.style.userSelect = ''
  window.removeEventListener('mousemove', onResize)
  window.removeEventListener('mouseup', stopResize)
  localStorage.setItem('panel_width', String(panelWidth.value))
}

onBeforeUnmount(stopResize)
</script>

<style scoped>
.app-layout {
  display: flex;
  height: 100%;
  width: 100%;
  overflow: hidden;
}

/* ---- 左侧功能栏（冷深色，与后台统一） ---- */
.sidebar {
  display: flex;
  flex-direction: column;
  flex-shrink: 0;
  background: var(--kb-sidebar-bg);
  border-right: 1px solid var(--kb-sidebar-divider);
  color: var(--kb-sidebar-text);
  transition: width 0.2s ease;
  overflow: hidden;
}
.sidebar-top {
  display: flex;
  align-items: center;
  justify-content: space-between;
  height: 56px;
  padding: 0 14px;
  border-bottom: 1px solid var(--kb-sidebar-divider);
  box-sizing: border-box;
  flex-shrink: 0;
}
.sidebar.is-collapsed .sidebar-top {
  flex-direction: row;
  justify-content: center;
  gap: 4px;
  padding: 0 4px;
}
.logo-text {
  font-size: 16px;
  font-weight: 700;
  color: var(--kb-sidebar-text-strong);
  white-space: nowrap;
}
.sidebar.is-collapsed .logo-text {
  font-size: 18px;
}
.collapse-btn {
  cursor: pointer;
  font-size: 18px;
  color: var(--kb-sidebar-text);
  flex-shrink: 0;
}
.collapse-btn:hover {
  color: var(--kb-sidebar-text-active);
}

.sidebar-middle {
  flex: 1;
  overflow-y: auto;
  overflow-x: hidden;
  padding: 8px;
  overscroll-behavior: contain;
}
.nav-item {
  display: flex;
  align-items: center;
  gap: 10px;
  height: 40px;
  padding: 0 12px;
  border-radius: 6px;
  cursor: pointer;
  color: var(--kb-sidebar-text);
  white-space: nowrap;
  margin-bottom: 2px;
}
.nav-item:hover {
  background: var(--kb-sidebar-bg-hover);
}
.nav-item.active {
  background: var(--kb-sidebar-bg-active);
  color: var(--kb-sidebar-text-active);
}
.nav-item.new-session {
  color: var(--kb-sidebar-text-active);
  font-weight: 500;
  margin-bottom: 10px;
}
.sidebar.is-collapsed .nav-item {
  justify-content: center;
  padding: 0;
}
.nav-icon {
  font-size: 18px;
  flex-shrink: 0;
}
.nav-text {
  font-size: 14px;
}

.sidebar-bottom {
  display: flex;
  align-items: center;
  gap: 8px;
  height: 56px;
  padding: 0 14px;
  border-top: 1px solid var(--kb-sidebar-divider);
  box-sizing: border-box;
  flex-shrink: 0;
}
.sidebar.is-collapsed .sidebar-bottom {
  justify-content: center;
  padding: 0;
}
.user-info {
  display: flex;
  align-items: center;
  gap: 10px;
  flex: 1;
  min-width: 0;
  cursor: pointer;
  overflow: hidden;
}
.logout-btn {
  cursor: pointer;
  color: var(--kb-sidebar-text);
  flex-shrink: 0;
}
.logout-btn:hover {
  color: var(--el-color-danger);
}

/* ---- 中间内容区 ---- */
.content {
  flex: 1;
  min-width: 0;
  overflow: auto;
  padding: 16px;
  box-sizing: border-box;
  background: var(--kb-content-bg);
  overscroll-behavior: contain;
}

/* ---- 右侧会话窗口 ---- */
.resizer {
  width: 5px;
  flex-shrink: 0;
  cursor: col-resize;
  background: var(--el-border-color-light);
  transition: background 0.2s;
}
.resizer:hover {
  background: var(--el-color-primary);
}
.conversation-panel {
  flex-shrink: 0;
  min-width: 0;
  overflow: hidden;
  background: var(--el-bg-color);
  border-left: 1px solid var(--el-border-color);
  overscroll-behavior: contain;
}
</style>
