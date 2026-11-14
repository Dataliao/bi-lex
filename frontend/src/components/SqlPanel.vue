<script setup lang="ts">
import { computed, ref } from 'vue'

import type { AnswerPayload } from '@/api/types'
import { copyText, formatLatency, formatTokens } from '@/utils/format'

/**
 * 生成的 SQL。
 *
 * 只放原文 + 成本指标，不做结构解析：这份 SQL 的用途是"人眼确认模型有没有理解对"，
 * 再叠一层语法树反而增加阅读负担。结构化诊断交给链路条与召回面板。
 */
const props = defineProps<{
  answer: AnswerPayload | null
  emptyNote?: string
}>()

const copied = ref(false)

const totalTokens = computed(() =>
  props.answer ? formatTokens(props.answer.token_in, props.answer.token_out) : '—',
)

async function copy(): Promise<void> {
  const ok = await copyText(props.answer?.sql ?? '')
  if (!ok) return
  copied.value = true
  window.setTimeout(() => {
    copied.value = false
  }, 1500)
}
</script>

<template>
  <section class="wb-card sqlp">
    <div class="wb-card__head">
      <span class="wb-card__title">生成的 SQL</span>
      <div class="sqlp__actions">
        <template v-if="answer">
          <span class="wb-pill wb-pill--neutral">
            {{ answer.path === 'deterministic' ? '确定性复用' : '模型生成' }}
          </span>
          <span class="wb-pill" :class="answer.exec_ok ? 'wb-pill--ok' : 'wb-pill--bad'">
            {{ answer.exec_ok ? '执行成功' : (answer.error_type ?? '失败') }}
          </span>
          <span class="wb-pill wb-pill--neutral">{{ formatLatency(answer.latency_ms) }}</span>
          <span class="wb-pill wb-pill--neutral" :title="`输入 ${answer.token_in} / 输出 ${answer.token_out}`">
            {{ totalTokens }} token
          </span>
          <span class="wb-pill wb-pill--neutral">{{ answer.row_count }} 行</span>
        </template>
        <button v-if="answer?.sql" class="sqlp__copy" type="button" @click="copy()">
          {{ copied ? '已复制' : '复制' }}
        </button>
      </div>
    </div>

    <div v-if="!answer" class="sqlp__blank">
      <span class="wb-muted">{{ emptyNote ?? '跑一次之后，这里显示模型生成的 SQL 与执行结果。' }}</span>
    </div>

    <template v-else>
      <pre v-if="answer.sql" class="wb-code sqlp__code" :class="{ 'sqlp__code--bad': !answer.exec_ok }">{{ answer.sql }}</pre>
      <p v-else class="wb-muted sqlp__blank">
        本次没有产出 SQL{{ answer.insufficient ? '（模型判定信息不足，需要澄清）' : '' }}。
      </p>

      <p v-if="answer.error_message" class="sqlp__error">
        {{ answer.error_type }}：{{ answer.error_message }}
      </p>

      <div v-if="answer.repairs.length > 0" class="sqlp__repairs">
        <span class="sqlp__repairs-title">修复动作 {{ answer.repair_count }} 次</span>
        <ul>
          <li v-for="r in answer.repairs" :key="r.attempt">
            <span class="wb-mono">#{{ r.attempt }}</span>
            <span class="wb-pill wb-pill--warn">{{ r.error_type }}</span>
            <span class="wb-secondary">{{ r.action }}</span>
          </li>
        </ul>
      </div>
    </template>
  </section>
</template>

<style scoped>
.sqlp {
  overflow: hidden;
}

.sqlp__actions {
  display: flex;
  align-items: center;
  gap: 6px;
  flex-wrap: wrap;
  justify-content: flex-end;
}

.sqlp__copy {
  border: 1px solid var(--wb-border);
  background: var(--wb-surface);
  color: var(--wb-text-secondary);
  font-size: 11.5px;
  font-family: inherit;
  padding: 1px 8px;
  border-radius: var(--wb-radius-sm);
  cursor: pointer;
}

.sqlp__copy:hover {
  border-color: var(--wb-border-strong);
  color: var(--wb-text);
}

.sqlp__blank {
  padding: 20px 16px;
  line-height: 1.6;
}

.sqlp__code {
  margin: 12px 16px;
  max-height: 320px;
}

.sqlp__code--bad {
  border-color: var(--wb-bad-soft);
}

.sqlp__error {
  margin: 0;
  padding: 0 16px 12px;
  font-size: 12px;
  color: var(--wb-bad);
  word-break: break-word;
}

.sqlp__repairs {
  border-top: 1px solid var(--wb-border);
  padding: 10px 16px 12px;
}

.sqlp__repairs-title {
  font-size: 12px;
  color: var(--wb-text-secondary);
}

.sqlp__repairs ul {
  list-style: none;
  margin: 6px 0 0;
  padding: 0;
  display: flex;
  flex-direction: column;
  gap: 4px;
  font-size: 12px;
}

.sqlp__repairs li {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
}
</style>
