/**
 * 测试台的核心状态：一次问答 + 它摊开的链路。
 *
 * 一个容易漏掉的点：问答会真实调模型，10~60 秒。**没有进度反馈的 30 秒等于卡死**，
 * 所以这里自己带一个秒表，页面直接读 `elapsed`，不用每个组件各写一个 setInterval。
 */

import { defineStore } from 'pinia'
import { computed, ref } from 'vue'

import { api, type QueryResult } from '@/modules/workbench/api'
import { usePrefsStore } from '@/modules/prefs/store'
import type { LoadState } from '@/shared/types/load'

export const useWorkbenchStore = defineStore('workbench', () => {
  const state = ref<LoadState>('idle')
  const current = ref<QueryResult | null>(null)
  const error = ref<string | null>(null)
  const elapsed = ref(0)
  const lastQuestion = ref<string | null>(null)

  const running = computed(() => state.value === 'loading')

  let timer: ReturnType<typeof setInterval> | null = null

  function startTimer(): void {
    stopTimer()
    elapsed.value = 0
    timer = setInterval(() => {
      elapsed.value += 1
    }, 1000)
  }

  function stopTimer(): void {
    if (timer !== null) {
      clearInterval(timer)
      timer = null
    }
  }

  async function run(question: string): Promise<QueryResult | null> {
    const prefs = usePrefsStore()
    state.value = 'loading'
    error.value = null
    lastQuestion.value = question
    startTimer()
    try {
      const result = await api.query({
        question,
        include_detail: true,
        use_vector: prefs.useVector,
      })
      current.value = result
      state.value = 'success'
      return result
    } catch (err) {
      current.value = null
      error.value = err instanceof Error ? err.message : String(err)
      state.value = 'error'
      return null
    } finally {
      stopTimer()
    }
  }

  function rerun(): Promise<QueryResult | null> {
    if (!lastQuestion.value) return Promise.resolve(null)
    return run(lastQuestion.value)
  }

  function clear(): void {
    state.value = 'idle'
    current.value = null
    error.value = null
    lastQuestion.value = null
    elapsed.value = 0
    stopTimer()
  }

  return { state, current, error, elapsed, running, lastQuestion, run, rerun, clear }
})
