<script setup lang="ts">
import { onMounted } from 'vue'
import { RouterLink, RouterView } from 'vue-router'

import HealthIndicator from '@/modules/health/components/HealthIndicator.vue'
import { useHealthStore } from '@/modules/health/store'
import { usePrefsStore } from '@/modules/prefs/store'

/**
 * 应用外壳：顶栏（品牌 + 偏好 + 健康徽标）+ 路由出口 + 两条全局横幅。
 *
 * 两条横幅不是"提示"，是**故障定位指令**：
 * - 后端不可达 → 直接把启动命令贴出来
 * - 模型未配置 → 提前说明"生成一定会失败"，避免把配置问题当成模型能力问题
 */
const health = useHealthStore()
const prefs = usePrefsStore()

onMounted(() => {
  void health.refresh()
})
</script>

<template>
  <div class="shell">
    <header class="shell__head">
      <div class="shell__brand">
        <span class="shell__logo">bi-lex</span>
        <span class="shell__sub">业务词典</span>
      </div>

      <nav class="shell__nav">
        <RouterLink to="/" class="shell__tab">测试台</RouterLink>
        <RouterLink to="/review" class="shell__tab">知识审核</RouterLink>
      </nav>

      <div class="shell__right">
        <label class="shell__toggle">
          <el-switch v-model="prefs.useVector" size="small" />
          <span>向量召回</span>
        </label>
        <HealthIndicator />
      </div>
    </header>

    <div v-if="health.state === 'error'" class="shell__banner">
      <strong>后端不可达</strong>
      <span>{{ health.error }}</span>
      <span class="wb-mono shell__banner-cmd">./.venv/Scripts/python.exe -m uvicorn api.main:app --port 5055</span>
    </div>
    <div v-else-if="health.llmMissing" class="shell__banner shell__banner--warn">
      <strong>模型未配置</strong>
      <span>LLM_API_KEY / LLM_MODEL 为空，只能走确定性复用路径，生成会失败。</span>
    </div>

    <main class="shell__body">
      <RouterView />
    </main>
  </div>
</template>

<style scoped>
.shell {
  display: flex;
  flex-direction: column;
  height: 100%;
}

.shell__head {
  display: flex;
  align-items: center;
  gap: var(--wb-gap-lg);
  padding: 0 20px;
  height: 52px;
  flex: 0 0 auto;
  background: var(--wb-surface);
  border-bottom: 1px solid var(--wb-border);
}

.shell__brand {
  display: flex;
  align-items: baseline;
  gap: 8px;
}

.shell__logo {
  font-size: 15px;
  font-weight: 500;
  letter-spacing: 0.2px;
}

.shell__sub {
  font-size: 12px;
  color: var(--wb-text-muted);
}

/* 用 exact-active：`/` 会匹配所有路径，用普通 active 时两个标签会同时亮 */
.shell__nav {
  display: flex;
  align-items: center;
  gap: 2px;
  margin-left: 8px;
}

.shell__tab {
  padding: 5px 10px;
  font-size: 12.5px;
  color: var(--wb-text-secondary);
  text-decoration: none;
  border-radius: var(--wb-radius-sm);
  white-space: nowrap;
}

.shell__tab:hover {
  background: var(--wb-neutral-soft);
}

.shell__tab.router-link-exact-active {
  color: var(--wb-text);
  background: var(--wb-neutral-soft);
  font-weight: 500;
}

.shell__right {
  margin-left: auto;
  display: flex;
  align-items: center;
  gap: var(--wb-gap);
}

.shell__toggle {
  display: flex;
  align-items: center;
  gap: 6px;
  font-size: 12px;
  color: var(--wb-text-secondary);
  cursor: pointer;
  white-space: nowrap;
}

.shell__banner {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 8px 20px;
  font-size: 12.5px;
  color: var(--wb-bad);
  background: var(--wb-bad-soft);
  border-bottom: 1px solid var(--wb-border);
}

.shell__banner--warn {
  color: var(--wb-warn);
  background: var(--wb-warn-soft);
}

.shell__banner-cmd {
  margin-left: auto;
  padding: 2px 8px;
  background: var(--wb-surface);
  border-radius: var(--wb-radius-sm);
  color: var(--wb-text-secondary);
}

.shell__body {
  flex: 1 1 auto;
  min-height: 0;
  overflow: auto;
}

/* 窄屏：顶栏只保留能认出来的信息，长文本一律收起 —— 挤成竖排比隐藏更糟 */
@media (max-width: 720px) {
  .shell__head {
    gap: 10px;
    padding: 0 12px;
  }

  .shell__sub {
    display: none;
  }

  .shell__toggle span {
    display: none;
  }
}
</style>
