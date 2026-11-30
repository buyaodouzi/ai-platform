import { computed, ref } from 'vue'
import { defineStore } from 'pinia'

import type { Skill } from '@/types'

// 静态数据：模拟管理后台发布的 skill 目录（后续 P3 接入后端接口）
const MOCK_SKILLS: Skill[] = [
  { id: 1, name: '代码解释', description: '解释任意代码片段的功能、逻辑与潜在问题', version: '1.2.0', author: '官方', category: '开发工具', tags: ['编程', '分析'], installed: true, enabled: true },
  { id: 2, name: '文档总结', description: '快速提炼长文档、会议纪要的核心要点', version: '1.0.3', author: '官方', category: '效率办公', tags: ['总结', '文档'], installed: true, enabled: true },
  { id: 3, name: '数据分析', description: '对表格数据进行统计并生成可视化建议', version: '2.0.0', author: '社区', category: '数据处理', tags: ['分析', '图表'], installed: true, enabled: false },
  { id: 4, name: '翻译助手', description: '多语言互译，支持专业术语与语气调整', version: '1.1.0', author: '官方', category: '语言工具', tags: ['翻译', '多语言'], installed: true, enabled: true },
  { id: 5, name: '网络搜索', description: '实时联网搜索，获取最新信息并附出处', version: '0.9.1', author: '社区', category: '信息检索', tags: ['搜索', '联网'], installed: false, enabled: false },
  { id: 6, name: '图像理解', description: '识别图片内容、文字并生成结构化描述', version: '0.8.0', author: '社区', category: '视觉理解', tags: ['图像', 'OCR'], installed: false, enabled: false },
]

export const useSkillStore = defineStore('skill', () => {
  const skills = ref<Skill[]>(MOCK_SKILLS.map((s) => ({ ...s })))

  const installedSkills = computed(() => skills.value.filter((s) => s.installed))

  function getById(id: number): Skill | undefined {
    return skills.value.find((s) => s.id === id)
  }

  function toggleEnabled(id: number) {
    const s = skills.value.find((s) => s.id === id)
    if (s) s.enabled = !s.enabled
  }

  function install(id: number) {
    const s = skills.value.find((s) => s.id === id)
    if (s) {
      s.installed = true
      s.enabled = true
    }
  }

  function uninstall(id: number) {
    const s = skills.value.find((s) => s.id === id)
    if (s) {
      s.installed = false
      s.enabled = false
    }
  }

  return { skills, installedSkills, getById, toggleEnabled, install, uninstall }
})
