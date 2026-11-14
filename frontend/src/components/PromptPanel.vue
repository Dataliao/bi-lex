<script setup lang="ts">
import { computed, ref, watch } from 'vue'

import type { PromptSection } from '@/api/types'
import { copyText } from '@/utils/format'

/**
 * 注入 Prompt 的知识内容。
 *
 * 这块是测试台的核心：过去只能看到"Prompt 5.5k 字符"，知道胖，却不知道胖在哪、
 * 到底给模型看了什么。这里逐块摊开，字符数与占比直接标在标题上。
 *
 * 默认只展开**知识块**（字段说明 / 取值对照 / 关联关系 / 筛选口径 / 候选取值），
 * 结构块默认收起 —— 它最长，且大多数时候只需要确认"注入了哪几张表"。
 */
const props = defineProps<{
  prompt: PromptSection | null
  emptyNote?: string
}>()

const open = ref<Set<number>>(new Set())
const systemOpen = ref(false)
const copied = ref(false)

/**
 * 总量口径以**后端实际发送长度**为准（system + user 拼接后的字符数）。
 * 自己把分块加起来会少算块之间的空行分隔符，占比就永远凑不满 100%。
 */
const total = computed(() => {
  if (!props.prompt) return 0
  if (props.prompt.total_chars > 0) return props.prompt.total_chars
  return props.prompt.system_chars + props.prompt.blocks.reduce((sum, b) => sum + b.chars, 0)
})

function share(chars: number): number {
  if (total.value === 0) return 0
  return Math.round((chars / total.value) * 100)
}

watch(
  () => props.prompt,
  (next) => {
    const expanded = new Set<number>()
    next?.blocks.forEach((block, index) => {
      if (block.label !== '可用表结构') expanded.add(index)
    })
    open.value = expanded
    systemOpen.value = false
  },
  { immediate: true },
)

function toggle(index: number): void {
  const next = new Set(open.value)
  if (next.has(index)) next.delete(index)
  else next.add(index)
  open.value = next
}

const fullText = computed(() => {
  if (!props.prompt) return ''
  return props.prompt.blocks.map((b) => b.content).join('\n\n')
})

async function copyAll(): Promise<void> {
  const ok = await copyText(fullText.value)
  if (!ok) return
  copied.value = true
  window.setTimeout(() => {
    copied.value = false
  }, 1500)
}
</script>

<template>
  <section class="wb-card prompt">
    <div class="wb-card__head">
      <span class="wb-card__title">
        Prompt 注入内容
        <span v-if="prompt && total > 0" class="wb-pill wb-pill--neutral">
          {{ total.toLocaleString() }} 字符 · 系统 + {{ prompt.blocks.length }} 块
        </span>
      </span>
      <button
        v-if="prompt && total > 0"
        class="prompt__copy"
        type="button"
        @click="copyAll()"
      >
        {{ copied ? '已复制' : '复制用户消息' }}
      </button>
    </div>

    <div v-if="!prompt || total === 0" class="prompt__blank">
      <span class="wb-muted">{{ emptyNote ?? '跑一次之后，这里逐块展开真正发给模型的内容。' }}</span>
    </div>

    <template v-else>
      <div class="prompt__bar" role="presentation">
        <span
          class="prompt__bar-seg prompt__bar-seg--system"
          :style="{ width: `${share(prompt.system_chars)}%` }"
          :title="`系统规则 ${prompt.system_chars} 字符`"
        />
        <span
          v-for="(block, i) in prompt.blocks"
          :key="`seg-${i}`"
          class="prompt__bar-seg"
          :style="{ width: `${share(block.chars)}%` }"
          :title="`${block.label} ${block.chars} 字符`"
        />
      </div>

      <div class="prompt__block">
        <button class="prompt__row" type="button" :aria-expanded="systemOpen" @click="systemOpen = !systemOpen">
          <span class="prompt__label">系统规则（固定）</span>
          <span class="prompt__meta">{{ prompt.system_chars }} 字符 · {{ share(prompt.system_chars) }}%</span>
          <span class="prompt__chev">{{ systemOpen ? '收起' : '展开' }}</span>
        </button>
        <pre v-if="systemOpen" class="wb-code prompt__code">{{ prompt.system_text }}</pre>
      </div>

      <div v-for="(block, i) in prompt.blocks" :key="`blk-${i}`" class="prompt__block">
        <button class="prompt__row" type="button" :aria-expanded="open.has(i)" @click="toggle(i)">
          <span class="prompt__label">{{ block.label }}</span>
          <span class="prompt__meta">{{ block.chars.toLocaleString() }} 字符 · {{ share(block.chars) }}%</span>
          <span class="prompt__chev">{{ open.has(i) ? '收起' : '展开' }}</span>
        </button>
        <pre v-if="open.has(i)" class="wb-code prompt__code">{{ block.content }}</pre>
      </div>
    </template>
  </section>
</template>

<style scoped>
.prompt {
  overflow: hidden;
}

.prompt__copy {
  border: 1px solid var(--wb-border);
  background: var(--wb-surface);
  color: var(--wb-text-secondary);
  font-size: 11.5px;
  font-family: inherit;
  padding: 1px 8px;
  border-radius: var(--wb-radius-sm);
  cursor: pointer;
}

.prompt__copy:hover {
  border-color: var(--wb-border-strong);
  color: var(--wb-text);
}

/* 标题里带一枚字符数 pill，窄屏时允许换行，否则会挤到复制按钮下面 */
.prompt :deep(.wb-card__title) {
  min-width: 0;
  flex-wrap: wrap;
}

.prompt__blank {
  padding: 20px 16px;
  line-height: 1.6;
}

.prompt__bar {
  display: flex;
  height: 4px;
  background: var(--wb-surface-sunken);
}

.prompt__bar-seg {
  display: block;
  height: 100%;
  background: var(--wb-accent);
  opacity: 0.42;
  border-right: 1px solid var(--wb-surface);
}

.prompt__bar-seg--system {
  background: var(--wb-text-muted);
  opacity: 0.5;
}

.prompt__block {
  border-bottom: 1px solid var(--wb-border);
}

.prompt__block:last-child {
  border-bottom: 0;
}

.prompt__row {
  display: flex;
  align-items: baseline;
  gap: 10px;
  width: 100%;
  padding: 7px 16px;
  border: 0;
  background: transparent;
  font-family: inherit;
  text-align: left;
  cursor: pointer;
}

.prompt__row:hover {
  background: var(--wb-surface-hover);
}

.prompt__label {
  font-size: 12.5px;
  color: var(--wb-text);
}

.prompt__meta {
  margin-left: auto;
  font-family: var(--wb-mono);
  font-size: 11.5px;
  color: var(--wb-text-muted);
  white-space: nowrap;
}

.prompt__chev {
  font-size: 11.5px;
  color: var(--wb-accent);
  width: 32px;
  text-align: right;
  flex: 0 0 auto;
}

.prompt__code {
  margin: 0 16px 10px;
  max-height: 300px;
  font-size: 12px;
}
</style>
