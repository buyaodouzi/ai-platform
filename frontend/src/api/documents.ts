import http from './http'
import type { Document } from '@/types'

export function listDocuments() {
  return http.get<Document[]>('/documents').then((r) => r.data)
}

export function uploadDocument(file: File, description?: string) {
  const form = new FormData()
  form.append('file', file)
  if (description) form.append('description', description)
  return http
    .post<Document>('/documents', form, {
      headers: { 'Content-Type': 'multipart/form-data' },
      timeout: 300000, // 上传 + 解析 + embedding 可能较久
    })
    .then((r) => r.data)
}

export function deleteDocument(id: number) {
  return http.delete(`/documents/${id}`).then((r) => r.data)
}
