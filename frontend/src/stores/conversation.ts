import { defineStore } from 'pinia'
import { ref } from 'vue'

import {
  copyConversation as copyConversationApi,
  createConversation,
  deleteConversation as deleteConversationApi,
  getConversation,
  listConversations,
  streamChat,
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

  let loaded = false
  let loadPromise: Promise<void> | null = null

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

  // 默认打开「第一个有会话的工作区」的第一个会话；
  // 若靠前的工作区没有任何会话，则按工作区顺序顺位向后找
  async function loadInitialConversation() {
    if (current.value) return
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
  ) {
    const conv = await createConversation({
      workspace_id: workspaceId,
      model,
      mode,
      agent_id: agentId,
      agent_name: agentName,
    })
    current.value = conv
    messages.value = []
    await fetchConversations()
    return conv
  }

  async function send(content: string) {
    if (!current.value) return
    const convId = current.value.id
    const startTime = Date.now()

    // 乐观添加用户消息
    messages.value.push({
      id: -Date.now(),
      conversation_id: convId,
      role: 'user',
      content,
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

    await streamChat(convId, content, (event) => {
      if (event.type === 'reasoning') {
        messages.value[assistantIdx].reasoning_content =
          (messages.value[assistantIdx].reasoning_content ?? '') +
          (event.content ?? '')
      } else if (event.type === 'delta') {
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
          messages.value[assistantIdx] = event.message
          if (existingCalls) {
            messages.value[assistantIdx].tool_calls = existingCalls
          }
        }
        messages.value[assistantIdx].elapsed_ms = Date.now() - startTime
      } else if (event.type === 'error') {
        messages.value[assistantIdx].content = event.content ?? '模型调用失败'
        messages.value[assistantIdx].elapsed_ms = Date.now() - startTime
      }
    })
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
    fetchConversations,
    fetchWorkspaces,
    loadAll,
    loadInitialConversation,
    openCreateDialog,
    closeCreateDialog,
    openConversation,
    newConversation,
    send,
    copyConversation,
    moveConversation,
    deleteConversation,
  }
})
