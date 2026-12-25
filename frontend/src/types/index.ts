export const MODELS = ['deepseek-v4-flash', 'deepseek-v4-pro'] as const

export const REASONING_LEVELS = [
  { value: 'low', label: '快速' },
  { value: 'medium', label: '均衡' },
  { value: 'high', label: '深度' },
] as const

export interface Token {
  access_token: string
  token_type: string
}

export interface LoginRequest {
  username: string
  password: string
}

export interface RegisterRequest {
  email: string
  username: string
  password: string
}

export interface User {
  id: number
  email: string
  username: string
  is_active: boolean
  is_superuser: boolean
  created_at: string
}

export interface Workspace {
  id: number
  name: string
  created_at: string
  updated_at: string
}

export interface Agent {
  id: number
  name: string
  description?: string | null
  model: string
  system_prompt?: string | null
  temperature: number
  is_active: boolean
  created_at: string
  updated_at: string
}

export interface Skill {
  id: number
  name: string
  description: string | null
  version: string
  status: string
  installed: boolean
  enabled: boolean
}

export interface Mcp {
  id: number
  name: string
  description: string | null
  version: string
  status: string
  installed: boolean
  enabled: boolean
}

export interface Document {
  id: number
  name: string
  ext: string | null
  size: number | null
  status: string
  chunk_count: number
  owner_id: number
  uploader_name: string | null
  created_at: string
}

export type MessageRole = 'system' | 'user' | 'assistant'

export interface Citation {
  index: number
  document_name: string
  content: string
}

export interface ToolCall {
  name: string
  output?: string
  citations?: Citation[]
}

export interface Message {
  id: number
  conversation_id: number
  role: MessageRole
  content: string
  reasoning_content?: string | null
  /** L1 章节卡片标记：novel_chapter = 小说章节正文（前端渲染章节卡片） */
  message_type?: string | null
  elapsed_ms?: number
  tool_calls?: ToolCall[]
  /** 乐观添加的用户消息存完整 data URL（用于前端回显）；后端契约是裸 base64，发送时由 store 剥离前缀 */
  image_base64?: string | null
  created_at: string
}

export interface Conversation {
  id: number
  title: string
  user_id: number
  workspace_id: number | null
  workspace_name?: string | null
  model: string
  reasoning_level: string
  mode: string
  agent_id?: number | null
  agent_name?: string | null
  orchestration_id?: number | null
  orchestration_name?: string | null
  created_at: string
  updated_at: string
  messages?: Message[]
}

export interface MessageReply {
  user_message: Message
  assistant_message: Message | null
}
