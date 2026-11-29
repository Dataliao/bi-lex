<script setup lang="ts">
import { computed } from 'vue'

import { useCopy } from '@/shared/composables/useCopy'

/**
 * 复制按钮（三处面板共用）。
 *
 * 只负责"把这段文本复制走 + 给自己一个反馈"，不关心文本来自 SQL 还是 Prompt。
 */
const props = withDefaults(
  defineProps<{
    text: string | null | undefined
    label?: string
    doneLabel?: string
  }>(),
  { label: '复制', doneLabel: '已复制' },
)

const { copied, failed, copy } = useCopy(() => props.text ?? '')

const caption = computed(() => {
  if (copied.value) return props.doneLabel
  if (failed.value) return '复制失败'
  return props.label
})
</script>

<template>
  <button class="copy" type="button" :disabled="!text" @click="copy()">
    {{ caption }}
  </button>
</template>

<style scoped>
.copy {
  border: 1px solid var(--wb-border);
  background: var(--wb-surface);
  color: var(--wb-text-secondary);
  font-size: 11.5px;
  font-family: inherit;
  padding: 1px 8px;
  border-radius: var(--wb-radius-sm);
  cursor: pointer;
  white-space: nowrap;
}

.copy:hover:not(:disabled) {
  border-color: var(--wb-border-strong);
  color: var(--wb-text);
}

.copy:disabled {
  opacity: 0.5;
  cursor: default;
}
</style>
