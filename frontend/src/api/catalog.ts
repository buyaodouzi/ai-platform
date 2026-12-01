import http from './http'
import type { Mcp, Plugin, Skill } from '@/types'

// 目录 + 用户配置接口：从管理后台读目录，用户安装/启用持久化到后端
function catalogApi(resource: string) {
  return {
    list: () => http.get<any[]>(`/${resource}`).then((r) => r.data),
    install: (id: number) => http.post(`/${resource}/${id}/install`).then((r) => r.data),
    uninstall: (id: number) => http.post(`/${resource}/${id}/uninstall`).then((r) => r.data),
    toggle: (id: number) => http.post(`/${resource}/${id}/toggle`).then((r) => r.data),
  }
}

export const skillsApi = catalogApi('skills')
export const mcpsApi = catalogApi('mcps')
export const pluginsApi = catalogApi('plugins')

export function listSkills() {
  return skillsApi.list() as Promise<Skill[]>
}
export function listMcps() {
  return mcpsApi.list() as Promise<Mcp[]>
}
export function listPlugins() {
  return pluginsApi.list() as Promise<Plugin[]>
}
