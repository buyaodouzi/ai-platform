import http from './http'

export function listModels() {
  return http.get<string[]>('/models').then((r) => r.data)
}
