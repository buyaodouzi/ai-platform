<template>
  <div class="novel-library">
    <h2 class="view-title">我的小说</h2>

    <div class="library-body">
      <!-- 左侧：项目列表 -->
      <aside class="project-list">
        <div class="project-list-header">
          <span>小说项目</span>
          <el-button link type="primary" :loading="loadingProjects" @click="loadProjects">
            刷新
          </el-button>
        </div>
        <div v-loading="loadingProjects" class="project-items">
          <div
            v-for="p in projects"
            :key="p.id"
            class="project-item"
            :class="{ active: selectedId === p.id }"
            @click="selectProject(p.id)"
          >
            <div class="project-name">{{ p.name }}</div>
            <div class="project-meta">
              <el-tag size="small" :type="p.status === 0 ? 'success' : 'info'">
                {{ p.status === 0 ? '已完成' : '创作中' }}
              </el-tag>
              <span class="stage">{{ p.current_stage }}</span>
              <span class="chapter">第 {{ p.current_chapter }} 章</span>
            </div>
          </div>
          <el-empty
            v-if="!loadingProjects && projects.length === 0"
            description="暂无小说项目。在会话中选择「专业写小说」智能体开始创作。"
            :image-size="70"
          />
        </div>
      </aside>

      <!-- 右侧：项目详情 -->
      <section class="project-detail">
        <template v-if="selectedProject">
          <header class="detail-header">
            <div>
              <span class="detail-name">{{ selectedProject.name }}</span>
              <span class="detail-genre">{{ selectedProject.genre || '题材未定' }}</span>
            </div>
            <span class="detail-stage">当前：{{ selectedProject.current_stage }} · 第 {{ selectedProject.current_chapter }} 章</span>
          </header>

          <el-tabs v-model="activeTab" class="detail-tabs">
            <!-- 章节阅读 -->
            <el-tab-pane label="📖 章节" name="chapters">
              <div v-loading="loadingStory">
                <el-table :data="storyline.chapters" size="small" empty-text="还没有章节">
                  <el-table-column prop="chapter_no" label="章" width="60" />
                  <el-table-column prop="title" label="标题" min-width="140" show-overflow-tooltip />
                  <el-table-column label="字数" width="90">
                    <template #default="{ row }">{{ row.tokens }}</template>
                  </el-table-column>
                  <el-table-column label="状态" width="90">
                    <template #default="{ row }">
                      <el-tag v-if="row.status === 1" type="success" size="small">定稿</el-tag>
                      <el-tag v-else type="info" size="small">草稿</el-tag>
                    </template>
                  </el-table-column>
                  <el-table-column label="审查" width="110">
                    <template #default="{ row }">
                      <span v-if="row.verdict" :class="row.verdict === '通过' ? 'ok-text' : 'warn-text'">
                        {{ row.verdict }}{{ row.revision_count ? `×${row.revision_count}` : '' }}
                      </span>
                      <span v-else class="muted-text">—</span>
                    </template>
                  </el-table-column>
                  <el-table-column label="操作" width="80">
                    <template #default="{ row }">
                      <el-button link type="primary" @click="openChapter(row.chapter_no)">阅读</el-button>
                    </template>
                  </el-table-column>
                </el-table>
              </div>
            </el-tab-pane>

            <!-- 情感弧线 -->
            <el-tab-pane label="📈 情感弧线" name="emotion">
              <div ref="emotionEl" class="chart-box" v-loading="loadingStory" />
              <el-empty v-if="!loadingStory && !hasEmotion" description="暂无情感值数据（定稿后生成）" :image-size="60" />
            </el-tab-pane>

            <!-- 伏笔追踪 -->
            <el-tab-pane label="🧵 伏笔追踪" name="foreshadow">
              <div ref="foreshadowEl" class="chart-box" v-loading="loadingStory" />
              <el-empty v-if="!loadingStory && foreshadows.length === 0" description="暂无伏笔数据" :image-size="60" />
            </el-tab-pane>

            <!-- 关系网络 -->
            <el-tab-pane label="🕸 关系网络" name="relations">
              <div ref="relationEl" class="chart-box" v-loading="loadingMemory" />
              <el-empty v-if="!loadingMemory && !hasRelations" description="暂无人物关系数据" :image-size="60" />
            </el-tab-pane>

            <!-- 层级聚合 -->
            <el-tab-pane label="📚 层级聚合" name="aggregates">
              <div v-loading="loadingAgg">
                <el-timeline v-if="aggregates.length" class="agg-timeline">
                  <el-timeline-item
                    v-for="node in aggregates"
                    :key="node.id"
                    :timestamp="node.source_span || ''"
                    :type="aggType(node.fact_key)"
                    placement="top"
                  >
                    <div class="agg-title">{{ node.fact_key }}</div>
                    <div class="agg-content">{{ node.content }}</div>
                  </el-timeline-item>
                </el-timeline>
                <el-empty v-else description="暂无聚合节点（每 5 章定稿后生成卷摘要）" :image-size="60" />
              </div>
            </el-tab-pane>
          </el-tabs>
        </template>
        <el-empty v-else description="选择左侧项目查看详情" :image-size="90" />
      </section>
    </div>

    <!-- 章节阅读弹窗 -->
    <el-dialog
      v-model="chapterDialog"
      :title="`第 ${currentChapter?.chapter_no ?? ''} 章 ${currentChapter?.title ?? ''}`"
      width="min(760px, 92vw)"
      top="4vh"
    >
      <div class="chapter-content">{{ currentChapter?.content ?? '（暂无正文）' }}</div>
    </el-dialog>
  </div>
