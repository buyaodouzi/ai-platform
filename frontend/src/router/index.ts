import { createRouter, createWebHistory } from 'vue-router'

import { useAuthStore } from '@/stores/auth'

const router = createRouter({
  history: createWebHistory(),
  routes: [
    {
      path: '/login',
      name: 'login',
      component: () => import('@/views/LoginView.vue'),
      meta: { public: true },
    },
    {
      path: '/',
      component: () => import('@/layouts/AppLayout.vue'),
      redirect: '/workspace',
      children: [
        {
          path: 'workspace',
          name: 'workspace',
          component: () => import('@/views/WorkspaceView.vue'),
        },
        {
          path: 'skill',
          name: 'skill',
          component: () => import('@/views/SkillView.vue'),
          meta: { title: 'Skill' },
        },
        {
          path: 'skill/:id',
          name: 'skill-detail',
          component: () => import('@/views/SkillDetailView.vue'),
          meta: { title: 'Skill 详情' },
        },
        {
          path: 'mcp',
          name: 'mcp',
          component: () => import('@/views/MCPView.vue'),
          meta: { title: 'MCP' },
        },
        {
          path: 'mcp/:id',
          name: 'mcp-detail',
          component: () => import('@/views/MCPDetailView.vue'),
          meta: { title: 'MCP 详情' },
        },
        {
          path: 'rag',
          name: 'rag',
          component: () => import('@/views/PlaceholderView.vue'),
          meta: { title: 'RAG' },
        },
        {
          path: 'plugins',
          name: 'plugins',
          component: () => import('@/views/PluginView.vue'),
          meta: { title: '插件' },
        },
        {
          path: 'plugins/:id',
          name: 'plugin-detail',
          component: () => import('@/views/PluginDetailView.vue'),
          meta: { title: '插件详情' },
        },
        {
          path: 'automation',
          name: 'automation',
          component: () => import('@/views/PlaceholderView.vue'),
          meta: { title: '自动化任务' },
        },
        {
          path: 'settings',
          name: 'settings',
          component: () => import('@/views/SettingsView.vue'),
        },
      ],
    },
    {
      path: '/:pathMatch(.*)*',
      name: 'not-found',
      component: () => import('@/views/NotFoundView.vue'),
      meta: { public: true },
    },
  ],
})

router.beforeEach((to) => {
  const auth = useAuthStore()
  if (!to.meta.public && !auth.token) {
    return { name: 'login', query: { redirect: to.fullPath } }
  }
  if (to.name === 'login' && auth.token) {
    return { name: 'workspace' }
  }
})

export default router
