import { computed, ref } from 'vue'
import { defineStore } from 'pinia'

import { listPlugins } from '@/api/catalog'
import type { Plugin } from '@/types'

export const usePluginStore = defineStore('plugin', () => {
  const plugins = ref<Plugin[]>([])
  const loaded = ref(false)

  async function loadPlugins() {
    const items = await listPlugins()
    const prevMap = new Map(plugins.value.map((p) => [p.id, p]))
    plugins.value = items.map((p) => {
      const prev = prevMap.get(p.id)
      return {
        ...p,
        installed: prev?.installed ?? false,
        enabled: prev?.enabled ?? false,
      }
    })
    loaded.value = true
  }

  const installedPlugins = computed(() => plugins.value.filter((p) => p.installed))

  function getById(id: number): Plugin | undefined {
    return plugins.value.find((p) => p.id === id)
  }

  function toggleEnabled(id: number) {
    const p = plugins.value.find((x) => x.id === id)
    if (p) p.enabled = !p.enabled
  }

  function install(id: number) {
    const p = plugins.value.find((x) => x.id === id)
    if (p) {
      p.installed = true
      p.enabled = true
    }
  }

  function uninstall(id: number) {
    const p = plugins.value.find((x) => x.id === id)
    if (p) {
      p.installed = false
      p.enabled = false
    }
  }

  return { plugins, installedPlugins, loaded, loadPlugins, getById, toggleEnabled, install, uninstall }
})
