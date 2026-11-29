/**
 * 痕迹列表。
 *
 * 只做"看"和"重跑"，不做删除 —— 删掉一条痕迹等于删掉"这次为什么错"的证据。
 * 默认只列 `channel=api`：混进回归脚本的记录之后，人自己刚问的那条会被冲走。
 */

import { defineStore } from 'pinia'
import { computed, ref } from 'vue'

import { api } from '@/modules/history/api'
import type { TraceItem } from '@/shared/api/types'
import type { LoadState } from '@/shared/types/load'

export const useHistoryStore = defineStore('history', () => {
  const items = ref<TraceItem[]>([])
  const state = ref<LoadState>('idle')
  const error = ref<string | null>(null)
  const onlyFailed = ref(false)
  /** 展开的那条（详情接口才带 SQL 与修复动作） */
  const openedId = ref<string | null>(null)
  const opened = ref<TraceItem | null>(null)

  const count = computed(() => items.value.length)

  async function refresh(): Promise<void> {
    state.value = 'loading'
    error.value = null
    try {
      items.value = await api.recent({ limit: 50, only_failed: onlyFailed.value })
      state.value = 'success'
      openedId.value = null
      opened.value = null
    } catch (err) {
      items.value = []
      error.value = err instanceof Error ? err.message : String(err)
      state.value = 'error'
    }
  }

  async function toggle(traceId: string): Promise<void> {
    if (openedId.value === traceId) {
      openedId.value = null
      opened.value = null
      return
    }
    openedId.value = traceId
    opened.value = null
    try {
      opened.value = await api.detail(traceId)
    } catch (err) {
      error.value = err instanceof Error ? err.message : String(err)
    }
  }

  return { items, state, error, onlyFailed, openedId, opened, count, refresh, toggle }
})
