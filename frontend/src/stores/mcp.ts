import { computed, ref } from 'vue'
import { defineStore } from 'pinia'

import { listMcps } from '@/api/catalog'
import type { Mcp } from '@/types'

export const useMcpStore = defineStore('mcp', () => {
  const mcps = ref<Mcp[]>([])
  const loaded = ref(false)

  async function loadMcps() {
    const items = await listMcps()
    const prevMap = new Map(mcps.value.map((m) => [m.id, m]))
    mcps.value = items.map((m) => {
      const prev = prevMap.get(m.id)
      return {
        ...m,
        installed: prev?.installed ?? false,
        enabled: prev?.enabled ?? false,
      }
    })
    loaded.value = true
  }

  const installedMcps = computed(() => mcps.value.filter((m) => m.installed))

  function getById(id: number): Mcp | undefined {
    return mcps.value.find((m) => m.id === id)
  }

  function toggleEnabled(id: number) {
    const m = mcps.value.find((x) => x.id === id)
    if (m) m.enabled = !m.enabled
  }

  function install(id: number) {
    const m = mcps.value.find((x) => x.id === id)
    if (m) {
      m.installed = true
      m.enabled = true
    }
  }

  function uninstall(id: number) {
    const m = mcps.value.find((x) => x.id === id)
    if (m) {
      m.installed = false
      m.enabled = false
    }
  }

  return { mcps, installedMcps, loaded, loadMcps, getById, toggleEnabled, install, uninstall }
})
