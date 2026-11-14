<script setup lang="ts">
import { ref } from 'vue'

import { copyText } from '@/utils/format'

const props = withDefaults(
  defineProps<{
    title: string
    sql: string | null | undefined
    tone?: 'default' | 'ok' | 'bad'
    maxHeight?: string
  }>(),
  { tone: 'default', maxHeight: '260px' },
)

const copied = ref(false)

async function copy(): Promise<void> {
  const ok = await copyText(props.sql ?? '')
  if (!ok) return
  copied.value = true
  window.setTimeout(() => {
    copied.value = false
  }, 1500)
}
</script>

<template>
  <div class="sql">
    <div class="sql__head">
      <span class="sql__title">{{ title }}</span>
      <button class="sql__copy" type="button" :disabled="!sql" @click="copy()">
        {{ copied ? '已复制' : '复制' }}
      </button>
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

.sql__copy {
  border: 1px solid var(--wb-border);
  background: var(--wb-surface);
  color: var(--wb-text-secondary);
  font-size: 11.5px;
  font-family: inherit;
  padding: 1px 8px;
  border-radius: var(--wb-radius-sm);
  cursor: pointer;
}

.sql__copy:hover:not(:disabled) {
  border-color: var(--wb-border-strong);
  color: var(--wb-text);
}

.sql__copy:disabled {
  opacity: 0.5;
  cursor: default;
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
