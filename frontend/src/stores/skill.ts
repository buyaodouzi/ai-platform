import { computed, ref } from 'vue'
import { defineStore } from 'pinia'

import { skillsApi } from '@/api/catalog'
import type { Skill } from '@/types'

export const useSkillStore = defineStore('skill', () => {
  const skills = ref<Skill[]>([])
  const loaded = ref(false)

  async function loadSkills() {
    skills.value = await skillsApi.list()
    loaded.value = true
  }

  const installedSkills = computed(() => skills.value.filter((s) => s.installed))

  function getById(id: number): Skill | undefined {
    return skills.value.find((s) => s.id === id)
  }

  async function toggleEnabled(id: number) {
    await skillsApi.toggle(id)
    const s = skills.value.find((x) => x.id === id)
    if (s) s.enabled = !s.enabled
  }

  async function install(id: number) {
    await skillsApi.install(id)
    const s = skills.value.find((x) => x.id === id)
    if (s) {
      s.installed = true
      s.enabled = true
    }
  }

  async function uninstall(id: number) {
    await skillsApi.uninstall(id)
    const s = skills.value.find((x) => x.id === id)
    if (s) {
      s.installed = false
      s.enabled = false
    }
  }

  return { skills, installedSkills, loaded, loadSkills, getById, toggleEnabled, install, uninstall }
})
