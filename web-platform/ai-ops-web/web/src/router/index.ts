import { createRouter, createWebHistory } from 'vue-router'

const router = createRouter({
  history: createWebHistory(),
  routes: [
    {
      path: '/login',
      name: 'Login',
      component: () => import('@/views/Login.vue'),
    },
    {
      path: '/',
      component: () => import('@/components/AppLayout.vue'),
      meta: { requiresAuth: true },
      children: [
        { path: '', redirect: '/create' },
        {
          path: 'create',
          name: 'ProjectWizard',
          component: () => import('@/views/ProjectWizard.vue'),
          meta: { title: '新建项目' },
        },
        {
          path: 'sop',
          name: 'SOPLEarner',
          component: () => import('@/views/SOPLEarner.vue'),
          meta: { title: 'SOP管理' },
        },
        {
          path: 'history',
          name: 'TaskHistory',
          component: () => import('@/views/TaskHistory.vue'),
          meta: { title: '历史项目' },
        },
        {
          path: 'dashboard',
          name: 'Dashboard',
          component: () => import('@/views/Dashboard.vue'),
          meta: { title: '数据看板' },
        },
        {
          path: 'admin',
          name: 'Admin',
          component: () => import('@/views/Admin.vue'),
          meta: { title: '管理后台', roles: ['admin'] },
        },
      ],
    },
  ],
})

function isTokenValid(token: string | null): boolean {
  if (!token) return false
  try {
    const payload = JSON.parse(atob(token.split('.')[1]))
    return payload.exp * 1000 > Date.now()
  } catch {
    return false
  }
}

router.beforeEach((to, _from, next) => {
  const token = localStorage.getItem('token')
  const valid = isTokenValid(token)
  if (to.meta.requiresAuth && !valid) {
    if (token) localStorage.clear() // 过期token清掉
    next('/login')
  } else if (to.path === '/login' && valid) {
    next('/create')
  } else {
    next()
  }
})

export default router
