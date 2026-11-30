<template>
  <el-dialog
    v-model="store.createDialogVisible"
    title="新增会话"
    width="440px"
    @open="onOpen"
  >
    <el-form label-width="80px">
      <el-form-item label="工作区">
        <el-select v-model="form.workspace_id" style="width: 100%">
          <el-option
            v-for="w in store.workspaces"
            :key="w.id"
            :label="w.name"
            :value="w.id"
          />
        </el-select>
      </el-form-item>
      <el-form-item label="模型">
        <el-select v-model="form.model" style="width: 100%">
          <el-option
            v-for="m in MODELS"
            :key="m"
            :label="m"
            :value="m"
          />
        </el-select>
      </el-form-item>
    </el-form>
    <template #footer>
      <el-button @click="store.closeCreateDialog()">取消</el-button>
      <el-button type="primary" @click="onConfirm">创建</el-button>
    </template>
  </el-dialog>
</template>

<script setup lang="ts">
import { reactive } from 'vue'
import { ElMessage } from 'element-plus'

import { useConversationStore } from '@/stores/conversation'
import { MODELS } from '@/types'

const store = useConversationStore()

const form = reactive<{ workspace_id: number | ''; model: string }>({
  workspace_id: '',
  model: MODELS[0],
})

function onOpen() {
  form.workspace_id = store.workspaces[0]?.id ?? ''
  form.model = MODELS[0]
}

async function onConfirm() {
  if (form.workspace_id === '') {
    ElMessage.warning('请选择工作区')
    return
  }
  await store.newConversation(
    form.workspace_id as number,
    form.model,
  )
  store.closeCreateDialog()
  ElMessage.success('已创建会话')
}
</script>
