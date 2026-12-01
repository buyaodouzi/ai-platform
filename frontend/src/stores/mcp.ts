import { computed, ref } from 'vue'
import { defineStore } from 'pinia'

import { mcpsApi } from '@/api/catalog'
import type { Mcp } from '@/types'

export const useMcpStore = defineStore('mcp', () => {
  const mcps = ref<Mcp[]>([])
  const loaded = ref(false)

  async function loadMcps() {
    mcps.value = await mcpsApi.list()
    loaded.value = true
  }

  const installedMcps = computed(() => mcps.value.filter((m) => m.installed))

  function getById(id: number): Mcp | undefined {
    return mcps.value.find((m) => m.id === id)
  }

  async function toggleEnabled(id: number) {
    await mcpsApi.toggle(id)
    const m = mcps.value.find((x) => x.id === id)
    if (m) m.enabled = !m.enabled
  }

  async function install(id: number) {
    await mcpsApi.install(id)
    const m = mcps.value.find((x) => x.id === id)
    if (m) {
      m.installed = true
      m.enabled = true
    }
  }

  async function uninstall(id: number) {
    await mcpsApi.uninstall(id)
    const m = mcps.value.find((x) => x.id === id)
    if (m) {
      m.installed = false
      m.enabled = false
    }
  }

  return { mcps, installedMcps, loaded, loadMcps, getById, toggleEnabled, install, uninstall }
})
