import { createRouter, createWebHashHistory } from 'vue-router'

const routes = [
  { path: '/', redirect: '/monitor' },
  { path: '/monitor', name: 'Monitor', component: () => import('../views/Monitor.vue') },
  { path: '/logs', name: 'Logs', component: () => import('../views/Logs.vue') },
  { path: '/settings', name: 'Settings', component: () => import('../views/Settings.vue') },
  { path: '/status', name: 'SystemStatus', component: () => import('../views/SystemStatus.vue') },
  { path: '/analyze', name: 'VideoAnalyzer', component: () => import('../views/VideoAnalyzer.vue') }
]

const router = createRouter({
  history: createWebHashHistory(),
  routes
})

export default router
