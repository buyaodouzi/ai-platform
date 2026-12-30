import { defineStore } from 'pinia'
import { ref } from 'vue'

import {
  approveOrchestration,
  copyConversation as copyConversationApi,
  createConversation,
  deleteConversation as deleteConversationApi,
  getConversation,
  listConversations,
  streamChat,
  streamOrchestrate,
  updateConversation,
} from '@/api/conversations'
import { listWorkspaces } from '@/api/workspaces'
import type { Citation, Conversation, Message, Workspace } from '@/types'

function parseCitations(output: string): Citation[] {
  const citations: Citation[] = []
  const regex = /【(\d+)】《([^》]+)》：([\s\S]*?)(?=【\d+】|$)/g
  let m: RegExpExecArray | null
  while ((m = regex.exec(output))) {
    citations.push({
      index: Number(m[1]),
      document_name: m[2],
      content: m[3].trim(),
    })
  }
  return citations
}

export const useConversationStore = defineStore('conversation', () => {
  const conversations = ref<Conversation[]>([])
  const workspaces = ref<Workspace[]>([])
  const current = ref<Conversation | null>(null)
  const messages = ref<Message[]>([])
  const loading = ref(false)
  const createDialogVisible = ref(false)
  const pendingApproval = ref(false)

  let loaded = false
  let loadPromise: Promise<void> | null = null

  // 记住上次打开的会话，刷新后自动恢复
  const LAST_CONV_KEY = 'ai_platform_last_conversation_id'

  function readLastConvId(): number | null {
    try {
      const v = localStorage.getItem(LAST_CONV_KEY)
      const n = v ? Number(v) : NaN
      return Number.isFinite(n) && n > 0 ? n : null
    } catch {
      return null
    }
  }

  function writeLastConvId(id: number) {
    try {
      localStorage.setItem(LAST_CONV_KEY, String(id))
    } catch {
      /* ignore */
    }
  }

  function clearLastConvId() {
    try {
      localStorage.removeItem(LAST_CONV_KEY)
    } catch {
      /* ignore */
    }
  }

  async function fetchConversations(search?: string) {
    conversations.value = await listConversations(search)
  }

  async function fetchWorkspaces() {
    workspaces.value = await listWorkspaces()
  }

  // 一次性加载，避免多个组件重复请求
  async function loadAll() {
    if (loaded) return
    if (!loadPromise) {
      loadPromise = (async () => {
        try {
          await Promise.all([fetchWorkspaces(), fetchConversations()])
          loaded = true
        } catch {
          loaded = false
        } finally {
          loadPromise = null
        }
      })()
    }
    await loadPromise
  }

  // 优先恢复上次打开的会话（若仍存在），否则回退到
  // 「第一个有会话的工作区」的第一个会话
  async function loadInitialConversation() {
    if (current.value) return
    const lastId = readLastConvId()
    if (lastId != null && conversations.value.some((c) => c.id === lastId)) {
      await openConversation(lastId)
      return
    }
    for (const ws of workspaces.value) {
      const conv = conversations.value.find((c) => c.workspace_id === ws.id)
      if (conv) {
        await openConversation(conv.id)
        return
      }
    }
  }

  function openCreateDialog() {
    createDialogVisible.value = true
  }

  function closeCreateDialog() {
    createDialogVisible.value = false
  }

  async function openConversation(id: number) {
    loading.value = true
    try {
      const conv = await getConversation(id)
      current.value = conv
      messages.value = conv.messages ?? []
      writeLastConvId(id)
    } finally {
      loading.value = false
    }
  }

  async function newConversation(
    workspaceId?: number,
    model?: string,
    mode?: string,
    agentId?: number,
    agentName?: string,
    orchestrationId?: number,
    orchestrationName?: string,
  ) {
    const conv = await createConversation({
      workspace_id: workspaceId,
      model,
      mode,
      agent_id: agentId,
      agent_name: agentName,
      orchestration_id: orchestrationId,
      orchestration_name: orchestrationName,
    })
    current.value = conv
    messages.value = []
    writeLastConvId(conv.id)
    await fetchConversations()
    return conv
  }

  async function send(content: string, imageDataUrl?: string | null) {
    if (!current.value) return
    const convId = current.value.id
    const startTime = Date.now()

    // data URL → 裸 base64（后端契约），同时保留 data URL 供前端回显
    const imageRaw = imageDataUrl ? (imageDataUrl.split(',')[1] ?? null) : null

    // 乐观添加用户消息
    messages.value.push({
      id: -Date.now(),
      conversation_id: convId,
      role: 'user',
      content,
      image_base64: imageDataUrl ?? null,
      created_at: '',
    })

    // 助手占位
    const assistantIdx = messages.value.length
    messages.value.push({
      id: -Date.now() - 1,
      conversation_id: convId,
      role: 'assistant',
      content: '',
      reasoning_content: '',
      created_at: '',
    })

    // 编排模式：主管拆解 → 成员执行 → 汇总（可能触发人机审批）
    // 主管拆解与步骤执行过程写入 reasoning_content（可折叠的「思考过程」），
    // 最终回答写入 content，与 deepseek harness 的思考/回答交互一致
    if (current.value.mode === 'orchestration') {
      await streamOrchestrate(convId, content, (event) => {
        const msg = messages.value[assistantIdx]
        if (event.type === 'plan') {
          if (event.mode === 'chat') {
            // 普通对话：无拆解，等 done 直接落最终回答
            msg.content = ''
          } else {
            const steps = event.steps ?? []
            let text = `主管拆解为 ${steps.length} 步：\n`
            steps.forEach((s, i) => {
              text += `${i + 1}. ${s.instruction}\n`
            })
            msg.reasoning_content = text
            msg.content = ''
          }
        } else if (event.type === 'step_start') {
          msg.reasoning_content =
            (msg.reasoning_content ?? '') +
            `\n🔧 步骤${event.step}：${event.agent} 执行中…`
        } else if (event.type === 'step_done') {
          msg.reasoning_content =
            (msg.reasoning_content ?? '') +
            (event.failed
              ? `\n⚠️ 步骤${event.step} 失败（已降级，主管补位）`
              : `\n✅ 步骤${event.step} 完成`)
        } else if (event.type === 'approval_request') {
          pendingApproval.value = true
          msg.content = event.content ?? ''
          msg.elapsed_ms = Date.now() - startTime
        } else if (event.type === 'done') {
          const reasoning = msg.reasoning_content
          if (event.message) {
            messages.value[assistantIdx] = event.message
            if (reasoning) messages.value[assistantIdx].reasoning_content = reasoning
          }
          messages.value[assistantIdx].elapsed_ms = Date.now() - startTime
        } else if (event.type === 'error') {
          msg.content = event.content ?? '编排执行失败'
          msg.elapsed_ms = Date.now() - startTime
        }
      })
      return
    }

    await streamChat(convId, content, (event) => {
      if (event.type === 'reasoning') {
        messages.value[assistantIdx].reasoning_content =
          (messages.value[assistantIdx].reasoning_content ?? '') +
          (event.content ?? '')      } else if (event.type === 'delta') {
        messages.value[assistantIdx].content += event.content ?? ''
      } else if (event.type === 'tool_call') {
        const msg = messages.value[assistantIdx]
        if (!msg.tool_calls) msg.tool_calls = []
        msg.tool_calls.push({ name: event.name ?? '' })
      } else if (event.type === 'tool_result') {
        const msg = messages.value[assistantIdx]
        const calls = msg.tool_calls ?? []
        if (calls.length > 0) {
          const last = calls[calls.length - 1]
          last.output = event.output
          if (last.name === 'kb_search') {
            last.citations = parseCitations(event.output ?? '')
          }
        }
      } else if (event.type === 'done') {
        if (event.message) {
          // 后端消息不含 tool_calls（不落库），保留流式期间积累的记录
          const existingCalls = messages.value[assistantIdx].tool_calls
          const existingReasoning = messages.value[assistantIdx].reasoning_content
          messages.value[assistantIdx] = event.message
          if (existingCalls) {
            messages.value[assistantIdx].tool_calls = existingCalls
          }
          if (existingReasoning) {
            messages.value[assistantIdx].reasoning_content = existingReasoning
          }
        }
        messages.value[assistantIdx].elapsed_ms = Date.now() - startTime
      } else if (event.type === 'error') {
        messages.value[assistantIdx].content = event.content ?? '模型调用失败'
        messages.value[assistantIdx].elapsed_ms = Date.now() - startTime
      }
    }, imageRaw)
  }

  async function approve(reject = false) {
    if (!current.value) return
    const convId = current.value.id
    const res = await approveOrchestration(convId, !reject)
    pendingApproval.value = false
    const idx = messages.value.length - 1
    if (messages.value[idx]?.role !== 'assistant') return
    if (!reject && res.message) {
      messages.value[idx] = res.message
    } else if (reject) {
      messages.value[idx].content = '已驳回，未生成最终回答'
    }
  }

  async function copyConversation(id: number, workspaceId?: number) {
    await copyConversationApi(id, workspaceId)
    await fetchConversations()
  }

  async function moveConversation(id: number, workspaceId: number) {
    await updateConversation(id, { workspace_id: workspaceId })
    await fetchConversations()
    if (current.value?.id === id) {
      await openConversation(id)
    }
  }

  async function deleteConversation(id: number) {
    await deleteConversationApi(id)
    if (current.value?.id === id) {
      current.value = null
      messages.value = []
      clearLastConvId()
    }
    await fetchConversations()
  }

  return {
    conversations,
    workspaces,
    current,
    messages,
    loading,
    createDialogVisible,
    pendingApproval,
    fetchConversations,
    fetchWorkspaces,
    loadAll,
    loadInitialConversation,
    openCreateDialog,
    closeCreateDialog,
    openConversation,
    newConversation,
    send,
    approve,
    copyConversation,
    moveConversation,
    deleteConversation,
  }
})
