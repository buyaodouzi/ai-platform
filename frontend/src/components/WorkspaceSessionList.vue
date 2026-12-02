<template>
  <div class="wsm">
    <!-- 工具栏 -->
    <div class="wsm-toolbar">
      <el-input
        v-model="search"
        class="wsm-search"
        placeholder="搜索会话 / 工作区 / 模型"
        clearable
        @input="onSearchInput"
        @clear="onSearchInput"
        @keyup.enter="onSearchInput"
      >
        <template #prefix>
          <el-icon><Search /></el-icon>
        </template>
      </el-input>
      <div class="wsm-actions">
        <el-button @click="onAddWorkspace">
          <el-icon><FolderAdd /></el-icon>
          <span>新增工作区</span>
        </el-button>
      </div>
    </div>

    <!-- 搜索结果 -->
    <div v-if="searching" class="wsm-results">
      <div v-if="store.conversations.length === 0" class="empty">无匹配结果</div>
      <div
        v-for="c in store.conversations"
        :key="c.id"
        class="result-item"
        @click="store.openConversation(c.id)"
      >
        <span class="r-title">{{ c.title }}</span>
        <el-tag size="small" type="warning">{{ c.workspace_name || '未分组' }}</el-tag>
        <el-tag size="small" type="info">{{ c.model }}</el-tag>
      </div>
    </div>

    <!-- 工作区列表 -->
    <div v-else class="wsm-workspaces">
      <div v-if="store.workspaces.length === 0" class="empty">暂无工作区</div>
      <div v-for="ws in store.workspaces" :key="ws.id" class="workspace">
        <div class="ws-header">
          <span class="ws-name">{{ ws.name }}</span>
          <span class="ws-count">{{ (grouped.get(ws.id) || []).length }} 个会话</span>
          <div class="ws-ops">
            <el-button link type="primary" size="small" @click="onRenameWorkspace(ws)">
              改名
            </el-button>
            <el-button
              link
              type="danger"
              size="small"
              :disabled="isCurrentWorkspace(ws.id)"
              @click="onDeleteWorkspace(ws)"
            >
              删除
            </el-button>
          </div>
        </div>

        <div class="ws-convs">
          <div
            v-for="c in grouped.get(ws.id) || []"
            :key="c.id"
            class="conv-item"
            :class="{ active: c.id === store.current?.id }"
            @click="store.openConversation(c.id)"
          >
            <span class="c-title">{{ c.title }}</span>
            <el-tag size="small" type="info">{{ c.model }}</el-tag>
            <div class="c-ops" @click.stop>
              <el-button link size="small" @click="onCopy(c)">复制</el-button>
              <el-button link size="small" @click="openMoveDialog(c)">移动</el-button>
              <el-button
                link
                type="danger"
                size="small"
                :disabled="c.id === store.current?.id"
                @click="onDeleteConversation(c)"
              >
                删除
              </el-button>
            </div>
          </div>
          <div v-if="(grouped.get(ws.id) || []).length === 0" class="ws-empty">
            暂无会话
          </div>
        </div>
      </div>
    </div>

    <!-- 移动会话弹窗 -->
    <el-dialog v-model="moveVisible" title="移动会话" width="400px">
      <el-select v-model="moveForm.workspace_id" style="width: 100%">
        <el-option
          v-for="w in store.workspaces"
          :key="w.id"
          :label="w.name"
          :value="w.id"
        />
      </el-select>
      <template #footer>
        <el-button @click="moveVisible = false">取消</el-button>
        <el-button type="primary" @click="onMoveConversation">确定</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup lang="ts">
import { computed, onMounted, reactive, ref } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { FolderAdd, Search } from '@element-plus/icons-vue'

import {
  createWorkspace,
  deleteWorkspace,
  updateWorkspace,
} from '@/api/workspaces'
import { useConversationStore } from '@/stores/conversation'
import type { Conversation, Workspace } from '@/types'

const store = useConversationStore()

const search = ref('')
const searching = ref(false)

const moveVisible = ref(false)
const moveForm = reactive<{ conversation_id: number | null; workspace_id: number | '' }>({
  conversation_id: null,
  workspace_id: '',
})

const grouped = computed(() => {
  const map = new Map<number, Conversation[]>()
  for (const c of store.conversations) {
    if (c.workspace_id == null) continue
    if (!map.has(c.workspace_id)) map.set(c.workspace_id, [])
    map.get(c.workspace_id)!.push(c)
  }
  return map
})

function isCurrentWorkspace(wsId: number) {
  return store.current?.workspace_id === wsId
}

async function load() {
  await store.loadAll()
}

