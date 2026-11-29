/**
 * 审核台状态。
 *
 * 核心取舍：**勾选是本地状态，直到点"上线"才一起提交**。
 * 每勾一下就打一次接口的话，用户改主意时会在库里留下一串无意义的审核记录；
 * 而审核记录是要被人回头看的东西，不该记录犹豫过程。
 */

import { defineStore } from 'pinia'
import { computed, ref } from 'vue'

import { api } from '@/modules/review/api'
import type { ChangesetDetail, ChangesetSummary, MineResult } from '@/shared/api/types'
import type { LoadState } from '@/shared/types/load'

type Banner = { kind: 'ok' | 'warn' | 'bad'; text: string } | null

export const useReviewStore = defineStore('review', () => {
  const pending = ref<ChangesetSummary[]>([])
  const state = ref<LoadState>('idle')
  const error = ref<string | null>(null)

  const selectedId = ref<number | null>(null)
  const detail = ref<ChangesetDetail | null>(null)
  const detailState = ref<LoadState>('idle')
  const detailError = ref<string | null>(null)

  /** 本地勾选：下标 → 是否采纳。加载详情时用后端值初始化。 */
  const accepted = ref<Set<number>>(new Set())

  const mining = ref(false)
  const approving = ref(false)
  const discarding = ref(false)
  const banner = ref<Banner>(null)

  const question = ref('')
  const sql = ref('')
  const lastMine = ref<MineResult | null>(null)

  const acceptedCount = computed(() => accepted.value.size)
  const changeCount = computed(() => detail.value?.changes.length ?? 0)
  const canApprove = computed(
    () => !!detail.value && detail.value.status === 'draft' && acceptedCount.value > 0 && !approving.value,
  )

  function _syncAcceptedFromDetail(): void {
    const next = new Set<number>()
    detail.value?.changes.forEach((change, idx) => {
      if (change.accepted) next.add(idx)
    })
    accepted.value = next
  }

  async function refresh(): Promise<void> {
    state.value = 'loading'
    error.value = null
    try {
      pending.value = await api.pending()
      state.value = 'success'
      // 选中的批次如果被签/被作废，列表刷新后要跟着重选，否则详情区停在旧状态
      if (selectedId.value != null && !pending.value.some((p) => p.changeset_id === selectedId.value)) {
        selectedId.value = pending.value[0]?.changeset_id ?? null
      }
      if (selectedId.value == null && pending.value.length > 0) {
        selectedId.value = pending.value[0].changeset_id
      }
      if (selectedId.value != null) await load(selectedId.value)
      else {
        detail.value = null
        detailState.value = 'success'
      }
    } catch (err) {
      error.value = err instanceof Error ? err.message : String(err)
      state.value = 'error'
    }
  }

  async function load(changesetId: number): Promise<void> {
    selectedId.value = changesetId
    detailState.value = 'loading'
    detailError.value = null
    try {
      detail.value = await api.detail(changesetId)
      _syncAcceptedFromDetail()
      detailState.value = 'success'
    } catch (err) {
      detail.value = null
      detailError.value = err instanceof Error ? err.message : String(err)
      detailState.value = 'error'
    }
  }

  function toggle(index: number, value: boolean): void {
    const next = new Set(accepted.value)
    if (value) next.add(index)
    else next.delete(index)
    accepted.value = next
  }

  async function mine(): Promise<void> {
    if (mining.value) return
    if (question.value.trim().length < 2 || sql.value.trim().length < 6) {
      banner.value = { kind: 'warn', text: '问题和 SQL 都要填（SQL 至少 6 个字符）' }
      return
    }
    mining.value = true
    banner.value = null
    try {
      const result = await api.mine({ question: question.value.trim(), sql: sql.value.trim() })
      lastMine.value = result
      banner.value =
        result.change_count > 0
          ? {
              kind: 'ok',
              text: `挖出 ${result.change_count} 条改动（术语 ${result.counts.term} / 同义词 ${result.counts.synonym} / 口径 ${result.counts.rule}），已进待审`,
            }
          : { kind: 'warn', text: '这条 SQL 里没有挖出新的知识（可能词典里已经有了）' }
      await refresh()
      await load(result.changeset_id)
    } catch (err) {
      // 502 = 模型不通；与"挖出 0 条"必须分开提示，否则会以为模型没东西可挖
      banner.value = { kind: 'bad', text: err instanceof Error ? err.message : String(err) }
    } finally {
      mining.value = false
    }
  }

  async function approve(): Promise<void> {
    const current = detail.value
    if (!current || approving.value) return
    approving.value = true
    banner.value = null
    try {
      const indices = Array.from(accepted.value).sort((a, b) => a - b)
      const rejected = current.changes.map((_, idx) => idx).filter((idx) => !accepted.value.has(idx))
      // 先落审核结论再上线：这样"谁批了哪几条"在库里是留下的，
      // 而不是只体现在最终内容上。
      await api.decide(current.changeset_id, { accepted: indices, rejected })
      const result = await api.approve(current.changeset_id)
      const skipped = result.skipped.length
        ? `，跳过 ${result.skipped.length} 条（冲突或已被改过）`
        : ''
      banner.value = {
        kind: 'ok',
        text: `已上线：应用 ${result.applied} 条${skipped} → 发布 #${result.release_id}（${result.entry_count} 条目）`,
      }
      await refresh()
    } catch (err) {
      banner.value = { kind: 'bad', text: err instanceof Error ? err.message : String(err) }
    } finally {
      approving.value = false
    }
  }

  async function discard(): Promise<void> {
    const current = detail.value
    if (!current || discarding.value) return
    discarding.value = true
    banner.value = null
    try {
      await api.discard(current.changeset_id, '审核台整批作废')
      banner.value = { kind: 'warn', text: `批次 #${current.changeset_id} 已作废（记录保留）` }
      await refresh()
    } catch (err) {
      banner.value = { kind: 'bad', text: err instanceof Error ? err.message : String(err) }
    } finally {
      discarding.value = false
    }
  }

  function clearBanner(): void {
    banner.value = null
  }

  return {
    pending,
    state,
    error,
    selectedId,
    detail,
    detailState,
    detailError,
    accepted,
    acceptedCount,
    changeCount,
    canApprove,
    mining,
    approving,
    discarding,
    banner,
    question,
    sql,
    lastMine,
    refresh,
    load,
    toggle,
    mine,
    approve,
    discard,
    clearBanner,
  }
})
