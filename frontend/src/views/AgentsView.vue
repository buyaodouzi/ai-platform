<template>
  <div class="agents">
    <div class="toolbar">
      <h3>智能体</h3>
      <el-button type="primary" @click="openDialog()">新建智能体</el-button>
    </div>

    <el-row :gutter="16">
      <el-col v-for="a in agents" :key="a.id" :span="8">
        <el-card class="agent-card">
          <template #header>
            <div class="card-header">
              <span>{{ a.name }}</span>
              <div>
                <el-button link type="primary" @click="openDialog(a)">
                  编辑
                </el-button>
                <el-button link type="danger" @click="onDelete(a.id)">
                  删除
                </el-button>
              </div>
            </div>
          </template>
          <p class="desc">{{ a.description || '暂无描述' }}</p>
          <el-tag size="small">{{ a.model }}</el-tag>
        </el-card>
      </el-col>
    </el-row>

    <el-dialog
      v-model="dialogVisible"
      :title="editing ? '编辑智能体' : '新建智能体'"
      width="520px"
    >
      <el-form :model="form" label-width="90px">
        <el-form-item label="名称">
          <el-input v-model="form.name" />
        </el-form-item>
        <el-form-item label="描述">
          <el-input v-model="form.description" type="textarea" />
        </el-form-item>
        <el-form-item label="模型">
          <el-input v-model="form.model" />
        </el-form-item>
        <el-form-item label="系统提示">
          <el-input
            v-model="form.system_prompt"
            type="textarea"
            :rows="4"
          />
        </el-form-item>
        <el-form-item label="温度">
          <el-slider
            v-model="form.temperature"
            :min="0"
            :max="2"
            :step="0.1"
          />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="dialogVisible = false">取消</el-button>
        <el-button type="primary" @click="onSave">保存</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup lang="ts">
import { ElMessage, ElMessageBox } from 'element-plus'
import { onMounted, reactive, ref } from 'vue'

import {
  createAgent,
  deleteAgent,
  listAgents,
  updateAgent,
} from '@/api/agents'
import type { Agent } from '@/types'

const agents = ref<Agent[]>([])
const dialogVisible = ref(false)
const editing = ref<Agent | null>(null)

const form = reactive({
  name: '',
  description: '',
  model: 'deepseek-chat',
  system_prompt: '',
  temperature: 0.7,
})

const emptyForm = {
  name: '',
  description: '',
  model: 'deepseek-chat',
  system_prompt: '',
  temperature: 0.7,
}

function openDialog(agent?: Agent) {
  editing.value = agent ?? null
  if (agent) {
    Object.assign(form, {
      name: agent.name,
      description: agent.description ?? '',
      model: agent.model,
      system_prompt: agent.system_prompt ?? '',
      temperature: agent.temperature,
    })
  } else {
    Object.assign(form, emptyForm)
  }
  dialogVisible.value = true
}

async function load() {
  agents.value = await listAgents()
}

async function onSave() {
  if (!form.name) return
  if (editing.value) {
    await updateAgent(editing.value.id, { ...form })
  } else {
    await createAgent({ ...form })
  }
  ElMessage.success('已保存')
  dialogVisible.value = false
  await load()
}

async function onDelete(id: number) {
  await ElMessageBox.confirm('确定删除该智能体吗？', '提示', {
    type: 'warning',
  })
  await deleteAgent(id)
  ElMessage.success('已删除')
  await load()
}

onMounted(load)
</script>

<style scoped>
.toolbar {
  display: flex;
  justify-content: space-between;
  align-items: center;
  margin-bottom: 16px;
}
.agent-card {
  margin-bottom: 16px;
}
.card-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
}
.desc {
  color: var(--el-text-color-secondary);
  min-height: 40px;
  margin-bottom: 12px;
}
</style>
