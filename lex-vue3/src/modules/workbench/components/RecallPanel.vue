<script setup lang="ts">
import { computed } from 'vue'

import type { RecallBlock } from '@/shared/api/types'

/**
 * 召回结果。
 *
 * 展示的是"问题里的说法被词典认成了什么"。两列信息缺一不可：
 * 命中了哪些条目（`hits`），以及库里没有精确匹配时给出的候选取值（`candidates`）。
 * 只给命中数不给明细，等于让人相信一个看不见的过程。
 */
const props = defineProps<{ recall: RecallBlock | null }>()

const hits = computed(() => props.recall?.hits ?? [])
const candidates = computed(() => props.recall?.candidates ?? [])
const counts = computed(
  () => props.recall?.counts ?? { terms: 0, values: 0, relations: 0 },
)

function where(table: string | null, column: string | null): string {
  if (!table && !column) return '—'
  if (!column) return table ?? '—'
  return table ? `${table}.${column}` : column
}
</script>

<template>
  <section class="wb-card recall">
    <div class="wb-card__head">
      <span class="wb-card__title">
        召回结果
        <span v-if="recall" class="wb-pill wb-pill--neutral">{{ recall.hit_count }} 条命中</span>
        <span v-if="recall" class="wb-pill" :class="recall.vector_used ? 'wb-pill--ok' : 'wb-pill--neutral'">
          {{ recall.vector_used ? '含向量召回' : '仅精确匹配' }}
        </span>
      </span>
    </div>

    <div v-if="!recall" class="recall__blank">
      <span class="wb-muted">跑一次之后，这里显示问题命中了哪些词条、哪些取值。</span>
    </div>

    <template v-else>
      <div class="recall__counts">
        <div class="recall__count">
          <span class="recall__num">{{ counts.terms }}</span>
          <span class="recall__label">字段 / 指标说明</span>
        </div>
        <div class="recall__count">
          <span class="recall__num">{{ counts.values }}</span>
          <span class="recall__label">取值对照</span>
        </div>
        <div class="recall__count">
          <span class="recall__num">{{ counts.relations }}</span>
          <span class="recall__label">关联关系</span>
        </div>
        <p class="recall__hint wb-muted">
          这三个数才是"真正进了 Prompt"的条数；上面的命中数是召回池，池子会被裁剪。
        </p>
      </div>

      <div v-if="hits.length === 0" class="recall__blank">
        <span class="wb-muted">
          本次没有召回任何词条。结构块会兜底整库注入，模型仍能生成 —— 但业务口径要靠它自己猜。
        </span>
      </div>

      <div v-else class="recall__scroll">
        <table class="recall__table">
          <thead>
            <tr>
              <th class="recall__score-col">分数</th>
              <th>命中条目</th>
              <th class="recall__type-col">类型</th>
              <th>位置</th>
              <th class="recall__biz-col">业务名</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="hit in hits" :key="hit.entity_id">
              <td class="recall__score">{{ hit.score.toFixed(2) }}</td>
              <td class="recall__name">{{ hit.name }}</td>
              <td class="recall__type-col">
                <span class="wb-pill wb-pill--neutral">{{ hit.entity_type }}</span>
              </td>
              <td class="recall__where wb-mono">{{ where(hit.table, hit.column) }}</td>
              <td class="recall__biz-col">{{ hit.business_name ?? '—' }}</td>
            </tr>
          </tbody>
        </table>
      </div>

      <div v-if="candidates.length > 0" class="recall__cands">
        <div class="recall__cands-head">
          <span class="recall__sub-title">候选取值</span>
          <span class="wb-muted">库里没有精确匹配时给出，避免模型臆造</span>
        </div>
        <ul class="recall__cand-list">
          <li v-for="(c, i) in candidates" :key="i" class="recall__cand">
            <span class="recall__score">{{ c.similarity?.toFixed(2) ?? '—' }}</span>
            <code class="recall__where">{{ where(c.table, c.column) }}</code>
            <span class="recall__arrow">→</span>
            <span class="recall__cand-value">{{ c.value }}</span>
            <span v-if="c.freq" class="wb-muted">出现 {{ c.freq }} 次</span>
          </li>
        </ul>
      </div>

      <p v-if="recall.vector_note" class="recall__note wb-muted">
        向量备注：{{ recall.vector_note }}
      </p>
    </template>
  </section>
</template>

<style scoped>
.recall {
  overflow: hidden;
}

.recall__blank {
  padding: 20px 16px;
  line-height: 1.6;
}

.recall__counts {
  display: flex;
  align-items: stretch;
  gap: 0;
  border-bottom: 1px solid var(--wb-border);
  flex-wrap: wrap;
}

.recall__count {
  display: flex;
  flex-direction: column;
  gap: 1px;
  padding: 10px 16px;
  border-right: 1px solid var(--wb-border);
  min-width: 118px;
}

.recall__num {
  font-family: var(--wb-mono);
  font-size: 16px;
  color: var(--wb-text);
}

.recall__label {
  font-size: 11.5px;
  color: var(--wb-text-muted);
}

.recall__hint {
  flex: 1 1 240px;
  align-self: center;
  padding: 10px 16px;
  line-height: 1.5;
  margin: 0;
}

.recall__scroll {
  max-height: 360px;
  overflow: auto;
}

.recall__table {
  width: 100%;
  border-collapse: collapse;
  font-size: 12.5px;
}

.recall__table th,
.recall__table td {
  padding: 6px 12px;
  border-bottom: 1px solid var(--wb-border);
  text-align: left;
  white-space: nowrap;
}

.recall__table th {
  position: sticky;
  top: 0;
  background: var(--wb-surface-sunken);
  color: var(--wb-text-secondary);
  font-weight: 500;
  font-size: 12px;
  z-index: 1;
}

.recall__table tbody tr:last-child td {
  border-bottom: 0;
}

.recall__score-col {
  width: 62px;
}

.recall__score {
  font-family: var(--wb-mono);
  color: var(--wb-text-muted);
  text-align: right;
}

.recall__name {
  color: var(--wb-text);
  white-space: normal;
  word-break: break-word;
}

.recall__where {
  font-family: var(--wb-mono);
  color: var(--wb-text-secondary);
}

.recall__type-col {
  width: 92px;
}

.recall__biz-col {
  color: var(--wb-text-secondary);
  white-space: normal;
}

.recall__cands {
  border-top: 1px solid var(--wb-border);
  padding: 10px 16px 12px;
}

.recall__cands-head {
  display: flex;
  align-items: baseline;
  gap: 8px;
  margin-bottom: 6px;
}

.recall__sub-title {
  font-size: 12px;
  font-weight: 500;
  color: var(--wb-text);
}

.recall__cand-list {
  list-style: none;
  margin: 0;
  padding: 0;
  display: flex;
  flex-direction: column;
  gap: 3px;
  font-size: 12px;
}

.recall__cand {
  display: flex;
  align-items: baseline;
  gap: 6px;
  flex-wrap: wrap;
}

.recall__arrow {
  color: var(--wb-text-muted);
}

.recall__cand-value {
  font-family: var(--wb-mono);
  color: var(--wb-text);
}

.recall__note {
  padding: 0 16px 12px;
  line-height: 1.5;
}

@media (max-width: 720px) {
  .recall__type-col,
  .recall__biz-col {
    display: none;
  }
}
</style>
