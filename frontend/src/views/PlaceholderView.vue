<template>
  <div class="placeholder">
    <h2>{{ title }}</h2>
    <p>该模块正在开发中…</p>
  </div>
</template>

<script setup lang="ts">
import { computed } from 'vue'
import { useRoute } from 'vue-router'

const route = useRoute()
const title = computed(() => (route.meta.title as string) || '')
</script>

<style scoped>
.placeholder {
  text-align: center;
  padding: 80px 20px;
  color: var(--el-text-color-secondary);
}
.placeholder h2 {
  margin: 0 0 8px;
  font-size: 20px;
  color: var(--el-text-color-primary);
}
</style>
