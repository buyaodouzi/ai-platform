import http from './http'
import { useAuthStore } from '@/stores/auth'
import type { Conversation, Message } from '@/types'

export interface StreamEvent {
  type:
    | 'user'
    | 'reasoning'
    | 'delta'
    | 'done'
    | 'error'
    | 'tool_call'
    | 'tool_result'
    | 'plan'
    | 'step_start'
    | 'step_done'
    | 'approval_request'
  message?: Message
  content?: string
  name?: string
  output?: string
  steps?: Array<{ agent_id: number; instruction: string }>
  step?: number
  agent?: string
  instruction?: string
  failed?: boolean
  mode?: string
}

export function listConversations(search?: string) {
  return http
    .get<Conversation[]>('/conversations', {
      params: search ? { search } : {},
    })
    .then((r) => r.data)
}

export function getConversation(id: number) {
  return http.get<Conversation>(`/conversations/${id}`).then((r) => r.data)
}

export function createConversation(payload: {
  title?: string
  workspace_id?: number
  model?: string
  reasoning_level?: string
  mode?: string
  agent_id?: number
  agent_name?: string
  orchestration_id?: number
  orchestration_name?: string
}) {
  return http.post<Conversation>('/conversations', payload).then((r) => r.data)
}

export function updateConversation(
  id: number,
  payload: {
    title?: string
    workspace_id?: number
    model?: string
    reasoning_level?: string
    mode?: string
    agent_id?: number
    agent_name?: string
  },
) {
  return http
    .patch<Conversation>(`/conversations/${id}`, payload)
    .then((r) => r.data)
}

export function copyConversation(id: number, workspace_id?: number) {
  return http
    .post<Conversation>(`/conversations/${id}/copy`, { workspace_id })
    .then((r) => r.data)
}

export function deleteConversation(id: number) {
  return http.delete(`/conversations/${id}`).then((r) => r.data)
}

async function streamSse(
  path: string,
  body: unknown,
  onEvent: (event: StreamEvent) => void,
) {
  const auth = useAuthStore()
  const base = import.meta.env.VITE_API_BASE_URL ?? '/api/v1'
  const resp = await fetch(`${base}${path}`, {
    method: 'POST',
    headers: {
      'Content-Type': 'application/json',
      Authorization: `Bearer ${auth.token}`,
    },
    body: JSON.stringify(body),
  })
  if (!resp.ok) {
    throw new Error(`HTTP ${resp.status}`)
  }
  const reader = resp.body!.getReader()
  const decoder = new TextDecoder()
  let buffer = ''
  while (true) {
    const { done, value } = await reader.read()
    if (done) break
    buffer += decoder.decode(value, { stream: true })
    const chunks = buffer.split('\n\n')
    buffer = chunks.pop() ?? ''
    for (const chunk of chunks) {
      const line = chunk.split('\n').find((l) => l.startsWith('data: '))
      if (!line) continue
      try {
        onEvent(JSON.parse(line.slice(6)) as StreamEvent)
      } catch {
        // 忽略解析失败
      }
    }
  }
}

export function streamMessage(
  id: number,
  content: string,
  onEvent: (event: StreamEvent) => void,
  imageBase64?: string | null,
) {
  return streamSse(
    `/conversations/${id}/messages`,
    { role: 'user', content, image_base64: imageBase64 ?? null },
    onEvent,
  )
}

export function streamChat(
  id: number,
  content: string,
  onEvent: (event: StreamEvent) => void,
  imageBase64?: string | null,
) {
  return streamSse(
    `/conversations/${id}/chat`,
    { content, image_base64: imageBase64 ?? null },
    onEvent,
  )
}

export function streamOrchestrate(
  id: number,
  content: string,
  onEvent: (event: StreamEvent) => void,
) {
  return streamSse(`/conversations/${id}/orchestrate`, { content }, onEvent)
}

export function approveOrchestration(id: number, approved: boolean) {
  return http
    .post<{ ok: boolean; rejected?: boolean; message?: Message }>(
      `/conversations/${id}/approval`,
      { approved },
    )
    .then((r) => r.data)
}

export interface OrchestrationItem {
  id: number
  name: string
  description: string | null
}
export function listOrchestrations() {
  return http.get<OrchestrationItem[]>('/orchestrations').then((r) => r.data)
}
