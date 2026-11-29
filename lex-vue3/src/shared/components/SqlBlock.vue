<script setup lang="ts">
import CopyButton from '@/shared/components/CopyButton.vue'

/**
 * 一段 SQL 的只读展示块（标题 + 复制 + 代码）。
 *
 * 历史抽屉用它展示"当时的 SQL"，SQL 面板用它展示"这一轮的 SQL" ——
 * 同一份渲染逻辑，两处复用，不再各写一个复制按钮。
 */
withDefaults(
  defineProps<{
    title: string
    sql: string | null | undefined
    tone?: 'default' | 'ok' | 'bad'
    maxHeight?: string
  }>(),
  { tone: 'default', maxHeight: '260px' },
)
</script>

<template>
  <div class="sql">
    <div class="sql__head">
      <span class="sql__title">{{ title }}</span>
      <CopyButton :text="sql" />
    </div>
    <pre v-if="sql" class="wb-code sql__code" :class="`sql__code--${tone}`" :style="{ maxHeight }">{{ sql }}</pre>
    <p v-else class="wb-muted sql__empty">（无 SQL）</p>
  </div>
</template>

<style scoped>
.sql {
  display: flex;
  flex-direction: column;
  min-width: 0;
}

.sql__head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-bottom: 6px;
}

.sql__title {
  font-size: 12px;
  font-weight: 500;
  color: var(--wb-text-secondary);
}

.sql__code {
  margin: 0;
}

.sql__code--ok {
  border-color: var(--wb-ok-soft);
}

.sql__code--bad {
  border-color: var(--wb-bad-soft);
}

.sql__empty {
  padding: 8px 0;
}
</style>
