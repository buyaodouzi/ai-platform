import { computed, ref } from 'vue'
import { defineStore } from 'pinia'

import type { Plugin } from '@/types'

// 静态数据：模拟管理后台发布的插件目录
const MOCK_PLUGINS: Plugin[] = [
  { id: 1, name: '代码高亮', description: '对话中的代码块语法高亮显示', version: '1.0.0', author: '官方', category: '显示', tags: ['代码', '高亮'], installed: true, enabled: true },
  { id: 2, name: 'Markdown 预览', description: '渲染 Markdown 格式的回答内容', version: '1.2.0', author: '官方', category: '显示', tags: ['Markdown', '渲染'], installed: true, enabled: true },
  { id: 3, name: '剪贴板增强', description: '一键复制回答内容并保留格式', version: '0.8.0', author: '社区', category: '效率', tags: ['剪贴板', '复制'], installed: true, enabled: false },
  { id: 4, name: '语音输入', description: '语音转文字输入，支持多语言', version: '0.6.0', author: '社区', category: '输入', tags: ['语音', '输入'], installed: false, enabled: false },
  { id: 5, name: '深色主题', description: '为对话界面提供深色配色方案', version: '1.0.1', author: '官方', category: '外观', tags: ['主题', '深色'], installed: false, enabled: false },
]

export const usePluginStore = defineStore('plugin', () => {
  const plugins = ref<Plugin[]>(MOCK_PLUGINS.map((p) => ({ ...p })))

  const installedPlugins = computed(() => plugins.value.filter((p) => p.installed))

  function getById(id: number): Plugin | undefined {
    return plugins.value.find((p) => p.id === id)
  }

  function toggleEnabled(id: number) {
    const p = plugins.value.find((p) => p.id === id)
    if (p) p.enabled = !p.enabled
  }

  function install(id: number) {
    const p = plugins.value.find((p) => p.id === id)
    if (p) {
      p.installed = true
      p.enabled = true
    }
  }

  function uninstall(id: number) {
    const p = plugins.value.find((p) => p.id === id)
    if (p) {
      p.installed = false
      p.enabled = false
    }
  }

  return { plugins, installedPlugins, getById, toggleEnabled, install, uninstall }
})
