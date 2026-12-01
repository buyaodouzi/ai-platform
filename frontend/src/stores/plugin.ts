import { computed, ref } from 'vue'
import { defineStore } from 'pinia'

import { pluginsApi } from '@/api/catalog'
import type { Plugin } from '@/types'

export const usePluginStore = defineStore('plugin', () => {
  const plugins = ref<Plugin[]>([])
  const loaded = ref(false)

  async function loadPlugins() {
    plugins.value = await pluginsApi.list()
    loaded.value = true
  }

  const installedPlugins = computed(() => plugins.value.filter((p) => p.installed))

  function getById(id: number): Plugin | undefined {
    return plugins.value.find((p) => p.id === id)
  }

  async function toggleEnabled(id: number) {
    await pluginsApi.toggle(id)
    const p = plugins.value.find((x) => x.id === id)
    if (p) p.enabled = !p.enabled
  }

  async function install(id: number) {
    await pluginsApi.install(id)
    const p = plugins.value.find((x) => x.id === id)
    if (p) {
      p.installed = true
      p.enabled = true
    }
  }

  async function uninstall(id: number) {
    await pluginsApi.uninstall(id)
    const p = plugins.value.find((x) => x.id === id)
    if (p) {
      p.installed = false
      p.enabled = false
    }
  }

  return { plugins, installedPlugins, loaded, loadPlugins, getById, toggleEnabled, install, uninstall }
})
