/** 痕迹接口：最近问答列表 + 单条详情。 */

import { http, request } from '@/shared/api/http'
import type { TraceItem } from '@/shared/api/types'

export interface TraceQuery {
  limit?: number
  channel?: string
  only_failed?: boolean
}

export const api = {
  recent: (params: TraceQuery = {}) =>
    request<TraceItem[]>(() => http.get<TraceItem[]>('/api/traces', { params })),

  detail: (traceId: string) =>
    request<TraceItem>(() => http.get<TraceItem>(`/api/traces/${traceId}`)),
}
