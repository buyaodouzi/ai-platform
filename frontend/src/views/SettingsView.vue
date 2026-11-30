<template>
  <el-card>
    <h3>设置</h3>
    <p>当前用户：{{ auth.username || '未登录' }}</p>
    <p>项目配置请参见后端 backend/.env 与前端 frontend/.env 文件。</p>
  </el-card>
</template>

<script setup lang="ts">
import { useAuthStore } from '@/stores/auth'

const auth = useAuthStore()
</script>
