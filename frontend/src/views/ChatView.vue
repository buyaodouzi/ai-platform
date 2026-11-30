<template>
  <div class="chat-view">
    <h2 class="view-title">对话</h2>
    <WorkspaceSessionList />
  </div>
</template>

<script setup lang="ts">
import WorkspaceSessionList from '@/components/WorkspaceSessionList.vue'
</script>

<style scoped>
.chat-view {
  display: flex;
  flex-direction: column;
}
.view-title {
  margin: 0 0 16px;
}
</style>
