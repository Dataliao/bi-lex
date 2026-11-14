<script setup lang="ts">
import { onMounted, ref } from 'vue'

import SqlBlock from '@/components/SqlBlock.vue'
import StateBlock from '@/components/StateBlock.vue'
import type { TraceItem } from '@/api/types'
import { useHistoryStore } from '@/stores/history'
import { formatLatency, formatTokens } from '@/utils/format'

/**
 * 历史搜索记录。
 *
 * 为什么这一列必须有 token：只看耗时无法区分"模型慢"和"Prompt 太胖"，
 * 这两件事的处置方式完全不同 —— 前者换模型/调超时，后者裁结构块。
 *
 * 详情只展示 trace 里真实存下来的东西（SQL / 结果数 / 成本）。
 * 召回与 Prompt 不在这里重放：trace 没存这两块，编一份假的比不显示更糟，
 * 想看就把问题填回输入框再跑一次（"重跑"）。
 */
const emit = defineEmits<{ rerun: [question: string] }>()

const history = useHistoryStore()
const selected = ref<TraceItem | null>(null)
const open = ref(false)

onMounted(() => {
  void history.load()
})

function pick(item: TraceItem): void {
  selected.value = item
  open.value = true
}

function rerun(): void {
  const question = selected.value?.question
  if (!question) return
  open.value = false
  emit('rerun', question)
}

function time(value: string | null): string {
  if (!value) return '—'
  return value.replace('T', ' ').slice(5, 16)
}
</script>

<template>
  <section class="wb-card hist">
    <div class="wb-card__head">
      <span class="wb-card__title">
        历史记录
        <span v-if="history.items.length > 0" class="wb-pill wb-pill--neutral">
          {{ history.items.length }}
        </span>
      </span>
      <button class="hist__refresh" type="button" @click="history.load()">刷新</button>
    </div>

    <StateBlock
      :state="history.state"
      :error="history.error"
      :empty="history.items.length === 0"
      empty-text="还没有使用记录"
      min-height="180px"
      @retry="history.load()"
    >
      <ul class="hist__list">
        <li v-for="item in history.items" :key="item.trace_id">
          <button class="hist__item" type="button" @click="pick(item)">
            <span class="hist__line">
              <span class="hist__dot" :class="item.exec_ok ? 'hist__dot--ok' : 'hist__dot--bad'" />
              <span class="hist__q" :title="item.question">{{ item.question }}</span>
            </span>
            <span class="hist__line hist__line--meta">
              <span class="hist__time">{{ time(item.created_at) }}</span>
              <span class="wb-pill wb-pill--neutral hist__channel">{{ item.channel }}</span>
              <span class="hist__cost">{{ formatLatency(item.latency_ms) }}</span>
              <span class="hist__cost">{{ formatTokens(item.token_in, item.token_out) }} tok</span>
            </span>
          </button>
        </li>
      </ul>
    </StateBlock>

    <p class="hist__note wb-muted">
      来源含测试台与外部调用（api / eval / replay / cli），pytest 的 test 记录已排除。
    </p>

    <el-drawer v-model="open" :title="'历史详情'" size="520px" direction="rtl" class="wb-drawer">
      <template v-if="selected">
        <p class="hist__drawer-q">{{ selected.question }}</p>

        <div class="hist__pills">
          <span class="wb-pill wb-pill--neutral">{{ time(selected.created_at) }}</span>
          <span class="wb-pill wb-pill--neutral">{{ selected.channel }}</span>
          <span class="wb-pill wb-pill--neutral">{{ selected.path }}</span>
          <span class="wb-pill" :class="selected.exec_ok ? 'wb-pill--ok' : 'wb-pill--bad'">
            {{ selected.exec_ok ? '执行成功' : (selected.error_type ?? '失败') }}
          </span>
        </div>

        <dl class="hist__kv">
          <dt>响应耗时</dt>
          <dd>{{ formatLatency(selected.latency_ms) }}</dd>
          <dt>token</dt>
          <dd>
            输入 {{ selected.token_in ?? '—' }} · 输出 {{ selected.token_out ?? '—' }} ·
            合计 {{ formatTokens(selected.token_in, selected.token_out) }}
          </dd>
          <dt>结果行数</dt>
          <dd>{{ selected.row_count ?? '—' }}</dd>
          <dt>快照</dt>
          <dd>{{ selected.snapshot_id ?? '—' }}</dd>
        </dl>

        <div class="hist__sql">
          <SqlBlock title="当时的 SQL" :sql="selected.sql" max-height="320px" />
        </div>

        <div class="hist__drawer-actions">
          <el-button type="primary" @click="rerun()">用这个问题重跑</el-button>
          <span class="wb-muted">重跑会真实调用一次模型</span>
        </div>
      </template>
    </el-drawer>
  </section>
</template>

<style scoped>
.hist {
  display: flex;
  flex-direction: column;
  overflow: hidden;
}

.hist__refresh {
  border: 0;
  background: transparent;
  color: var(--wb-text-muted);
  font-size: 11.5px;
  font-family: inherit;
  cursor: pointer;
}

.hist__refresh:hover {
  color: var(--wb-accent);
}

.hist__list {
  list-style: none;
  margin: 0;
  padding: 0;
  max-height: calc(100vh - 232px);
  overflow: auto;
}

.hist__item {
  display: flex;
  flex-direction: column;
  gap: 2px;
  width: 100%;
  padding: 8px 16px;
  border: 0;
  border-bottom: 1px solid var(--wb-border);
  background: transparent;
  font-family: inherit;
  text-align: left;
  cursor: pointer;
}

.hist__item:hover {
  background: var(--wb-surface-hover);
}

.hist__line {
  display: flex;
  align-items: center;
  gap: 6px;
  min-width: 0;
}

.hist__line--meta {
  padding-left: 12px;
}

.hist__dot {
  width: 5px;
  height: 5px;
  border-radius: 50%;
  flex: 0 0 auto;
  background: var(--wb-text-muted);
}

.hist__dot--ok {
  background: var(--wb-ok);
}

.hist__dot--bad {
  background: var(--wb-bad);
}

.hist__q {
  font-size: 12.5px;
  color: var(--wb-text);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.hist__time,
.hist__cost {
  font-family: var(--wb-mono);
  font-size: 11px;
  color: var(--wb-text-muted);
  white-space: nowrap;
}

.hist__cost:last-child {
  margin-left: auto;
}

.hist__channel {
  font-size: 10.5px;
  padding: 0 6px;
  line-height: 16px;
}

.hist__note {
  padding: 8px 16px 10px;
  border-top: 1px solid var(--wb-border);
  line-height: 1.5;
}

.hist__drawer-q {
  margin-bottom: 12px;
  line-height: 1.6;
  color: var(--wb-text);
}

.hist__pills {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  margin-bottom: 14px;
}

.hist__kv {
  display: grid;
  grid-template-columns: auto 1fr;
  gap: 4px 12px;
  margin: 0 0 14px;
  font-size: 12.5px;
}

.hist__kv dt {
  color: var(--wb-text-muted);
  white-space: nowrap;
}

.hist__kv dd {
  margin: 0;
  color: var(--wb-text-secondary);
  word-break: break-word;
}

.hist__sql {
  padding-top: 12px;
  border-top: 1px solid var(--wb-border);
}

.hist__drawer-actions {
  display: flex;
  align-items: center;
  gap: 10px;
  margin-top: 16px;
}
</style>
