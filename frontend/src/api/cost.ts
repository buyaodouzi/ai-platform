import http from './http'

export interface CostByModel {
  model: string
  prompt_tokens: number
  completion_tokens: number
  cost_yuan: number
  calls: number
}

export interface CostSummary {
  total_cost_yuan: number
  total_calls: number
  by_model: CostByModel[]
}

export function getCostSummary() {
  return http.get<CostSummary>('/cost/summary').then((r) => r.data)
}
