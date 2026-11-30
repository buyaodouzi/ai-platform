import http from './http'
import type { Workspace } from '@/types'

export function listWorkspaces() {
  return http.get<Workspace[]>('/workspaces').then((r) => r.data)
}

export function createWorkspace(name: string) {
  return http.post<Workspace>('/workspaces', { name }).then((r) => r.data)
}

export function updateWorkspace(id: number, name: string) {
  return http.patch<Workspace>(`/workspaces/${id}`, { name }).then((r) => r.data)
}

export function deleteWorkspace(id: number) {
  return http.delete(`/workspaces/${id}`).then((r) => r.data)
}
