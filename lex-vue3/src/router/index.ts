import { createRouter, createWebHistory } from 'vue-router'

/**
 * 两个页面：测试台（问答验证 + 链路摊开）与审核台（挖掘产出的逐条审核）。
 *
 * 两者是**互补而不是重复**：测试台问"这一次跑通了没有"，审核台问"挖出来的知识能不能用"。
 * 合并成一个页面会让这两件事互相抢空间 —— 一个要宽的结果表，一个要并排的改前/改后。
 *
 * 用 history 模式：刷新不能 404，因此**部署时必须配 rewrite**（见 README）。
 */
const router = createRouter({
  history: createWebHistory(import.meta.env.BASE_URL),
  routes: [
    {
      path: '/',
      name: 'workbench',
      component: () => import('@/modules/workbench/WorkbenchView.vue'),
      meta: { title: '测试台' },
    },
    {
      path: '/review',
      name: 'review',
      component: () => import('@/modules/review/ReviewView.vue'),
      meta: { title: '知识审核' },
    },
    // 批量回归不在界面里（属于流水线），旧书签回落到首页
    { path: '/batch', redirect: '/' },
    {
      path: '/:pathMatch(.*)*',
      name: 'not-found',
      component: () => import('@/modules/system/NotFoundView.vue'),
      meta: { title: '页面不存在' },
    },
  ],
})

router.afterEach((to) => {
  const title = typeof to.meta.title === 'string' ? to.meta.title : ''
  document.title = title ? `${title} · bi-lex` : 'bi-lex'
})

export default router
