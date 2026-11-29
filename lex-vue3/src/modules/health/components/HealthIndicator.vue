<script setup lang="ts">
import { computed } from 'vue'

import { useHealthStore } from '@/modules/health/store'

/**
 * 顶栏的健康徽标：一个点 + 一行字，点一下重连。
 *
 * 不用 toast / 弹窗：服务掉线是**持续状态**，不是一次性事件。
 * 徽标常驻在那里，恢复后自己变绿，比弹一个要人手动关掉的框更合适。
 */
const health = useHealthStore()

const tone = computed(() => {
  if (health.state === 'success') return 'ok'
  if (health.state === 'error') return 'bad'
  return 'idle'
})

const title = computed(() => {
  if (health.state === 'success' && health.data) {
    return `${health.data.version} · 快照 ${health.data.snapshot_id ?? '无'} · 点击刷新`
  }
  return '点击重试连接'
})

const shortLabel = computed(() => {
  if (health.state === 'success') return '在线'
  if (health.state === 'loading') return '…'
  return '离线'
})
</script>

<template>
  <button
    class="health"
    type="button"
    :title="title"
    :aria-label="health.state === 'success' ? '服务正常，点击刷新' : '服务未连接，点击重试'"
    @click="health.refresh()"
  >
    <span class="dot" :class="`dot--${tone}`" />
    <span class="health__text">
      <template v-if="health.state === 'success' && health.data">
        {{ health.data.version }} · 快照 {{ health.data.snapshot_id ?? '无' }}
      </template>
      <template v-else-if="health.state === 'loading'">连接中…</template>
      <template v-else>服务未连接</template>
    </span>
    <!-- 窄屏只剩状态点会变成一个没有含义的圆圈，补一个最短标签 -->
    <span class="health__short">{{ shortLabel }}</span>
  </button>
</template>

<style scoped>
.health {
  display: flex;
  align-items: center;
  gap: 6px;
  padding: 4px 10px;
  border: 1px solid var(--wb-border);
  border-radius: 999px;
  background: var(--wb-surface-sunken);
  color: var(--wb-text-secondary);
  font-size: 12px;
  font-family: inherit;
  cursor: pointer;
  white-space: nowrap;
}

.health:hover {
  border-color: var(--wb-border-strong);
}

.dot {
  width: 6px;
  height: 6px;
  border-radius: 50%;
  background: var(--wb-text-muted);
}

.dot--ok {
  background: var(--wb-ok);
}

.dot--bad {
  background: var(--wb-bad);
}

/* 短标签只在窄屏出现，宽屏用完整版本与快照号 */
.health__short {
  display: none;
  white-space: nowrap;
}

@media (max-width: 720px) {
  .health {
    padding: 6px 8px;
  }

  .health__text {
    display: none;
  }

  .health__short {
    display: inline;
  }
}
</style>
