<template>
  <div class="login-page">
    <div class="login-card">
      <!-- 顶部品牌区 -->
      <div class="login-brand">
        <div class="brand-logo">
          <el-icon><ChatDotRound /></el-icon>
        </div>
        <h1 class="brand-title">AI Platform</h1>
        <p class="brand-desc">智能助手平台 · 对话、知识库与多 Agent 协作</p>
      </div>

      <!-- 下方登录 / 注册 -->
      <div class="login-form">
        <el-tabs v-model="mode" stretch>
          <el-tab-pane label="登录" name="login">
            <el-form :model="loginForm" @submit.prevent="onLogin">
              <el-form-item>
                <el-input
                  v-model="loginForm.username"
                  placeholder="用户名"
                  size="large"
                  @keyup.enter="onLogin"
                >
                  <template #prefix><el-icon><User /></el-icon></template>
                </el-input>
              </el-form-item>
              <el-form-item>
                <el-input
                  v-model="loginForm.password"
                  type="password"
                  placeholder="密码"
                  size="large"
                  show-password
                  @keyup.enter="onLogin"
                >
                  <template #prefix><el-icon><Lock /></el-icon></template>
                </el-input>
              </el-form-item>
              <el-button
                type="primary"
                class="submit"
                size="large"
                :loading="loading"
                @click="onLogin"
              >
                登录
              </el-button>
            </el-form>
          </el-tab-pane>

          <el-tab-pane label="注册" name="register">
            <el-form :model="registerForm" @submit.prevent="onRegister">
              <el-form-item>
                <el-input v-model="registerForm.username" placeholder="用户名" size="large">
                  <template #prefix><el-icon><User /></el-icon></template>
                </el-input>
              </el-form-item>
              <el-form-item>
                <el-input v-model="registerForm.email" placeholder="邮箱" size="large">
                  <template #prefix><el-icon><Message /></el-icon></template>
                </el-input>
              </el-form-item>
              <el-form-item>
                <el-input
                  v-model="registerForm.password"
                  type="password"
                  placeholder="密码"
                  size="large"
                  show-password
                >
                  <template #prefix><el-icon><Lock /></el-icon></template>
                </el-input>
              </el-form-item>
              <el-button
                type="primary"
                class="submit"
                size="large"
                :loading="loading"
                @click="onRegister"
              >
                注册
              </el-button>
            </el-form>
          </el-tab-pane>
        </el-tabs>
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
import { ElMessage } from 'element-plus'
import { ChatDotRound, Lock, Message, User } from '@element-plus/icons-vue'
import { reactive, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'

import { register as registerApi } from '@/api/auth'
import { useAuthStore } from '@/stores/auth'

const router = useRouter()
const route = useRoute()
const auth = useAuthStore()

const mode = ref<'login' | 'register'>('login')
const loading = ref(false)
const loginForm = reactive({ username: '', password: '' })
const registerForm = reactive({ username: '', email: '', password: '' })

async function onLogin() {
  if (!loginForm.username || !loginForm.password) return
  loading.value = true
  try {
    await auth.login({ ...loginForm })
    const redirect = (route.query.redirect as string) || '/workspace'
    router.push(redirect)
  } catch {
    // 拦截器已提示
  } finally {
    loading.value = false
  }
}

async function onRegister() {
  if (!registerForm.username || !registerForm.email || !registerForm.password) {
    return
  }
  loading.value = true
  try {
    await registerApi({ ...registerForm })
    ElMessage.success('注册成功，请登录')
    mode.value = 'login'
  } catch {
    // 拦截器已提示
  } finally {
    loading.value = false
  }
}
</script>

<style scoped>
.login-page {
  min-height: 100vh;
  display: flex;
  align-items: center;
  justify-content: center;
  padding: 24px;
  box-sizing: border-box;
  background: linear-gradient(
    160deg,
    var(--el-color-primary-light-9) 0%,
    var(--el-bg-color) 45%
  );
}
.login-card {
  width: 400px;
  max-width: 100%;
  padding: 40px 36px 32px;
  box-sizing: border-box;
  background: var(--el-bg-color);
  border: 1px solid var(--el-border-color-lighter);
  border-radius: 12px;
  box-shadow: 0 12px 40px rgba(30, 41, 59, 0.08);
}

/* ---- 顶部品牌区 ---- */
.login-brand {
  text-align: center;
}
.brand-logo {
  width: 56px;
  height: 56px;
  margin: 0 auto 16px;
  border-radius: 14px;
  display: flex;
  align-items: center;
  justify-content: center;
  font-size: 30px;
  color: #ffffff;
  background: linear-gradient(
    135deg,
    var(--el-color-primary-dark-2) 0%,
    var(--el-color-primary) 100%
  );
}
.brand-title {
  margin: 0 0 8px;
  font-size: 22px;
  font-weight: 700;
  color: var(--el-text-color-primary);
}
.brand-desc {
  margin: 0 0 20px;
  font-size: 13px;
  color: var(--el-text-color-secondary);
}

/* ---- 下方登录/注册 ---- */
.login-form {
  border-top: 1px solid var(--el-border-color-lighter);
  padding-top: 16px;
}
.submit {
  width: 100%;
  margin-top: 4px;
}
</style>
