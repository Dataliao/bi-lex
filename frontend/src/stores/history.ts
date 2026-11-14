/**
 * 历史搜索记录。
 *
 * 边界很清楚：这里只做**列表**，不猜"这条属于哪次运行"。
 * 详情来自 `query_trace` 本身（问题 / SQL / 耗时 / token），
 * 召回与 Prompt 只对"刚刚在页面上跑过的那一次"可见 —— trace 里没有存这两块，
 * 硬凑一份假的明细比不显示更糟。
 */

import { defineStore } from 'pinia'
import { ref } from 'vue'

import { api } from '@/api/client'
import type { TraceItem } from '@/api/types'
import type { LoadState } from './health'

/** 默认只看真实使用：pytest 的 `test` 通道会把列表刷满。 */
const CHANNELS = 'api,eval,replay,cli'

export const useHistoryStore = defineStore('history', () => {
  const state = ref<LoadState>('idle')
  const items = ref<TraceItem[]>([])
  const error = ref<string | null>(null)

  async function load(limit = 30): Promise<void> {
    // 首次进入用骨架屏；之后刷新不再把列表打回"加载中"，否则每跑一次闪一下
    if (state.value !== 'success') state.value = 'loading'
    error.value = null
    try {
      items.value = await api.traces({ limit, channels: CHANNELS })
      state.value = 'success'
    } catch (err) {
      items.value = []
      error.value = err instanceof Error ? err.message : String(err)
      state.value = 'error'
    }
  }

  return { state, items, error, load }
})
