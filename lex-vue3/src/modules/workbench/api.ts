/** 测试台接口：`POST /api/query`（一次完整问答，真实调用模型）。 */

import { http, request, TIMEOUT } from '@/shared/api/http'
import type { AnswerPayload, QueryDetail } from '@/shared/api/types'

/** 后端原始响应：主结果 + 可选的链路明细。拆成两半是前端自己的事（见下）。 */
interface QueryResponse extends AnswerPayload {
  detail?: QueryDetail | null
}

export interface QueryPayload {
  question: string
  include_detail?: boolean
  use_vector?: boolean
}

export interface QueryResult {
  answer: AnswerPayload
  detail: QueryDetail | null
}

export const api = {
  /** ⚠️ 会真实调用一次模型，超时按 4 分钟给。 */
  query: (payload: QueryPayload) =>
    request<QueryResult>(async () => {
      const response = await http.post<QueryResponse>('/api/query', payload, {
        timeout: TIMEOUT.diagnose,
      })
      const { detail, ...answer } = response.data
      return { data: { answer: answer as AnswerPayload, detail: detail ?? null } }
    }),
}
