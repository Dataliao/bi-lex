<script setup lang="ts">
/**
 * 四态容器：加载 / 空 / 错误 / 成功。
 *
 * 为什么做成组件：四态是**每个数据区域都要有**的纪律。散落着写，
 * 迟早有一页只有成功态，然后线上显示一片空白还没人知道为什么。
 */
withDefaults(
  defineProps<{
    state: 'idle' | 'loading' | 'success' | 'error'
    error?: string | null
    empty?: boolean
    emptyText?: string
    loadingText?: string
    minHeight?: string
  }>(),
  {
    error: null,
    empty: false,
    emptyText: '暂无数据',
    loadingText: '加载中…',
    minHeight: '120px',
  },
)

defineEmits<{ retry: [] }>()
</script>

<template>
  <div class="state" :style="{ minHeight }">
    <div v-if="state === 'loading'" class="state__box" role="status" aria-live="polite">
      <div class="state__skeleton">
        <span v-for="n in 3" :key="n" class="state__bar" :style="{ width: `${92 - n * 14}%` }" />
      </div>
      <p class="wb-muted">{{ loadingText }}</p>
    </div>

    <div v-else-if="state === 'error'" class="state__box" role="alert">
      <p class="state__title wb-bad">加载失败</p>
      <p class="state__desc">{{ error }}</p>
      <el-button size="small" @click="$emit('retry')">重试</el-button>
    </div>

    <div v-else-if="state === 'success' && empty" class="state__box">
      <p class="state__desc wb-muted">{{ emptyText }}</p>
      <slot name="empty-action" />
    </div>

    <slot v-else-if="state === 'success'" />

    <div v-else class="state__box">
      <p class="state__desc wb-muted">尚未开始</p>
    </div>
  </div>
</template>

<style scoped>
.state {
  display: flex;
  flex-direction: column;
}

.state > :deep(*) {
  min-width: 0;
}

.state__box {
  flex: 1;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 10px;
  padding: 24px 16px;
  text-align: center;
}

.state__skeleton {
  width: 100%;
  max-width: 320px;
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.state__bar {
  height: 8px;
  border-radius: 999px;
  background: var(--wb-neutral-soft);
  animation: pulse 1.4s ease-in-out infinite;
}

.state__bar:nth-child(2) {
  animation-delay: 0.15s;
}

.state__bar:nth-child(3) {
  animation-delay: 0.3s;
}

@keyframes pulse {
  0%,
  100% {
    opacity: 0.55;
  }
  50% {
    opacity: 1;
  }
}

@media (prefers-reduced-motion: reduce) {
  .state__bar {
    animation: none;
  }
}

.state__title {
  font-size: 13px;
  font-weight: 500;
}

.state__desc {
  font-size: 12.5px;
  color: var(--wb-text-secondary);
  max-width: 480px;
  word-break: break-word;
}
</style>
