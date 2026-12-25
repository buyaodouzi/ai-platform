import http from './http'

export interface NovelProjectItem {
  id: number
  name: string
  genre?: string | null
  theme?: string | null
  style_anchor?: string | null
  current_stage: string
  current_chapter: number
  status: number
  main_model?: string | null
  created_at?: string
}

export interface StorylineChapter {
  chapter_no: number
  title?: string | null
  summary?: string | null
  tokens: number
  emotion_value?: number | null
  status: number
  revision_count: number
  verdict?: string | null
  issue_count: number
  facts_count: number
  planted_foreshadows: string[]
  recycled_foreshadows: string[]
}

export interface StorylineData {
  chapters: StorylineChapter[]
  total: number
  finished: number
  emotion_range: [number, number]
}

export interface AggregateNode {
  id: number
  fact_key: string
  content: string
  source_span?: string | null
}

export interface NovelCharacterItem {
  id: number
  name: string
  role?: string | null
  relations?: Record<string, string> | null
  goal?: string | null
}

export interface NovelMemoryData {
  facts: Array<{ fact_key: string; content: string; fact_type: number }>
  characters: NovelCharacterItem[]
  open_foreshadows: Array<{ name: string; content?: string | null; planted_chapter: number }>
}

export interface NovelChapterItem {
  chapter_no: number
  title?: string | null
  content?: string | null
  tokens: number
  status: number
}

export function listNovelProjects() {
  return http.get<NovelProjectItem[]>('/novels/projects').then((r) => r.data)
}

export function getNovelProject(id: number) {
  return http.get<NovelProjectItem>(`/novels/projects/${id}`).then((r) => r.data)
}

export function getNovelStoryline(id: number) {
  return http
    .get<StorylineData>(`/novels/projects/${id}/storyline`)
    .then((r) => r.data)
}

export function getNovelAggregates(id: number) {
  return http
    .get<{ nodes: AggregateNode[]; count: number }>(`/novels/projects/${id}/aggregates`)
    .then((r) => r.data)
}

export function getNovelMemory(id: number) {
  return http.get<NovelMemoryData>(`/novels/projects/${id}/memory`).then((r) => r.data)
}

export function getNovelChapter(id: number, no: number) {
  return http
    .get<NovelChapterItem>(`/novels/projects/${id}/chapters/${no}`)
    .then((r) => r.data)
}
