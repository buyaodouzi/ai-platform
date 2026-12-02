<template>
  <div class="rag-view">
    <h2 class="view-title">RAG 知识库</h2>

    <!-- 上传区 -->
    <div class="upload-section">
      <div class="field-inline">
        <span class="field-label">简介</span>
        <el-input
          v-model="description"
          placeholder="请输入文档简介（可选）"
          class="desc-input"
          clearable
        />
      </div>
      <el-upload
        :auto-upload="false"
        :show-file-list="false"
        accept=".pdf,.docx,.md,.txt"
        :on-change="onFileChange"
      >
        <el-button type="primary">
          <el-icon><Upload /></el-icon>
          <span>选择文档</span>
        </el-button>
      </el-upload>
      <el-button
        v-if="selectedFile"
        type="success"
        :loading="store.uploading"
        @click="onUpload"
      >
        上传
      </el-button>
      <span v-if="selectedFile" class="file-name" :title="selectedFile.name">
        {{ selectedFile.name }}
      </span>
    </div>

    <!-- 文档列表 -->
    <el-table
      :data="store.documents"
      v-loading="store.loading"
      class="doc-table"
      empty-text="暂无文档，请上传"
    >
      <el-table-column
        prop="name"
        label="文档名称"
        min-width="180"
        show-overflow-tooltip
      />
      <el-table-column prop="ext" label="类型" width="80" />
      <el-table-column prop="uploader_name" label="上传人员" width="110" />
      <el-table-column label="上传日期" width="170">
        <template #default="{ row }">{{ formatDate(row.created_at) }}</template>
      </el-table-column>
      <el-table-column prop="chunk_count" label="切片数" width="80" />
      <el-table-column label="状态" width="90">
        <template #default="{ row }">
          <el-tag v-if="row.status === 'ready'" type="success" size="small">
            已完成
          </el-tag>
          <el-tag v-else-if="row.status === 'processing'" type="warning" size="small">
            处理中
          </el-tag>
          <el-tag v-else-if="row.status === 'pending'" type="info" size="small">
            待处理
          </el-tag>
          <el-tag v-else type="danger" size="small">失败</el-tag>
        </template>
      </el-table-column>
      <el-table-column label="操作" width="90">
        <template #default="{ row }">
          <el-button link type="danger" @click="onDelete(row)">删除</el-button>
        </template>
      </el-table-column>
    </el-table>
  </div>
</template>

<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { Upload } from '@element-plus/icons-vue'
import type { UploadFile } from 'element-plus'

import { useDocumentStore } from '@/stores/document'
import type { Document } from '@/types'

const store = useDocumentStore()

const description = ref('')
const selectedFile = ref<File | null>(null)

function onFileChange(file: UploadFile) {
  if (file.raw) selectedFile.value = file.raw
}

async function onUpload() {
  if (!selectedFile.value) return
  try {
    await store.upload(selectedFile.value, description.value.trim() || undefined)
    ElMessage.success('上传成功')
    selectedFile.value = null
    description.value = ''
  } catch {
    // 错误已由 http 拦截器提示
  }
}

async function onDelete(row: Document) {
  await ElMessageBox.confirm(`确定删除文档「${row.name}」吗？`, '删除确认', {
    type: 'warning',
  })
  await store.remove(row.id)
  ElMessage.success('已删除')
}

function formatDate(s: string) {
  if (!s) return '-'
  return new Date(s).toLocaleString('zh-CN', { hour12: false })
}

onMounted(() => store.fetchDocuments())
</script>

<style scoped>
.rag-view {
  display: flex;
  flex-direction: column;
  gap: 16px;
}
.view-title {
  margin: 0;
}
.upload-section {
  display: flex;
  align-items: center;
  gap: 12px;
  padding: 16px;
  background: var(--el-bg-color);
  border: 1px solid var(--el-border-color-light);
  border-radius: 8px;
  flex-wrap: wrap;
}
.desc-input {
  width: 280px;
}
.file-name {
  color: var(--el-text-color-secondary);
  font-size: 13px;
  max-width: 320px;
  overflow: hidden;
  white-space: nowrap;
  text-overflow: ellipsis;
}
.doc-table {
  background: var(--el-bg-color);
  border-radius: 8px;
}
</style>
