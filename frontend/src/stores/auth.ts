import { defineStore } from 'pinia'
import { ref } from 'vue'

import { login as loginApi } from '@/api/auth'
import type { LoginRequest } from '@/types'

const TOKEN_KEY = 'ai_platform_token'
const USERNAME_KEY = 'ai_platform_username'

export const useAuthStore = defineStore('auth', () => {
  const token = ref<string>(localStorage.getItem(TOKEN_KEY) ?? '')
  const username = ref<string>(localStorage.getItem(USERNAME_KEY) ?? '')

  function setToken(value: string) {
    token.value = value
    localStorage.setItem(TOKEN_KEY, value)
  }

  async function login(payload: LoginRequest) {
    const data = await loginApi(payload)
    setToken(data.access_token)
    username.value = payload.username
    localStorage.setItem(USERNAME_KEY, payload.username)
  }

  function logout() {
    token.value = ''
    username.value = ''
    localStorage.removeItem(TOKEN_KEY)
    localStorage.removeItem(USERNAME_KEY)
  }

  return { token, username, setToken, login, logout }
})
