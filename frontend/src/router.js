import { createRouter, createWebHistory } from 'vue-router'
import { auth } from './api.js'
import { adminSiteTitle } from './site.js'

const routes = [
  // 前台
  { path: '/', component: () => import('./views/public/HomePage.vue') },
  { path: '/survey/:id', component: () => import('./views/public/SurveyPage.vue'), props: true },

  // 後台
  { path: '/admin/login', component: () => import('./views/admin/LoginPage.vue'), meta: { title: '後台登入' } },
  {
    path: '/admin',
    component: () => import('./views/admin/AdminLayout.vue'),
    meta: { requiresAuth: true },
    children: [
      { path: '', component: () => import('./views/admin/SurveyList.vue'), meta: { title: '問卷管理' } },
      { path: 'surveys/new', component: () => import('./views/admin/SurveyEditor.vue'), meta: { title: '新增問卷', minRole: 'editor' } },
      { path: 'surveys/:id', component: () => import('./views/admin/SurveyEditor.vue'), props: true, meta: { title: '編輯問卷' } },
      { path: 'surveys/:id/preview', component: () => import('./views/admin/PreviewPage.vue'), props: true, meta: { title: '預覽' } },
      { path: 'surveys/:id/responses', component: () => import('./views/admin/ResponsesPage.vue'), props: true, meta: { title: '回覆' } },
      { path: 'surveys/:id/stats', component: () => import('./views/admin/StatsPage.vue'), props: true, meta: { title: '統計' } },
      { path: 'account', component: () => import('./views/admin/AccountPage.vue'), meta: { title: '我的帳號' } },
      { path: 'password', redirect: '/admin/account' },
      { path: 'users', component: () => import('./views/admin/UsersPage.vue'), meta: { title: '帳號管理', minRole: 'admin' } },
    ],
  },
  { path: '/:pathMatch(.*)*', component: () => import('./views/public/HomePage.vue') },
]

const router = createRouter({
  history: createWebHistory(),
  routes,
  scrollBehavior: () => ({ top: 0 }),
})

router.beforeEach((to) => {
  if (to.matched.some((r) => r.meta.requiresAuth) && !auth.token) {
    return { path: '/admin/login', query: { redirect: to.fullPath } }
  }
  // 介面層的角色導向；實際權限由後端檢查
  const minRole = to.matched.map((r) => r.meta.minRole).filter(Boolean).pop()
  if (minRole && auth.token && !auth.hasRole(minRole)) return { path: '/admin' }
  if (to.meta.title) document.title = `${to.meta.title}｜${adminSiteTitle()}`
})

export default router
