<script setup lang="ts">
import { onMounted } from 'vue'

import { useHistoryStore } from '@/modules/history/store'
import StateBlock from '@/shared/components/StateBlock.vue'
import type { TraceItem } from '@/shared/api/types'

/**
 * 痕迹卡：最近问了什么、错在哪、修复了几次。
 *
 * 放在测试台侧栏，是因为它回答的是同一个问题 —— "刚才那问为什么不对"。
 * 它不负责统计与回归（那是另一条流水线的事），所以只有列表 + 展开详情。
 */
const history = useHistoryStore()

const emit = defineEmits<{ rerun: [question: string] }>()

function verdict(trace: TraceItem): { cls: string; text: string } {
  if (trace.insufficient) return { cls: 'wb-pill--warn', text: '认输' }
  if (!trace.exec_ok) return { cls: 'wb-pill--bad', text: trace.error_type || '失败' }
  return { cls: 'wb-pill--ok', text: `${trace.row_count ?? 0} 行` }
}

onMounted(() => {
  void history.refresh()
})
</script>

<template>
  <div class="wb-card history">
    <header class="wb-card__head">
      <h2 class="wb-card__title">
        最近问答
        <span class="wb-pill wb-pill--neutral">{{ history.count }}</span>
      </h2>
      <label class="history__filter">
        <el-switch v-model="history.onlyFailed" size="small" @change="history.refresh()" />
        <span class="wb-muted">只看失败</span>
      </label>
    </header>

    <StateBlock
      :state="history.state"
      :error="history.error"
      :empty="history.count === 0"
      empty-text="还没有问答记录（页面提问才会留痕，脚本调用记在 cli 通道）"
      loading-text="读取痕迹…"
      min-height="140px"
      @retry="history.refresh()"
    >
      <ul class="history__list">
        <li v-for="item in history.items" :key="item.trace_id" class="history__row">
          <button type="button" class="history__line" @click="history.toggle(item.trace_id)">
            <span class="history__q">{{ item.question }}</span>
            <span class="history__meta">
              <span class="wb-pill" :class="verdict(item).cls">{{ verdict(item).text }}</span>
              <span class="wb-muted">{{ item.latency_ms ?? '—' }} ms</span>
              <span class="wb-muted">{{ (item.created_at || '').slice(11, 16) }}</span>
            </span>
          </button>

          <div v-if="history.openedId === item.trace_id" class="history__detail">
            <p v-if="!history.opened" class="wb-muted">读取详情…</p>
            <template v-else>
              <pre class="history__sql wb-code">{{ history.opened.sql || '（没有生成 SQL）' }}</pre>
              <p v-if="history.opened.error_message" class="history__err wb-bad">
                {{ history.opened.error_type }}：{{ history.opened.error_message }}
              </p>
              <ul v-if="(history.opened.repairs || []).length" class="history__repairs">
                <li v-for="(r, i) in history.opened.repairs" :key="i">
                  <span class="wb-mono">#{{ r.attempt }} {{ r.action }}</span>
                  <span class="wb-muted"> {{ r.error_type }}</span>
                </li>
              </ul>
              <div class="history__ops">
                <el-button size="small" @click="emit('rerun', item.question)">用这个问题再跑一次</el-button>
                <span class="wb-muted">路径 {{ history.opened.path }} · token {{ history.opened.token_in }} + {{ history.opened.token_out }}</span>
              </div>
            </template>
          </div>
        </li>
      </ul>
    </StateBlock>
  </div>
</template>

<style scoped>
.history {
  display: flex;
  flex-direction: column;
  min-height: 0;
}

.history__filter {
  display: flex;
  align-items: center;
  gap: 6px;
}

.history__list {
  list-style: none;
  margin: 0;
  padding: 4px;
  max-height: 46vh;
  overflow: auto;
}

.history__row + .history__row {
  border-top: 1px solid var(--wb-border);
}

.history__line {
  width: 100%;
  display: flex;
  flex-direction: column;
  gap: 4px;
  padding: 8px;
  text-align: left;
  border: none;
  background: none;
  cursor: pointer;
  color: var(--wb-text);
  border-radius: var(--wb-radius-sm);
}

.history__line:hover {
  background: var(--wb-surface-hover);
}

.history__q {
  font-size: 12.5px;
  line-height: 1.45;
  display: -webkit-box;
  -webkit-line-clamp: 2;
  -webkit-box-orient: vertical;
  overflow: hidden;
}

.history__meta {
  display: flex;
  align-items: center;
  gap: 8px;
}

.history__detail {
  padding: 0 8px 10px;
  display: flex;
  flex-direction: column;
  gap: 6px;
}

.history__sql {
  margin: 0;
  padding: 8px;
  max-height: 160px;
  overflow: auto;
  font-size: 11.5px;
  line-height: 1.6;
  white-space: pre-wrap;
  word-break: break-word;
  color: var(--wb-text-secondary);
  background: var(--wb-surface-sunken);
  border: 1px solid var(--wb-border);
  border-radius: var(--wb-radius-sm);
}

.history__err {
  font-size: 12px;
  word-break: break-word;
}

.history__repairs {
  margin: 0;
  padding-left: 16px;
  font-size: 12px;
}

.history__ops {
  display: flex;
  align-items: center;
  gap: 10px;
  flex-wrap: wrap;
}
</style>