</template>

<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref } from 'vue'
import * as echarts from 'echarts'

import {
  getNovelAggregates,
  getNovelChapter,
  getNovelMemory,
  getNovelProject,
  getNovelStoryline,
  listNovelProjects,
  type AggregateNode,
  type NovelChapterItem,
  type NovelMemoryData,
  type NovelProjectItem,
  type StorylineData,
} from '@/api/novels'

const projects = ref<NovelProjectItem[]>([])
const selectedId = ref<number | null>(null)
const selectedProject = ref<NovelProjectItem | null>(null)
const activeTab = ref('chapters')
const loadingProjects = ref(false)
const loadingStory = ref(false)
const loadingMemory = ref(false)
const loadingAgg = ref(false)

const storyline = ref<StorylineData>({ chapters: [], total: 0, finished: 0, emotion_range: [-5, 5] })
const memory = ref<NovelMemoryData>({ facts: [], characters: [], open_foreshadows: [] })
const aggregates = ref<AggregateNode[]>([])
const chapterDialog = ref(false)
const currentChapter = ref<NovelChapterItem | null>(null)

// ---- 图表 ----
const emotionEl = ref<HTMLElement | null>(null)
const foreshadowEl = ref<HTMLElement | null>(null)
const relationEl = ref<HTMLElement | null>(null)
let emotionChart: echarts.ECharts | null = null
let foreshadowChart: echarts.ECharts | null = null
let relationChart: echarts.ECharts | null = null

const hasEmotion = computed(() => storyline.value.chapters.some((c) => c.emotion_value !== null && c.emotion_value !== undefined))
const hasRelations = computed(() => memory.value.characters.some((c) => c.relations && Object.keys(c.relations).length > 0))

interface ForeshadowSpan {
  name: string
  planted: number | null
  recycled: number | null
}

const foreshadows = computed<ForeshadowSpan[]>(() => {
  const map = new Map<string, ForeshadowSpan>()
  for (const ch of storyline.value.chapters) {
    for (const name of ch.planted_foreshadows) {
      if (!map.has(name)) map.set(name, { name, planted: ch.chapter_no, recycled: null })
    }
    for (const name of ch.recycled_foreshadows) {
      const item = map.get(name) ?? { name, planted: null, recycled: null }
      item.recycled = ch.chapter_no
      map.set(name, item)
    }
  }
  for (const f of memory.value.open_foreshadows) {
    if (!map.has(f.name)) map.set(f.name, { name: f.name, planted: f.planted_chapter, recycled: null })
  }
  return [...map.values()]
})

async function loadProjects() {
  loadingProjects.value = true
  try {
    projects.value = await listNovelProjects()
  } finally {
    loadingProjects.value = false
  }
}

async function selectProject(id: number) {
  selectedId.value = id
  selectedProject.value = null
  activeTab.value = 'chapters'
  try {
    selectedProject.value = await getNovelProject(id)
  } catch {
    selectedProject.value = projects.value.find((p) => p.id === id) ?? null
  }
  await Promise.all([loadStoryline(), loadMemory(), loadAggregates()])
}

async function loadStoryline() {
  if (!selectedId.value) return
  loadingStory.value = true
  try {
    storyline.value = await getNovelStoryline(selectedId.value)
    await nextTick()
    renderEmotion()
    renderForeshadow()
  } finally {
    loadingStory.value = false
  }
}

async function loadMemory() {
  if (!selectedId.value) return
  loadingMemory.value = true
  try {
    memory.value = await getNovelMemory(selectedId.value)
    await nextTick()
    renderRelations()
  } finally {
    loadingMemory.value = false
  }
}

async function loadAggregates() {
  if (!selectedId.value) return
  loadingAgg.value = true
  try {
    const data = await getNovelAggregates(selectedId.value)
    aggregates.value = data.nodes
  } finally {
    loadingAgg.value = false
  }
}

