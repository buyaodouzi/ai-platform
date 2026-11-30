import http from './http'
import type { Agent } from '@/types'

export function listAgents() {
  return http.get<Agent[]>('/agents').then((r) => r.data)
}

export function createAgent(payload: Partial<Agent>) {
  return http.post<Agent>('/agents', payload).then((r) => r.data)
}

export function updateAgent(id: number, payload: Partial<Agent>) {
  return http.patch<Agent>(`/agents/${id}`, payload).then((r) => r.data)
}

export function deleteAgent(id: number) {
  return http.delete(`/agents/${id}`).then((r) => r.data)
}
