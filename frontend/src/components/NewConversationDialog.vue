<template>
  <el-dialog
    v-model="store.createDialogVisible"
    title="新增会话"
    width="480px"
    @open="onOpen"
  >
    <el-form label-width="70px">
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
      <el-form-item label="类型">
        <el-radio-group v-model="form.mode">
          <el-radio value="model">模型</el-radio>
          <el-radio value="agent">智能体</el-radio>
        </el-radio-group>
      </el-form-item>
      <el-form-item v-if="form.mode === 'model'" label="模型">
        <el-select v-model="form.model" placeholder="请选择模型">
          <el-option v-for="m in models" :key="m" :label="m" :value="m" />
        </el-select>
      </el-form-item>
      <el-form-item v-else label="智能体">
        <el-select v-model="form.agent_id" placeholder="请选择智能体">
          <el-option v-for="a in agents" :key="a.id" :label="a.name" :value="a.id" />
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

import { listAgents, listModels, type AgentItem } from '@/api/models'
import { useConversationStore } from '@/stores/conversation'

const store = useConversationStore()

const models = ref<string[]>([])
const agents = ref<AgentItem[]>([])
const form = reactive<{
  workspace_id: number | ''
  mode: 'model' | 'agent'
  model: string
  agent_id: number | ''
}>({
  workspace_id: '',
  mode: 'model',
  model: '',
  agent_id: '',
})

async function onOpen() {
  form.workspace_id = store.workspaces[0]?.id ?? ''
  form.mode = 'model'
  form.model = ''
  form.agent_id = ''
  try {
    models.value = await listModels()
    form.model = models.value[0] ?? ''
    agents.value = await listAgents()
    form.agent_id = agents.value[0]?.id ?? ''
  } catch {
    models.value = []
    agents.value = []
    form.agent_id = ''
  }
}

async function onConfirm() {
  if (form.workspace_id === '') {
    ElMessage.warning('请选择工作区')
    return
  }
  if (form.mode === 'model') {
    if (!form.model) {
      ElMessage.warning('请选择模型')
      return
    }
    await store.newConversation(form.workspace_id as number, form.model)
  } else {
    if (form.agent_id === '') {
      ElMessage.warning('请选择智能体')
      return
    }
    const agent = agents.value.find((a) => a.id === form.agent_id)
    await store.newConversation(
      form.workspace_id as number,
      agent?.model ?? '',
      'agent',
      form.agent_id as number,
      agent?.name ?? '',
    )
  }
  store.closeCreateDialog()
  ElMessage.success('已创建会话')
}
</script>