async function openChapter(no: number) {
  if (!selectedId.value) return
  try {
    currentChapter.value = await getNovelChapter(selectedId.value, no)
    chapterDialog.value = true
  } catch {
    /* 弹错由 http 拦截器处理 */
  }
}

function aggType(key: string): 'success' | 'warning' | 'danger' {
  if (key.startsWith('聚合@')) return 'success'
  if (key.startsWith('闭包@')) return 'warning'
  return 'danger'
}

// ---- 情感弧线 ----
function renderEmotion() {
  if (!emotionEl.value) return
  if (!emotionChart) emotionChart = echarts.init(emotionEl.value)
  const chapters = storyline.value.chapters
  const pts = chapters
    .filter((c) => c.emotion_value !== null && c.emotion_value !== undefined)
    .map((c) => [c.chapter_no, c.emotion_value as number])
  emotionChart.setOption({
    grid: { left: 48, right: 24, top: 32, bottom: 36 },
    tooltip: {
      trigger: 'axis',
      formatter: (params: unknown) => {
        const arr = params as Array<{ data: [number, number] }>
        if (!arr.length) return ''
        const [no, v] = arr[0].data
        return `第 ${no} 章<br/>情感值：${v}`
      },
    },
    xAxis: { type: 'value', name: '章节', minInterval: 1, axisLabel: { precision: 0 } },
    yAxis: { type: 'value', name: '情感值', min: -5, max: 5, interval: 1 },
    series: [
      {
        type: 'line',
        data: pts,
        smooth: true,
        symbolSize: 7,
        areaStyle: { opacity: 0.12 },
        lineStyle: { color: '#409eff', width: 2 },
        itemStyle: { color: '#409eff' },
        markLine: {
          silent: true,
          symbol: 'none',
          lineStyle: { color: '#909399', type: 'dashed' },
          data: [{ yAxis: 0 }],
        },
      },
    ],
  })
}

// ---- 伏笔追踪（埋设→回收 跨度图） ----
function renderForeshadow() {
  if (!foreshadowEl.value) return
  if (!foreshadowChart) foreshadowChart = echarts.init(foreshadowEl.value)
  const items = foreshadows.value
  const total = storyline.value.total || 1
  const scatter: Array<{ value: [number, string]; symbol: string; symbolSize: number; itemStyle: object }> = []
  const lines: Array<Array<{ coord: [number, string] }>> = []
  items.forEach((f) => {
    const planted = f.planted ?? 1
    scatter.push({ value: [planted, f.name], symbol: 'circle', symbolSize: 11, itemStyle: { color: '#409eff', borderColor: '#fff', borderWidth: 1 } })
    if (f.recycled !== null) {
      scatter.push({ value: [f.recycled, f.name], symbol: 'circle', symbolSize: 11, itemStyle: { color: '#67c23a' } })
      lines.push([{ coord: [planted, f.name] }, { coord: [f.recycled, f.name] }])
    } else {
      scatter.push({ value: [total + 1, f.name], symbol: 'diamond', symbolSize: 9, itemStyle: { color: '#e6a23c' } })
    }
  })
  foreshadowChart.setOption({
    grid: { left: 130, right: 40, top: 24, bottom: 36 },
    tooltip: {
      trigger: 'item',
      formatter: (p: unknown) => {
        const item = p as { value: [number, string]; name: string }
        const [x] = item.value
        return `${item.name}<br/>第 ${x > total ? '未回收' : x + ' 章'}`
      },
    },
    xAxis: { type: 'value', name: '章节', min: 0, max: total + 1, minInterval: 1, axisLabel: { precision: 0 } },
    yAxis: { type: 'category', data: items.map((f) => f.name), inverse: true },
    series: [
      {
        type: 'scatter',
        data: scatter,
        markLine: { silent: true, symbol: ['none', 'none'], lineStyle: { color: '#909399', type: 'dashed' }, data: lines },
      },
    ],
  })
}

