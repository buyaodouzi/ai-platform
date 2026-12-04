import http from './http'

export function listModels() {
  return http.get<string[]>('/models').then((r) => r.data)
}

export interface AgentItem {
  id: number
  name: string
  model: string
  description?: string | null
}

export function listAgents() {
  return http.get<AgentItem[]>('/agents').then((r) => r.data)
}
