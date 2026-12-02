<template>
  <div class="login-page">
    <el-card class="login-card">
      <h2 class="title">AI Platform</h2>
      <el-tabs v-model="mode">
        <el-tab-pane label="登录" name="login">
          <el-form :model="loginForm" label-width="64px" @submit.prevent="onLogin">
            <el-form-item label="用户名">
              <el-input v-model="loginForm.username" placeholder="请输入用户名" />
            </el-form-item>
            <el-form-item label="密码">
              <el-input
                v-model="loginForm.password"
                type="password"
                placeholder="请输入密码"
                show-password
                @keyup.enter="onLogin"
              />
            </el-form-item>
            <el-button
              type="primary"
              class="submit"
              :loading="loading"
              @click="onLogin"
            >
              登录
            </el-button>
          </el-form>
        </el-tab-pane>

        <el-tab-pane label="注册" name="register">
          <el-form :model="registerForm" label-width="64px" @submit.prevent="onRegister">
            <el-form-item label="用户名">
              <el-input v-model="registerForm.username" placeholder="请输入用户名" />
            </el-form-item>
            <el-form-item label="邮箱">
              <el-input v-model="registerForm.email" placeholder="请输入邮箱" />
            </el-form-item>
            <el-form-item label="密码">
              <el-input
                v-model="registerForm.password"
                type="password"
                placeholder="请输入密码"
                show-password
              />
            </el-form-item>
            <el-button
              type="primary"
              class="submit"
              :loading="loading"
              @click="onRegister"
            >
              注册
            </el-button>
          </el-form>
        </el-tab-pane>
      </el-tabs>
    </el-card>
  </div>
</template>

<script setup lang="ts">
import { ElMessage } from 'element-plus'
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
  height: 100vh;
  display: flex;
  align-items: center;
  justify-content: center;
  background: var(--el-fill-color-light);
}
.login-card {
  width: 380px;
}
.title {
  text-align: center;
  margin: 0 0 12px;
}
.submit {
  width: 100%;
}
</style>
