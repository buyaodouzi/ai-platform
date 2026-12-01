import http from './http'
import type { Mcp, Plugin, Skill } from '@/types'

// 目录接口：从管理后台读取已发布（published）的 skill/mcp/插件
export function listSkills() {
  return http.get<Skill[]>('/skills').then((r) => r.data)
}

export function listMcps() {
  return http.get<Mcp[]>('/mcps').then((r) => r.data)
}

export function listPlugins() {
  return http.get<Plugin[]>('/plugins').then((r) => r.data)
}
