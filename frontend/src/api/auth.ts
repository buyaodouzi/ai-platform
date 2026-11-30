import http from './http'
import type { LoginRequest, RegisterRequest, Token } from '@/types'

export function login(payload: LoginRequest) {
  return http.post<Token>('/auth/login', payload).then((r) => r.data)
}

export function register(payload: RegisterRequest) {
  return http.post('/auth/register', payload).then((r) => r.data)
}
