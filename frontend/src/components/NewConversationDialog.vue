<template>
  <el-dialog
    v-model="store.createDialogVisible"
    title="新增会话"
    width="480px"
    @open="onOpen"
  >
    <el-form label-width="55px">
      <el-form-item label="工作区">
        <el-select v-model="form.workspace_id">
          <el-option
            v-for="w in store.workspaces"
            :key="w.id"
            :label="w.name"
            :value="w.id"
          />
        </el-select>
      </el-form-item>
      <el-form-item label="模型">
        <el-select v-model="form.model" placeholder="请选择模型">
          <el-option
            v-for="m in models"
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
import { reactive, ref } from 'vue'
import { ElMessage } from 'element-plus'

import { listModels } from '@/api/models'
import { useConversationStore } from '@/stores/conversation'

const store = useConversationStore()

const models = ref<string[]>([])
const form = reactive<{ workspace_id: number | ''; model: string }>({
  workspace_id: '',
  model: '',
})

async function onOpen() {
  form.workspace_id = store.workspaces[0]?.id ?? ''
  form.model = ''
  try {
    models.value = await listModels()
    form.model = models.value[0] ?? ''
  } catch {
    models.value = []
    form.model = ''
  }
}

async function onConfirm() {
  if (form.workspace_id === '') {
    ElMessage.warning('请选择工作区')
    return
  }
  if (!form.model) {
    ElMessage.warning('请选择模型')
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