// ---- 关系网络 ----
function renderRelations() {
  if (!relationEl.value) return
  if (!relationChart) relationChart = echarts.init(relationEl.value)
  const chars = memory.value.characters
  const nodes: Array<{ name: string; category: number; symbolSize: number }> = []
  const edges: Array<{ source: string; target: string; label: { show: boolean; formatter: string } }> = []
  const roleIndex = new Map<string, number>()
  const ensureNode = (name: string) => {
    if (!nodes.some((n) => n.name === name)) {
      nodes.push({ name, category: 0, symbolSize: 46 })
    }
  }
  chars.forEach((c) => ensureNode(c.name))
  chars.forEach((c) => {
    const rels = c.relations ?? {}
    for (const [target, text] of Object.entries(rels)) {
      ensureNode(target)
      edges.push({ source: c.name, target, label: { show: true, formatter: text.slice(0, 12) } })
    }
  })
  // 分类着色：按 role 分组
  chars.forEach((c) => {
    const role = c.role || '角色'
    if (!roleIndex.has(role)) roleIndex.set(role, roleIndex.size)
  })
  nodes.forEach((n) => {
    const ch = chars.find((c) => c.name === n.name)
    n.category = ch ? roleIndex.get(ch.role || '角色') ?? 0 : 0
    n.symbolSize = ch && ch.role === '主角' ? 56 : 46
  })
  const categories = [...roleIndex.entries()].map(([name]) => ({ name }))
  relationChart.setOption({
    tooltip: {
      trigger: 'item',
      formatter: (p: unknown) => {
        const item = p as { dataType: string; data: { name: string; source?: string; target?: string } }
        if (item.dataType === 'edge') return `${item.data.source} → ${item.data.target}`
        return item.data.name
      },
    },
    legend: categories.length > 1 ? { data: categories.map((c) => c.name), top: 4 } : undefined,
    series: [
      {
        type: 'graph',
        layout: 'force',
        roam: true,
        draggable: true,
        categories,
        data: nodes,
        edges,
        force: { repulsion: 320, edgeLength: 130, gravity: 0.08 },
        label: { show: true, position: 'bottom', fontSize: 12 },
        edgeLabel: { fontSize: 10, color: '#909399' },
        lineStyle: { color: '#c0c4cc', curveness: 0.12 },
        emphasis: { focus: 'adjacency' },
      },
    ],
  })
}

function resizeCharts() {
  emotionChart?.resize()
  foreshadowChart?.resize()
  relationChart?.resize()
}

onMounted(() => {
  loadProjects()
  window.addEventListener('resize', resizeCharts)
})

onBeforeUnmount(() => {
  window.removeEventListener('resize', resizeCharts)
  emotionChart?.dispose()
  foreshadowChart?.dispose()
  relationChart?.dispose()
})
</script>

<style scoped>
.novel-library {
  display: flex;
  flex-direction: column;
  height: 100%;
}
.view-title {
  margin: 0 0 12px;
  font-size: 18px;
  font-weight: 600;
  color: var(--el-text-color-primary);
}
.library-body {
  display: flex;
  gap: 14px;
  flex: 1;
  min-height: 0;
}
.project-list {
  width: 260px;
  flex-shrink: 0;
  display: flex;
  flex-direction: column;
  border: 1px solid var(--el-border-color-light);
  border-radius: 8px;
  background: var(--el-bg-color);
  overflow: hidden;
}
.project-list-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 10px 14px;
  font-weight: 600;
  border-bottom: 1px solid var(--el-border-color-lighter);
}
.project-items {
  flex: 1;
  overflow-y: auto;
  padding: 8px;
}
.project-item {
  padding: 10px 12px;
  border-radius: 6px;
  cursor: pointer;
  margin-bottom: 6px;
  border: 1px solid transparent;
}
.project-item:hover {
  background: var(--el-fill-color-light);
}
.project-item.active {
  background: var(--el-color-primary-light-9);
  border-color: var(--el-color-primary-light-5);
}
.project-name {
  font-weight: 600;
  font-size: 14px;
  margin-bottom: 6px;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.project-meta {
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: 12px;
  color: var(--el-text-color-secondary);
}
.project-detail {
  flex: 1;
  min-width: 0;
  display: flex;
  flex-direction: column;
  border: 1px solid var(--el-border-color-light);
  border-radius: 8px;
  background: var(--el-bg-color);
  padding: 14px;
  overflow: hidden;
}
.detail-header {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  margin-bottom: 8px;
}
.detail-name {
  font-size: 16px;
  font-weight: 700;
  margin-right: 10px;
}
.detail-genre {
  font-size: 13px;
  color: var(--el-text-color-secondary);
}
.detail-stage {
  font-size: 13px;
  color: var(--el-color-primary);
}
.detail-tabs {
  flex: 1;
  min-height: 0;
}
.chart-box {
  width: 100%;
  height: 420px;
}
.agg-timeline {
  padding-left: 4px;
  max-height: 460px;
  overflow-y: auto;
}
.agg-title {
  font-weight: 600;
  margin-bottom: 4px;
}
.agg-content {
  font-size: 13px;
  color: var(--el-text-color-regular);
  white-space: pre-wrap;
  line-height: 1.6;
}
.chapter-content {
  white-space: pre-wrap;
  line-height: 1.9;
  font-size: 14px;
  max-height: 70vh;
  overflow-y: auto;
}
.ok-text {
  color: var(--el-color-success);
}
.warn-text {
  color: var(--el-color-warning);
}
.muted-text {
  color: var(--el-text-color-placeholder);
}
</style>
