<script setup lang="ts">
import { computed, ref, watch } from 'vue'

/**
 * 结果表。
 *
 * 不用 `el-table`：后端单次最多 500 行，组件库的行渲染在 500 行时明显掉帧，
 * 而这里需要的只是"看数"，原生表格 + 前端分页更轻也更稳。
 */
const props = withDefaults(
  defineProps<{
    columns: string[]
    rows: unknown[][]
    pageSize?: number
  }>(),
  { pageSize: 50 },
)

const page = ref(1)

watch(
  () => props.rows,
  () => {
    page.value = 1
  },
)

const totalPages = computed(() =>
  props.rows.length === 0 ? 1 : Math.ceil(props.rows.length / props.pageSize),
)

const paged = computed(() => {
  const start = (page.value - 1) * props.pageSize
  return props.rows.slice(start, start + props.pageSize)
})

function display(value: unknown): string {
  if (value === null || value === undefined) return '—'
  if (typeof value === 'object') return JSON.stringify(value)
  return String(value)
}
</script>

<template>
  <div class="grid">
    <div v-if="rows.length === 0" class="grid__empty">
      <span class="wb-muted">执行成功，但结果为空（0 行）—— 通常是过滤条件或取值映射不对</span>
    </div>

    <div v-else class="grid__scroll">
      <table class="grid__table">
        <thead>
          <tr>
            <th class="grid__idx">#</th>
            <th v-for="(col, i) in columns" :key="i">{{ col }}</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="(row, ri) in paged" :key="ri">
            <td class="grid__idx">{{ (page - 1) * pageSize + ri + 1 }}</td>
            <td v-for="(cell, ci) in row" :key="ci" :class="{ 'grid__num': typeof cell === 'number' }">
              {{ display(cell) }}
            </td>
          </tr>
        </tbody>
      </table>
    </div>

    <div v-if="totalPages > 1" class="grid__pager">
      <el-pagination
        v-model:current-page="page"
        :page-size="pageSize"
        :total="rows.length"
        layout="prev, pager, next, total"
        small
        background
      />
    </div>
  </div>
</template>

<style scoped>
.grid {
  display: flex;
  flex-direction: column;
  min-width: 0;
}

.grid__scroll {
  overflow: auto;
  max-height: 420px;
  border: 1px solid var(--wb-border);
  border-radius: var(--wb-radius);
}

.grid__table {
  width: 100%;
  border-collapse: collapse;
  font-size: 12.5px;
}

.grid__table th,
.grid__table td {
  padding: 6px 10px;
  border-bottom: 1px solid var(--wb-border);
  text-align: left;
  white-space: nowrap;
}

.grid__table th {
  position: sticky;
  top: 0;
  z-index: 1;
  background: var(--wb-surface-sunken);
  color: var(--wb-text-secondary);
  font-weight: 500;
  font-size: 12px;
}

.grid__table tbody tr:hover {
  background: var(--wb-surface-hover);
}

.grid__table tbody tr:last-child td {
  border-bottom: 0;
}

.grid__idx {
  width: 44px;
  color: var(--wb-text-muted);
  text-align: right;
}

.grid__num {
  font-family: var(--wb-mono);
  text-align: right;
}

.grid__empty {
  padding: 20px 16px;
  border: 1px dashed var(--wb-border);
  border-radius: var(--wb-radius);
  text-align: center;
}

.grid__pager {
  display: flex;
  justify-content: flex-end;
  padding-top: 8px;
}
</style>
