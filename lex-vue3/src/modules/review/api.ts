/**
 * 挖掘与审核接口。
 *
 * 四个路径分得很细是有原因的：
 * - `/api/mine` 会真实调一次模型（十几秒），超时按长档给；
 * - `/decide` 只记结论，秒回；
 * - `/approve` 会写条目 + 重建发布，也很快，但**后果最大**，所以单独一个路径，
 *   不跟 `/decide` 合并 —— 合并之后"我只是想标一下"和"上线"就共用一个按钮了。
 */

import { http, request, TIMEOUT } from '@/shared/api/http'
import type {
  ApproveResult,
  ChangesetDetail,
  ChangesetSummary,
  DecideResult,
  MineResult,
} from '@/shared/api/types'

export interface MinePayload {
  question: string
  sql: string
  operator?: string
}

export const api = {
  mine: (payload: MinePayload) =>
    request<MineResult>(() => http.post<MineResult>('/api/mine', payload, { timeout: TIMEOUT.diagnose })),

  pending: (limit = 50) =>
    request<ChangesetSummary[]>(() =>
      http.get<ChangesetSummary[]>('/api/review/pending', { params: { limit } }),
    ),

  detail: (changesetId: number) =>
    request<ChangesetDetail>(() => http.get<ChangesetDetail>(`/api/review/item/${changesetId}`)),

  decide: (changesetId: number, body: { accepted?: number[]; rejected?: number[]; note?: string }) =>
    request<DecideResult>(() =>
      http.post<DecideResult>(`/api/review/item/${changesetId}/decide`, body),
    ),

  approve: (changesetId: number, note?: string) =>
    request<ApproveResult>(() =>
      http.post<ApproveResult>(`/api/review/item/${changesetId}/approve`, { note }, {
        timeout: TIMEOUT.build,
      }),
    ),

  discard: (changesetId: number, note?: string) =>
    request<{ changeset_id: number; status: string }>(() =>
      http.post(`/api/review/item/${changesetId}/discard`, { note }),
    ),
}
