<template>
  <div class="workspace-view">
    <h2 class="view-title">工作区</h2>
    <WorkspaceSessionList />
  </div>
</template>

<script setup lang="ts">
import WorkspaceSessionList from '@/components/WorkspaceSessionList.vue'
</script>

<style scoped>
.workspace-view {
  display: flex;
  flex-direction: column;
}
.view-title {
  margin: 0 0 16px;
}
</style>
