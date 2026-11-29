/**
 * 服务健康状态（`GET /healthz`）。
 *
 * 四态在这里落地的意义：**连不上后端时，页面要告诉你去哪启动**，
 * 而不是让每个组件各自弹一句 "Network Error"。
 */

import { defineStore } from 'pinia'
import { computed, ref } from 'vue'

import { api } from '@/modules/health/api'
import type { HealthPayload } from '@/shared/api/types'
import type { LoadState } from '@/shared/types/load'

export const useHealthStore = defineStore('health', () => {
  const state = ref<LoadState>('idle')
  const data = ref<HealthPayload | null>(null)
  const error = ref<string | null>(null)

  const ready = computed(() => state.value === 'success' && data.value?.status === 'ok')
  const llmMissing = computed(
    () => state.value === 'success' && data.value != null && !data.value.llm_configured,
  )

  async function refresh(): Promise<void> {
    state.value = 'loading'
    error.value = null
    try {
      data.value = await api.health()
      state.value = 'success'
    } catch (err) {
      data.value = null
      error.value = err instanceof Error ? err.message : String(err)
      state.value = 'error'
    }
  }

  return { state, data, error, ready, llmMissing, refresh }
})