// 操作后强制刷新（绕过 loadAll 的缓存，确保列表数据更新）
async function refresh() {
  await Promise.all([store.fetchWorkspaces(), store.fetchConversations()])
}

async function onSearchInput() {
  searching.value = !!search.value.trim()
  await store.fetchConversations(search.value.trim() || undefined)
}

async function onAddWorkspace() {
  const { value } = await ElMessageBox.prompt('请输入工作区名称', '新增工作区', {
    inputPlaceholder: '工作区名称',
    inputValidator: (v: string) => (v && v.trim() ? true : '名称不能为空'),
  })
  await createWorkspace(value.trim())
  ElMessage.success('已新增工作区')
  await refresh()
}

async function onRenameWorkspace(ws: Workspace) {
  const { value } = await ElMessageBox.prompt('请输入新名称', '修改工作区名称', {
    inputValue: ws.name,
    inputValidator: (v: string) => (v && v.trim() ? true : '名称不能为空'),
  })
  await updateWorkspace(ws.id, value.trim())
  ElMessage.success('已修改')
  await refresh()
}

async function onDeleteWorkspace(ws: Workspace) {
  await ElMessageBox.confirm(
    `确定删除工作区「${ws.name}」及其所有会话吗？`,
    '删除确认',
    { type: 'warning' },
  )
  await deleteWorkspace(ws.id)
  ElMessage.success('已删除')
  await refresh()
}

async function onCopy(c: Conversation) {
  await store.copyConversation(c.id)
  ElMessage.success('已复制')
}

function openMoveDialog(c: Conversation) {
  moveForm.conversation_id = c.id
  moveForm.workspace_id = c.workspace_id ?? ''
  moveVisible.value = true
}

async function onMoveConversation() {
  if (moveForm.conversation_id == null || moveForm.workspace_id === '') return
  await store.moveConversation(
    moveForm.conversation_id,
    moveForm.workspace_id as number,
  )
  moveVisible.value = false
  ElMessage.success('已移动')
  await refresh()
}

async function onDeleteConversation(c: Conversation) {
  await ElMessageBox.confirm(`确定删除会话「${c.title}」吗？`, '删除确认', {
    type: 'warning',
  })
  await store.deleteConversation(c.id)
  ElMessage.success('已删除')
  await refresh()
}

onMounted(load)
</script>

<style scoped>
.wsm {
  display: flex;
  flex-direction: column;
  gap: 16px;
}
.wsm-toolbar {
  display: flex;
  align-items: center;
  gap: 12px;
}
.wsm-search {
  flex: 1;
  max-width: 360px;
}
.wsm-actions {
  display: flex;
  gap: 8px;
  margin-left: auto;
}

.empty {
  color: var(--el-text-color-secondary);
  text-align: center;
  padding: 40px 0;
}

.wsm-results {
  display: flex;
  flex-direction: column;
  gap: 8px;
}
.result-item {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 12px 16px;
  border-radius: 8px;
  background: var(--el-bg-color);
  border: 1px solid var(--el-border-color-light);
  cursor: pointer;
}
.result-item:hover {
  border-color: var(--el-color-primary-light-5);
}
.r-title {
  flex: 1;
  min-width: 0;
  overflow: hidden;
  white-space: nowrap;
  text-overflow: ellipsis;
}

.wsm-workspaces {
  display: flex;
  flex-direction: column;
  gap: 16px;
}
.workspace {
  background: var(--el-bg-color);
  border: 1px solid var(--el-border-color-light);
  border-radius: 8px;
  padding: 12px 16px;
}
.ws-header {
  display: flex;
  align-items: center;
  gap: 12px;
  margin-bottom: 8px;
}
.ws-name {
  font-weight: 600;
}
.ws-count {
  color: var(--el-text-color-secondary);
  font-size: 12px;
}
.ws-ops {
  margin-left: auto;
  display: flex;
  gap: 4px;
}
.ws-convs {
  display: flex;
  flex-direction: column;
  gap: 6px;
}
.conv-item {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 8px 12px;
  border-radius: 6px;
  cursor: pointer;
}
.conv-item:hover {
  background: var(--el-fill-color-light);
}
.conv-item.active {
  background: var(--el-color-primary-light-9);
}
.c-title {
  flex: 1;
  min-width: 0;
  overflow: hidden;
  white-space: nowrap;
  text-overflow: ellipsis;
}
.c-ops {
  display: flex;
  gap: 4px;
}
.ws-empty {
  color: var(--el-text-color-secondary);
  font-size: 13px;
  padding: 4px 12px;
}
</style>
