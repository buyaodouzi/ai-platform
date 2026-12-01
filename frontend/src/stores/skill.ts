import { computed, ref } from 'vue'
import { defineStore } from 'pinia'

import { listSkills } from '@/api/catalog'
import type { Skill } from '@/types'

export const useSkillStore = defineStore('skill', () => {
  const skills = ref<Skill[]>([])
  const loaded = ref(false)

  async function loadSkills() {
    const items = await listSkills()
    // 保留本地安装/启用状态（刷新后重新合并）
    const prevMap = new Map(skills.value.map((s) => [s.id, s]))
    skills.value = items.map((s) => {
      const prev = prevMap.get(s.id)
      return {
        ...s,
        installed: prev?.installed ?? false,
        enabled: prev?.enabled ?? false,
      }
    })
    loaded.value = true
  }

  const installedSkills = computed(() => skills.value.filter((s) => s.installed))

  function getById(id: number): Skill | undefined {
    return skills.value.find((s) => s.id === id)
  }

  function toggleEnabled(id: number) {
    const s = skills.value.find((x) => x.id === id)
    if (s) s.enabled = !s.enabled
  }

  function install(id: number) {
    const s = skills.value.find((x) => x.id === id)
    if (s) {
      s.installed = true
      s.enabled = true
    }
  }

  function uninstall(id: number) {
    const s = skills.value.find((x) => x.id === id)
    if (s) {
      s.installed = false
      s.enabled = false
    }
  }

  return { skills, installedSkills, loaded, loadSkills, getById, toggleEnabled, install, uninstall }
})
