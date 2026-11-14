import { createRouter, createWebHistory } from 'vue-router'

/**
 * 只有一个页面：测试台。
 *
 * 批量回归与题库已经从界面撤掉 —— 它们属于回归流水线，不属于"验证这一次跑通"的页面。
 * `/batch` 保留一条重定向，纯粹是为了不让旧书签落到 404。
 *
 * 用 history 模式：刷新不能 404，因此**部署时必须配 rewrite**（见 README）。
 */
const router = createRouter({
  history: createWebHistory(import.meta.env.BASE_URL),
  routes: [
    {
      path: '/',
      name: 'workbench',
      component: () => import('@/views/WorkbenchView.vue'),
      meta: { title: '测试台' },
    },
    { path: '/batch', redirect: '/' },
    {
      path: '/:pathMatch(.*)*',
      name: 'not-found',
      component: () => import('@/views/NotFoundView.vue'),
      meta: { title: '页面不存在' },
    },
  ],
})

router.afterEach((to) => {
  const title = typeof to.meta.title === 'string' ? to.meta.title : ''
  document.title = title ? `${title} · bi-lex` : 'bi-lex'
})

export default router
