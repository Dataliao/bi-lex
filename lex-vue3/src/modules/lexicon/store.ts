/**
 * 词典状态与构建。
 *
 * 这个 store 存在的唯一原因：**空词典是静默失败**。
 * 服务能起来、问题能提交，但召回为空 → 生成只能靠 schema 硬猜，
 * 结果看着"像模型笨"，实际是词典没建。页面必须能一眼看出这件事。
 */

import { defineStore } from 'pinia'
import { computed, ref } from 'vue'

import { api } from '@/modules/lexicon/api'
import type { LexiconBuildResult, LexiconStatus } from '@/shared/api/types'
import type { LoadState } from '@/shared/types/load'

export const useLexiconStore = defineStore('lexicon', () => {
  const status = ref<LexiconStatus | null>(null)
  const state = ref<LoadState>('idle')
  const error = ref<string | null>(null)

  const building = ref(false)
  /** 构建结果留在页面上（而不是弹一个 toast 就消失）：数字要能对着日志核。 */
  const lastBuild = ref<LexiconBuildResult | null>(null)
  const buildError = ref<string | null>(null)
  /** 开发期直通：候选一步放行到 active。生产必须关掉。 */
  const promote = ref(true)

  const ready = computed(() => status.value?.ready === true)
  const candidateCount = computed(() => status.value?.by_status?.candidate ?? 0)
  const activeCount = computed(() => status.value?.by_status?.active ?? 0)
  /** 构建过但没放行：有候选、没有可检索条目。这是最容易误判成"构建失败"的状态。 */
  const builtButNotPromoted = computed(
    () => !ready.value && candidateCount.value > 0 && activeCount.value === 0,
  )

  async function refresh(): Promise<void> {
    state.value = 'loading'
    error.value = null
    try {
      status.value = await api.status()
      state.value = 'success'
    } catch (err) {
      status.value = null
      error.value = err instanceof Error ? err.message : String(err)
      state.value = 'error'
    }
  }

  async function build(): Promise<void> {
    if (building.value) return
    building.value = true
    buildError.value = null
    try {
      lastBuild.value = await api.build(promote.value)
      // 建完立刻刷新状态：快照号变了，页面上的"快照 #N"必须跟上，
      // 否则会出现"构建成功但页面显示未构建"的错觉。
      await refresh()
    } catch (err) {
      buildError.value = err instanceof Error ? err.message : String(err)
    } finally {
      building.value = false
    }
  }

  return {
    status,
    state,
    error,
    building,
    lastBuild,
    buildError,
    promote,
    ready,
    candidateCount,
    activeCount,
    builtButNotPromoted,
    refresh,
    build,
  }
})
