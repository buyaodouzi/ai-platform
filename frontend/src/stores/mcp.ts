import { computed, ref } from 'vue'
import { defineStore } from 'pinia'

import type { Mcp } from '@/types'

// 静态数据：模拟管理后台发布的 MCP 服务器目录
const MOCK_MCPS: Mcp[] = [
  { id: 1, name: '文件系统', description: '访问本地文件系统，读写与管理文件', version: '1.0.0', author: '官方', category: '系统', tags: ['文件', '读写'], installed: true, enabled: true },
  { id: 2, name: '数据库查询', description: '连接 MySQL/PostgreSQL 执行查询', version: '1.3.0', author: '官方', category: '数据', tags: ['数据库', 'SQL'], installed: true, enabled: true },
  { id: 3, name: '浏览器自动化', description: '控制浏览器完成网页操作与抓取', version: '0.9.0', author: '社区', category: '网络', tags: ['浏览器', '自动化'], installed: true, enabled: false },
  { id: 4, name: 'GitHub', description: '查询仓库、Issue、PR 等 GitHub 数据', version: '1.1.2', author: '社区', category: '开发', tags: ['GitHub', '代码'], installed: false, enabled: false },
  { id: 5, name: '天气查询', description: '查询全球城市实时天气与预报', version: '0.7.0', author: '社区', category: '生活', tags: ['天气', '查询'], installed: false, enabled: false },
]

export const useMcpStore = defineStore('mcp', () => {
  const mcps = ref<Mcp[]>(MOCK_MCPS.map((m) => ({ ...m })))

  const installedMcps = computed(() => mcps.value.filter((m) => m.installed))

  function getById(id: number): Mcp | undefined {
    return mcps.value.find((m) => m.id === id)
  }

  function toggleEnabled(id: number) {
    const m = mcps.value.find((m) => m.id === id)
    if (m) m.enabled = !m.enabled
  }

  function install(id: number) {
    const m = mcps.value.find((m) => m.id === id)
    if (m) {
      m.installed = true
      m.enabled = true
    }
  }

  function uninstall(id: number) {
    const m = mcps.value.find((m) => m.id === id)
    if (m) {
      m.installed = false
      m.enabled = false
    }
  }

  return { mcps, installedMcps, getById, toggleEnabled, install, uninstall }
})
